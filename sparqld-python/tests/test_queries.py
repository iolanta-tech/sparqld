from pyoxigraph import (
    QuerySolutions,
    RdfFormat,
    Triple,
    Variable,
    serialize,
)
from sparqld import Sparqld

from tests.store_examples import BONJOUR, INTEGER, PREDICATE, SECOND_GRAPH, SUBJECT


def test_select_results(dataset: Sparqld):
    solutions = dataset.query(
        'PREFIX ex: <urn:> SELECT ?v ?missing WHERE { ?s ex:value ?v }'
    )
    assert isinstance(solutions, QuerySolutions)
    assert solutions.variables == [Variable('v'), Variable('missing')]
    rows = list(solutions)
    assert {row['v'] for row in rows} == {INTEGER, BONJOUR}
    assert all(row['missing'] is None for row in rows)


def test_query_respects_dataset_clauses(dataset: Sparqld):
    explicit = dataset.query(
        'SELECT ?v FROM <sparqld:second.ttl> WHERE { <urn:subject> <urn:value> ?v }'
    )
    assert isinstance(explicit, QuerySolutions)
    assert [row['v'] for row in explicit] == [BONJOUR]
    named = dataset.query(
        """
        SELECT ?g FROM NAMED <sparqld:second.ttl>
        WHERE { GRAPH ?g { <urn:subject> <urn:value> ?v } }
        """
    )
    assert isinstance(named, QuerySolutions)
    assert [row['g'] for row in named] == [SECOND_GRAPH]
    assert not bool(
        dataset.query(
            'ASK FROM NAMED <sparqld:second.ttl> { <urn:subject> <urn:value> ?v }'
        )
    )


def test_graph_results(dataset: Sparqld):
    construct = dataset.query('CONSTRUCT WHERE { <urn:subject> <urn:value> ?o }')
    describe = dataset.query('DESCRIBE <urn:subject>')
    expected = {Triple(SUBJECT, PREDICATE, term) for term in (BONJOUR, INTEGER)}
    assert set(cast(Iterator[Triple], construct)) == expected
    assert set(cast(Iterator[Triple], describe)) == expected


def test_serialize_graph_result(dataset: Sparqld):
    construct = dataset.query(
        'CONSTRUCT WHERE { <urn:subject> <urn:value> ?o }', o=INTEGER
    )
    assert serialize(cast(Iterator[Triple], construct), format=RdfFormat.N_TRIPLES) == (
        b'<urn:subject> <urn:value> "42"^^<http://www.w3.org/2001/XMLSchema#integer> .\n'
    )


from collections.abc import Iterator
from typing import cast
