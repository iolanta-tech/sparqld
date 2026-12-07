"""Regression tests for the repository's Flake8 naming rule."""

from pathlib import Path

import sh

from jeeves.repository import SH_CWD


def test_rejects_leading_underscore_declarations(tmp_path: Path) -> None:
    """Report naming violations in Python files and stubs."""
    program = tmp_path / 'example.py'
    program.write_text("""
from external import Public as _alias

_CONSTANT, other = 1, 2
type _Alias = str

class _Class:
    _attribute = 4

    def __init__(self, _argument):
        self._instance = _argument

    async def _method(self):
        return _CONSTANT
""")
    (tmp_path / 'example.pyi').write_text('def __private() -> None: ...\n')
    report = sh.flake8(
        '--select',
        'SPQ',
        str(tmp_path),
        _cwd=SH_CWD,
        _ok_code=1,
    )
    lines = str(report).splitlines()
    reported = {row.rsplit(': ', 1)[1] for row in lines}
    assert reported == {
        '_alias',
        '_CONSTANT',
        '_Alias',
        '_Class',
        '_attribute',
        '_argument',
        '_instance',
        '_method',
        '__private',
    }


def test_allows_required_names(tmp_path: Path) -> None:
    """Allow names required by Python and used by an external API."""
    program = tmp_path / 'example.py'
    program.write_text("""
from external import _Api
from external import _OtherApi as _OtherApi

__all__ = []
_ = None
api = _Api()
api._external_attribute = None

class Example:
    def __init__(self):
        self.__dict__['api'] = api
""")
    assert not str(sh.flake8('--select', 'SPQ', str(program), _cwd=SH_CWD))
