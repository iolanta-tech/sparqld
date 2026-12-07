---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
"@id": reference/clients/curl.md
"@type": schema:TechArticle
name: Query sparqld with curl
title: curl
description: Send SPARQL Protocol requests to sparqld with curl.
---

# :material-web: `curl`

[`curl`](https://curl.se/) sends SPARQL Protocol requests directly over HTTP.
Save this query as `query.rq`:

{{ source('docs/queries/ask-data.rq', title='query.rq') }}

Set `PORT` to your server's port. Run each command from the directory containing `query.rq`.

=== "GET"

{{ http_example('curl-get', indent=4) }}

=== "POST query body"

{{ http_example('curl-post-body', indent=4) }}

=== "POST form"

{{ http_example('curl-post-form', indent=4) }}
