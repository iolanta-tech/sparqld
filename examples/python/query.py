from pathlib import Path

from pyoxigraph import NamedNode
from sparqld import Sparqld

example = Path(__file__).parent
knowledge_base = Sparqld(directory=example / 'project')
query = (example / 'name.rq').read_text()

for row in knowledge_base.query(
    query,
    subject=NamedNode('http://dbpedia.org/resource/Alpha_Centauri'),
):
    print(row['name'].value)
