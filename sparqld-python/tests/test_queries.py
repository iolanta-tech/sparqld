import pytest
from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import XSD
from sparqld import SparqldStore

from tests.store_examples import BONJOUR, INTEGER, SECOND_GRAPH, SUBJECT


def test_native_select_results(dataset: Dataset):
    rows = dataset.query(
        'SELECT ?v ?missing WHERE { ?s ex:value ?v }',
        initNs={'ex': URIRef('urn:')},
    )
    assert {row.v for row in rows} == {INTEGER, BONJOUR}
    assert all(row.missing is None for row in rows)


def test_native_query_respects_dataset_clauses(dataset: Dataset):
    explicit = dataset.query(
        'SELECT ?v FROM <sparqld:second.ttl> WHERE { <urn:subject> <urn:value> ?v }'
    )
    assert [row.v for row in explicit] == [BONJOUR]
    named = dataset.query(
        """
        SELECT ?g FROM NAMED <sparqld:second.ttl>
        WHERE { GRAPH ?g { <urn:subject> <urn:value> ?v } }
        """
    )
    assert [row.g for row in named] == [SECOND_GRAPH]
    assert not dataset.query(
        'ASK FROM NAMED <sparqld:second.ttl> { <urn:subject> <urn:value> ?v }'
    ).askAnswer


def test_native_graph_results(dataset: Dataset):
    construct = dataset.query(
        'CONSTRUCT { <urn:s> <urn:p> ?o } WHERE { <urn:subject> <urn:value> ?o }'
    )
    assert construct.type == 'CONSTRUCT'
    assert len(construct.graph) == 2
    assert dataset.query('DESCRIBE <urn:subject>').type == 'DESCRIBE'


def test_native_ask_with_bindings(dataset: Dataset):
    assert dataset.query(
        'ASK { ?s <urn:value> ?v }',
        initBindings={'s': SUBJECT, 'v': Literal('42', datatype=XSD.integer)},
    ).askAnswer


def _unexpected_fallback(*args: object, **kwargs: object):
    pytest.fail('The native evaluator did not handle a supported binding')


def test_projected_bindings_stay_native(
    dataset: Dataset, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(SparqldStore, '_query_snapshot', _unexpected_fallback)
    rows = dataset.query(
        'SELECT ?v WHERE { <urn:subject> <urn:value> ?v }',
        initBindings={'v': INTEGER},
    )
    assert [row.v for row in rows] == [INTEGER]


def test_unprojected_bindings_use_rdflib(dataset: Dataset):
    rows = dataset.query(
        'SELECT ?s WHERE { ?s <urn:value> ?v }',
        initBindings={'v': INTEGER, 'unused': URIRef('urn:unused')},
    )
    assert [row.s for row in rows] == [SUBJECT]
