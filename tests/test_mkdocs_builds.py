"""Verify query routing and option validation in MkDocs builds."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from mkdocs.commands.build import build
from mkdocs.config import load_config
from pydantic import ValidationError
from ruamel.yaml import YAML

from docs_macros import registration
from mkdocs_macros_sparqld import configuration
from mkdocs_macros_sparqld.macros import SparqldMacros
from mkdocs_macros_sparqld.table import SelectBindings

ENCODING = 'utf-8'
CONFIG_VALUE = 'configured'
CUSTOM_SETTINGS = 'directory = "data"\npatterns = ["excluded.ttl"]\n'
VALUE_QUERY = 'SELECT ?value WHERE { <urn:subject> <urn:predicate> ?value }'


def test_mkdocs_applies_overrides_per_build(tmp_path: Path) -> None:
    """Use plugin settings for one environment and the file for another."""
    settings = tmp_path / 'custom.toml'
    settings.write_text(CUSTOM_SETTINGS, encoding=ENCODING)
    write_sources(tmp_path / 'data', CONFIG_VALUE)
    write_sources(tmp_path / 'override', 'from MkDocs')
    override_env = SimpleNamespace(
        project_dir=tmp_path,
        conf={
            'extra': {
                'sparqld': {
                    'config': settings.name,
                    'directory': 'override',
                    'patterns': ['included.ttl'],
                    'query_timeout': 2,
                },
            },
        },
    )
    override = SparqldMacros(override_env)
    file_env = SimpleNamespace(
        project_dir=tmp_path,
        conf={'extra': {'sparqld': {'config': settings.name}}},
    )
    file_macros = SparqldMacros(file_env)

    assert macro_bindings(override) == ['from MkDocs']
    assert macro_bindings(file_macros) == ['excluded']
    assert override_env.sparqld is override.sparqld
    assert override_env.sparqld is not file_env.sparqld
    assert settings.read_text(encoding=ENCODING) == CUSTOM_SETTINGS


def macro_bindings(macros: SparqldMacros) -> list[str]:
    bindings = macros.sparql(VALUE_QUERY)
    assert isinstance(bindings, SelectBindings)
    return [row['value'] for row in bindings.rows]


def test_mkdocs_rebuild_reads_changed_data(tmp_path: Path) -> None:
    """Reinitializing the MkDocs plugin reloads data for the next build."""
    settings = tmp_path / 'mkdocs.yml'
    YAML().dump(
        {
            'site_name': 'Test',
            'plugins': [
                {
                    'macros': {
                        'modules': ['mkdocs_macros_sparqld'],
                        'on_error_fail': True,
                    }
                },
            ],
        },
        settings,
    )
    docs = tmp_path / 'docs'
    write_sources(docs, 'First value')
    (docs / 'index.md').write_text(
        f'{{{{ sparql("{VALUE_QUERY}") | sparql_table }}}}',
        encoding=ENCODING,
    )
    config = load_config(config_file=str(settings))
    output = tmp_path / 'site' / 'index.html'

    build(config)
    assert 'First value' in output.read_text(encoding=ENCODING)

    write_sources(docs, 'Second value')
    build(config)
    rendered = output.read_text(encoding=ENCODING)
    assert 'Second value' in rendered
    assert 'First value' not in rendered


def test_decision_log_uses_its_build_sparqld(tmp_path: Path) -> None:
    first = decision_environment(tmp_path / 'first', 'First decision')
    second = decision_environment(tmp_path / 'second', 'Second decision')

    first_log = first.decision_log()
    assert '[First decision]' in first_log
    assert 'adr-status--draft">Draft</span>' in first_log
    assert 'adr-date">1 January 2026</span>' in first_log
    assert '[Second decision]' in second.decision_log()


def decision_environment(project: Path, title: str) -> SimpleNamespace:
    source = project / 'docs'
    source.mkdir(parents=True)
    (source / 'decision.ttl').write_text(
        f"""@prefix schema: <https://schema.org/> .
<urn:adr> schema:keywords "decision" ;
  schema:name "{title}" ;
  schema:creativeWorkStatus "draft" ;
  schema:dateCreated "2026-01-01" ;
  schema:author "Author" .
""",
        encoding=ENCODING,
    )
    env = SimpleNamespace(project_dir=project, conf={})
    env.macro = lambda function, name=None: setattr(
        env,
        name or function.__name__,
        function,
    )
    configuration.configure(env)
    registration.define_env(env)
    return env


@pytest.mark.parametrize(
    ('key', 'setting'),
    [
        ('directory', ''),
        ('directory', 17),
        ('config', ''),
        ('patterns', '*.ttl'),
        ('patterns', [True]),
    ],
)
def test_mkdocs_rejects_invalid_options(
    tmp_path: Path,
    key: str,
    setting: object,
) -> None:
    env = SimpleNamespace(
        project_dir=tmp_path,
        conf={'extra': {'sparqld': {key: setting}}},
    )
    with pytest.raises(ValidationError, match=r'extra\.sparqld') as error:
        configuration.configure(env)
    details = error.value.errors()  # noqa: WPS441
    assert {detail['loc'][0] for detail in details} == {key}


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
