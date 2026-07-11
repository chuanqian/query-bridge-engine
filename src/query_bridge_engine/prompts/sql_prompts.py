from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from query_bridge_engine.prompts.prompt_base import BasePrompt


class GenerateSQLPrompt(BasePrompt):
    """MySQL generation prompt loaded from the packaged Jinja2 template."""

    template_path = "generate_sql.tmpl"

    def __init__(self, **kwargs: Any) -> None:
        kwargs["template_path"] = kwargs.get("template_path", self.template_path)
        super().__init__(**kwargs)


class FixSQLPrompt(BasePrompt):
    """MySQL repair prompt loaded from the packaged Jinja2 template."""

    template_path = "fix_sql.tmpl"

    def __init__(self, **kwargs: Any) -> None:
        kwargs["template_path"] = kwargs.get("template_path", self.template_path)
        super().__init__(**kwargs)


def render_generate_sql_prompt(
    user_query: str,
    context: Mapping[str, Any],
) -> str:
    return GenerateSQLPrompt(
        question=user_query,
        current_time=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S"),
        **context,
    ).to_string()


def render_fix_sql_prompt(
    user_query: str,
    generated_sql: str,
    feedback_json: Mapping[str, Any],
    sql_execute_error: str,
    context: Mapping[str, Any],
) -> str:
    return FixSQLPrompt(
        question=user_query,
        generated_sql=generated_sql,
        feedback_json=feedback_json,
        sql_execute_error=sql_execute_error,
        current_time=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S"),
        **context,
    ).to_string()
