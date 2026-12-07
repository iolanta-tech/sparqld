"""Decision-log macro."""

from pyoxigraph import QuerySolution, QuerySolutions
from sparqld import Sparqld

from docs_macros.adr import ADR_STATUS, human_date
from docs_macros.locations import QUERIES_DIR

DECISIONS_PREFIX = 'sparqld:project/decisions/'


def decision_page(graph: str) -> str:
    """Return the link from the decisions index to one decision graph."""
    if graph.startswith(DECISIONS_PREFIX):
        return graph.removeprefix(DECISIONS_PREFIX)
    return graph.rsplit('/', 1)[-1]


def decision_heading(decision: QuerySolution) -> str:
    title = decision['title'].value
    page = decision_page(decision['graph'].value)
    return f'-   __[{title}]({page})__'


def decision_card(decision: QuerySolution) -> list[str]:
    status_key = decision['status'].value.lower()
    status = ADR_STATUS.get(
        status_key,
        status_key.replace('_', ' ').title(),
    )
    created = human_date(decision['date'].value)
    return [
        decision_heading(decision),
        '',
        '    ---',
        '',
        f'    <span class="adr-status adr-status--{status_key}">{status}</span>',
        '',
        f'    :material-calendar-outline: <span class="adr-date">{created}</span>',
        '',
    ]


def decision_log(sparqld: Sparqld) -> str:
    query = (QUERIES_DIR / 'decisions.rq').read_text()
    decisions = sparqld.query(query)
    if not isinstance(decisions, QuerySolutions):
        raise TypeError('The decision log requires a SELECT query.')
    cards = ['<div class="grid cards adr-cards" markdown>', '']
    for decision in decisions:
        cards.extend(decision_card(decision))
    cards.append('</div>')
    return '\n'.join(cards)
