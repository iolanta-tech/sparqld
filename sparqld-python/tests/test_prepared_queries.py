import pytest
from rdflib import Dataset
from rdflib.plugins.sparql import prepareQuery

from tests.store_examples import BONJOUR, SECOND_GRAPH, SUBJECT


def test_prepared_query_with_binding(dataset: Dataset):
    query = prepareQuery(
        "SELECT ?v WHERE { ?s <urn:value> ?v FILTER(lang(?v) = 'fr') }"
    )
    rows = dataset.query(query, initBindings={'s': SUBJECT})
    assert [row.v for row in rows] == [BONJOUR]


@pytest.mark.parametrize(
    'query',
    [
        'SELECT ?v FROM <sparqld:first.ttl> WHERE { <urn:subject> <urn:value> ?v }',
        """
        SELECT ?g FROM NAMED <sparqld:first.ttl>
        WHERE { GRAPH ?g { <urn:subject> <urn:value> ?v } }
        """,
        'SELECT ?g WHERE { GRAPH ?g { <urn:subject> <urn:value> 42 } }',
    ],
)
def test_prepared_query_respects_graph_selection(dataset: Dataset, query: str):
    named = dataset.graph(SECOND_GRAPH)
    prepared_rows = named.query(prepareQuery(query))
    assert set(prepared_rows) == set(named.query(query))


def test_prepared_query_with_missing_graph(dataset: Dataset):
    named = dataset.graph(SECOND_GRAPH)
    query = prepareQuery('ASK FROM <sparqld:missing.ttl> { ?s ?p ?o }')
    assert not named.query(query).askAnswer
