from rdflib import Literal, URIRef

SUBJECT = URIRef('urn:subject')
PREDICATE = URIRef('urn:value')
FIRST_GRAPH = URIRef('sparqld:first.ttl')
SECOND_GRAPH = URIRef('sparqld:second.ttl')
BONJOUR = Literal('bonjour', lang='fr')
ANSWER = 42
INTEGER = Literal(ANSWER)
