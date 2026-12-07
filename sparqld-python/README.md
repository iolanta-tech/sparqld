# sparqld

Query a directory of RDF files with the embedded sparqld engine.

```sh
pip install sparqld
```

```python
from pyoxigraph import NamedNode
from sparqld import Sparqld

dataset = Sparqld('/path/to/project')
result = dataset.query(
    'SELECT ?s ?p ?o WHERE { ?s ?p ?o }',
    o=NamedNode('https://example.org/object'),
)
for row in result:
    print(row['s'], row['p'])
```

Pass the SPARQL text as the first positional argument and supply variable
bindings as keyword arguments. Bindings accept PyOxigraph `NamedNode`,
`BlankNode`, and RDF 1.1 `Literal`. Oxigraph requires substituted variables in a
`SELECT` query to appear in its projection.

`SELECT` returns PyOxigraph `QuerySolutions`. Call `bool()` on the PyOxigraph
`QueryBoolean` returned by `ASK`. `CONSTRUCT` and `DESCRIBE` return an
iterator of PyOxigraph `Triple` objects suitable for `pyoxigraph.serialize()`.

The default graph is the union of the source graphs. SPARQL dataset clauses
such as `FROM` can select specific graphs.

Sparqld reads `sparqld.toml` and watches the configuration and source files
while the `Sparqld` instance lives. Pass `config=...` to select another file
or `watch=False` to load a fixed snapshot. Edit the source files to change the
RDF data.

`Sparqld(directory)` reads `sparqld.toml` from that directory and uses the
argument as the source directory. `Sparqld()` looks for `sparqld.toml` in the
current working directory.

To use the source directory specified by a configuration file, pass its path
as `config`. Relative directories in that file resolve from its parent
folder, which is also the default source directory. Relative paths passed as
arguments resolve from the current working directory. A directory argument
overrides the source directory specified by the file.

Build and install from the checkout with `pip install ./sparqld-python`.
Building from source requires Rust 1.89 or later. Wheels target CPython 3.10
and later.
