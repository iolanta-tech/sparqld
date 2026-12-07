"""Register query macros and filters for a MkDocs environment."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mkdocs_macros_sparqld import render
from mkdocs_macros_sparqld.configuration import configure
from mkdocs_macros_sparqld.roadmap.render import render_roadmap
from mkdocs_macros_sparqld.table import SelectBindings

__all__ = [
    'configure',
    'define_env',
]


def resolve_project_file(project_dir: Path, relative: str) -> Path:
    path = (project_dir / relative).resolve()
    if not path.is_relative_to(project_dir):
        raise ValueError(f'Invalid path outside the MkDocs project: {relative}')
    if not path.is_file():
        raise ValueError(f'File does not exist: {relative}')
    return path


class SparqldMacros:
    """Macros and filters bound to one MkDocs environment."""

    def __init__(self, env: Any) -> None:
        self.project_directory = configure(env)
        self.sparqld = env.sparqld

    def sparql(self, query: str) -> render.QueryOutput:
        """Run a verbatim SPARQL query. SELECT returns bindings for sparql_table."""
        return render.query_output(self.sparqld.query(query))

    def stored_sparql(self, path: str) -> render.QueryOutput:
        """Run a `.rq` file relative to the MkDocs project root."""
        query = resolve_project_file(self.project_directory, path).read_text(
            encoding='utf-8'
        )
        return self.sparql(query)

    def roadmap_mermaid(self, path: str, target_iri: str | None = None) -> str:
        """Render a stored roadmap SELECT query as a Mermaid flowchart."""
        bindings = self.stored_sparql(path)
        if not isinstance(bindings, SelectBindings):
            raise TypeError('The roadmap query must return SELECT bindings')
        return render_roadmap(bindings, target_iri)

    def sparql_table(
        self,
        rows: SelectBindings | list[dict[str, str]],
    ) -> str:
        """Render SELECT bindings from sparql() / stored_sparql() as a Markdown table."""
        return render.bindings_table(rows)


def define_env(env: Any) -> None:
    """Register sparqld documentation macros and filters."""
    macros = SparqldMacros(env)
    env.macro(macros.sparql)
    env.macro(macros.stored_sparql)
    env.macro(macros.roadmap_mermaid)
    env.filter(macros.sparql_table)
