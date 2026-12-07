from collections.abc import Iterator
from os import PathLike
from typing import TypeAlias

from pyoxigraph import BlankNode, Literal, NamedNode, Triple

SourcePath: TypeAlias = str | PathLike[str]  # noqa: UP040
BindingTerm: TypeAlias = NamedNode | BlankNode | Literal  # noqa: UP040

class NativeSparqld:
    def __init__(
        self,
        config: SourcePath | None,
        directory: SourcePath | None,
        patterns: list[str],
        query_timeout: float | None,
        watch: bool | None,
    ) -> None: ...
    def query(
        self, query: str, bindings: list[tuple[str, BindingTerm]]
    ) -> bytes | Iterator[Triple]: ...
