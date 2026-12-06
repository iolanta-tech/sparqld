curl --silent --show-error --fail-with-body "http://127.0.0.1:$PORT/" \
  --header "Content-Type: application/sparql-query" \
  --data-binary "@query.rq"
