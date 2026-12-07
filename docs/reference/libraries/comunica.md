---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
"@id": reference/libraries/comunica.md
"@type": schema:TechArticle
name: Query sparqld with Comunica
title: Comunica
description: Run a SELECT query against sparqld with Node.js and Comunica.
---

# :simple-javascript: Comunica [:material-open-in-new:](https://comunica.dev/docs/query/getting_started/query_app/)

Save this query as `query.rq`:

{{ source('docs/queries/alpha-centauri-name.rq', title='query.rq') }}

Install `@comunica/query-sparql` and save this script as `comunica.mjs` in the same directory:

{{ source('docs/reference/libraries/comunica.mjs', title='comunica.mjs') }}

Set `PORT` to your server's port, then run the script from that directory:

{{ http_example('comunica') }}
