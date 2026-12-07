"""Read repository metadata from GitHub's public REST API."""

# flake8: noqa: WPS202

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pydantic import (
    AliasPath,
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    TypeAdapter,
)

from github_repository import repository_path

API_ROOT = 'https://api.github.com/repos'
REQUEST_TIMEOUT_SECONDS = 15
GitHubPage = Annotated[str, StringConstraints(pattern=r'^https://github[.]com/[^\s]+$')]


class Repository(BaseModel):
    html_url: str
    stargazers_count: int = Field(ge=0, strict=True)


class Release(BaseModel):
    tag_name: str = Field(min_length=1)
    html_url: GitHubPage
    published_at: AwareDatetime

    def record(self) -> dict[str, str]:
        return {
            'tag': self.tag_name,
            'url': self.html_url,
            'publishedAt': utc_timestamp(self.published_at),
        }


class Commit(BaseModel):
    sha: str = Field(pattern=r'^[a-f0-9]{40}$')
    html_url: GitHubPage
    committed_at: AwareDatetime = Field(
        validation_alias=AliasPath('commit', 'committer', 'date'),
    )

    def record(self) -> dict[str, str]:
        return {
            'sha': self.sha,
            'url': self.html_url,
            'committedAt': utc_timestamp(self.committed_at),
        }


def fetch_snapshot(repository: str) -> dict:
    metadata = Repository.model_validate_json(
        fetch_response(f'{API_ROOT}/{repository}')
    )
    canonical = repository_path(metadata.html_url)
    if canonical is None:
        raise ValueError(f'Invalid GitHub repository URL: {metadata.html_url}')
    canonical_endpoint = f'{API_ROOT}/{canonical}'
    release = latest_release(canonical_endpoint)
    commit = latest_commit(canonical_endpoint)
    snapshot = {
        '@id': metadata.html_url,
        '@type': 'schema:SoftwareSourceCode',
        'stars': metadata.stargazers_count,
        'observedAt': utc_timestamp(datetime.now(UTC)),
    }
    if release is not None:
        snapshot['latestRelease'] = release.record()
    if commit is not None:
        snapshot['latestCommit'] = commit.record()
    return snapshot


def latest_release(endpoint: str) -> Release | None:
    try:
        return Release.model_validate_json(
            fetch_response(f'{endpoint}/releases/latest')
        )
    except HTTPError as error:
        if error.code != HTTPStatus.NOT_FOUND:
            raise
        return None


def latest_commit(endpoint: str) -> Commit | None:
    try:
        commits = TypeAdapter(list[Commit]).validate_json(
            fetch_response(f'{endpoint}/commits?per_page=1')
        )
    except HTTPError as error:
        if error.code != HTTPStatus.CONFLICT:
            raise
        return None
    return next(iter(commits), None)


def fetch_response(url: str) -> bytes:
    request = Request(
        url,
        headers={
            'Accept': 'application/vnd.github+json',
            'User-Agent': 'sparqld-documentation',
            'X-GitHub-Api-Version': '2022-11-28',
        },
    )
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return response.read()


def utc_timestamp(timestamp: datetime) -> str:
    return (
        timestamp.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')
    )
