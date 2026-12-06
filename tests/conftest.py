"""Shared fixtures for executable documentation examples."""

import time
from collections.abc import Iterator
from pathlib import Path
from urllib.request import urlopen

import pytest
import sh
from serving import (
    ROOT,
    SERVER_LOG_NAME,
    WAIT_SECONDS,
    Server,
    _available_port,
    _launch,
)


@pytest.fixture(scope='session')
def sparqld_binary() -> Path:
    """Build the current checkout before testing its public interface."""
    target_directory = ROOT / 'target'
    sh.cargo.build(
        '--locked',
        '--target-dir',
        str(target_directory),
        _cwd=str(ROOT),
    )
    return target_directory / 'debug/sparqld'


@pytest.fixture(scope='session')
def endpoint(
    sparqld_binary: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    """Serve the documentation dataset with the current checkout."""
    logs = tmp_path_factory.mktemp('documentation-endpoint')
    port = _available_port()
    with _launch(
        sparqld_binary,
        logs / SERVER_LOG_NAME,
        port,
        ('http', '--host', '127.0.0.1', '--port', str(port), '--no-watch'),
        working_directory=ROOT,
    ) as server:
        _wait_for_endpoint(server)
        yield server.endpoint


def _wait_for_endpoint(server: Server) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        assert server.process.poll() is None, 'sparqld exited before serving HTTP'
        try:
            with urlopen(server.endpoint, timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    pytest.fail('Timed out waiting for the sparqld endpoint')
