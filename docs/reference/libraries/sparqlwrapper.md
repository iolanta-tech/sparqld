---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
"@id": reference/libraries/sparqlwrapper.md
"@type": schema:TechArticle
name: Query sparqld with SPARQLWrapper
title: SPARQLWrapper
description: Run a SELECT query against sparqld with Python and SPARQLWrapper.
---

# :simple-python: SPARQLWrapper [:material-open-in-new:](https://sparqlwrapper.readthedocs.io/en/latest/main.html)

Save this query as `query.rq`:

{{ source('docs/queries/alpha-centauri-name.rq', title='query.rq') }}

Install `SPARQLWrapper` and save this script as `sparqlwrapper.py` in the same directory:

{{ source('docs/reference/libraries/sparqlwrapper.py', title='sparqlwrapper.py') }}

Set `PORT` to your server's port, then run the script from that directory:

{{ http_example('sparqlwrapper') }}
