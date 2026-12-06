# sparqld

Query a directory of RDF files with RDFLib and the embedded sparqld engine.

```sh
pip install sparqld
```

```python
from rdflib import URIRef
from sparqld import open_dataset

dataset = open_dataset('/path/to/project')
try:
    result = dataset.query(
        'SELECT ?s ?p ?o WHERE { ?s ?p ?o }',
        initBindings={'o': URIRef('https://example.org/object')},
    )
    for row in result:
        print(row.s, row.p)
finally:
    dataset.close()
```

`open_dataset()` uses the union of the source graphs as the default graph.
Use RDFLib's `Dataset(store="sparqld")` and `dataset.open(directory)` for
RDFLib's standard default graph selection.

The store reads `sparqld.toml` and watches the configuration and source files.
Pass `config=...` to select another file or `watch=False` to load a fixed
snapshot. Call `dataset.store.diagnostics()` for source-loading errors.
Edit the source files to change the RDF data.

An explicit directory overrides the directory in `sparqld.toml`. To use the
configured directory, open the project with `open_dataset(working_directory=...)`.

Prepared queries use RDFLib with a stable copy of the dataset. Native SPARQL
queries use the sparqld engine. Text queries with bindings that the native
engine cannot substitute use RDFLib.

Build and install from the checkout with `pip install ./sparqld-python`.
Building from source requires Rust 1.89 or later. Wheels target CPython 3.10
and later.
