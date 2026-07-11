from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from loguru import logger

from query_bridge_engine.deepseek import create_deepseek_model
from query_bridge_engine.prompts.sql_prompts import render_generate_sql_prompt
from query_bridge_engine.settings import Settings
from query_bridge_engine.sql.context import SQLGenerationContext, load_sql_generation_context
from query_bridge_engine.sql.response import (
    load_json_object,
    message_text,
    normalize_text_list,
    sql_error_result,
    strip_code_fence,
)
from query_bridge_engine.sql.safety import SQL_DIALECT, normalize_read_only_sql


def generate_sql(
    user_query: str,
    context: SQLGenerationContext | Mapping[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
) -> dict[str, Any]:
    """Generate and parse one safe, read-only MySQL statement."""

    query = user_query.strip()
    if not query:
        return sql_error_result("用户查询为空", error="Missing user query")

    try:
        sql_context = (
            context
            if isinstance(context, SQLGenerationContext)
            else SQLGenerationContext.from_mapping(context)
        )
        system_prompt = render_generate_sql_prompt(query, sql_context.to_prompt_context())
        generation_model = model or create_deepseek_model(settings)
        response = generation_model.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=f"请为以下查询生成只读 MySQL SQL：{query}"),
            ]
        )
    except Exception as exc:
        logger.exception("SQL generation model call failed")
        return sql_error_result("SQL 生成模型调用失败", error=f"{type(exc).__name__}: {exc}")

    content = message_text(response)
    sql_text, risks_or_todos = parse_sql_generation_output(content)
    if not sql_text:
        return sql_error_result(
            "SQL 生成结果为空",
            error="generate_sql_result missing",
            risks_or_todos=risks_or_todos,
        )

    try:
        normalized_sql = normalize_generated_sql(sql_text)
    except ValueError as exc:
        return sql_error_result(
            "生成的 SQL 未通过只读安全检查",
            error=str(exc),
            risks_or_todos=risks_or_todos,
        )

    logger.info("Generated one read-only MySQL statement")
    return {
        "status": "success",
        "dialect": SQL_DIALECT,
        "sql_text": normalized_sql,
        "risks_or_todos": risks_or_todos,
    }


def mysql_generate_sql(user_query: str) -> str:
    """Generate one read-only MySQL SQL statement from a natural-language query."""

    logger.info("Deep Agent tool called: mysql_generate_sql")
    context = load_sql_generation_context(user_query)
    result = generate_sql(user_query, context)
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


def parse_sql_generation_output(content: str) -> tuple[str, list[str]]:
    """Parse the expected JSON response, with a fenced SQL fallback."""

    parsed = load_json_object(content)
    if isinstance(parsed, Mapping):
        sql_text = str(parsed.get("generate_sql_result") or "").strip()
        return sql_text, normalize_text_list(parsed.get("risks_or_todos"))
    return strip_code_fence(content), []


def normalize_generated_sql(sql: str) -> str:
    """Require exactly one read-only statement and normalize it to MySQL."""

    return normalize_read_only_sql(sql)
