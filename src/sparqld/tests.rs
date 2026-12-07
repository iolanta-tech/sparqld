use std::fs;
use std::sync::{Arc, RwLock, mpsc};
use std::thread;
use std::time::{Duration, Instant};

use oxigraph::model::{GraphName, NamedNode, NamedOrBlankNode, Variable};
use oxigraph::sparql::CancellationToken;
use oxigraph::store::Store;

use super::{ActiveDataset, DatasetQueryResults, Sparqld, State};
use crate::query::QueryPolicy;
use crate::{DatasetStats, QueryError, SparqldOptions};

impl Sparqld {
    /// Wrap a seeded test store as a dataset.
    pub(crate) fn from_store(store: Store, policy: QueryPolicy) -> Self {
        Self {
            state: Arc::new(RwLock::new(State {
                active: ActiveDataset {
                    store,
                    policy,
                    watcher: None,
                    stats: DatasetStats {
                        loaded_files: 0,
                        failed_files: 0,
                        ignored_files: 0,
                        triples: 0,
                    },
                },
                configuration_error: None,
            })),
            _configuration: None,
        }
    }

    /// Hold the configuration publication lock in a transport cancellation test.
    pub(crate) fn hold_configuration_lock(&self) -> impl Drop + '_ {
        self.state.write().expect("dataset state lock poisoned")
    }
}

#[test]
fn respects_explicit_dataset_and_requested_default_graph() {
    let directory = tempfile::tempdir().unwrap();
    fs::write(
        directory.path().join("first.ttl"),
        "<urn:first> <urn:value> <urn:object> .",
    )
    .unwrap();
    fs::write(
        directory.path().join("second.ttl"),
        "<urn:second> <urn:value> <urn:object> .",
    )
    .unwrap();
    let dataset = Sparqld::open(
        SparqldOptions {
            directory: directory.path().to_owned(),
            patterns: Vec::new(),
            query_timeout: None,
        },
        false,
    )
    .unwrap();
    let first = GraphName::from(NamedNode::new("sparqld:first.ttl").unwrap());
    assert!(ask(&dataset, "ASK { <urn:second> ?p ?o }", None));
    assert!(ask(&dataset, "ASK { <urn:first> ?p ?o }", Some(&first)));
    assert!(!ask(&dataset, "ASK { <urn:second> ?p ?o }", Some(&first)));
    assert!(!ask(
        &dataset,
        "ASK { <urn:first> ?p ?o }",
        Some(&GraphName::DefaultGraph)
    ));
    assert!(ask(
        &dataset,
        "ASK FROM <sparqld:second.ttl> { <urn:second> ?p ?o }",
        Some(&first)
    ));
    assert!(!ask(
        &dataset,
        "ASK FROM NAMED <sparqld:second.ttl> { <urn:first> ?p ?o }",
        None
    ));
    assert!(ask(
        &dataset,
        "ASK FROM NAMED <sparqld:second.ttl> { GRAPH ?graph { <urn:second> ?p ?o } }",
        None
    ));
    assert!(!ask(
        &dataset,
        "ASK FROM NAMED <sparqld:second.ttl> { GRAPH ?graph { <urn:first> ?p ?o } }",
        None
    ));
}

#[test]
fn applies_native_bindings_and_namespaces_without_serializing_terms() {
    let directory = tempfile::tempdir().unwrap();
    fs::write(
        directory.path().join("source.ttl"),
        r#"<urn:key> <urn:retained:value> "quoted \"value\""@en ."#,
    )
    .unwrap();
    let dataset = Sparqld::open(
        SparqldOptions {
            directory: directory.path().to_owned(),
            patterns: Vec::new(),
            query_timeout: None,
        },
        false,
    )
    .unwrap();
    let key = Variable::new("key").unwrap();
    let object = Variable::new("object").unwrap();
    let binding = NamedNode::new("urn:key").unwrap().into();
    let query = "PREFIX ex: <urn:retained:> SELECT ?key ?object WHERE { ?key ex:value ?object }";
    let DatasetQueryResults::Solutions { rows, .. } = dataset
        .query_with_bindings(
            query,
            None,
            &[("ex".into(), "urn:overridden:".into())],
            &[(key, binding)],
        )
        .unwrap()
    else {
        panic!("SELECT must return solutions");
    };
    assert_eq!(rows.len(), 1);
    let expected =
        oxigraph::model::Literal::new_language_tagged_literal(r#"quoted "value""#, "en").unwrap();
    assert_eq!(rows[0].get(&object), Some(&expected.into()));
}

#[test]
fn reloads_configuration_and_sources_without_changing_admitted_snapshots() {
    let directory = tempfile::tempdir().unwrap();
    let root = directory.path();
    for folder in ["first", "second"] {
        fs::create_dir(root.join(folder)).unwrap();
        fs::write(
            root.join(folder).join("source.ttl"),
            format!("<urn:{folder}> <urn:value> <urn:object> ."),
        )
        .unwrap();
    }
    let config = root.join("sparqld.toml");
    fs::write(&config, "directory = 'first'").unwrap();
    let dataset = Sparqld::from_config(root, None, None, Vec::new(), None, None).unwrap();
    assert!(ask(&dataset, "ASK { <urn:first> ?p ?o }", None));
    let first_subject = NamedOrBlankNode::from(NamedNode::new("urn:first").unwrap());
    let old_snapshot = dataset
        .admit(|active| {
            active
                .store
                .quads_for_pattern(Some(first_subject.as_ref()), None, None, None)
        })
        .unwrap();

    fs::write(&config, "directory = [").unwrap();
    wait_until(|| {
        dataset
            .query("ASK { <urn:first> ?p ?o }", None)
            .is_err_and(|error| error.to_string().contains("invalid configuration"))
    });
    fs::write(&config, "directory = 'second'").unwrap();
    wait_until(|| {
        matches!(
            dataset.query("ASK { <urn:second> ?p ?o }", None),
            Ok(DatasetQueryResults::Boolean(true))
        )
    });
    assert!(!ask(&dataset, "ASK { <urn:first> ?p ?o }", None));
    assert_eq!(
        old_snapshot.collect::<Result<Vec<_>, _>>().unwrap().len(),
        1
    );

    fs::write(root.join("second/broken.ttl"), "not turtle").unwrap();
    wait_until(|| {
        ask(
            &dataset,
            "ASK FROM <sparqld:> { <sparqld:broken.ttl#load-error> a \
             <http://persistence.uni-leipzig.org/nlp2rdf/ontologies/rlog#Entry> }",
            None,
        )
    });
    assert!(ask(&dataset, "ASK { <urn:second> ?p ?o }", None));
    fs::write(
        root.join("second/source.ttl"),
        "<urn:changed> <urn:value> <urn:object> .",
    )
    .unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:changed> ?p ?o }", None));
    assert!(!ask(&dataset, "ASK { <urn:second> ?p ?o }", None));
}

#[cfg(unix)]
#[test]
fn reloads_atomically_replaced_and_retargeted_configuration_symlinks() {
    use std::os::unix::fs::symlink;

    let directory = tempfile::tempdir().unwrap();
    let root = directory.path();
    for folder in ["first", "second", "third", "fourth"] {
        fs::create_dir(root.join(folder)).unwrap();
        fs::write(
            root.join(folder).join("source.ttl"),
            format!("<urn:{folder}> <urn:value> <urn:object> ."),
        )
        .unwrap();
    }

    let config = root.join("sparqld.toml");
    let first_target = tempfile::tempdir().unwrap();
    let second_target = tempfile::tempdir().unwrap();
    let first_config = first_target.path().join("settings.toml");
    let second_config = second_target.path().join("settings.toml");
    fs::write(&first_config, "directory = 'first'").unwrap();
    fs::write(&second_config, "directory = 'third'").unwrap();
    symlink(&first_config, &config).unwrap();

    let dataset = Sparqld::from_config(root, None, None, Vec::new(), None, None).unwrap();
    assert!(ask(&dataset, "ASK { <urn:first> ?p ?o }", None));

    let replacement = first_target.path().join("replacement.toml");
    fs::write(&replacement, "directory = 'second'").unwrap();
    fs::rename(replacement, &first_config).unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:second> ?p ?o }", None));

    let replacement = root.join("replacement.toml");
    symlink(&second_config, &replacement).unwrap();
    fs::rename(replacement, &config).unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:third> ?p ?o }", None));

    let replacement = second_target.path().join("replacement.toml");
    fs::write(&replacement, "directory = 'fourth'").unwrap();
    fs::rename(replacement, &second_config).unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:fourth> ?p ?o }", None));
}

#[cfg(unix)]
#[test]
fn recovers_when_the_configuration_symlink_target_directory_is_recreated() {
    use std::os::unix::fs::symlink;

    let directory = tempfile::tempdir().unwrap();
    let root = directory.path();
    let project = root.join("project");
    let target = root.join("config/nested");
    let data = project.join("data");
    fs::create_dir(&project).unwrap();
    fs::create_dir_all(&target).unwrap();
    fs::create_dir(&data).unwrap();
    fs::write(
        data.join("source.ttl"),
        "<urn:first> <urn:value> <urn:object> .",
    )
    .unwrap();
    fs::write(
        data.join("next.ttl"),
        "<urn:next> <urn:value> <urn:object> .",
    )
    .unwrap();
    let settings = target.join("settings.toml");
    fs::write(&settings, "directory = 'data'\npatterns = ['source.ttl']").unwrap();
    symlink(
        "../config/nested/settings.toml",
        project.join("sparqld.toml"),
    )
    .unwrap();

    let dataset = Sparqld::from_config(&project, None, None, Vec::new(), None, None).unwrap();
    assert!(ask(&dataset, "ASK { <urn:first> ?p ?o }", None));
    fs::rename(root.join("config"), root.join("moved")).unwrap();
    wait_until(|| dataset.query("ASK {}", None).is_err());

    fs::create_dir_all(&target).unwrap();
    fs::write(&settings, "directory = [").unwrap();
    wait_until(|| {
        dataset
            .query("ASK {}", None)
            .is_err_and(|error| error.to_string().contains("invalid configuration"))
    });
    fs::write(&settings, "directory = 'data'\npatterns = ['next.ttl']").unwrap();
    wait_until(|| {
        matches!(
            dataset.query("ASK { <urn:next> ?p ?o }", None),
            Ok(DatasetQueryResults::Boolean(true))
        )
    });
    assert!(!ask(&dataset, "ASK { <urn:first> ?p ?o }", None));
}

#[cfg(unix)]
#[test]
fn reloads_when_an_intermediate_config_symlink_changes() {
    use std::os::unix::fs::symlink;

    let directory = tempfile::tempdir().unwrap();
    let root = directory.path();
    for name in ["first", "second", "third", "project", "config"] {
        fs::create_dir(root.join(name)).unwrap();
    }
    for name in ["first", "second", "third"] {
        fs::write(
            root.join("project").join(format!("{name}.ttl")),
            format!("<urn:{name}> <urn:value> <urn:object> ."),
        )
        .unwrap();
        fs::write(
            root.join(name).join("settings.toml"),
            format!("patterns = ['{name}.ttl']"),
        )
        .unwrap();
    }

    let config = root.join("config/settings.toml");
    symlink("../data/settings.toml", &config).unwrap();
    symlink("first", root.join("data")).unwrap();
    let project = root.join("project");
    symlink("../config/settings.toml", project.join("sparqld.toml")).unwrap();

    let dataset = Sparqld::from_config(&project, None, None, Vec::new(), None, None).unwrap();
    assert!(ask(&dataset, "ASK { <urn:first> ?p ?o }", None));

    let replacement = root.join("replacement");
    symlink("second", &replacement).unwrap();
    fs::rename(&replacement, root.join("data")).unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:second> ?p ?o }", None));

    symlink("../third/settings.toml", &replacement).unwrap();
    fs::rename(&replacement, config).unwrap();
    wait_until(|| ask(&dataset, "ASK { <urn:third> ?p ?o }", None));
}

#[test]
fn cancelled_transport_queries_skip_result_packing() {
    let dataset = Sparqld::from_store(Store::new().unwrap(), QueryPolicy::new(None));
    let lock = dataset.hold_configuration_lock();
    let token = CancellationToken::new();
    let (started, waiting) = mpsc::channel();

    thread::scope(|scope| {
        let worker_token = token.clone();
        let worker = scope.spawn(|| {
            started.send(()).unwrap();
            dataset.query_for_transport("ASK {}", worker_token, |_, _| -> Result<(), QueryError> {
                panic!("cancelled query should skip serialization")
            })
        });
        waiting.recv().unwrap();
        token.cancel();
        drop(lock);
        assert!(matches!(
            worker
                .join()
                .unwrap()
                .unwrap_err()
                .downcast::<QueryError>()
                .as_deref(),
            Ok(QueryError::Cancelled),
        ));
    });
}

fn ask(dataset: &Sparqld, query: &str, graph: Option<&GraphName>) -> bool {
    match dataset.query(query, graph).unwrap() {
        DatasetQueryResults::Boolean(result) => result,
        _ => panic!("ASK must return a boolean result"),
    }
}

fn wait_until(probe: impl Fn() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(5);
    while Instant::now() < deadline {
        if probe() {
            return;
        }
        thread::sleep(Duration::from_millis(20));
    }
    panic!("timed out waiting for a dataset state");
}
