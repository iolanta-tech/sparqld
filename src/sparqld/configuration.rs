//! Resolve startup configuration and watch it for changes.

use std::collections::BTreeSet;
use std::io;
use std::path::{Component, Path, PathBuf};
use std::sync::{Arc, RwLock, mpsc};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use notify::{Event, EventKind, RecommendedWatcher, RecursiveMode, Watcher};

use super::{ActiveDataset, Sparqld, State};
use crate::config::{Config, HttpConfig};
use crate::watcher::RELOAD_DEBOUNCE;
use crate::{SparqldOptions, SparqldResult};

impl Sparqld {
    /// Load startup configuration and watch both sources and configuration by default.
    ///
    /// Directory and source-option overrides follow the CLI precedence. If
    /// neither a directory override nor a configured directory is present,
    /// use the directory that contains the configuration file.
    pub fn from_config(
        working_directory: &Path,
        config_path: Option<&Path>,
        directory: Option<PathBuf>,
        patterns: Vec<String>,
        query_timeout: Option<Duration>,
        watch: Option<bool>,
    ) -> SparqldResult<Self> {
        DatasetConfiguration::new(
            working_directory,
            config_path,
            directory,
            patterns,
            query_timeout,
            true,
        )?
        .open(watch.unwrap_or(true))
    }

    /// Load a configured dataset and subscribe before reading its initial settings.
    fn open_configuration(settings: DatasetConfiguration, watch: bool) -> SparqldResult<Self> {
        let subscription = watch
            .then(|| -> SparqldResult<_> {
                let (control, events) = mpsc::channel();
                let watcher = settings.subscribe(control.clone())?;
                Ok((watcher, (control, events)))
            })
            .transpose()?;
        let state = Arc::new(RwLock::new(State {
            active: settings.load(watch)?,
            configuration_error: None,
        }));
        let configuration = subscription
            .map(|(watcher, events)| {
                ConfigurationWatcher::start(watcher, events, settings, Arc::clone(&state))
            })
            .transpose()?;
        Ok(Self {
            state,
            _configuration: configuration,
        })
    }
}

/// Configuration path and the application's overrides.
pub struct DatasetConfiguration {
    /// Absolute configuration path, whether present or yet to be created.
    config_file: PathBuf,
    /// Whether absence of the configuration file is an error.
    required: bool,
    /// Application directory override.
    directory: Option<PathBuf>,
    /// Application source pattern overrides.
    patterns: Vec<String>,
    /// Application timeout override.
    query_timeout: Option<Duration>,
    /// Whether an omitted directory defaults to the configuration directory.
    default_directory: bool,
}

/// Work signalled by the configuration watcher.
enum ConfigEvent {
    /// The configured file changed.
    Reload,
    /// The filesystem watcher failed.
    Failed(String),
    /// The dataset is closing.
    Stop,
}

/// Subscription channels used by the configuration watcher.
type ConfigChannels = (mpsc::Sender<ConfigEvent>, mpsc::Receiver<ConfigEvent>);

/// Paths resolved for the current configuration watch.
struct ConfigSubscription {
    /// Backend subscription retained while processing events.
    _watcher: RecommendedWatcher,
}

impl DatasetConfiguration {
    /// Resolve the CLI configuration path and overrides.
    pub fn for_service(
        working_directory: &Path,
        config_path: Option<&Path>,
        directory: Option<PathBuf>,
        patterns: Vec<String>,
        query_timeout: Option<Duration>,
    ) -> SparqldResult<Self> {
        Self::new(
            working_directory,
            config_path,
            directory,
            patterns,
            query_timeout,
            false,
        )
    }

    /// Resolve the configuration path and overrides.
    fn new(
        working_directory: &Path,
        config_path: Option<&Path>,
        directory: Option<PathBuf>,
        patterns: Vec<String>,
        query_timeout: Option<Duration>,
        default_directory: bool,
    ) -> SparqldResult<Self> {
        let working_directory = working_directory.canonicalize()?;
        let config_file = working_directory.join(config_path.unwrap_or(Path::new("sparqld.toml")));
        if config_file.file_name().is_none() || config_file.parent().is_none() {
            return Err(io::Error::other("configuration path must name a file").into());
        }
        Ok(Self {
            config_file,
            required: config_path.is_some(),
            directory: directory.map(|directory| working_directory.join(directory)),
            patterns,
            query_timeout,
            default_directory,
        })
    }

    /// Parse current configuration and resolve source and HTTP settings.
    pub(crate) fn options(&self) -> io::Result<(SparqldOptions, HttpConfig)> {
        let parent = self
            .config_file
            .parent()
            .expect("configuration has a parent");
        let file_is_symlink = self
            .config_file
            .symlink_metadata()
            .is_ok_and(|metadata| metadata.is_symlink());
        let explicit = (self.required || file_is_symlink).then_some(self.config_file.as_path());
        let config = Config::load(parent, explicit)?;
        config.resolve_sources(
            self.directory.clone(),
            self.patterns.clone(),
            self.query_timeout,
            self.default_directory.then(|| parent.to_owned()),
        )
    }

    /// Load the dataset and optionally watch its sources and configuration.
    pub(crate) fn open(self, watch: bool) -> SparqldResult<Sparqld> {
        Sparqld::open_configuration(self, watch)
    }

    /// Parse current configuration and prepare a replacement dataset.
    fn load(&self, watch: bool) -> SparqldResult<ActiveDataset> {
        let (options, _) = self.options()?;
        ActiveDataset::open(options, watch)
    }

    /// Resolve each symlink along the configuration path and retain its location.
    fn watch_paths(&self) -> io::Result<Vec<PathBuf>> {
        const MAX_LINKS: usize = 40;
        let mut paths = Vec::new();
        let mut candidate = self.config_file.clone();
        'resolve: loop {
            let mut components = candidate.components();
            let mut path = PathBuf::new();
            while let Some(component) = components.next() {
                if component == Component::ParentDir {
                    path.pop();
                    continue;
                }
                path.push(component.as_os_str());
                if let Ok(link) = path.read_link() {
                    if paths.len() == MAX_LINKS {
                        return Err(io::Error::other(format!(
                            "Too many symlinks while resolving {}",
                            self.config_file.display(),
                        )));
                    }
                    candidate = path.with_file_name(link).join(components.as_path());
                    paths.push(path);
                    continue 'resolve;
                }
            }
            paths.push(path);
            return Ok(paths);
        }
    }

    /// Watch the requested configuration and the symlink target path, if present.
    fn subscribe(&self, sender: mpsc::Sender<ConfigEvent>) -> SparqldResult<ConfigSubscription> {
        let watch_paths = self.watch_paths()?;
        // The first link's parent stays reachable when its target moves.
        let parent = watch_paths[0]
            .ancestors()
            .skip(1)
            .find(|directory| directory.is_dir())
            .ok_or_else(|| io::Error::other("configuration path has no accessible parent"))?;
        let mut directories = BTreeSet::new();
        directories.insert(parent.to_owned());
        for target in &watch_paths {
            let ancestors = target.ancestors().skip(1);
            let shared = ancestors
                .clone()
                .find(|ancestor| parent.starts_with(ancestor));
            directories.extend(
                ancestors
                    .take_while(|ancestor| Some(*ancestor) != shared)
                    .chain(shared)
                    .filter(|ancestor| ancestor.is_dir())
                    .map(Path::to_owned),
            );
        }
        let watched_directory = parent.to_owned();
        let mut watcher = notify::recommended_watcher(move |event: notify::Result<Event>| {
            let message = match event {
                Ok(event) if event.need_rescan() => {
                    ConfigEvent::Failed("Filesystem watcher missed configuration changes".into())
                }
                Ok(event)
                    if event.paths.contains(&watched_directory) && !watched_directory.is_dir() =>
                {
                    ConfigEvent::Failed(format!(
                        "Configuration directory disappeared: {}",
                        watched_directory.display()
                    ))
                }
                Ok(event)
                    if !matches!(event.kind, EventKind::Access(_))
                        && event.paths.iter().any(|changed| {
                            watch_paths.iter().any(|target| target.starts_with(changed))
                        }) =>
                {
                    ConfigEvent::Reload
                }
                Err(error) => ConfigEvent::Failed(format!("Configuration watch error: {error}")),
                _ => return,
            };
            let _ = sender.send(message);
        })?;
        for directory in directories {
            watcher.watch(&directory, RecursiveMode::NonRecursive)?;
        }
        Ok(ConfigSubscription { _watcher: watcher })
    }
}

/// Own the configuration filesystem subscription and its processing thread.
pub(super) struct ConfigurationWatcher {
    /// Channel used to request worker shutdown.
    control: mpsc::Sender<ConfigEvent>,
    /// Thread joined when the dataset closes.
    worker: Option<JoinHandle<()>>,
}

impl ConfigurationWatcher {
    /// Start processing configuration changes after the initial load.
    fn start(
        subscription: ConfigSubscription,
        (control, events): ConfigChannels,
        settings: DatasetConfiguration,
        state: Arc<RwLock<State>>,
    ) -> io::Result<Self> {
        let sender = control.clone();
        let worker = thread::Builder::new()
            .name("sparqld-config-watcher".into())
            .spawn(move || watch_configuration(events, &settings, &state, sender, subscription))?;
        Ok(Self {
            control,
            worker: Some(worker),
        })
    }
}

impl Drop for ConfigurationWatcher {
    fn drop(&mut self) {
        let _ = self.control.send(ConfigEvent::Stop);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

/// Publish valid configuration changes and surface invalid ones to subsequent reads.
fn watch_configuration(
    events: mpsc::Receiver<ConfigEvent>,
    settings: &DatasetConfiguration,
    state: &RwLock<State>,
    control: mpsc::Sender<ConfigEvent>,
    mut subscription: ConfigSubscription,
) {
    while let Some(event) = next_config_event(&events) {
        match event {
            ConfigEvent::Reload => {
                let mut state = state.write().expect("dataset state lock poisoned");
                let replacement = (|| {
                    // Subscribe before loading so edits during a directory replacement are queued.
                    let next = settings.subscribe(control.clone())?;
                    drop(std::mem::replace(&mut subscription, next));
                    settings.load(true)
                })();
                match replacement {
                    Ok(active) => {
                        let previous = std::mem::replace(&mut state.active, active);
                        state.configuration_error = None;
                        drop(state);
                        drop(previous);
                    }
                    Err(error) => {
                        state.configuration_error = Some(format!(
                            "Could not reload {}: {error}",
                            settings.config_file.display()
                        ));
                    }
                }
            }
            ConfigEvent::Failed(message) => {
                let mut state = state.write().expect("dataset state lock poisoned");
                state.configuration_error = Some(message);
                return;
            }
            ConfigEvent::Stop => return,
        }
    }
}

/// Coalesce save and replacement events before starting a configuration reload.
fn next_config_event(events: &mpsc::Receiver<ConfigEvent>) -> Option<ConfigEvent> {
    let mut event = events.recv().ok()?;
    while matches!(event, ConfigEvent::Reload) {
        match events.recv_timeout(RELOAD_DEBOUNCE) {
            Ok(next) => event = next,
            Err(mpsc::RecvTimeoutError::Timeout) => break,
            Err(mpsc::RecvTimeoutError::Disconnected) => return None,
        }
    }
    Some(event)
}
