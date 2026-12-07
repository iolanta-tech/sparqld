"""Exercise the MkDocs macro package with the sparqld Python API."""

# flake8: noqa: WPS202

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from pyoxigraph import QuerySolutions

from mkdocs_macros_sparqld import configuration
from mkdocs_macros_sparqld.macros import SparqldMacros

ENCODING = 'utf-8'
CONFIG_NAME = 'sparqld.toml'
CONFIG_VALUE = 'configured'
DIRECTORY_KEY = 'directory'
DATASET_DIRECTORY = 'source'
TIMEOUT_KEY = 'query_timeout'
VALUE_QUERY = 'SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }'


def test_mkdocs_uses_docs_dir_without_config(tmp_path: Path) -> None:
    """Load the MkDocs source directory when there is no configuration file."""
    source = tmp_path / 'pages'
    write_sources(source, 'from docs')
    env = SimpleNamespace(project_dir=tmp_path, conf={'docs_dir': source})
    macros = SparqldMacros(env)

    assert macros.sparql('ASK { <urn:subject> <urn:predicate> "from docs" }') is True
    assert not (tmp_path / CONFIG_NAME).exists()


@pytest.mark.parametrize(
    ('directory_line', DIRECTORY_KEY),
    [('', '.'), ('directory = "dataset"\n', 'dataset')],
)
def test_mkdocs_uses_existing_configuration(
    tmp_path: Path,
    directory_line: str,
    directory: str,
) -> None:
    """Read the shared configuration from the MkDocs project root."""
    settings = tmp_path / CONFIG_NAME
    settings_text = f'{directory_line}patterns = ["included.ttl"]\n'
    settings.write_text(settings_text, encoding=ENCODING)
    write_sources(tmp_path / directory, CONFIG_VALUE)
    env = SimpleNamespace(
        project_dir=tmp_path,
        conf={},
    )
    configuration.configure(env)
    assert settings.read_text(encoding=ENCODING) == settings_text
    assert binding_values(env.sparqld.query(VALUE_QUERY)) == [CONFIG_VALUE]


def test_mkdocs_serializes_ask_and_construct(
    tmp_path: Path,
) -> None:
    """Serialize boolean and graph results from the Python API."""
    write_sources(tmp_path / DATASET_DIRECTORY, 'graph value')
    macros = SparqldMacros(
        SimpleNamespace(
            project_dir=tmp_path,
            conf={'extra': {'sparqld': {DIRECTORY_KEY: DATASET_DIRECTORY}}},
        ),
    )

    assert macros.sparql('ASK { ?s ?p ?o }') is True
    query = 'CONSTRUCT WHERE { <urn:subject> <urn:predicate> "graph value" }'
    body = macros.sparql(query)
    assert isinstance(body, str)
    assert '<urn:subject> <urn:predicate> "graph value"' in body
    assert not (tmp_path / CONFIG_NAME).exists()


def test_mkdocs_rejects_empty_directory(
    tmp_path: Path,
) -> None:
    """An explicitly empty path is invalid even if the docs directory exists."""
    (tmp_path / 'docs').mkdir()
    (tmp_path / CONFIG_NAME).write_text('directory = ""\n', encoding=ENCODING)
    env = SimpleNamespace(project_dir=tmp_path, conf={})
    with pytest.raises((RuntimeError, ValueError), match='directory must not be empty'):
        configuration.configure(env)


def test_mkdocs_discovers_config_in_data_dir(tmp_path: Path) -> None:
    """Keep native config discovery in the docs directory without a root config."""
    write_sources(tmp_path / 'docs', 'docs value')
    (tmp_path / 'docs' / CONFIG_NAME).write_text(
        'patterns = ["included.ttl"]\n',
        encoding=ENCODING,
    )
    env = SimpleNamespace(project_dir=tmp_path, conf={})
    configuration.configure(env)

    assert binding_values(env.sparqld.query(VALUE_QUERY)) == ['docs value']


def test_mkdocs_uses_explicit_overrides(tmp_path: Path) -> None:
    """Apply the MkDocs paths and patterns before the TOML defaults."""
    (tmp_path / CONFIG_NAME).write_text('invalid TOML', encoding=ENCODING)
    (tmp_path / 'custom.toml').write_text(
        'directory = "unused"\npatterns = ["excluded.ttl"]\n',
        encoding=ENCODING,
    )
    write_sources(tmp_path / DATASET_DIRECTORY, CONFIG_VALUE)
    settings = {
        'config': 'custom.toml',
        DIRECTORY_KEY: tmp_path / DATASET_DIRECTORY,
        'patterns': ('included.ttl',),
        TIMEOUT_KEY: 2,
    }
    env = SimpleNamespace(project_dir=tmp_path, conf={'extra': {'sparqld': settings}})
    configuration.configure(env)

    assert binding_values(env.sparqld.query(VALUE_QUERY)) == [CONFIG_VALUE]


@pytest.mark.parametrize(
    ('settings', 'message'),
    [
        ([], 'extra.sparqld'),
        ({'config': ''}, 'config'),
        ({DIRECTORY_KEY: None}, DIRECTORY_KEY),
        ({'patterns': ['included.ttl', 1]}, 'patterns'),
        ({TIMEOUT_KEY: '2'}, TIMEOUT_KEY),
        ({TIMEOUT_KEY: 0}, TIMEOUT_KEY),
        ({TIMEOUT_KEY: float('inf')}, TIMEOUT_KEY),
    ],
)
def test_mkdocs_rejects_invalid_settings(
    tmp_path: Path,
    settings: dict[str, object] | list[object],
    message: str,
) -> None:
    """Report validation errors through the MkDocs settings model."""
    env = SimpleNamespace(project_dir=tmp_path, conf={'extra': {'sparqld': settings}})

    with pytest.raises(ValidationError, match=message):
        configuration.configure(env)


def write_sources(directory: Path, literal: str) -> None:
    directory.mkdir(exist_ok=True)
    (directory / 'included.ttl').write_text(
        f'<urn:subject> <urn:predicate> "{literal}" .',
        encoding=ENCODING,
    )
    (directory / 'excluded.ttl').write_text(
        '<urn:subject> <urn:predicate> "excluded" .',
        encoding=ENCODING,
    )


def binding_values(solutions: QuerySolutions) -> list[str]:
    return [row['value'].value for row in solutions]
