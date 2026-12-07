"""Exercise graph discovery and offline GitHub snapshot refreshes."""

# flake8: noqa: WPS202

import json
from email.message import Message
from http import HTTPStatus
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, call
from urllib.error import HTTPError

import pytest
import typer
from ruamel.yaml import YAML

from jeeves import github_api, github_metadata

API_ROOT = 'https://api.github.com/repos'
IDENTIFIER = '@id'
HTML_URL = 'html_url'
LATEST_COMMIT = 'latestCommit'
URL = 'url'
RELEASE_PATH = '/releases/latest'
COMMITS_PATH = '/commits?per_page=1'
EMPTY_RELEASE = HTTPError('', HTTPStatus.NOT_FOUND, 'No releases', Message(), None)
EMPTY_HISTORY = HTTPError('', HTTPStatus.CONFLICT, 'Empty repository', Message(), None)
OLD_RECORD = 'observedAt: "2026-11-17T08:00:00Z"\nstars: 1\n'
OLDER_REPO = 'owner/older'
NEWER_REPO = 'owner/newer'
RECENT_RECORD = 'observedAt: "2026-11-18T08:00:00Z"\nstars: 9\n'


@pytest.mark.integration
def test_discovery_uses_non_generated_sources(
    tmp_path: Path,
    sparqld_binary: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yaml = YAML()
    yaml.dump(
        {
            '@graph': [
                {
                    IDENTIFIER: 'urn:project',
                    'urn:issue': {IDENTIFIER: 'https://github.com/Owner/Repo/issues/3'},
                    'urn:file': {
                        IDENTIFIER: 'https://github.com/owner/repo/blob/main/index.md'
                    },
                    'urn:topic': {IDENTIFIER: 'https://github.com/topics/python'},
                    'urn:description': 'https://github.com/literal/repo',
                },
                {
                    IDENTIFIER: 'http://www.github.com/Other/Project',
                    'urn:relationship': {IDENTIFIER: 'urn:project'},
                },
            ],
        },
        tmp_path / 'external.yamlld',
    )
    generated = tmp_path / 'results/github/removed'
    generated.mkdir(parents=True)
    yaml.dump(
        {IDENTIFIER: 'https://github.com/removed/entry', 'urn:stars': 1},
        generated / 'entry.yamlld',
    )
    monkeypatch.setattr(github_metadata, 'DOCUMENTATION', tmp_path)
    monkeypatch.setattr(github_metadata, 'PROJECT_ROOT', sparqld_binary.parents[2])

    assert github_metadata.discover_repositories() == {'owner/repo', 'other/project'}


def empty_repository(name: str) -> list:
    repo = {HTML_URL: f'https://github.com/{name}', 'stargazers_count': 0}
    return [json.dumps(repo).encode(), EMPTY_RELEASE, EMPTY_HISTORY]


def repository_calls(name: str) -> list:
    url = f'{API_ROOT}/{name}'
    return [call(url), call(f'{url}{RELEASE_PATH}'), call(f'{url}{COMMITS_PATH}')]


@pytest.fixture
def old_snapshots(tmp_path: Path) -> Path:
    owner = tmp_path / 'owner'
    owner.mkdir()
    (owner / 'older.yamlld').write_text(OLD_RECORD)
    (owner / 'newer.yamlld').write_text(RECENT_RECORD)
    return owner


@pytest.mark.parametrize(
    'limit_status', [HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS]
)
def test_refresh_stops_on_rate_limit(
    old_snapshots: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit_status: HTTPStatus,
) -> None:
    failure = HTTPError('', limit_status, 'Rate limit', Message(), None)
    fetch = Mock(side_effect=[*empty_repository('owner/missing'), failure])
    monkeypatch.setattr(github_api, 'fetch_response', fetch)
    monkeypatch.setattr(
        github_metadata,
        'discover_repositories',
        lambda: {NEWER_REPO, OLDER_REPO, 'owner/missing'},
    )
    monkeypatch.setattr(github_metadata, 'SNAPSHOTS', old_snapshots.parent)

    with pytest.raises(typer.Exit) as error:
        github_metadata.update_github()

    assert error.value.exit_code == 1
    assert fetch.call_args_list == [
        *repository_calls('owner/missing'),
        call(f'{API_ROOT}/owner/older'),
    ]
    assert (old_snapshots / 'older.yamlld').read_text() == OLD_RECORD
    assert (old_snapshots / 'newer.yamlld').read_text() == RECENT_RECORD


def test_refresh_continues_after_incomplete_read(
    old_snapshots: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch = Mock(
        side_effect=[
            *empty_repository(OLDER_REPO)[:2],
            IncompleteRead(b''),
            *empty_repository(NEWER_REPO),
        ]
    )
    monkeypatch.setattr(github_api, 'fetch_response', fetch)

    assert (
        github_metadata.refresh(
            {OLDER_REPO, NEWER_REPO},
            old_snapshots.parent,
        )
        is True
    )

    assert fetch.call_args_list == [
        *repository_calls(OLDER_REPO),
        *repository_calls(NEWER_REPO),
    ]
    assert (old_snapshots / 'older.yamlld').read_text() == OLD_RECORD
    new = YAML(typ='safe').load(old_snapshots / 'newer.yamlld')
    assert (new[IDENTIFIER], new['stars']) == ('https://github.com/owner/newer', 0)
    assert new.keys().isdisjoint({'latestRelease', LATEST_COMMIT})


CANONICAL_REPOSITORY = 'https://github.com/Owner/Repo'


def test_snapshot_keeps_long_url_on_one_line(tmp_path: Path) -> None:
    path = tmp_path / 'repo.yamlld'
    url = f'{CANONICAL_REPOSITORY}/commit/0123456789abcdef0123456789abcdef01234567'
    url = url.replace('/Repo/', '/long-repository-name-for-line-wrapping/')

    github_metadata.write_snapshot(path, {LATEST_COMMIT: {URL: url}})

    assert f'  url: {url}' in path.read_text().splitlines()
    assert YAML(typ='safe').load(path)[LATEST_COMMIT][URL] == url


def test_capture_keeps_release_and_commit_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = f'{CANONICAL_REPOSITORY}/releases/tag/1.2'
    sha = '0123456789abcdef0123456789abcdef01234567'
    commit = f'{CANONICAL_REPOSITORY}/commit/{sha}'
    fetch = Mock(
        side_effect=[
            json.dumps(
                {HTML_URL: CANONICAL_REPOSITORY, 'stargazers_count': 4}
            ).encode(),
            json.dumps(
                {
                    'tag_name': '1.2',
                    HTML_URL: release,
                    'published_at': '2026-11-17T10:00:00-04:00',
                }
            ).encode(),
            json.dumps(
                [
                    {
                        'sha': sha,
                        HTML_URL: commit,
                        'commit': {'committer': {'date': '2026-11-18T12:00:00Z'}},
                    }
                ]
            ).encode(),
        ]
    )
    monkeypatch.setattr(github_api, 'fetch_response', fetch)

    assert github_metadata.refresh({'old-owner/old-repo'}, tmp_path) is False
    assert fetch.call_args_list == [
        call(f'{API_ROOT}/old-owner/old-repo'),
        *repository_calls('owner/repo')[1:],
    ]
    snapshot = YAML(typ='safe').load(tmp_path / 'old-owner/old-repo.yamlld')

    assert (snapshot[IDENTIFIER], snapshot['stars']) == (CANONICAL_REPOSITORY, 4)
    assert snapshot['latestRelease'] == {
        'tag': '1.2',
        URL: release,
        'publishedAt': '2026-11-17T14:00:00Z',
    }
    assert snapshot[LATEST_COMMIT] == {
        'sha': sha,
        URL: commit,
        'committedAt': '2026-11-18T12:00:00Z',
    }
