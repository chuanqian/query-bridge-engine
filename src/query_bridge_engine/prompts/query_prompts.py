from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from query_bridge_engine.prompts.prompt_base import BasePrompt
from query_bridge_engine.settings import Settings


class QueryAgentSystemPrompt(BasePrompt):
    """Deep Agent system prompt loaded from a Jinja2 template file."""

    template_path = "query_agent_system.tmpl"

    def __init__(self, **kwargs: Any) -> None:
        kwargs["template_path"] = kwargs.get("template_path", self.template_path)
        super().__init__(**kwargs)


def render_query_agent_system_prompt(
    settings: Settings,
    *,
    tool_specs: list[dict[str, str]],
) -> str:
    return QueryAgentSystemPrompt(
        template_path=settings.prompt_template_path,
        current_time=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S"),
        app_name="Query Bridge Engine",
        model_name=settings.deepseek_model,
        database_name=settings.mysql_database,
        mysql_query_limit=settings.mysql_query_limit,
        tool_specs=tool_specs,
    ).to_string()
