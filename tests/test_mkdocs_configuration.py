"""Exercise the MkDocs macro package with the sparqld Python API."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from pyoxigraph import QuerySolutions

from mkdocs_macros_sparqld import configuration
from mkdocs_macros_sparqld.macros import SparqldMacros

_ENCODING = 'utf-8'
_CONFIG_NAME = 'sparqld.toml'
_CONFIG_VALUE = 'configured'
_VALUE_QUERY = 'SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }'


def test_mkdocs_uses_docs_dir_without_config(tmp_path: Path) -> None:
    """Load the MkDocs source directory when there is no configuration file."""
    source = tmp_path / 'pages'
    _write_sources(source, 'from docs')
    env = SimpleNamespace(project_dir=tmp_path, conf={'docs_dir': source})
    macros = SparqldMacros(env)

    assert macros.sparql('ASK { <urn:subject> <urn:predicate> "from docs" }') is True
    assert not (tmp_path / _CONFIG_NAME).exists()


@pytest.mark.parametrize(
    ('directory_line', 'directory'),
    [('', '.'), ('directory = "dataset"\n', 'dataset')],
)
def test_mkdocs_uses_existing_configuration(
    tmp_path: Path,
    directory_line: str,
    directory: str,
) -> None:
    """Read the shared configuration from the MkDocs project root."""
    settings = tmp_path / _CONFIG_NAME
    settings_text = f'{directory_line}patterns = ["included.ttl"]\n'
    settings.write_text(settings_text, encoding=_ENCODING)
    _write_sources(tmp_path / directory, _CONFIG_VALUE)
    env = SimpleNamespace(
        project_dir=tmp_path,
        conf={},
    )
    configuration.configure(env)
    assert settings.read_text(encoding=_ENCODING) == settings_text
    assert _bindings(env.sparqld.query(_VALUE_QUERY)) == [_CONFIG_VALUE]


def test_mkdocs_serializes_ask_and_construct(
    tmp_path: Path,
) -> None:
    """Serialize boolean and graph results from the Python API."""
    _write_sources(tmp_path / 'source', 'graph value')
    macros = SparqldMacros(
        SimpleNamespace(
            project_dir=tmp_path,
            conf={'extra': {'sparqld': {'directory': 'source'}}},
        ),
    )

    assert macros.sparql('ASK { ?s ?p ?o }') is True
    query = 'CONSTRUCT WHERE { <urn:subject> <urn:predicate> "graph value" }'
    body = macros.sparql(query)
    assert isinstance(body, str)
    assert '<urn:subject> <urn:predicate> "graph value"' in body
    assert not (tmp_path / _CONFIG_NAME).exists()


def test_mkdocs_rejects_empty_directory(
    tmp_path: Path,
) -> None:
    """An explicitly empty path is invalid even if the docs directory exists."""
    (tmp_path / 'docs').mkdir()
    (tmp_path / _CONFIG_NAME).write_text('directory = ""\n', encoding=_ENCODING)
    env = SimpleNamespace(project_dir=tmp_path, conf={})
    with pytest.raises((RuntimeError, ValueError), match='directory must not be empty'):
        configuration.configure(env)


def test_mkdocs_discovers_config_in_data_dir(tmp_path: Path) -> None:
    """Keep native config discovery in the docs directory without a root config."""
    _write_sources(tmp_path / 'docs', 'docs value')
    (tmp_path / 'docs' / _CONFIG_NAME).write_text(
        'patterns = ["included.ttl"]\n',
        encoding=_ENCODING,
    )
    env = SimpleNamespace(project_dir=tmp_path, conf={})
    configuration.configure(env)

    assert _bindings(env.sparqld.query(_VALUE_QUERY)) == ['docs value']


def _write_sources(directory: Path, literal: str) -> None:
    directory.mkdir(exist_ok=True)
    (directory / 'included.ttl').write_text(
        f'<urn:subject> <urn:predicate> "{literal}" .',
        encoding=_ENCODING,
    )
    (directory / 'excluded.ttl').write_text(
        '<urn:subject> <urn:predicate> "excluded" .',
        encoding=_ENCODING,
    )


def _bindings(solutions: QuerySolutions) -> list[str]:
    return [row['value'].value for row in solutions]
