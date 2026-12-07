"""Query RDF source files with the embedded sparqld engine."""

from collections.abc import Iterable, Iterator
from os import PathLike

import pyoxigraph

from sparqld.native import NativeSparqld

SourcePath = str | PathLike[str]
BindingTerm = pyoxigraph.NamedNode | pyoxigraph.BlankNode | pyoxigraph.Literal


class Sparqld:
    """A read-only, optionally watched directory of RDF source files."""

    def __init__(
        self,
        directory: SourcePath | None = None,
        *,
        config: SourcePath | None = None,
        patterns: Iterable[str] = (),
        query_timeout: float | None = None,
        watch: bool | None = None,
    ) -> None:
        self.native = NativeSparqld(
            config=config,
            directory=directory,
            patterns=list(patterns),
            query_timeout=query_timeout,
            watch=watch,
        )

    def query(
        self, query: str, /, **bindings: BindingTerm
    ) -> (
        pyoxigraph.QuerySolutions
        | pyoxigraph.QueryBoolean
        | Iterator[pyoxigraph.Triple]
    ):
        """Evaluate SPARQL with optional Oxigraph variable substitutions."""
        output = self.native.query(query, list(bindings.items()))
        if not isinstance(output, bytes):
            return output
        return pyoxigraph.parse_query_results(
            output, pyoxigraph.QueryResultsFormat.JSON
        )
