from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from functools import partial
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
from rdflib import Dataset, Literal, URIRef
from rdflib.plugins.sparql import operators, prepareQuery
from sparqld import open_dataset

from tests.store_examples import BONJOUR, INTEGER

POLL_INTERVAL = 0.02
RELEASE_TIMEOUT = 15
PAUSE_FUNCTION = URIRef('urn:pause-until-reloaded')
ORIGINAL_ANSWER = 'ASK { <urn:subject> <urn:value> 42 }'
RELOADED_ANSWER = 'ASK { <urn:subject> <urn:value> 84 }'
ENCODING = 'utf-8'
INVALID_CONFIGURATION = 'invalid configuration'


class QueryPause:
    """Pause one prepared query until the store reloads."""

    def __init__(self):
        self.entered = Event()
        self.release = Event()

    def wait(self, *_arguments: object) -> Literal:
        self.entered.set()
        if not self.release.wait(timeout=RELEASE_TIMEOUT):
            raise RuntimeError('Reload check did not release the prepared query')
        return Literal(True)


def _eventually(call: Callable[[], bool]):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if call():
            return
        sleep(POLL_INTERVAL)
    pytest.fail('sparqld did not process the filesystem change')


def _update_paused_dataset(dataset: Dataset, directory: Path, pause: QueryPause):
    with ExitStack() as cleanup:
        cleanup.callback(pause.release.set)
        assert pause.entered.wait(timeout=10)
        (directory / 'first.ttl').write_text(
            '<urn:subject> <urn:value> 84 .\n', encoding=ENCODING
        )
        _eventually(lambda: dataset.query(RELOADED_ANSWER).askAnswer)


def test_prepared_query_keeps_view_during_reload(
    directory: Path, request: pytest.FixtureRequest
):
    pause = QueryPause()
    operators.register_custom_function(PAUSE_FUNCTION, pause.wait, raw=True)
    request.addfinalizer(partial(operators.unregister_custom_function, PAUSE_FUNCTION))
    query = prepareQuery(
        """
        SELECT ?value WHERE {
            GRAPH <sparqld:first.ttl> { <urn:subject> <urn:value> 42 }
            FILTER(<urn:pause-until-reloaded>(42))
            GRAPH <sparqld:first.ttl> { <urn:subject> <urn:value> ?value }
        }
        """
    )
    with (
        closing(open_dataset(directory)) as dataset,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        pending_rows = executor.submit(lambda: list(dataset.query(query)))
        _update_paused_dataset(dataset, directory, pause)
        assert {row.value for row in pending_rows.result(timeout=10)} == {
            INTEGER,
            BONJOUR,
        }


def _reports_configuration_error(dataset: Dataset) -> bool:
    try:
        dataset.query(ORIGINAL_ANSWER)
    except RuntimeError as error:
        assert INVALID_CONFIGURATION in str(error)
        return True
    return False


def _uses_replacement_settings(dataset: Dataset) -> bool:
    try:
        return not dataset.query(ORIGINAL_ANSWER).askAnswer
    except RuntimeError as error:
        assert INVALID_CONFIGURATION in str(error)
        return False


def test_configuration_recovers_from_invalid_edit(directory: Path):
    configuration = directory / 'sparqld.toml'
    configuration.write_text('patterns = ["first.ttl"]\n', encoding=ENCODING)
    with closing(open_dataset(working_directory=directory)) as dataset:
        assert dataset.query(ORIGINAL_ANSWER).askAnswer
        configuration.write_text('patterns = [ invalid', encoding=ENCODING)
        _eventually(partial(_reports_configuration_error, dataset))
        configuration.write_text('patterns = ["second.ttl"]\n', encoding=ENCODING)
        _eventually(partial(_uses_replacement_settings, dataset))
        assert dataset.query('ASK { <urn:subject> <urn:value> "bonjour"@fr }').askAnswer
