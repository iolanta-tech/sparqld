"""Command and recorded HTTP response admonitions."""

import json
from pathlib import Path
from types import MappingProxyType

from docs_macros.locations import CLIENTS_DIR, ROOT_DIR, indent_block
from mkdocs_macros_sparqld.render import SelectResult

HTTP_EXAMPLES = MappingProxyType(
    {
        'curl-get': (CLIENTS_DIR / 'curl-get.sh', 'ask'),
        'curl-post-body': (CLIENTS_DIR / 'curl-post-body.sh', 'ask'),
        'curl-post-form': (CLIENTS_DIR / 'curl-post-form.sh', 'ask'),
        'sparqlwrapper': (
            'python sparqlwrapper.py',
            'select',
        ),
        'comunica': (
            'node comunica.mjs',
            'select',
        ),
    }
)


def http_example_response(name: str) -> dict | list[dict[str, str]]:
    """Return the recorded SPARQL result in the client's output format."""
    _, query_name = HTTP_EXAMPLES[name]
    captures = ROOT_DIR / 'tests/examples/http-clients/results'
    captured = (captures / query_name / 'results.json').read_text(encoding='utf-8')
    if name == 'comunica':
        return SelectResult.model_validate_json(captured).rows()
    return json.loads(captured)


def http_example(name: str, indent: int = 0) -> str:
    """Show a command beside its recorded HTTP result."""
    example_command, _ = HTTP_EXAMPLES[name]
    if isinstance(example_command, Path):
        example_command = example_command.read_text(encoding='utf-8').rstrip()
    response = http_example_response(name)
    result_lines = [
        f'```console\n{example_command}\n```',
        f'```json title="Response"\n{json.dumps(response, indent=2)}\n```',
    ]
    return indent_block('\n\n'.join(result_lines), indent)


def command(command_text: str, indent: int = 0) -> str:
    body = f'```console\n{command_text}\n```'
    return f'!!! command "Command"\n\n{indent_block(body, indent + 4)}\n'
