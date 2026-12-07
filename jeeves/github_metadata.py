"""Refresh checked-in GitHub metadata from public REST API responses."""

# flake8: noqa: WPS201, WPS202

from datetime import UTC, datetime
from http import HTTPStatus
from http.client import HTTPException
from pathlib import Path
from shutil import which
from sys import maxsize
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.error import HTTPError

import typer
from pydantic import AwareDatetime, BaseModel, Field
from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.emitter import RoundTripEmitter

from github_repository import repository_path
from jeeves.github_api import fetch_snapshot
from jeeves.repository import PROJECT_ROOT
from jeeves.sparqld_serve import query, serve, wait_until_ready
from mkdocs_macros_sparqld.render import SelectResult

DOCUMENTATION = PROJECT_ROOT / 'docs'
DISCOVERY = DOCUMENTATION / 'queries/github-repositories.rq'
SNAPSHOTS = DOCUMENTATION / 'results/github'
REFRESH_ERRORS = (OSError, ValueError, YAMLError, HTTPException)


def snapshot_context() -> dict:
    return {
        'schema': 'https://schema.org/',
        'xsd': 'http://www.w3.org/2001/XMLSchema#',
        'github': 'urn:sparqld:vocabulary:github:',
        'stars': 'github:stars',
        'observedAt': date_time_term('github:observedAt'),
        'latestRelease': 'github:latestRelease',
        'tag': 'schema:version',
        'publishedAt': date_time_term('schema:datePublished'),
        'latestCommit': 'github:latestCommit',
        'sha': 'schema:identifier',
        'committedAt': date_time_term('github:committedAt'),
        'url': {'@id': 'schema:url', '@type': '@id'},
    }


def date_time_term(predicate: str) -> dict[str, str]:
    return {'@id': predicate, '@type': 'xsd:dateTime'}


class Observation(BaseModel):
    observed_at: AwareDatetime = Field(alias='observedAt')


class SnapshotEmitter(RoundTripEmitter):
    def choose_scalar_style(self) -> str:
        style = super().choose_scalar_style()
        return '"' if style == "'" else style


def update_github() -> None:
    """Update snapshots for GitHub repositories referenced in the docs graph."""
    try:
        failed = refresh(discover_repositories(), SNAPSHOTS)
    except (OSError, RuntimeError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    if failed:
        raise typer.Exit(1)


def discover_repositories() -> set[str]:
    binary = sparqld_binary()
    with TemporaryDirectory(prefix='sparqld-github-') as temporary:
        log = Path(temporary) / 'server.log'
        with serve(DOCUMENTATION, binary, log) as server:
            wait_until_ready(server, (('github-repositories', DISCOVERY),), log)
            return parse_repositories(query(server.endpoint, DISCOVERY))


def sparqld_binary() -> Path:
    binary = PROJECT_ROOT / 'target/debug/sparqld'
    if not binary.is_file():
        installed = which('sparqld')
        if installed is None:
            raise RuntimeError('Build sparqld with cargo build or install it on PATH.')
        binary = Path(installed)
    return binary


def parse_repositories(response: bytes) -> set[str]:
    solutions = SelectResult.model_validate_json(response)
    paths = (repository_path(row['repository']) for row in solutions.rows())
    return {path for path in paths if path is not None}


def refresh(repositories: set[str], snapshots: Path) -> bool:
    failed = False
    targets = {repo: snapshots / f'{repo}.yamlld' for repo in sorted(repositories)}
    pending = sorted(targets, key=lambda repo: last_observation(targets[repo]))
    for repository in pending:
        try:
            write_snapshot(targets[repository], fetch_snapshot(repository))
        except HTTPError as error:
            typer.echo(f'{repository}: {error}', err=True)
            if error.code in {HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS}:
                return True
            failed = True
        except REFRESH_ERRORS as error:
            typer.echo(f'{repository}: {error}', err=True)
            failed = True
        else:
            typer.echo(f'Updated {repository}')
    return failed


def last_observation(path: Path) -> datetime:
    try:
        with path.open(encoding='utf-8') as snapshot:
            return Observation.model_validate(
                YAML(typ='safe').load(snapshot)
            ).observed_at
    except (FileNotFoundError, ValueError, YAMLError):
        return datetime.min.replace(tzinfo=UTC)


def write_snapshot(path: Path, snapshot: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    yaml = YAML()
    yaml.Emitter = SnapshotEmitter
    yaml.default_flow_style = False
    yaml.width = maxsize
    with NamedTemporaryFile(
        mode='w',
        encoding='utf-8',
        dir=path.parent,
        delete_on_close=False,
    ) as stream:
        yaml.dump({'@context': snapshot_context(), **snapshot}, stream)
        stream.close()
        Path(stream.name).replace(path)
