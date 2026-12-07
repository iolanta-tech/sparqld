"""SPARQL query examples rendered by MkDocs."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from mkdocs_macros_sparqld import macros

DOCS = Path(__file__).resolve().parents[1] / 'docs'


@pytest.mark.parametrize('row_count', [0, 11, 1000])
@pytest.mark.parametrize('query_method', ['sparql', 'stored_sparql'])
def test_query_macros_return_all_select_rows(
    tmp_path: Path,
    row_count: int,
    query_method: str,
) -> None:
    (tmp_path / 'docs').mkdir()
    names = sorted(f'name-{index}' for index in range(row_count))
    literals = ' '.join(f'"{name}"' for name in names)
    query = f'SELECT ?name WHERE {{ VALUES ?name {{ {literals} }} }} ORDER BY ?name'
    (tmp_path / 'query.rq').write_text(query, encoding='utf-8')
    configured_macros = macros.SparqldMacros(
        SimpleNamespace(project_dir=tmp_path, conf={}),
    )

    query_argument = query if query_method == 'sparql' else 'query.rq'

    assert getattr(configured_macros, query_method)(query_argument).rows == [
        {'name': name} for name in names
    ]


def test_documented_limit_only_for_pagination() -> None:
    limit_queries = {
        path.relative_to(DOCS).as_posix()
        for path in DOCS.rglob('*.rq')
        if re.search(r'\bLIMIT\b', path.read_text(), re.IGNORECASE)
    }
    assert limit_queries == {'queries/paginated-names.rq'}

    inline_query_pattern = re.compile(
        r"\{\{\s*sparql\(\s*(['\"])(.*?)\1\s*\)(?:\s*\|\s*[\w]+)*\s*\}\}",
        re.DOTALL,
    )
    inline_limit_queries = [
        path.relative_to(DOCS).as_posix()
        for path in DOCS.rglob('*.md')
        if any(
            re.search(r'\bLIMIT\b', match.group(2), re.IGNORECASE)
            for match in inline_query_pattern.finditer(path.read_text())
        )
    ]
    assert not inline_limit_queries
