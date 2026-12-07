---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
"@id": reference/integrations/python.md
"@type": schema:TechArticle
name: Python integration
title: Python
description: Query local RDF files from Python with sparqld and PyOxigraph.
---

# [:simple-python: Python](https://www.python.org/)

The `sparqld` Python package opens
local [RDF](https://www.w3.org/TR/rdf11-concepts/) files and runs
[SPARQL](../sparql/index.md) queries in your application. It uses
[:simple-python: PyOxigraph](https://oxigraph.org/pyoxigraph/) for RDF terms and
query results.

## Install

Install Python 3.11 or later, then install the package:

```console
pip install sparqld
```

## Query a directory

Create a `project` directory containing this
[YAML-LD](https://yaml-ld.org/) file:

{{ example_data('python/project/stars.yamlld', title='project/stars.yamlld') }}

Save the query and Python script next to the `project` directory:

{{ example_data('python/name.rq', title='name.rq') }}

{{ example_data('python/query.py', title='query.py') }}

From the directory containing `query.py`, run `python query.py` to print:

{{ example_data('python/result.txt', title='Result') }}

The first argument to `query()` is the SPARQL query. Keyword arguments bind
variables to PyOxigraph `NamedNode`, `BlankNode`, or RDF 1.1 `Literal` values.
For a `SELECT` query, include each bound variable in the projected variables.

## Results

`SELECT` returns `QuerySolutions`. Access a row by variable name, as shown in
the example. `ASK` returns `QueryBoolean`. Use `bool(result)` for its value.
`CONSTRUCT` and `DESCRIBE` return an iterator of PyOxigraph `Triple` objects.
Pass that iterator to `pyoxigraph.serialize()` to serialize the graph.

The default graph is the union of the [source graphs](../named-graphs.md). Use `FROM` or
`FROM NAMED` in a query to select graphs explicitly.

## Configuration and changes

`Sparqld(directory=...)` loads the specified directory. By default, it reads
`sparqld.toml` from that directory and watches the configuration and source
files while the object exists. Pass `config=Path(...)` to select a
configuration file, or `watch=False` to load a fixed snapshot. An explicit
directory overrides the directory in the configuration file. Use
`Sparqld(config=Path('sparqld.toml'))` to load the directory specified in that
file.

Use `patterns` to select source files and `query_timeout` to set a query time
limit in seconds.

Queries that arrive during a reload wait for it to finish. Queries already
running keep their original view. Invalid source files do not prevent queries
over the available data. Invalid configuration or watcher failures raise an
error on subsequent queries.
