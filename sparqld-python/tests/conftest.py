from pathlib import Path

import pytest
from rdflib import Dataset
from sparqld import open_dataset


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
def dataset(directory: Path, request: pytest.FixtureRequest) -> Dataset:
    opened = open_dataset(directory, watch=False)
    request.addfinalizer(opened.close)
    return opened
