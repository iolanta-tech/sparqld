"""Render SELECT bindings for MkDocs Markdown."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from pyoxigraph import QueryBoolean, RdfFormat, Triple, serialize
from pyoxigraph import QuerySolutions as OxigraphSolutions

from mkdocs_macros_sparqld.table import SelectBindings, render_bindings

JSON_CONFIG = ConfigDict(extra='ignore')


class Term(BaseModel):
    """One RDF term in a SPARQL JSON binding."""

    model_config = JSON_CONFIG

    term_type: Literal['uri', 'literal', 'bnode'] = Field(alias='type')
    lexical_form: str = Field(alias='value')


class AskResult(BaseModel):
    """SPARQL Query Results JSON for an ASK query."""

    model_config = JSON_CONFIG

    boolean: StrictBool


class QueryVariables(BaseModel):
    """Variable names projected by a SELECT query."""

    model_config = JSON_CONFIG

    variables: list[str] = Field(alias='vars')


class QuerySolutions(BaseModel):
    """Solution bindings for a SELECT query."""

    model_config = JSON_CONFIG

    bindings: list[dict[str, Term]]


class SelectResult(BaseModel):
    """SPARQL Query Results JSON for a SELECT query."""

    model_config = JSON_CONFIG

    head: QueryVariables
    solutions: QuerySolutions = Field(alias='results')

    def rows(self) -> list[dict[str, str]]:
        """Return each binding as variable names mapped to term values."""
        table: list[dict[str, str]] = []
        for binding in self.solutions.bindings:
            row: dict[str, str] = {}
            for name in self.head.variables:
                term = binding.get(name)
                if term is None:
                    row[name] = ''
                else:
                    row[name] = term.lexical_form
            table.append(row)
        return table

    def bindings(self) -> SelectBindings:
        """Return projected variables with their binding rows."""
        return SelectBindings(columns=list(self.head.variables), rows=self.rows())


QueryOutput = SelectBindings | bool | str


def query_output(
    output: OxigraphSolutions | QueryBoolean | Iterator[Triple],
) -> QueryOutput:
    """Convert a Python query result to a value for MkDocs templates."""
    if isinstance(output, OxigraphSolutions):
        columns = [projection.value for projection in output.variables]
        rows = [
            {
                column: '' if term is None else term.value
                for column, term in zip(
                    columns,
                    solution,
                    strict=True,
                )
            }
            for solution in output
        ]
        return SelectBindings(columns=columns, rows=rows)
    if isinstance(output, QueryBoolean):
        return bool(output)
    return cast(bytes, serialize(output, format=RdfFormat.TURTLE)).decode().strip()


def bindings_table(rows: SelectBindings | list[dict[str, str]]) -> str:
    """Render SELECT bindings as a Markdown table."""
    if isinstance(rows, SelectBindings):
        return render_bindings(list(rows.columns), rows.rows)
    if not rows:
        return ''
    return render_bindings([], rows)
