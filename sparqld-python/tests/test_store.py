from contextlib import closing
from pathlib import Path

import pytest
from rdflib import Dataset, Graph, Literal, URIRef
from sparqld import SparqldStore, open_dataset

from tests.store_examples import (
    BONJOUR,
    FIRST_GRAPH,
    INTEGER,
    PREDICATE,
    SECOND_GRAPH,
    SUBJECT,
)


def test_union_dataset(dataset: Dataset):
    assert set(dataset.objects(SUBJECT, PREDICATE)) == {BONJOUR, INTEGER}
    assert {
        graph for _, _, _, graph in dataset.quads((SUBJECT, PREDICATE, BONJOUR))
    } == {FIRST_GRAPH, SECOND_GRAPH}
    assert set(dataset.graph(SECOND_GRAPH).objects(SUBJECT, PREDICATE)) == {BONJOUR}


def test_standard_plugin(directory: Path):
    with closing(Dataset(store='sparqld')) as standard:
        standard.open(str(directory))
        assert list(standard.objects(SUBJECT, PREDICATE)) == []
        assert list(standard.query('ASK { <urn:subject> <urn:value> ?o }')) == [False]
        named = Graph(store=standard.store, identifier=FIRST_GRAPH)
        assert set(named.objects(SUBJECT, PREDICATE)) == {BONJOUR, INTEGER}
        assert list(named.query('ASK { <urn:subject> <urn:value> 42 }')) == [True]


@pytest.mark.parametrize(
    ('operation', 'argument'),
    [
        ('add', (SUBJECT, PREDICATE, Literal('write'))),
        ('remove', (SUBJECT, PREDICATE, Literal('write'))),
        ('update', 'INSERT DATA { <urn:s> <urn:p> <urn:o> }'),
        ('graph', URIRef('urn:new')),
    ],
)
def test_dataset_rejects_writes(dataset: Dataset, operation: str, argument: object):
    with pytest.raises(TypeError, match='read-only'):
        getattr(dataset, operation)(argument)


def test_store_rejects_creation(dataset: Dataset, directory: Path):
    with pytest.raises(TypeError, match='read-only'):
        dataset.store.open(str(directory), create=True)


def test_closed_dataset_rejects_queries(directory: Path):
    store = SparqldStore()
    opened = Dataset(store=store, default_union=True)
    with closing(opened):
        store.open({'directory': directory, 'watch': False})

    with pytest.raises(RuntimeError, match='closed'):
        opened.query('ASK { ?s ?p ?o }')


def test_bad_source_leaves_valid_data_queryable(directory: Path):
    (directory / 'broken.ttl').write_text('[ this is invalid Turtle', encoding='utf-8')
    with closing(open_dataset(directory, watch=False)) as opened:
        assert opened.query('ASK { <urn:subject> <urn:value> 42 }').askAnswer
        assert isinstance(opened.store, SparqldStore)
        assert {str(path) for path in opened.store.diagnostics()} == {'broken.ttl'}
