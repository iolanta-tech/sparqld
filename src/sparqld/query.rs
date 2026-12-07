//! Admit queries against a consistent snapshot and collect their results.

use std::io;

use oxigraph::model::{GraphName, Term, Triple, Variable};
use oxigraph::sparql::{
    BoundPreparedSparqlQuery, CancellationToken, QueryEvaluationError, QueryResults, QuerySolution,
};
use oxigraph::store::Store;

use super::{ActiveDataset, Sparqld};
use crate::query::{QueryExecution, check_execution, classify_engine_error, prepare_sparql};
use crate::watcher::DirectoryWatcher;
use crate::{QueryError, SparqldResult};

/// An owned SPARQL result collected within the query's execution budget.
pub enum DatasetQueryResults {
    /// Bindings for a SELECT query.
    Solutions {
        /// Projected variables in query order.
        variables: Vec<Variable>,
        /// Variable bindings for each result row.
        rows: Vec<QuerySolution>,
    },
    /// The result of an ASK query.
    Boolean(bool),
    /// RDF graph produced by a CONSTRUCT or DESCRIBE query.
    Graph {
        /// Triples in the result.
        triples: Vec<Triple>,
        /// Whether the query used DESCRIBE.
        describe: bool,
    },
}

impl Sparqld {
    /// Evaluate SPARQL text over a single dataset snapshot.
    ///
    /// An absent graph name selects the union. Explicit SPARQL dataset
    /// clauses take precedence over this graph selection.
    pub fn query(
        &self,
        query: &str,
        graph_name: Option<&GraphName>,
    ) -> SparqldResult<DatasetQueryResults> {
        self.query_with_namespaces(query, graph_name, &[])
    }

    /// Evaluate SPARQL text with extra prefix mappings.
    pub fn query_with_namespaces(
        &self,
        query: &str,
        graph_name: Option<&GraphName>,
        namespaces: &[(String, String)],
    ) -> SparqldResult<DatasetQueryResults> {
        self.query_with_bindings(query, graph_name, namespaces, &[])
    }

    /// Evaluate SPARQL text with extra prefixes and typed variable substitutions.
    ///
    /// Oxigraph reports an error if a substituted variable is outside the
    /// query's projection.
    pub fn query_with_bindings(
        &self,
        query: &str,
        graph_name: Option<&GraphName>,
        namespaces: &[(String, String)],
        bindings: &[(Variable, Term)],
    ) -> SparqldResult<DatasetQueryResults> {
        let admitted = self.admit(|dataset| {
            let execution = dataset.policy.begin();
            let (query, describe) = bind_query(
                &dataset.store,
                query,
                &execution,
                namespaces,
                graph_name,
                bindings,
            )?;
            Ok::<_, QueryError>((query, execution, describe))
        })?;
        let (query, execution, describe) = admitted?;
        let results = match query.execute() {
            Ok(results) => results,
            Err(error @ QueryEvaluationError::NotExistingSubstitutedVariable(_)) => {
                return Err(error.into());
            }
            Err(error) => return Err(classify_engine_error(&execution, error).into()),
        };
        Ok(collect_results(results, &execution, describe)?)
    }

    /// Evaluate one query and consume its lazy results within the same budget.
    pub(crate) fn query_for_transport<T>(
        &self,
        query: &str,
        token: CancellationToken,
        consume: impl FnOnce(QueryResults<'_>, &QueryExecution) -> Result<T, QueryError>,
    ) -> SparqldResult<T> {
        let (query, execution) = self.admit(|dataset| {
            let execution = dataset.policy.begin_with_token(token);
            check_execution(&execution)?;
            let (query, _) = bind_query(&dataset.store, query, &execution, &[], None, &[])?;
            Ok::<_, QueryError>((query, execution))
        })??;
        let results = query
            .execute()
            .map_err(|error| classify_engine_error(&execution, error))?;
        Ok(consume(results, &execution)?)
    }

    /// Capture a read snapshot while configuration and source publication are locked.
    pub(super) fn admit<T>(&self, read: impl FnOnce(&ActiveDataset) -> T) -> SparqldResult<T> {
        let state = self.state.read().expect("dataset state lock poisoned");
        if let Some(error) = &state.configuration_error {
            return Err(io::Error::other(error.clone()).into());
        }
        let active = &state.active;
        let status = active.watcher.as_ref().map(DirectoryWatcher::read_status);
        if let Some(error) = status.as_ref().and_then(|status| status.failure.as_ref()) {
            return Err(io::Error::other(error.clone()).into());
        }
        Ok(read(active))
    }
}

/// Bind a parsed query to a consistent store snapshot.
fn bind_query(
    store: &Store,
    query: &str,
    execution: &QueryExecution,
    namespaces: &[(String, String)],
    graph_name: Option<&GraphName>,
    bindings: &[(Variable, Term)],
) -> Result<(BoundPreparedSparqlQuery<'static>, bool), QueryError> {
    let (mut prepared, describe) = prepare_sparql(query, execution, namespaces)?;
    if prepared.dataset().is_default_dataset() {
        let specification = prepared.dataset_mut();
        match graph_name {
            Some(graph) => specification.set_default_graph(vec![graph.clone()]),
            None => specification.set_default_graph_as_union(),
        }
    }
    for (variable, term) in bindings {
        prepared = prepared.substitute_variable(variable.clone(), term.clone());
    }
    Ok((prepared.on_store(store), describe))
}

/// Collect results while enforcing the query budget from admission through the last row.
fn collect_results(
    results: QueryResults<'_>,
    execution: &QueryExecution,
    describe: bool,
) -> Result<DatasetQueryResults, QueryError> {
    let collected = match results {
        QueryResults::Solutions(solutions) => {
            let variables = solutions.variables().to_vec();
            let rows = solutions
                .map(|row| {
                    check_execution(execution)?;
                    row.map_err(|error| classify_engine_error(execution, error))
                })
                .collect::<Result<_, _>>()?;
            DatasetQueryResults::Solutions { variables, rows }
        }
        QueryResults::Boolean(result) => DatasetQueryResults::Boolean(result),
        QueryResults::Graph(triples) => {
            let triples = triples
                .map(|triple| {
                    check_execution(execution)?;
                    triple.map_err(|error| classify_engine_error(execution, error))
                })
                .collect::<Result<_, _>>()?;
            DatasetQueryResults::Graph { triples, describe }
        }
    };
    check_execution(execution)?;
    Ok(collected)
}
