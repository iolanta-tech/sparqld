//! Expose live read-only queries and investigation prompts through stdio MCP.

use oxigraph::{
    model::{Term, vocab::xsd},
    sparql::{CancellationToken, QueryResults},
};
use rmcp::{
    ServerHandler, ServiceExt,
    handler::server::wrapper::Parameters,
    model::{CallToolResult, ContentBlock, PromptMessage, Role},
    prompt, prompt_handler, prompt_router, tool, tool_handler, tool_router,
    transport::stdio,
};
use schemars::JsonSchema;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::{
    Sparqld, SparqldResult,
    query::{QueryError, QueryExecution, check_execution, classify_engine_error},
    server::{MAX_QUERY_SIZE, StartupGate, serialize_query_results},
};

/// Serve stdio MCP requests while initializing the dataset.
pub(crate) fn serve(
    initialize: impl FnOnce() -> SparqldResult<Sparqld> + Send + 'static,
) -> SparqldResult<()> {
    tokio::runtime::Runtime::new()?.block_on(async move {
        let startup = StartupGate::new();
        let server = McpServer {
            startup: startup.clone(),
        };
        let service = server.serve(stdio()).await?;

        match tokio::task::spawn_blocking(initialize).await {
            Ok(Ok(dataset)) => {
                log::info!("{}", crate::dataset_summary(dataset.stats()));
                startup.mark_ready(dataset);
            }
            Ok(Err(error)) => {
                log::error!("Could not initialize dataset: {error}");
                startup.mark_failed();
            }
            Err(error) => {
                log::error!("Dataset initialization task failed: {error}");
                startup.mark_failed();
            }
        }

        service.waiting().await?;
        Ok(())
    })
}

#[derive(Clone)]
/// MCP handlers waiting for the live dataset.
struct McpServer {
    /// Gate delaying queries until directory initialization finishes.
    startup: StartupGate,
}

/// Cancel an engine query when its request handler is dropped.
struct CancelEngineOnDrop(oxigraph::sparql::CancellationToken);

impl Drop for CancelEngineOnDrop {
    fn drop(&mut self) {
        self.0.cancel();
    }
}

#[derive(Debug, Deserialize, JsonSchema)]
/// Arguments accepted by the MCP query tool.
struct QueryParameters {
    /// A read-only SPARQL query to run against the current dataset.
    query: String,
}

#[derive(Debug, Deserialize, JsonSchema)]
/// Arguments accepted by the knowledge-base investigation prompt.
struct InvestigationParameters {
    /// A question to answer from the watched knowledge base.
    question: String,
}

#[tool_router]
impl McpServer {
    /// Wait for startup, evaluate a query, and propagate client cancellation to the engine.
    #[tool(
        description = "Run one read-only SPARQL query against the live file-backed dataset. SELECT and ASK return SPARQL Results JSON. CONSTRUCT and DESCRIBE return {triples: [{subject, predicate, object}]}, using SPARQL Results JSON RDF terms (type, value, optional datatype or xml:lang). Results are structured content with a matching JSON text fallback.",
        annotations(
            title = "Query sparqld",
            read_only_hint = true,
            open_world_hint = false
        )
    )]
    async fn query(
        &self,
        Parameters(parameters): Parameters<QueryParameters>,
        request_ct: tokio_util::sync::CancellationToken,
    ) -> CallToolResult {
        if parameters.query.len() > MAX_QUERY_SIZE {
            return error_result("Query is too large");
        }

        let startup = self.startup.clone();
        let readiness = tokio::task::spawn_blocking(move || startup.wait_until_ready()).await;
        let dataset = match readiness {
            Ok(Ok(dataset)) => dataset,
            Ok(Err(error)) => return error_result(error),
            Err(error) => return error_result(error),
        };

        let engine_token = CancellationToken::new();
        let _cancel_on_drop = CancelEngineOnDrop(engine_token.clone());
        let worker_token = engine_token.clone();
        let query = parameters.query;
        let mut worker = tokio::task::spawn_blocking(move || {
            dataset.query_for_transport(&query, worker_token, pack_results)
        });

        tokio::select! {
            _ = request_ct.cancelled() => {
                engine_token.cancel();
                worker.abort();
                error_result(QueryError::Cancelled)
            }
            response = &mut worker => tool_result(response),
        }
    }
}

#[prompt_router]
impl McpServer {
    /// Fill the bundled investigation prompt with the user's knowledge-base question.
    #[prompt(
        name = "investigate",
        title = "Investigate the knowledge base",
        description = "Answer a question by querying the watched knowledge base."
    )]
    async fn investigate(
        &self,
        Parameters(parameters): Parameters<InvestigationParameters>,
    ) -> Vec<PromptMessage> {
        vec![PromptMessage::new_text(
            Role::User,
            format!(
                include_str!("mcp/investigate.md"),
                question = parameters.question
            ),
        )]
    }
}

#[tool_handler(
    name = "sparqld",
    instructions = "Use query for read-only SPARQL over the watched directory. The default graph is the union of loaded source graphs. SPARQL Update is not supported."
)]
#[prompt_handler]
impl ServerHandler for McpServer {}

/// Evaluate a query and package its results as MCP structured content.
fn pack_results(
    results: QueryResults<'_>,
    execution: &QueryExecution,
) -> Result<CallToolResult, QueryError> {
    let output = match results {
        QueryResults::Graph(triples) => {
            let mut packed = Vec::new();
            for triple in triples {
                check_execution(execution)?;
                let triple = triple.map_err(|error| classify_engine_error(execution, error))?;
                packed.push(json!({
                    "subject": term_json(triple.subject.into()),
                    "predicate": term_json(triple.predicate.into()),
                    "object": term_json(triple.object),
                }));
            }
            json!({"triples": packed})
        }
        results => {
            let response = serialize_query_results(results, execution)?;
            serde_json::from_slice(&response.body)
                .map_err(|error| QueryError::Internal(error.to_string()))?
        }
    };
    check_execution(execution)?;
    Ok(CallToolResult::structured(output))
}

/// Convert a query worker's result or join failure into an MCP response.
fn tool_result(
    response: Result<SparqldResult<CallToolResult>, tokio::task::JoinError>,
) -> CallToolResult {
    match response {
        Ok(Ok(result)) => result,
        Ok(Err(error)) => error_result(error),
        Err(error) => error_result(error),
    }
}

/// Encode an RDF term using SPARQL Results JSON term conventions.
fn term_json(term: Term) -> Value {
    match term {
        Term::NamedNode(node) => json!({"type": "uri", "value": node.as_str()}),
        Term::BlankNode(node) => json!({"type": "bnode", "value": node.as_str()}),
        Term::Literal(literal) => {
            let mut value = json!({"type": "literal", "value": literal.value()});
            if let Some(language) = literal.language() {
                value["xml:lang"] = language.into();
            } else if literal.datatype() != xsd::STRING {
                value["datatype"] = literal.datatype().as_str().into();
            }
            value
        }
    }
}

/// Build an MCP error result from a displayable diagnostic.
fn error_result(error: impl std::fmt::Display) -> CallToolResult {
    CallToolResult::error(vec![ContentBlock::text(error.to_string())])
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use super::*;

    /// A cancelled query response must not wait for configuration publication.
    #[tokio::test]
    async fn cancels_while_waiting_for_the_configuration_lock() {
        let startup = StartupGate::new();
        startup.mark_ready(Sparqld::from_store(
            crate::new_dataset().unwrap(),
            crate::query::QueryPolicy::new(None),
        ));
        let dataset = startup.wait_until_ready().unwrap();
        let lock = dataset.hold_configuration_lock();
        let server = McpServer { startup };
        let cancellation = tokio_util::sync::CancellationToken::new();
        let request_token = cancellation.clone();
        let worker = tokio::spawn(async move {
            server
                .query(
                    Parameters(QueryParameters {
                        query: "ASK {}".into(),
                    }),
                    request_token,
                )
                .await
        });

        tokio::time::sleep(Duration::from_millis(50)).await;
        assert!(!worker.is_finished());
        cancellation.cancel();
        let result = tokio::time::timeout(Duration::from_secs(1), worker).await;
        drop(lock);
        let response = result
            .expect("cancellation waited for the dataset lock")
            .unwrap();
        assert_eq!(response.is_error, Some(true));
        assert_eq!(
            response.content[0].as_text().unwrap().text,
            "Query cancelled"
        );
    }
}
