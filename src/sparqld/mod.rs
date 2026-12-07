//! Open and query a live directory-backed dataset in the current process.

mod configuration;
mod query;
#[cfg(test)]
mod tests;

pub use configuration::DatasetConfiguration;
pub use query::DatasetQueryResults;

use std::io;
use std::sync::{Arc, RwLock};

use oxigraph::store::Store;

use self::configuration::ConfigurationWatcher;
use crate::patterns::SourcePatterns;
use crate::query::QueryPolicy;
use crate::watcher::DirectoryWatcher;
use crate::{DatasetStats, SparqldOptions, SparqldResult, load_dataset, new_dataset};

/// An in-process sparqld instance backed by a directory of RDF sources.
///
/// Each read captures a consistent view. When watching is enabled, a read
/// arriving during a reload waits until the reload is published.
pub struct Sparqld {
    /// Current dataset and configuration status.
    state: Arc<RwLock<State>>,
    /// Configuration watcher and reload worker, when enabled.
    _configuration: Option<ConfigurationWatcher>,
}

/// Current dataset and error from the latest configuration reload.
struct State {
    /// Last successfully opened dataset.
    active: ActiveDataset,
    /// Configuration error reported when new reads are admitted.
    configuration_error: Option<String>,
}

/// Store, query policy and source watcher for the current configuration.
struct ActiveDataset {
    /// Store used to capture Oxigraph read snapshots.
    store: Store,
    /// Execution budget for queries admitted to this store.
    policy: QueryPolicy,
    /// Live source watcher, when enabled.
    watcher: Option<DirectoryWatcher>,
    /// Source counts from the initial load.
    stats: DatasetStats,
}

impl ActiveDataset {
    /// Load the configured directory and subscribe to its source changes.
    fn open(options: SparqldOptions, watch: bool) -> SparqldResult<Self> {
        let directory = options.directory.canonicalize()?;
        let patterns = SourcePatterns::compile(&options.patterns).map_err(io::Error::other)?;
        let store = new_dataset()?;
        let (watcher, stats) = if watch {
            let (watcher, stats) =
                DirectoryWatcher::start_with_patterns(directory, store.clone(), patterns)?;
            (Some(watcher), stats)
        } else {
            let load = load_dataset(&directory, &store, &patterns)?;
            (None, load.stats())
        };
        Ok(Self {
            store,
            policy: QueryPolicy::new(options.query_timeout),
            watcher,
            stats,
        })
    }
}

impl Sparqld {
    /// Load a dataset with explicit settings, optionally watching its sources.
    pub fn open(options: SparqldOptions, watch: bool) -> SparqldResult<Self> {
        let state = Arc::new(RwLock::new(State {
            active: ActiveDataset::open(options, watch)?,
            configuration_error: None,
        }));
        Ok(Self {
            state,
            _configuration: None,
        })
    }

    /// Return counts from the initial source load.
    pub(crate) fn stats(&self) -> DatasetStats {
        self.state
            .read()
            .expect("dataset state lock poisoned")
            .active
            .stats
    }
}
