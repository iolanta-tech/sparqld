# mkdocs-macros-sparqld

[mkdocs-macros](https://mkdocs-macros-plugin.readthedocs.io/) pluglet that runs
[sparqld](https://github.com/iolanta-tech/sparqld) during `mkdocs build` /
`mkdocs serve` and expands SPARQL macros into rendered pages.

Full documentation:
[MkDocs integration](https://sparqld.iolanta.tech/reference/integrations/mkdocs/)

## Install

```console
pip install mkdocs-macros-sparqld
```

The pluglet opens a read-only dataset with the sparqld Python API.

## Configuration

Register the pluglet with mkdocs-macros:

```yaml
plugins:
  - macros:
      modules: [mkdocs_macros_sparqld]
```

The pluglet reads `sparqld.toml` next to `mkdocs.yml` when present. If the file
omits `directory`, it uses the directory containing that file. Without a
configuration file, it uses the MkDocs documentation directory. The pluglet
also reads a `sparqld.toml` in that directory if present. The pluglet loads the
dataset once per build.

Optional overrides under `extra.sparqld`:

```yaml
extra:
  sparqld:
    directory: data                    # overrides sparqld.toml for MkDocs
```

You can also set `config`, `patterns`, and `query_timeout` under
`extra.sparqld`. See the [MkDocs integration reference](https://sparqld.iolanta.tech/reference/integrations/mkdocs/).

## Macros and filters

- Use `sparql('SELECT …')` to run a SPARQL query.
- Use `stored_sparql('path/from/mkdocs/root.rq')` to run a query file relative
  to the MkDocs project root.
- Apply the `sparql_table` filter to render `SELECT` bindings as a Markdown table.
- Use `roadmap_mermaid('path/to/query.rq', target_iri)` to render a roadmap as
  a Mermaid flowchart. Omit `target_iri` to show all results. The query must
  return `roadmap_item`, `title`, and `kind` columns. Supported kinds are
  `goal`, `task`, `bug`, `decision`, and `position`. Optional columns are
  `status`, `group`, `group_title`, `blocker`, `blocker_title`, `blocker_kind`,
  and `contribution`. Positions require a decision in `group`; relationship
  endpoints require labels. Cycles fail the build. Configure a Mermaid fence
  as described in the [MkDocs Material diagram guide](https://squidfunk.github.io/mkdocs-material/reference/diagrams/).
## License

Apache-2.0 OR MIT
