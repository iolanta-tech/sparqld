"""Configure sparqld for a MkDocs build."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sparqld import Sparqld


class SparqldSettings(BaseModel):
    """Validate options under extra.sparqld in MkDocs."""

    model_config = ConfigDict(title='extra.sparqld', strict=True)

    config: str | Path | None = None
    directory: str | Path | None = None
    patterns: list[str] | tuple[str, ...] = ()
    query_timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)

    @field_validator('config', 'directory')
    @classmethod
    def check_path(cls, path: str | Path | None) -> str | Path:
        if path is None or path == '':
            raise ValueError('must be a non-empty path')
        return path


def read_sparqld_settings(env: Any) -> SparqldSettings:
    """Read the sparqld settings from the MkDocs environment."""
    extra = env.conf.get('extra') or {}
    config = extra.get('sparqld')
    if config is None:
        return SparqldSettings()
    return SparqldSettings.model_validate(config)


def resolve_project_directory(env: Any) -> Path:
    """Resolve the MkDocs project directory from the environment."""
    project_dir = getattr(env, 'project_dir', None)
    if project_dir is not None:
        return Path(project_dir).resolve()
    return Path(env.conf['docs_dir']).resolve().parent


def resolve_config_file(project_dir: Path, explicit: str | Path | None) -> Path | None:
    """Resolve the explicit configuration path or find local sparqld.toml."""
    if explicit is not None:
        return project_dir / explicit
    conventional = project_dir / 'sparqld.toml'
    if conventional.exists() or conventional.is_symlink():
        return conventional
    return None


def configure(env: Any) -> Path:
    """Bind a Sparqld instance and return the MkDocs project directory."""
    project_dir = resolve_project_directory(env)
    options = read_sparqld_settings(env)
    config = resolve_config_file(project_dir, options.config)
    directory = None
    if options.directory is not None:
        directory = project_dir / options.directory
    elif config is None:
        directory = project_dir / env.conf.get('docs_dir', 'docs')

    env.sparqld = Sparqld(
        directory,
        config=config,
        patterns=options.patterns,
        query_timeout=options.query_timeout,
        watch=False,
    )
    return project_dir
