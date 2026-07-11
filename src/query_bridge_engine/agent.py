from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from deepagents import create_deep_agent
from loguru import logger

from query_bridge_engine.deepseek import create_deepseek_model
from query_bridge_engine.langsmith_config import langsmith_runnable_config, langsmith_trace_context
from query_bridge_engine.prompts.query_prompts import render_query_agent_system_prompt
from query_bridge_engine.settings import Settings, get_settings
from query_bridge_engine.tools import MYSQL_TOOLS

def create_query_agent(
    settings: Settings | None = None,
    *,
    system_prompt: str | None = None,
):
    settings = settings or get_settings()
    logger.info("Creating Deep Agent with {} custom tools", len(MYSQL_TOOLS))
    return create_deep_agent(
        model=create_deepseek_model(settings),
        tools=MYSQL_TOOLS,
        system_prompt=system_prompt or build_default_system_prompt(settings),
    )


def build_default_system_prompt(settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    return render_query_agent_system_prompt(settings, tool_specs=_mysql_tool_specs())


def _mysql_tool_specs() -> list[dict[str, str]]:
    return [
        {
            "name": tool.__name__,
            "description": (tool.__doc__ or "").strip(),
        }
        for tool in MYSQL_TOOLS
    ]


def run_agent(
    prompt: str,
    *,
    system_prompt: str | None = None,
    settings: Settings | None = None,
) -> str:
    settings = settings or get_settings()
    logger.info("Invoking Deep Agent")
    agent = create_query_agent(settings, system_prompt=system_prompt)
    with langsmith_trace_context(settings):
        result = agent.invoke(
            {"messages": [{"role": "user", "content": prompt}]},
            config=langsmith_runnable_config(settings),
        )
    logger.info("Deep Agent invocation completed")
    return extract_final_text(result)


def extract_final_text(result: Mapping[str, Any]) -> str:
    messages = result.get("messages", [])
    if not isinstance(messages, Sequence):
        return str(result)

    for message in reversed(messages):
        content = getattr(message, "content", None)
        if content is None and isinstance(message, Mapping):
            content = message.get("content")
        text = _content_to_text(content)
        if text:
            return text
    return str(result)


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, Sequence) and not isinstance(content, bytes | bytearray):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""
