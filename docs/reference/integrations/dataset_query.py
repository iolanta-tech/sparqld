from mkdocs_macros_sparqld import run_query

content_type, body = run_query('ASK { ?s ?p ?o }')
