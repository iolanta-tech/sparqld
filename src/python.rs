use std::path::PathBuf;
use std::time::{Duration, Instant};

use oxigraph::model::{BlankNode, Literal, NamedNode, NamedOrBlankNode, Term, Triple, Variable};
use oxigraph::sparql::QueryEvaluationError;
use oxigraph::sparql::results::{QueryResultsFormat, QueryResultsSerializer};
use pyo3::exceptions::{PyRuntimeError, PyTimeoutError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use sparqld::{DatasetQueryResults, QueryError, Sparqld};

fn runtime_error(error: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(error.to_string())
}

fn value_error(error: impl std::fmt::Display) -> PyErr {
    PyValueError::new_err(error.to_string())
}

fn query_error(error: Box<dyn std::error::Error + Send + Sync>) -> PyErr {
    if matches!(
        error.downcast_ref::<QueryEvaluationError>(),
        Some(QueryEvaluationError::NotExistingSubstitutedVariable(_))
    ) {
        return value_error(error);
    }
    match error.downcast_ref::<QueryError>() {
        Some(QueryError::BadRequest(_)) => value_error(error),
        Some(QueryError::Timeout(_)) => PyTimeoutError::new_err(error.to_string()),
        _ => runtime_error(error),
    }
}

fn extract_binding_term(
    term: &Bound<'_, PyAny>,
    pyoxigraph: &Bound<'_, PyModule>,
) -> PyResult<Term> {
    if term.is_instance(&pyoxigraph.getattr("NamedNode")?)? {
        return NamedNode::new(term.getattr("value")?.extract::<String>()?)
            .map(Term::from)
            .map_err(value_error);
    }
    if term.is_instance(&pyoxigraph.getattr("BlankNode")?)? {
        return BlankNode::new(term.getattr("value")?.extract::<String>()?)
            .map(Term::from)
            .map_err(value_error);
    }
    if !term.is_instance(&pyoxigraph.getattr("Literal")?)? {
        return Err(PyTypeError::new_err(
            "A binding must be a pyoxigraph NamedNode, BlankNode, or Literal",
        ));
    }
    if !term.getattr("direction")?.is_none() {
        return Err(value_error(
            "Directional language-tagged literals require RDF 1.2",
        ));
    }
    let value = term.getattr("value")?.extract::<String>()?;
    let literal = if let Some(language) = term.getattr("language")?.extract::<Option<String>>()? {
        Literal::new_language_tagged_literal(value, language).map_err(value_error)?
    } else {
        let datatype = term
            .getattr("datatype")?
            .getattr("value")?
            .extract::<String>()?;
        Literal::new_typed_literal(value, NamedNode::new(datatype).map_err(value_error)?)
    };
    Ok(literal.into())
}

#[pyclass(module = "sparqld.native")]
struct GraphTriples {
    triples: std::vec::IntoIter<Triple>,
    pyoxigraph: Py<PyModule>,
}

#[pymethods]
impl GraphTriples {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __next__(&mut self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        let Some(triple) = self.triples.next() else {
            return Ok(None);
        };
        let pyoxigraph = self.pyoxigraph.bind(py);
        let named_node = pyoxigraph.getattr("NamedNode")?;
        let subject = match triple.subject {
            NamedOrBlankNode::NamedNode(node) => named_node.call1((node.as_str(),))?,
            NamedOrBlankNode::BlankNode(node) => {
                pyoxigraph.getattr("BlankNode")?.call1((node.as_str(),))?
            }
        };
        let predicate = named_node.call1((triple.predicate.as_str(),))?;
        let object = match triple.object {
            Term::NamedNode(node) => named_node.call1((node.as_str(),))?,
            Term::BlankNode(node) => pyoxigraph.getattr("BlankNode")?.call1((node.as_str(),))?,
            Term::Literal(literal) => {
                let keywords = PyDict::new(py);
                if let Some(language) = literal.language() {
                    keywords.set_item("language", language)?;
                } else {
                    let datatype = named_node.call1((literal.datatype().as_str(),))?;
                    keywords.set_item("datatype", datatype)?;
                }
                pyoxigraph
                    .getattr("Literal")?
                    .call((literal.value(),), Some(&keywords))?
            }
        };
        let triple = pyoxigraph
            .getattr("Triple")?
            .call1((subject, predicate, object))?;
        Ok(Some(triple.unbind()))
    }
}

#[pyclass(module = "sparqld.native", frozen)]
struct NativeSparqld {
    sparqld: Sparqld,
}

#[pymethods]
impl NativeSparqld {
    #[new]
    #[pyo3(signature = (config, directory, patterns, query_timeout, watch))]
    fn new(
        py: Python<'_>,
        config: Option<PathBuf>,
        directory: Option<PathBuf>,
        patterns: Vec<String>,
        query_timeout: Option<f64>,
        watch: Option<bool>,
    ) -> PyResult<Self> {
        let timeout = query_timeout
            .map(Duration::try_from_secs_f64)
            .transpose()
            .map_err(|error| value_error(format!("invalid query_timeout: {error}")))?;
        if let Some(timeout) = timeout {
            if timeout.is_zero() {
                return Err(value_error("query_timeout must be positive"));
            }
            if Instant::now().checked_add(timeout).is_none() {
                return Err(value_error("query_timeout is too large"));
            }
        }
        let sparqld = py
            .detach(|| {
                let directory = directory.map(std::path::absolute).transpose()?;
                let config_base = match (&config, &directory) {
                    (None, Some(directory)) => directory.clone(),
                    _ => std::env::current_dir()?,
                };
                Sparqld::from_config(
                    &config_base,
                    config.as_deref(),
                    directory,
                    patterns,
                    timeout,
                    watch,
                )
            })
            .map_err(runtime_error)?;
        Ok(Self { sparqld })
    }

    fn query<'py>(
        &self,
        py: Python<'py>,
        query: &str,
        bindings: Vec<(String, Bound<'py, PyAny>)>,
    ) -> PyResult<Py<PyAny>> {
        let pyoxigraph = PyModule::import(py, "pyoxigraph")?;
        let bindings: Vec<_> = bindings
            .into_iter()
            .map(|(name, term)| {
                let variable = Variable::new(name).map_err(value_error)?;
                Ok((variable, extract_binding_term(&term, &pyoxigraph)?))
            })
            .collect::<PyResult<_>>()?;
        let results = py.detach(|| {
            self.sparqld
                .query_with_bindings(query, None, &[], &bindings)
                .map_err(query_error)
        })?;
        let serializer = QueryResultsSerializer::from_format(QueryResultsFormat::Json);
        let payload = match results {
            DatasetQueryResults::Graph { triples, .. } => {
                let iterator = GraphTriples {
                    triples: triples.into_iter(),
                    pyoxigraph: pyoxigraph.unbind(),
                };
                return Py::new(py, iterator).map(Py::into_any);
            }
            DatasetQueryResults::Boolean(value) => {
                serializer.serialize_boolean_to_writer(Vec::new(), value)
            }
            DatasetQueryResults::Solutions { variables, rows } => py.detach(|| {
                let mut writer = serializer.serialize_solutions_to_writer(Vec::new(), variables)?;
                for row in &rows {
                    writer.serialize(row)?;
                }
                writer.finish()
            }),
        }
        .map_err(runtime_error)?;
        Ok(PyBytes::new(py, &payload).into_any().unbind())
    }
}

#[pymodule]
fn native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeSparqld>()
}
