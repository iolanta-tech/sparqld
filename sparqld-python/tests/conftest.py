from pathlib import Path

import pytest
from sparqld import Sparqld


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    (tmp_path / 'first.ttl').write_text(
        '<urn:subject> <urn:value> "bonjour"@fr, 42 .\n', encoding='utf-8'
    )
    (tmp_path / 'second.ttl').write_text(
        '<urn:subject> <urn:value> "bonjour"@fr .\n', encoding='utf-8'
    )
    return tmp_path


@pytest.fixture
def sparqld(directory: Path) -> Sparqld:
    return Sparqld(directory, watch=False)
