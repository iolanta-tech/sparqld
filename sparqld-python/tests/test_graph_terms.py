from collections.abc import Iterator
from typing import cast

from pyoxigraph import BlankNode, Literal, NamedNode, Triple
from sparqld import Sparqld

from tests.store_examples import PREDICATE, SUBJECT

BLANK_PREDICATE = NamedNode('urn:blank')


def test_construct_preserves_rdf_terms(sparqld: Sparqld) -> None:
    graph = sparqld.query(
        """
        CONSTRUCT {
          <urn:subject> <urn:blank> _:shared .
          _:shared <urn:value> <urn:object>, "bonjour"@fr, "0042"^^<urn:datatype> .
        }
        WHERE {}
        """,
    )
    assert isinstance(graph, Iterator)
    triples = set(cast(Iterator[Triple], graph))
    blank_node = next(
        triple.object for triple in triples if triple.predicate == BLANK_PREDICATE
    )
    assert isinstance(blank_node, BlankNode)
    assert triples == {
        Triple(SUBJECT, BLANK_PREDICATE, blank_node),
        Triple(blank_node, PREDICATE, NamedNode('urn:object')),
        Triple(blank_node, PREDICATE, Literal('bonjour', language='fr')),
        Triple(
            blank_node,
            PREDICATE,
            Literal('0042', datatype=NamedNode('urn:datatype')),
        ),
    }
