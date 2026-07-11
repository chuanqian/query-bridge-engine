"""Public package API with lazy imports for lightweight initialization."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "SSE_MEDIA_TYPE": ("query_bridge_engine.sse", "SSE_MEDIA_TYPE"),
    "SSEMessageEvent": ("query_bridge_engine.sse", "SSEMessageEvent"),
    "SQLGenerationContext": ("query_bridge_engine.sql.context", "SQLGenerationContext"),
    "astream_agent_sse": ("query_bridge_engine.sse", "astream_agent_sse"),
    "execute_sql": ("query_bridge_engine.sql.execution", "execute_sql"),
    "format_sse_event": ("query_bridge_engine.sse", "format_sse_event"),
    "fix_sql": ("query_bridge_engine.sql.repair", "fix_sql"),
    "generate_sql": ("query_bridge_engine.sql.generation", "generate_sql"),
    "load_sql_generation_context": (
        "query_bridge_engine.sql.context",
        "load_sql_generation_context",
    ),
    "main": ("query_bridge_engine.cli", "main"),
    "mysql_execute_sql": ("query_bridge_engine.sql.execution", "mysql_execute_sql"),
    "mysql_fix_sql": ("query_bridge_engine.sql.repair", "mysql_fix_sql"),
    "mysql_generate_sql": ("query_bridge_engine.sql.generation", "mysql_generate_sql"),
    "run_agent": ("query_bridge_engine.agent", "run_agent"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attribute_name = target
    value = getattr(import_module(module_name), attribute_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
