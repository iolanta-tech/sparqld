from pathlib import Path

import pytest
from pyoxigraph import QuerySolutions
from sparqld import Sparqld

from tests.store_examples import FIRST_GRAPH, SECOND_GRAPH


def test_source_graph_names(dataset: Sparqld):
    rows = dataset.query(
        'SELECT ?g WHERE { GRAPH ?g { <urn:subject> <urn:value> "bonjour"@fr } }'
    )
    assert isinstance(rows, QuerySolutions)
    assert {row['g'] for row in rows} == {FIRST_GRAPH, SECOND_GRAPH}


def test_update_is_rejected(dataset: Sparqld):
    with pytest.raises(ValueError):
        dataset.query('INSERT DATA { <urn:s> <urn:p> <urn:o> }')


def test_bad_source_leaves_valid_data_queryable(directory: Path):
    (directory / 'broken.ttl').write_text('[ this is invalid Turtle', encoding='utf-8')
    opened = Sparqld(directory, watch=False)
    assert bool(opened.query('ASK { <urn:subject> <urn:value> 42 }'))


@pytest.mark.parametrize('relative_config', [False, True])
def test_explicit_configuration(
    directory: Path, monkeypatch: pytest.MonkeyPatch, relative_config: bool
):
    settings = directory / 'settings'
    settings.mkdir()
    config = settings / 'custom.toml'
    config.write_text('directory = ".."\n', encoding='utf-8')
    monkeypatch.chdir(directory)
    if relative_config:
        config = config.relative_to(directory)
    query = 'ASK { <urn:subject> <urn:value> 42 }'
    assert bool(Sparqld(config=config, watch=False).query(query))
    assert not bool(Sparqld('settings', config=config, watch=False).query(query))


@pytest.mark.parametrize('timeout', [0, 1e19])
def test_invalid_query_timeout(directory: Path, timeout: float):
    with pytest.raises(ValueError, match='query_timeout'):
        Sparqld(directory, query_timeout=timeout, watch=False)
