from pathlib import Path

import pytest
from pyoxigraph import BaseDirection, BlankNode, Literal, QueryBoolean, QuerySolutions
from sparqld import Sparqld

from tests.store_examples import ANSWER, BONJOUR, INTEGER, SUBJECT


def test_ask_with_bindings(sparqld: Sparqld):
    answer = sparqld.query('ASK { ?s <urn:value> ?v }', s=SUBJECT, v=INTEGER)
    assert isinstance(answer, QueryBoolean)
    assert bool(answer)


def test_blank_node_binding(tmp_path: Path):
    (tmp_path / 'blank.ttl').write_text('<urn:subject> <urn:value> [] .', encoding='utf-8')
    sparqld = Sparqld(tmp_path, watch=False)
    rows = sparqld.query('SELECT ?v WHERE { <urn:subject> <urn:value> ?v }')
    assert isinstance(rows, QuerySolutions)
    blank_node = next(rows)['v']
    assert isinstance(blank_node, BlankNode)

    answer = sparqld.query('ASK { <urn:subject> <urn:value> ?v }', v=blank_node)
    assert isinstance(answer, QueryBoolean)
    assert bool(answer)


def test_projected_bindings(sparqld: Sparqld):
    rows = sparqld.query('SELECT ?v WHERE { <urn:subject> <urn:value> ?v }', v=INTEGER)
    assert isinstance(rows, QuerySolutions)
    assert [row['v'] for row in rows] == [INTEGER]


def test_binding_named_query(sparqld: Sparqld):
    rows = sparqld.query(
        'SELECT DISTINCT ?query WHERE { <urn:subject> <urn:value> ?query }',
        query=BONJOUR,
    )
    assert isinstance(rows, QuerySolutions)
    assert [row['query'] for row in rows] == [BONJOUR]


def test_unprojected_binding_fails(sparqld: Sparqld):
    with pytest.raises(ValueError, match='v'):
        sparqld.query('SELECT ?s WHERE { ?s <urn:value> ?v }', v=INTEGER)


def test_python_value_is_rejected(sparqld: Sparqld):
    with pytest.raises(TypeError, match='pyoxigraph'):
        sparqld.query('ASK { <urn:subject> <urn:value> ?v }', v=ANSWER)  # ty: ignore[invalid-argument-type]


def test_directional_literal_is_rejected(sparqld: Sparqld):
    directional = Literal('bonjour', language='fr', direction=BaseDirection('ltr'))
    with pytest.raises(ValueError, match='RDF 1.2'):
        sparqld.query('ASK { ?s ?p ?o }', o=directional)
