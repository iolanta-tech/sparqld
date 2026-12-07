"""MkDocs macros for project documentation."""

from functools import partial
from typing import Any

from docs_macros.adr import adr_metadata, example_code, universe_metadata
from docs_macros.commands import command, http_example
from docs_macros.compatibility import client_compatibility
from docs_macros.decisions import decision_log
from docs_macros.environment import EnvironmentMacros, default_prefix_table
from docs_macros.github import github_latest_release, github_stars
from docs_macros.locations import CLIENT_COMPATIBILITY_PATH

__all__ = ['CLIENT_COMPATIBILITY_PATH']


# @todo(roadmap-extracted-contributions): Include code-owned roadmap outcomes.
# description: >
#   Extend docs/queries/roadmap.rq to include Riddles contributions from the
#   repository root through the native dataset. Preserve
#   native roadmap records, mission contributions, and blocker direction.
#   Adapt Riddles headline and
#   urn:riddle:blockedBy predicates into the roadmap result columns.
# acceptance:
#   - Render native and extracted outcomes together from real endpoint results.
#   - Test cross-file dependencies between code annotations and native records.
# blocked-by:
#   - riddles-integration


def register_source_macros(env: Any, macros: EnvironmentMacros) -> None:
    env.macro(macros.source)
    env.macro(default_prefix_table)
    env.macro(macros.example_data)
    env.macro(example_code)
    env.macro(macros.result_data)
    env.macro(macros.client_data)
    env.macro(github_stars)
    env.macro(github_latest_release)


def register_page_macros(env: Any, macros: EnvironmentMacros) -> None:
    env.macro(adr_metadata)
    env.macro(universe_metadata)
    env.macro(partial(decision_log, env.sparqld), 'decision_log')
    env.macro(http_example)
    env.macro(client_compatibility)
    env.macro(command)
    env.macro(macros.agent_conversation)
    env.macro(macros.directory_tree)


def define_env(env: Any) -> None:
    """Register documentation macros."""
    macros = EnvironmentMacros(env)
    register_source_macros(env, macros)
    register_page_macros(env, macros)
