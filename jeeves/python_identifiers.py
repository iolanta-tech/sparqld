"""Flake8 check for identifiers declared with a leading underscore."""

import ast
import re
from collections.abc import Iterator
from typing import Protocol, cast

DUNDER_NAME = re.compile(r'__[^_](?:.*[^_])?__')


class LocatedNode(Protocol):
    """Source coordinates on AST nodes that declare names."""

    lineno: int
    col_offset: int


type Finding = tuple[int, int, str, type]


class PythonIdentifiers:
    """Report underscore-prefixed declarations and bindings."""

    def __init__(self, tree: ast.AST) -> None:
        """Store the syntax tree supplied by Flake8."""
        self.tree = tree

    def run(self) -> Iterator[Finding]:
        """Yield Flake8 diagnostics with their source locations."""
        for node in ast.walk(self.tree):
            name = declared_name(node)
            if name is None or not has_leading_underscore(name):
                continue
            location = cast(LocatedNode, node)
            message = f'SPQ001 Use a name without leading underscores: {name}'
            yield location.lineno, location.col_offset, message, type(self)


def has_leading_underscore(name: str) -> bool:
    """Recognize rejected names while allowing dunders and the discard name."""
    return name.startswith('_') and name != '_' and not DUNDER_NAME.fullmatch(name)


def declared_name(node: ast.AST) -> str | None:
    """Return the name introduced or assigned by a syntax node."""
    match node:
        case ast.Attribute(value=owner, attr=name, ctx=ast.Store()) if receiver(owner):
            return name
        case ast.alias(name=imported, asname=str() as alias) if alias != imported:
            return alias
        case (
            ast.ClassDef(name=name)
            | ast.FunctionDef(name=name)
            | ast.AsyncFunctionDef(name=name)
            | ast.arg(arg=name)
            | ast.Name(id=name, ctx=ast.Store())
            | ast.ExceptHandler(name=str() as name)
            | ast.MatchAs(name=str() as name)
            | ast.MatchStar(name=str() as name)
            | ast.MatchMapping(rest=str() as name)
            | ast.TypeVar(name=name)
            | ast.ParamSpec(name=name)
            | ast.TypeVarTuple(name=name)
        ):
            return name
    return None


def receiver(node: ast.expr) -> bool:
    """Identify assignments through conventional method receivers."""
    return isinstance(node, ast.Name) and node.id in {'self', 'cls'}
