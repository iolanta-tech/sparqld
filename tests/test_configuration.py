"""Exercise configuration through the HTTP endpoint."""

import json
import os
import time
from http import HTTPStatus
from pathlib import Path
from urllib.error import HTTPError

import pytest
from serving import (
    ROOT,
    WAIT_SECONDS,
    Server,
    available_port,
    execute_query,
    launch,
    wait_for_queries,
)

from mkdocs_macros_sparqld.render import AskResult, SelectResult


def write_result(path: Path, expected_value: str) -> None:
    path.write_text(json.dumps({
        'head': {'vars': ['value']},
        'results': {'bindings': [{'value': {'type': 'literal', 'value': expected_value}}]},
    }))


@pytest.mark.parametrize('custom_config', [False, True])
def test_http_configuration_and_cli_overrides(
    sparqld_binary: Path,
    tmp_path: Path,
    custom_config: bool,
) -> None:
    """Load the documented settings, then override the directory and HTTP options."""
    configured_port = available_port()
    template = ROOT / 'docs/examples/configuration/sparqld.toml'
    config = template.read_text().replace('port = 8080', f'port = {configured_port}')
    config_path = tmp_path / 'sparqld.toml'
    config_arguments = ()
    if custom_config:
        config_path.write_text('broken discovery file')
        config_arguments = ('-c', 'settings/selected.toml')
        config_path = tmp_path / config_arguments[1]
        config_path.parent.mkdir()
    config_path.write_text(config)

    data = config_path.parent / 'data'
    data.mkdir()
    (data / 'included.ttl').write_text('<urn:subject> <urn:predicate> "config" .')
    (data / 'skipped.nt').write_text('<urn:subject> <urn:predicate> "skipped" .')
    explicit = tmp_path / 'explicit'
    explicit.mkdir()
    (explicit / 'included.nt').write_text('<urn:subject> <urn:predicate> "explicit" .')
    (explicit / 'skipped.ttl').write_text('<urn:subject> <urn:predicate> "skipped" .')

    query = tmp_path / 'values.rq'
    query.write_text('SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }')
    queries = (('values', query),)
    results = tmp_path / 'expected'
    result = results / 'values/results.json'
    result.parent.mkdir(parents=True)
    write_result(result, 'config')

    with launch(
        sparqld_binary, tmp_path / 'config.log', configured_port, (*config_arguments, 'http'), tmp_path,
    ) as server:
        wait_for_queries(server, queries, results)

    override_port = available_port()
    while override_port == configured_port:
        override_port = available_port()
    config_path.write_text(config.replace('127.0.0.1', 'invalid address'))
    arguments = (
        *config_arguments,
        '--directory', 'explicit', '--pattern', '*.nt',
        'http', '--host', '127.0.0.1', '--port', str(override_port), '--watch',
    )
    write_result(result, 'explicit')
    with launch(
        sparqld_binary, tmp_path / 'override.log', override_port, arguments, tmp_path,
    ) as server:
        wait_for_queries(server, queries, results)
        (explicit / 'included.nt').write_text('<urn:subject> <urn:predicate> "reloaded" .')
        write_result(result, 'reloaded')
        wait_for_queries(server, queries, results)


POLL_SECONDS = 0.1
STATIC_CHECK_SECONDS = 1.5


@pytest.mark.parametrize('use_fifo', [False, True])
def test_http_reloads_settings_and_sources(
    sparqld_binary: Path,
    tmp_path: Path,
    use_fifo: bool,
) -> None:
    """Publish replaced settings, report malformed settings, and resume source reloads."""
    if use_fifo and not hasattr(os, 'mkfifo'):
        pytest.skip('FIFO configuration test requires POSIX')
    config, query = create_reload_example(tmp_path)
    port = available_port()

    with launch(
        sparqld_binary, tmp_path / 'reload.log', port, ('http', '--port', str(port)), tmp_path,
    ) as server:
        wait_for_value(server, query, 'first')
        wait_for_config_error(server, query, break_configuration(config, use_fifo))

        replace_configuration(config)
        wait_for_value(server, query, 'second')

        write_source(tmp_path / 'second/data.ttl', 'updated')
        wait_for_value(server, query, 'updated')


def test_http_no_watch_keeps_initial_snapshot(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Keep serving the initial snapshot when both input types change."""
    config = tmp_path / 'sparqld.toml'
    config.write_text('directory = "."')
    write_source(tmp_path / 'data.ttl', 'initial')
    query = tmp_path / 'values.rq'
    query.write_text('SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }')
    port = available_port()

    with launch(
        sparqld_binary, tmp_path / 'static.log', port,
        ('http', '--port', str(port), '--no-watch'), tmp_path,
    ) as server:
        wait_for_value(server, query, 'initial')
        initial = execute_query(server.endpoint, query)
        write_source(tmp_path / 'data.ttl', 'updated')
        break_configuration(config, use_fifo=False)
        check_initial_value(server, query, initial)


@pytest.mark.skipif(os.name != 'posix', reason='requires POSIX symlinks')
def test_http_follows_config_parent_symlink(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Resolve relative source directories against the selected config path after a retarget."""
    query = create_parent_link_example(tmp_path)
    port = available_port()
    with launch(
        sparqld_binary, tmp_path / 'symlink.log', port,
        ('--config', 'settings-link/live.toml', 'http', '--port', str(port)), tmp_path,
    ) as server:
        wait_for_value(server, query, 'original')
        replacement = tmp_path / 'replacement-link'
        replacement.symlink_to('redirected', target_is_directory=True)
        replacement.replace(tmp_path / 'settings-link')
        wait_for_value(server, query, 'redirected')


def create_parent_link_example(directory: Path) -> Path:
    for label in ('original', 'redirected'):
        target = directory / label
        write_source(target / 'data/source.ttl', label)
        (target / 'live.toml').write_text('directory = "data"')
    (directory / 'settings-link').symlink_to('original', target_is_directory=True)
    query = directory / 'values.rq'
    query.write_text('SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }')
    return query


def create_reload_example(directory: Path) -> tuple[Path, Path]:
    config = directory / 'sparqld.toml'
    config.write_text('directory = "first"')
    write_source(directory / 'first/data.ttl', 'first')
    write_source(directory / 'second/data.ttl', 'second')
    write_source(directory / 'second/excluded.ttl', 'excluded')
    query = directory / 'values.rq'
    query.write_text(
        'SELECT ?value FROM <sparqld:data.ttl> WHERE { <urn:subject> <urn:predicate> ?value }',
    )
    return config, query


def replace_configuration(config: Path) -> None:
    replacement = config.with_name('replacement.toml')
    replacement.write_text('directory = "second"\npatterns = ["data.ttl", "excluded.ttl"]')
    replacement.replace(config)


def write_source(path: Path, literal: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<urn:subject> <urn:predicate> "{literal}" .')


def wait_for_value(server: Server, query: Path, expected_value: str) -> None:
    expected_directory = query.parent / 'expected'
    expected_file = expected_directory / 'values/results.json'
    expected_file.parent.mkdir(parents=True, exist_ok=True)
    write_result(expected_file, expected_value)
    wait_for_queries(server, (('values', query),), expected_directory)


def break_configuration(config: Path, use_fifo: bool) -> bytes:
    if use_fifo:
        fifo = config.with_name('invalid.toml')
        os.mkfifo(fifo)
        fifo.replace(config)
        return b'configuration must be a regular file'
    config.write_text('directory = [')
    return b'invalid configuration'


def wait_for_config_error(server: Server, query: Path, message: bytes) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            execute_query(server.endpoint, query)
        except HTTPError as error:
            assert error.code == HTTPStatus.SERVICE_UNAVAILABLE
            assert message in error.read()
            return
        time.sleep(POLL_SECONDS)
    pytest.fail('sparqld kept accepting queries after loading malformed configuration')


def check_initial_value(
    server: Server, query: Path, initial: AskResult | SelectResult,
) -> None:
    # Check for longer than the watcher debounce period.
    deadline = time.monotonic() + STATIC_CHECK_SECONDS
    while time.monotonic() < deadline:
        assert execute_query(server.endpoint, query) == initial
        time.sleep(POLL_SECONDS)
