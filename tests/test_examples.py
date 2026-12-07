"""Run documented scenarios through the public SPARQL endpoint."""

import json
import shutil
from pathlib import Path

from ruamel.yaml import YAML
from serving import (
    PROJECT_DIR,
    ROOT,
    SERVER_LOG_NAME,
    serve,
    wait_for_queries,
)

CONTEXT_RELOAD = ROOT / 'docs/examples/context-reload'
CONTEXT_RELOAD_GOLDENS = ROOT / 'tests/examples/context-reload/results'
OLD_CONTEXT_RESULTS = CONTEXT_RELOAD_GOLDENS / 'old'
CONTEXT_RELOAD_QUERIES = tuple(
    (name, CONTEXT_RELOAD / 'queries' / f'{name}.rq')
    for name in ('alpha-centauri', 'failures')
)
CONFLICT_QUERIES = CONTEXT_RELOAD_QUERIES + (
    ('dependencies', ROOT / 'docs/queries/context-dependencies.rq'),
)
SCENARIO = ROOT / 'docs/examples/recursive-context'
RECURSIVE_GOLDENS = ROOT / 'tests/examples/recursive-context/results'
QUERIES = (
    ('declaration', SCENARIO / 'queries/declaration.rq'),
    ('failures', SCENARIO / 'queries/failures.rq'),
    ('alpha-centauri', SCENARIO / 'queries/alpha-centauri.rq'),
    ('dependencies', ROOT / 'docs/queries/context-dependencies.rq'),
)
YAML_CODEC = YAML()
CONTEXT_URL = 'urn:context:second'


def dump_yaml(path: Path, document: dict) -> None:
    with path.open('w') as stream:
        YAML_CODEC.dump(document, stream)


def registered_body(name_term: str) -> dict:
    return {
        '@context': {'name': name_term},
        '@type': 'http://www.w3.org/ns/json-ld#Context',
        'http://schema.org/contentUrl': {'@id': CONTEXT_URL},
    }


def test_recursive_context_example(sparqld_binary: Path, tmp_path: Path) -> None:
    """Query the unchanged documentation project directly."""
    with serve(
        SCENARIO / PROJECT_DIR,
        sparqld_binary,
        tmp_path / SERVER_LOG_NAME,
    ) as server:
        wait_for_queries(server, QUERIES, RECURSIVE_GOLDENS / 'initial')


def test_declaration_removal_unregisters_context(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Remove the registration in a temporary project and wait for the error state."""
    project = shutil.copytree(SCENARIO / PROJECT_DIR, tmp_path / PROJECT_DIR)
    body = project / 'example.jsonld'
    with serve(project, sparqld_binary, tmp_path / SERVER_LOG_NAME) as server:
        wait_for_queries(server, QUERIES, RECURSIVE_GOLDENS / 'initial')
        document = json.loads(body.read_text())
        document.pop('http://schema.org/contentUrl')
        body.write_text(json.dumps(document))
        wait_for_queries(server, QUERIES, RECURSIVE_GOLDENS / 'unregistered')


def test_default_context_needs_no_request(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Expand dollar aliases from the embedded default context with no request."""
    scenario = ROOT / 'docs/examples/default-context'
    goldens = ROOT / 'tests/examples/default-context/results'
    log = tmp_path.joinpath(SERVER_LOG_NAME)
    with serve(scenario / PROJECT_DIR, sparqld_binary, log) as server:
        wait_for_queries(
            server,
            (('triples', scenario / 'queries/triples.rq'),),
            goldens,
        )


def test_context_registration_recovery_and_change(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Register, retarget, and unregister a context while generic metadata remains."""
    project = shutil.copytree(CONTEXT_RELOAD / PROJECT_DIR, tmp_path / PROJECT_DIR)
    body = project / 'body.yamlld'
    alternate = project / 'alternate.yamlld'
    with serve(project, sparqld_binary, tmp_path / SERVER_LOG_NAME) as server:
        wait_for_queries(
            server,
            CONTEXT_RELOAD_QUERIES,
            CONTEXT_RELOAD_GOLDENS / 'unregistered',
        )
        dump_yaml(body, registered_body('urn:old'))
        wait_for_queries(server, CONTEXT_RELOAD_QUERIES, OLD_CONTEXT_RESULTS)
        dump_yaml(body, {'@context': {'name': 'urn:old'}})
        dump_yaml(alternate, registered_body('urn:new'))
        wait_for_queries(
            server,
            CONTEXT_RELOAD_QUERIES,
            CONTEXT_RELOAD_GOLDENS / 'new',
        )
        dump_yaml(alternate, {'@context': {'name': 'urn:new'}})
        wait_for_queries(
            server,
            CONTEXT_RELOAD_QUERIES,
            CONTEXT_RELOAD_GOLDENS / 'unregistered',
        )


def test_conflicting_registration_matches_restart(
    sparqld_binary: Path,
    tmp_path: Path,
) -> None:
    """Invalidate both bodies and their consumer, then recover on deletion."""
    project = shutil.copytree(CONTEXT_RELOAD / PROJECT_DIR, tmp_path / PROJECT_DIR)
    body = project / 'body.yamlld'
    alternate = project / 'alternate.yamlld'
    dump_yaml(body, registered_body('urn:old'))
    with serve(project, sparqld_binary, tmp_path / SERVER_LOG_NAME) as server:
        wait_for_queries(server, CONTEXT_RELOAD_QUERIES, OLD_CONTEXT_RESULTS)
        dump_yaml(alternate, registered_body('urn:new'))
        wait_for_queries(
            server,
            CONFLICT_QUERIES,
            CONTEXT_RELOAD_GOLDENS / 'ambiguous',
        )
    with serve(project, sparqld_binary, tmp_path / SERVER_LOG_NAME) as server:
        wait_for_queries(
            server,
            CONFLICT_QUERIES,
            CONTEXT_RELOAD_GOLDENS / 'ambiguous',
        )
        alternate.unlink()
        wait_for_queries(server, CONTEXT_RELOAD_QUERIES, OLD_CONTEXT_RESULTS)
