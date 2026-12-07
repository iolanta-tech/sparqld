from collections.abc import Callable
from functools import partial
from pathlib import Path
from time import monotonic, sleep

import pytest
from pyoxigraph import QuerySolutions
from sparqld import Sparqld

from tests.store_examples import BONJOUR, INTEGER

POLL_INTERVAL = 0.02
ORIGINAL_ANSWER = 'ASK { <urn:subject> <urn:value> 42 }'
RELOADED_ANSWER = 'ASK { <urn:subject> <urn:value> 84 }'
ENCODING = 'utf-8'
INVALID_CONFIGURATION = 'invalid configuration'


def eventually(call: Callable[[], bool]):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if call():
            return
        sleep(POLL_INTERVAL)
    pytest.fail('sparqld did not process the filesystem change')


def test_query_result_keeps_view_during_reload(directory: Path):
    sparqld = Sparqld(directory)
    previous = sparqld.query('SELECT ?value WHERE { <urn:subject> <urn:value> ?value }')
    assert isinstance(previous, QuerySolutions)
    (directory / 'first.ttl').write_text(
        '<urn:subject> <urn:value> 84 .\n', encoding=ENCODING
    )
    eventually(lambda: bool(sparqld.query(RELOADED_ANSWER)))
    assert {row['value'] for row in previous} == {INTEGER, BONJOUR}


def reports_configuration_error(sparqld: Sparqld) -> bool:
    try:
        sparqld.query(ORIGINAL_ANSWER)
    except RuntimeError as error:
        assert INVALID_CONFIGURATION in str(error)
        return True
    return False


def uses_replacement_settings(sparqld: Sparqld) -> bool:
    try:
        return not bool(sparqld.query(ORIGINAL_ANSWER))
    except RuntimeError as error:
        assert INVALID_CONFIGURATION in str(error)
        return False


def test_configuration_recovers_from_invalid_edit(directory: Path):
    configuration = directory / 'sparqld.toml'
    configuration.write_text('patterns = ["first.ttl"]\n', encoding=ENCODING)
    sparqld = Sparqld(directory)
    assert bool(sparqld.query(ORIGINAL_ANSWER))
    configuration.write_text('patterns = [ invalid', encoding=ENCODING)
    eventually(partial(reports_configuration_error, sparqld))
    configuration.write_text('patterns = ["second.ttl"]\n', encoding=ENCODING)
    eventually(partial(uses_replacement_settings, sparqld))
    assert bool(sparqld.query('ASK { <urn:subject> <urn:value> "bonjour"@fr }'))
