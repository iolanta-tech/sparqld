//! Watch directory changes and publish debounced source reloads.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, RwLock, RwLockReadGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use notify::event::{CreateKind, RemoveKind};
use notify::{Event, EventKind, RecommendedWatcher, RecursiveMode, Watcher};

use oxigraph::store::Store;

use crate::patterns::SourcePatterns;
use crate::{DatasetStats, SparqldResult, load_dataset, loader};

/// Quiet interval used to combine filesystem events into one reload batch.
pub(crate) const RELOAD_DEBOUNCE: Duration = Duration::from_millis(500);

/// Input delivered to the filesystem worker's control channel.
enum Message {
    /// A filesystem event or watcher backend error.
    Event(notify::Result<Event>),
    /// Request to stop the worker.
    Stop,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
/// Observed change applied to a filesystem path.
enum FileChange {
    /// A path was created.
    Created,
    /// An existing path was modified.
    Changed,
    /// A path was removed.
    Deleted,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
/// Filesystem entry classification used in change diagnostics.
enum EntryKind {
    /// A regular file was observed.
    File,
    /// A directory was observed.
    Directory,
    /// The entry type could not be determined from events or filesystem state.
    Unknown,
}

impl EntryKind {
    /// Return the entry label used at the start of a log message.
    fn noun(self) -> &'static str {
        match self {
            Self::File => "File",
            Self::Directory => "Directory",
            Self::Unknown => "Path",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
/// Coalesced change and entry type for one filesystem path.
struct PathChange {
    /// Change after merging all observed events for the path.
    change: FileChange,
    /// Best available classification of the changed entry.
    entry_kind: EntryKind,
}

impl PathChange {
    /// Combine changes while preserving known entry types when the next type is unknown.
    fn merge(self, next: Self) -> Self {
        Self {
            change: self.change.merge(next.change),
            entry_kind: match next.entry_kind {
                EntryKind::Unknown => self.entry_kind,
                entry_kind => entry_kind,
            },
        }
    }
}

impl FileChange {
    /// Combine consecutive events, treating deletion followed by creation as modification.
    fn merge(self, next: Self) -> Self {
        match (self, next) {
            (Self::Created, Self::Changed) => Self::Created,
            (Self::Deleted, Self::Created) => Self::Changed,
            (_, next) => next,
        }
    }

    /// Return the past-tense action used in change diagnostics.
    fn verb(self) -> &'static str {
        match self {
            Self::Created => "created",
            Self::Changed => "changed",
            Self::Deleted => "deleted",
        }
    }
}

/// Own the filesystem subscription and reload worker for one served directory.
pub(crate) struct DirectoryWatcher {
    /// Backend watcher kept alive for the lifetime of the subscription.
    watcher: Option<RecommendedWatcher>,
    /// Channel used to deliver events and request worker shutdown.
    control: Sender<Message>,
    /// Worker joined when the directory watcher is dropped.
    worker: Option<JoinHandle<()>>,
    /// Reload admission and current diagnostics shared with readers.
    status: Arc<RwLock<WatchStatus>>,
}

/// State visible to readers after a completed reload.
pub(crate) struct WatchStatus {
    /// Terminal filesystem watcher error, if any.
    pub(crate) failure: Option<String>,
    /// Latest per-source load errors.
    pub(crate) load_errors: BTreeMap<PathBuf, String>,
}

impl DirectoryWatcher {
    #[cfg(test)]
    pub(crate) fn start(directory: PathBuf, dataset: Store) -> SparqldResult<(Self, DatasetStats)> {
        Self::start_with_patterns(directory, dataset, SourcePatterns::all())
    }

    /// Start watching before the initial load, then process queued changes with source patterns.
    pub(crate) fn start_with_patterns(
        directory: PathBuf,
        dataset: Store,
        source_patterns: SourcePatterns,
    ) -> SparqldResult<(Self, DatasetStats)> {
        let (control, events) = mpsc::channel();
        let event_control = control.clone();
        let mut watcher = notify::recommended_watcher(move |event| {
            let _ = event_control.send(Message::Event(event));
        })?;
        watcher.watch(&directory, RecursiveMode::Recursive)?;

        // The watch is active before the initial load, so changes made while it
        // is loading remain queued for the worker and cannot be missed.
        let load = load_dataset(&directory, &dataset, &source_patterns)?;
        let stats = load.stats();
        let loaded_sources = load.loaded_sources;
        let status = Arc::new(RwLock::new(WatchStatus {
            failure: None,
            load_errors: load.load_errors,
        }));
        let worker_status = Arc::clone(&status);
        let worker = thread::Builder::new()
            .name("sparqld-watcher".into())
            .spawn(move || {
                watch(
                    events,
                    directory,
                    dataset,
                    source_patterns,
                    loaded_sources,
                    worker_status,
                )
            })?;

        Ok((
            Self {
                watcher: Some(watcher),
                control,
                worker: Some(worker),
                status,
            },
            stats,
        ))
    }

    /// Admit a new read when no source reload is in progress.
    pub(crate) fn read_status(&self) -> RwLockReadGuard<'_, WatchStatus> {
        self.status.read().expect("source watcher lock poisoned")
    }
}

impl Drop for DirectoryWatcher {
    fn drop(&mut self) {
        self.watcher.take();
        let _ = self.control.send(Message::Stop);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

/// Coalesce filesystem events and reload changed paths after the debounce interval.
fn watch(
    events: Receiver<Message>,
    directory: PathBuf,
    dataset: Store,
    source_patterns: SourcePatterns,
    mut loaded_sources: BTreeSet<PathBuf>,
    status: Arc<RwLock<WatchStatus>>,
) {
    let mut reload_at: Option<Instant> = None;
    let mut changed_paths = BTreeMap::new();

    loop {
        let message = if let Some(deadline) = reload_at {
            match events.recv_timeout(deadline.saturating_duration_since(Instant::now())) {
                Ok(message) => message,
                Err(RecvTimeoutError::Timeout) => {
                    let mut status = status.write().expect("source watcher lock poisoned");
                    reload(
                        &directory,
                        &changed_paths,
                        &dataset,
                        &mut loaded_sources,
                        &mut status,
                        &source_patterns,
                    );
                    changed_paths.clear();
                    reload_at = None;
                    continue;
                }
                Err(RecvTimeoutError::Disconnected) => return,
            }
        } else {
            match events.recv() {
                Ok(message) => message,
                Err(_) => return,
            }
        };

        match message {
            Message::Event(Ok(event)) => {
                if event.need_rescan() {
                    mark_watch_failure(&status, "Filesystem watcher missed source changes".into());
                    return;
                }
                if event.paths.contains(&directory) && !directory.is_dir() {
                    mark_watch_failure(
                        &status,
                        format!("Watched directory disappeared: {}", directory.display()),
                    );
                    return;
                }
                let Some(change) = file_change(&event) else {
                    continue;
                };
                let event_entry_kind = explicit_entry_kind(&event).or_else(|| {
                    event
                        .paths
                        .iter()
                        .find_map(|path| existing_entry_kind(path))
                });
                for path in event.paths {
                    let entry_kind = explicit_entry_kind_from_kind(event.kind)
                        .or_else(|| existing_entry_kind(&path))
                        .or(event_entry_kind)
                        .unwrap_or(EntryKind::Unknown);
                    let change = PathChange { change, entry_kind };
                    changed_paths
                        .entry(path)
                        .and_modify(|previous| *previous = previous.merge(change))
                        .or_insert(change);
                }
                reload_at = Some(Instant::now() + RELOAD_DEBOUNCE);
            }
            Message::Event(Err(error)) => {
                mark_watch_failure(&status, format!("Filesystem watch error: {error}"));
            }
            Message::Stop => return,
        }
    }
}

/// Record a terminal watch failure for new reads and log the cause.
fn mark_watch_failure(status: &RwLock<WatchStatus>, message: String) {
    log::error!("{message}");
    status
        .write()
        .expect("source watcher lock poisoned")
        .failure = Some(message);
}

/// Format a set of changed paths relative to the served directory.
fn format_changed_paths(directory: &Path, paths: &BTreeSet<PathBuf>) -> String {
    if paths.is_empty() {
        return "filesystem changes".to_owned();
    }
    paths
        .iter()
        .map(|path| {
            let relative = path.strip_prefix(directory).unwrap_or(path);
            if relative.as_os_str().is_empty() {
                ".".to_owned()
            } else {
                relative.display().to_string()
            }
        })
        .collect::<Vec<_>>()
        .join(", ")
}

/// Format one changed path, representing the served directory itself as a dot.
fn format_changed_path(directory: &Path, path: &Path) -> String {
    let relative = path.strip_prefix(directory).unwrap_or(path);
    if relative.as_os_str().is_empty() {
        ".".to_owned()
    } else {
        relative.display().to_string()
    }
}

/// Classify filesystem events that can change the dataset's source content.
fn file_change(event: &Event) -> Option<FileChange> {
    match event.kind {
        EventKind::Any | EventKind::Modify(_) => Some(FileChange::Changed),
        EventKind::Create(_) => Some(FileChange::Created),
        EventKind::Remove(_) => Some(FileChange::Deleted),
        _ => None,
    }
}

/// Read a file or directory classification explicitly carried by an event.
fn explicit_entry_kind(event: &Event) -> Option<EntryKind> {
    explicit_entry_kind_from_kind(event.kind)
}

/// Extract a file or directory classification from a create or remove event kind.
fn explicit_entry_kind_from_kind(kind: EventKind) -> Option<EntryKind> {
    match kind {
        EventKind::Create(CreateKind::File) | EventKind::Remove(RemoveKind::File) => {
            Some(EntryKind::File)
        }
        EventKind::Create(CreateKind::Folder) | EventKind::Remove(RemoveKind::Folder) => {
            Some(EntryKind::Directory)
        }
        _ => None,
    }
}

/// Classify a path from its current filesystem state.
fn existing_entry_kind(path: &Path) -> Option<EntryKind> {
    if path.is_dir() {
        Some(EntryKind::Directory)
    } else if path.is_file() {
        Some(EntryKind::File)
    } else {
        None
    }
}

/// Reload a batch, update source tracking, and log each observed path's outcome.
fn reload(
    directory: &Path,
    changed_paths: &BTreeMap<PathBuf, PathChange>,
    dataset: &Store,
    loaded_sources: &mut BTreeSet<PathBuf>,
    status: &mut WatchStatus,
    source_patterns: &SourcePatterns,
) {
    let path_set = changed_paths.keys().cloned().collect::<BTreeSet<_>>();
    let paths = format_changed_paths(directory, &path_set);
    match loader::retry::reload_with_retries(
        directory,
        &path_set,
        loaded_sources,
        &status.load_errors,
        dataset,
        source_patterns,
    ) {
        Ok(report) => {
            for message in reload_messages(directory, changed_paths, &report) {
                log::info!("{message}");
            }
            *loaded_sources = report.loaded_sources;
            status.load_errors = report.load_errors;
        }
        Err(error) => {
            let message = format!("Could not reload {paths}: {error}");
            log::error!("{message}; continuing to serve the previous dataset");
            status.failure = Some(message);
        }
    }
}

/// Format per-path reload outcomes, including dependent sources and loading failures.
fn reload_messages(
    directory: &Path,
    changed_paths: &BTreeMap<PathBuf, PathChange>,
    report: &loader::ReloadReport,
) -> Vec<String> {
    changed_paths
        .iter()
        .map(|(path, observed)| {
            let relative = path.strip_prefix(directory).unwrap_or(path);
            let direct = report.updates.iter().find(|update| update.path == relative);
            let direct_failure = report
                .failures
                .iter()
                .find(|failure| failure.path == relative);
            let change = if path.exists() {
                observed.change
            } else {
                FileChange::Deleted
            };
            let entry_kind = match observed.entry_kind {
                EntryKind::Unknown if direct.is_some() || direct_failure.is_some() => {
                    EntryKind::File
                }
                entry_kind => entry_kind,
            };
            let prefix = format!(
                "{} {}: {}",
                entry_kind.noun(),
                change.verb(),
                format_changed_path(directory, path)
            );

            if entry_kind == EntryKind::Directory {
                return format!("{prefix}; ignored");
            }

            if let Some(failure) = direct_failure {
                return format!("{prefix}; {}", failure_message(failure));
            }
            if let Some(update) = direct {
                return format!("{prefix}; {}", direct_update_message(update));
            }

            let dependent_updates = report
                .impacts
                .get(relative)
                .into_iter()
                .flatten()
                .filter_map(|source| report.updates.iter().find(|update| &update.path == source))
                .collect::<Vec<_>>();
            let dependent_failures = report
                .impacts
                .get(relative)
                .into_iter()
                .flatten()
                .filter_map(|source| {
                    report
                        .failures
                        .iter()
                        .find(|failure| &failure.path == source)
                })
                .collect::<Vec<_>>();
            if !dependent_failures.is_empty() {
                return match dependent_failures.as_slice() {
                    [failure] => format!("{prefix}; {}", failure_message(failure)),
                    failures => format!(
                        "{prefix}; failed to load dependent source files: {}",
                        failures
                            .iter()
                            .map(|failure| failure.path.display().to_string())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ),
                };
            }
            match dependent_updates.as_slice() {
                [] => format!("{prefix}; ignored"),
                [update] => format!("{prefix}; {}", dependent_update_message(update)),
                updates => format!("{prefix}; updated {} dependent source files", updates.len()),
            }
        })
        .collect()
}

/// Format the attempted format, target graph, and diagnostic for a failed source.
fn failure_message(failure: &loader::SourceFailure) -> String {
    format!(
        "failed to load as {} into {}: {}",
        failure.format, failure.graph, failure.error
    )
}

/// Describe a directly changed source's graph update and quad count.
fn direct_update_message(update: &loader::SourceUpdate) -> String {
    let action = match update.kind {
        loader::SourceUpdateKind::Loaded => "loaded as",
        loader::SourceUpdateKind::Reloaded => "reloaded as",
        loader::SourceUpdateKind::Removed => "removed",
    };
    format!(
        "{action} {} ({})",
        update.graph,
        triple_count(update.triples)
    )
}

/// Describe a dependent source's graph update and quad count.
fn dependent_update_message(update: &loader::SourceUpdate) -> String {
    let action = match update.kind {
        loader::SourceUpdateKind::Loaded => "loaded",
        loader::SourceUpdateKind::Reloaded => "reloaded",
        loader::SourceUpdateKind::Removed => "removed",
    };
    format!(
        "{action} {} ({})",
        update.graph,
        triple_count(update.triples)
    )
}

/// Format a quad count with the appropriate plural suffix for log messages.
fn triple_count(count: usize) -> String {
    let suffix = if count == 1 { "" } else { "s" };
    format!("{count} triple{suffix}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::Duration;

    use oxigraph::model::{NamedNodeRef, QuadRef};
    use tempfile::tempdir;

    #[test]
    fn reloads_created_modified_and_deleted_files() {
        let directory = tempdir().unwrap();
        let dataset = Store::new().unwrap();
        let (watcher, stats) =
            DirectoryWatcher::start(directory.path().to_owned(), dataset.clone()).unwrap();
        assert_eq!(stats.loaded_files, 0);

        let source = directory.path().join("source.ttl");
        fs::write(&source, "<urn:subject> <urn:predicate> <urn:first> .").unwrap();
        wait_until(|| contains_object(&dataset, "urn:first"));

        fs::write(&source, "<urn:subject> <urn:predicate> <urn:second> .").unwrap();
        wait_until(|| {
            contains_object(&dataset, "urn:second") && !contains_object(&dataset, "urn:first")
        });

        fs::remove_file(source).unwrap();
        wait_until(|| !contains_object(&dataset, "urn:second"));
        drop(watcher);
    }

    #[test]
    fn reports_a_watcher_backend_failure_to_new_readers() {
        let directory = tempdir().unwrap();
        let (watcher, _) =
            DirectoryWatcher::start(directory.path().to_owned(), Store::new().unwrap()).unwrap();
        watcher
            .control
            .send(Message::Event(Err(notify::Error::generic(
                "backend failed",
            ))))
            .unwrap();

        wait_until(|| watcher.read_status().failure.is_some());
        assert_eq!(
            watcher.read_status().failure.as_deref(),
            Some("Filesystem watch error: backend failed")
        );
    }

    #[test]
    fn formats_changed_paths_relative_to_the_served_directory() {
        let directory = Path::new("/srv/documents");
        let paths = BTreeSet::from([
            directory.join("zeta.ttl"),
            directory.join("nested/alpha.md"),
        ]);

        assert_eq!(
            format_changed_paths(directory, &paths),
            "nested/alpha.md, zeta.ttl"
        );
    }

    #[test]
    fn describes_each_files_loader_outcome() {
        let directory = tempdir().unwrap();
        for relative in [
            "stylesheets/extra.css",
            "index.md",
            "index.js",
            "foo.yamlld",
        ] {
            let path = directory.path().join(relative);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, "source").unwrap();
        }
        let changed_paths = BTreeMap::from([
            (
                directory.path().join("stylesheets/extra.css"),
                PathChange {
                    change: FileChange::Changed,
                    entry_kind: EntryKind::File,
                },
            ),
            (
                directory.path().join("index.md"),
                PathChange {
                    change: FileChange::Changed,
                    entry_kind: EntryKind::File,
                },
            ),
            (
                directory.path().join("index.js"),
                PathChange {
                    change: FileChange::Created,
                    entry_kind: EntryKind::File,
                },
            ),
            (
                directory.path().join("foo.yamlld"),
                PathChange {
                    change: FileChange::Created,
                    entry_kind: EntryKind::File,
                },
            ),
        ]);
        let report = loader::ReloadReport {
            loaded_sources: BTreeSet::from([
                PathBuf::from("foo.yamlld"),
                PathBuf::from("index.md"),
            ]),
            load_errors: BTreeMap::new(),
            updates: vec![
                loader::SourceUpdate {
                    path: PathBuf::from("foo.yamlld"),
                    graph: "sparqld:foo.yamlld".to_owned(),
                    triples: 8,
                    kind: loader::SourceUpdateKind::Loaded,
                },
                loader::SourceUpdate {
                    path: PathBuf::from("index.md"),
                    graph: "sparqld:index.md".to_owned(),
                    triples: 5,
                    kind: loader::SourceUpdateKind::Reloaded,
                },
            ],
            failures: Vec::new(),
            impacts: BTreeMap::from([
                (
                    PathBuf::from("foo.yamlld"),
                    BTreeSet::from([PathBuf::from("foo.yamlld")]),
                ),
                (
                    PathBuf::from("index.md"),
                    BTreeSet::from([PathBuf::from("index.md")]),
                ),
                (PathBuf::from("index.js"), BTreeSet::new()),
                (PathBuf::from("stylesheets/extra.css"), BTreeSet::new()),
            ]),
        };

        assert_eq!(
            reload_messages(directory.path(), &changed_paths, &report),
            [
                "File created: foo.yamlld; loaded as sparqld:foo.yamlld (8 triples)",
                "File created: index.js; ignored",
                "File changed: index.md; reloaded as sparqld:index.md (5 triples)",
                "File changed: stylesheets/extra.css; ignored",
            ]
        );
    }

    #[test]
    fn describes_a_failed_source_with_its_path_and_graph() {
        let directory = tempdir().unwrap();
        let source = directory.path().join("broken.xml");
        fs::write(&source, "<rdf:RDF></rdf:RDF>").unwrap();
        let changed_paths = BTreeMap::from([(
            source,
            PathChange {
                change: FileChange::Created,
                entry_kind: EntryKind::File,
            },
        )]);
        let error = "XML namespaces are required in RDF/XML";
        let report = loader::ReloadReport {
            loaded_sources: BTreeSet::new(),
            load_errors: BTreeMap::from([(PathBuf::from("broken.xml"), error.to_owned())]),
            updates: vec![loader::SourceUpdate {
                path: PathBuf::from("broken.xml"),
                graph: "sparqld:broken.xml".to_owned(),
                triples: 3,
                kind: loader::SourceUpdateKind::Removed,
            }],
            failures: vec![loader::SourceFailure {
                path: PathBuf::from("broken.xml"),
                graph: "sparqld:broken.xml".to_owned(),
                format: "RDF/XML",
                error: error.to_owned(),
            }],
            impacts: BTreeMap::from([(
                PathBuf::from("broken.xml"),
                BTreeSet::from([PathBuf::from("broken.xml")]),
            )]),
        };

        assert_eq!(
            reload_messages(directory.path(), &changed_paths, &report),
            [
                "File created: broken.xml; failed to load as RDF/XML into sparqld:broken.xml: XML namespaces are required in RDF/XML"
            ]
        );
    }

    #[test]
    fn describes_a_deleted_directory_as_a_directory() {
        let directory = tempdir().unwrap();
        let deleted = directory.path().join("examples/context-files/people");
        let changed_paths = BTreeMap::from([(
            deleted,
            PathChange {
                change: FileChange::Deleted,
                entry_kind: EntryKind::Directory,
            },
        )]);
        let report = loader::ReloadReport {
            loaded_sources: BTreeSet::new(),
            load_errors: BTreeMap::new(),
            updates: Vec::new(),
            failures: Vec::new(),
            impacts: BTreeMap::from([(
                PathBuf::from("examples/context-files/people"),
                BTreeSet::new(),
            )]),
        };

        assert_eq!(
            reload_messages(directory.path(), &changed_paths, &report),
            ["Directory deleted: examples/context-files/people; ignored"]
        );
    }

    #[test]
    fn does_not_attribute_a_source_failure_to_its_created_directory() {
        let directory = tempdir().unwrap();
        let created = directory.path().join("conversations");
        fs::create_dir(&created).unwrap();
        let source = created.join("user.txt");
        fs::write(&source, "Use the SPARQL endpoint").unwrap();
        let changed_paths = BTreeMap::from([
            (
                created,
                PathChange {
                    change: FileChange::Created,
                    entry_kind: EntryKind::Directory,
                },
            ),
            (
                source,
                PathChange {
                    change: FileChange::Created,
                    entry_kind: EntryKind::File,
                },
            ),
        ]);
        let error = "The subject of a triple must be an IRI or a blank node";
        let report = loader::ReloadReport {
            loaded_sources: BTreeSet::new(),
            load_errors: BTreeMap::from([(
                PathBuf::from("conversations/user.txt"),
                error.to_owned(),
            )]),
            updates: Vec::new(),
            failures: vec![loader::SourceFailure {
                path: PathBuf::from("conversations/user.txt"),
                graph: "sparqld:conversations/user.txt".to_owned(),
                format: "N-Triples",
                error: error.to_owned(),
            }],
            impacts: BTreeMap::from([
                (
                    PathBuf::from("conversations"),
                    BTreeSet::from([PathBuf::from("conversations/user.txt")]),
                ),
                (
                    PathBuf::from("conversations/user.txt"),
                    BTreeSet::from([PathBuf::from("conversations/user.txt")]),
                ),
            ]),
        };

        assert_eq!(
            reload_messages(directory.path(), &changed_paths, &report),
            [
                "Directory created: conversations; ignored",
                "File created: conversations/user.txt; failed to load as N-Triples into sparqld:conversations/user.txt: The subject of a triple must be an IRI or a blank node",
            ]
        );
    }

    #[test]
    fn takes_the_entry_kind_from_remove_events() {
        let directory = tempdir().unwrap();
        let event = Event::new(EventKind::Remove(RemoveKind::Folder))
            .add_path(directory.path().join("deleted"));

        assert_eq!(explicit_entry_kind(&event), Some(EntryKind::Directory));
    }

    fn contains_object(dataset: &Store, object: &str) -> bool {
        dataset
            .contains(QuadRef::new(
                NamedNodeRef::new("urn:subject").unwrap(),
                NamedNodeRef::new("urn:predicate").unwrap(),
                NamedNodeRef::new(object).unwrap(),
                NamedNodeRef::new("sparqld:source.ttl").unwrap(),
            ))
            .unwrap()
    }

    fn wait_until(mut condition: impl FnMut() -> bool) {
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if condition() {
                return;
            }
            thread::sleep(Duration::from_millis(20));
        }
        panic!("timed out waiting for the dataset to reload");
    }
}
