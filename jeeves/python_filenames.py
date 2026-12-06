"""Lint Python filenames."""

import re
from collections.abc import Iterable
from pathlib import Path

import sh

from jeeves.findings import relative_path
from jeeves.repository import PROJECT_ROOT, SH_CWD

_DUNDER_MODULE = re.compile(r'__[^_](?:.*[^_])?__')
_PYTHON_SUFFIXES = ('.py', '.pyi')


def findings(changed_paths: set[str] | None = None) -> list[str]:
    """Report Python filenames that start with an underscore outside dunder names."""
    files = sh.ruff.check('--show-files', str(PROJECT_ROOT), _cwd=SH_CWD)
    return [
        f'{path}: remove the leading underscores from the Python filename'
        for path in invalid_paths(str(files).splitlines())
        if changed_paths is None or path in changed_paths
    ]


def invalid_paths(filenames: Iterable[str]) -> Iterable[str]:
    """Yield repository-relative names of Python files that violate the rule."""
    for filename in filenames:
        path = Path(filename)
        if (
            path.suffix in _PYTHON_SUFFIXES
            and path.stem.startswith('_')
            and not _DUNDER_MODULE.fullmatch(path.stem)
        ):
            yield relative_path(filename)


def modified_paths(base: str, modified: Iterable[str]) -> set[str]:
    """Return changed paths, including renames and empty files."""
    options = ('--name-only', '--diff-filter=ACMRT', '-z')
    paths = set(modified)
    for revision in (f'{base}...HEAD', 'HEAD'):
        changed = sh.git.diff(*options, revision, _cwd=SH_CWD, _tty_out=False)
        paths.update(str(changed).split('\0'))
    return paths
