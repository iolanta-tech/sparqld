import pytest
from pyoxigraph import BaseDirection, Literal, QueryBoolean, QuerySolutions
from sparqld import Sparqld

from tests.store_examples import ANSWER, BONJOUR, INTEGER, SUBJECT


def test_ask_with_bindings(dataset: Sparqld):
    answer = dataset.query('ASK { ?s <urn:value> ?v }', s=SUBJECT, v=INTEGER)
    assert isinstance(answer, QueryBoolean)
    assert bool(answer)


def test_projected_bindings(dataset: Sparqld):
    rows = dataset.query('SELECT ?v WHERE { <urn:subject> <urn:value> ?v }', v=INTEGER)
    assert isinstance(rows, QuerySolutions)
    assert [row['v'] for row in rows] == [INTEGER]


def test_binding_named_query(dataset: Sparqld):
    rows = dataset.query(
        'SELECT DISTINCT ?query WHERE { <urn:subject> <urn:value> ?query }',
        query=BONJOUR,
    )
    assert isinstance(rows, QuerySolutions)
    assert [row['query'] for row in rows] == [BONJOUR]


def test_unprojected_binding_fails(dataset: Sparqld):
    with pytest.raises(ValueError, match='v'):
        dataset.query('SELECT ?s WHERE { ?s <urn:value> ?v }', v=INTEGER)


def test_python_value_is_rejected(dataset: Sparqld):
    with pytest.raises(TypeError, match='pyoxigraph'):
        dataset.query('ASK { <urn:subject> <urn:value> ?v }', v=ANSWER)  # ty: ignore[invalid-argument-type]


def test_directional_literal_is_rejected(dataset: Sparqld):
    directional = Literal('bonjour', language='fr', direction=BaseDirection('ltr'))
    with pytest.raises(ValueError, match='RDF 1.2'):
        dataset.query('ASK { ?s ?p ?o }', o=directional)
