---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
"@id": reference/integrations/mkdocs.md
"@type": schema:TechArticle
name: MkDocs integration
title: MkDocs
description: Build-time sparqld queries for MkDocs through the mkdocs-macros-sparqld pluglet.
---

# :simple-materialformkdocs: MkDocs

[`mkdocs-macros-sparqld`](https://pypi.org/project/mkdocs-macros-sparqld/) is an
[mkdocs-macros](https://mkdocs-macros-plugin.readthedocs.io/) pluglet. During
`mkdocs build` or `mkdocs serve` it opens a read-only sparqld dataset and
expands SPARQL macros into the rendered pages.

This documentation site uses the pluglet for its live SPARQL examples.

## :material-download-outline: Install

```console
pip install mkdocs-macros-sparqld
```

## :material-file-cog-outline: Required configuration

Register the pluglet with mkdocs-macros:

```yaml
{% include 'reference/integrations/mkdocs-macros.yml' %}
```

The pluglet reads `sparqld.toml` next to `mkdocs.yml` when present. If that
file omits `directory`, the pluglet uses the directory containing the file.
Without a configuration file, it uses the MkDocs documentation directory.
In that case, sparqld also reads a `sparqld.toml` in the documentation
directory if present.

## :material-tune-variant: Optional customization

Override defaults under `extra.sparqld` only when you need them:

```yaml
{% include 'reference/integrations/mkdocs-macros-extra.yml' %}
```

| Key | Default | When to set it |
| --- | --- | --- |
| `config` | `sparqld.toml` | Select a configuration file relative to the MkDocs project root. |
| `directory` | Configuration file or MkDocs documentation directory | Override the source directory. |
| `patterns` | Configuration file | Select source files with glob patterns. |
| `query_timeout` | Configuration file | Set the query time limit in seconds. |

## :material-function-variant: Macros and filters

### `sparql`

Run a verbatim SPARQL query. A `SELECT` returns a list of binding dicts (one
dict per row, keys are variable names).

{% raw %}
```markdown
{{ sparql('SELECT ?name WHERE { <http://dbpedia.org/resource/Alpha_Centauri> <https://schema.org/name> ?name }') | sparql_table }}
```
{% endraw %}

{{ sparql('SELECT ?name WHERE { <http://dbpedia.org/resource/Alpha_Centauri> <https://schema.org/name> ?name }') | sparql_table }}

### `stored_sparql`

Run a `.rq` file whose path is relative to the MkDocs project root (the
directory that contains `mkdocs.yml`). Save this example as `docs/queries/names.rq`:

{{ source('docs/queries/names.rq', title='names.rq') }}

{% raw %}
```markdown
{{ stored_sparql('docs/queries/names.rq') | sparql_table }}
```
{% endraw %}

{{ stored_sparql('docs/queries/names.rq') | sparql_table }}

### `sparql_table` filter

Render `SELECT` bindings as a Markdown table. Pipe the result of `sparql` or
`stored_sparql`:

{% raw %}
```markdown
{{ stored_sparql('docs/queries/names.rq') | sparql_table }}
```
{% endraw %}

## :material-code-braces: Programmatic helpers

A local MkDocs macros module can query the shared `env.sparqld` instance:

```python
{% include 'reference/integrations/dataset_query.py' %}
```
