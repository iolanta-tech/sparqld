"""Markdown rendering for SELECT bindings."""

from pyoxigraph import Store

from mkdocs_macros_sparqld.render import bindings_table, query_output
from mkdocs_macros_sparqld.table import SelectBindings


def test_bindings_table_renders_rows() -> None:
    table = bindings_table(
        SelectBindings(
            columns=['name'],
            rows=[{'name': 'Alpha Centauri'}],
        )
    )
    assert table == ('| name |\n| --- |\n| Alpha Centauri |')


def test_bindings_table_keeps_headers_when_empty() -> None:
    table = bindings_table(SelectBindings(columns=['file'], rows=[]))
    assert table == '| file |\n| --- |'


def test_bindings_table_accepts_plain_rows() -> None:
    table = bindings_table([{'subject': 'a', 'predicate': 'b'}])
    assert '| subject | predicate |' in table
    assert '| a | b |' in table


def test_query_output_keeps_empty_select_vars() -> None:
    parsed = query_output(Store().query('SELECT ?file WHERE { ?file ?p ?o }'))
    assert isinstance(parsed, SelectBindings)
    assert parsed.columns == ['file']
    assert parsed.rows == []
    assert bindings_table(parsed) == '| file |\n| --- |'


def test_query_output_keeps_term_values() -> None:
    query = (
        'SELECT ?missing ?iri ?name WHERE { VALUES (?iri ?name) { (<urn:a> "A"@en) } }'
    )
    parsed = query_output(Store().query(query))
    assert isinstance(parsed, SelectBindings)
    assert parsed.rows == [{'missing': '', 'iri': 'urn:a', 'name': 'A'}]


def test_query_output_ask_boolean() -> None:
    assert query_output(Store().query('ASK { ?s ?p ?o }')) is False
