import json
import os
from pathlib import Path

from SPARQLWrapper import JSON, SPARQLWrapper

client = SPARQLWrapper(f'http://127.0.0.1:{os.environ["PORT"]}/')
query = Path('query.rq').read_text(encoding='utf-8')
client.setQuery(query)
client.setReturnFormat(JSON)
print(json.dumps(client.queryAndConvert(), indent=2))
