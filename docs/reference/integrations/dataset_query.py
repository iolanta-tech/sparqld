from typing import Any


def define_env(env: Any) -> None:
    @env.macro
    def has_data() -> bool:  # noqa: WPS430
        return bool(env.sparqld.query('ASK { ?s ?p ?o }'))
