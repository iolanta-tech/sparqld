"""Verify documentation macro formatting."""

from docs_macros.sources import code_fence


def test_code_fence_outlasts_nested_fences() -> None:
    source = '# Title\n\n```sh\necho hi\n```\n'
    rendered = code_fence(source, 'markdown')
    assert rendered.startswith('````markdown\n')
    assert rendered.endswith('\n````')
    assert '```sh\necho hi\n```' in rendered


def test_decision_page_keeps_a_directory_index() -> None:
    """Link a nested decision to its directory, and a flat decision to its file."""
    from docs_macros.decisions import decision_page

    nested = (
        'sparqld:project/decisions/'
        + 'implement-yaml-ld-and-markdown-ld-lsp-support-with/index.md'
    )
    flat = 'sparqld:project/decisions/implement-sparqld-in.md'

    assert decision_page(nested) == (
        'implement-yaml-ld-and-markdown-ld-lsp-support-with/index.md'
    )
    assert decision_page(flat) == 'implement-sparqld-in.md'
    assert decision_page('https://example.org/decision') == 'decision'
