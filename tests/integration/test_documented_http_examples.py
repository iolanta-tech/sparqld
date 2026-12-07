"""Verify the recorded HTTP examples against a live sparqld server."""

import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlparse

import pytest
import sh

from docs_macros.commands import HTTP_EXAMPLES, http_example_response
from docs_macros.locations import ROOT_DIR


@pytest.fixture(scope='module')
def http_example_port(endpoint: str) -> str:
    """Get the port used by the checkout's documentation server."""
    return str(urlparse(endpoint).port)


@pytest.mark.integration
@pytest.mark.parametrize('name', HTTP_EXAMPLES)
def test_documented_http_example(
    name: str,
    http_example_port: str,
    tmp_path: Path,
) -> None:
    launch, _ = HTTP_EXAMPLES[name]
    query = 'ask-data.rq' if name.startswith('curl-') else 'alpha-centauri-name.rq'
    shutil.copy(ROOT_DIR / 'docs/queries' / query, tmp_path / 'query.rq')
    if name in {'comunica', 'sparqlwrapper'}:
        suffix = 'mjs' if name == 'comunica' else 'py'
        shutil.copy(ROOT_DIR / f'docs/reference/libraries/{name}.{suffix}', tmp_path)
    if name == 'comunica':
        (tmp_path / 'node_modules').symlink_to(ROOT_DIR / 'node_modules')
    arguments = [str(launch)] if isinstance(launch, Path) else ['-c', launch]
    response = sh.sh(
        *arguments,
        _env={**os.environ, 'PORT': http_example_port},
        _cwd=str(tmp_path),
    )
    assert json.loads(str(response)) == http_example_response(name)
