from pyoxigraph import Literal, NamedNode

SUBJECT = NamedNode('urn:subject')
PREDICATE = NamedNode('urn:value')
FIRST_GRAPH = NamedNode('sparqld:first.ttl')
SECOND_GRAPH = NamedNode('sparqld:second.ttl')
BONJOUR = Literal('bonjour', language='fr')
ANSWER = 42
INTEGER = Literal(ANSWER)
