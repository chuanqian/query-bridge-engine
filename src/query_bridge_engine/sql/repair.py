from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from loguru import logger

from query_bridge_engine.deepseek import create_deepseek_model
from query_bridge_engine.prompts.sql_prompts import render_fix_sql_prompt
from query_bridge_engine.settings import Settings
from query_bridge_engine.sql.context import SQLGenerationContext, load_sql_generation_context
from query_bridge_engine.sql.response import (
    load_json_object,
    message_text,
    normalize_text_list,
    sql_error_result,
    strip_code_fence,
)
from query_bridge_engine.sql.safety import normalize_read_only_sql


def fix_sql(
    user_query: str,
    generated_sql: str,
    feedback_json: Mapping[str, Any] | None = None,
    sql_execute_error: str = "",
    context: SQLGenerationContext | Mapping[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
) -> dict[str, Any]:
    """Repair one MySQL statement using validation or execution diagnostics."""

    query = user_query.strip()
    if not query:
        return sql_error_result("用户查询为空", error="Missing user query")

    original_sql = generated_sql.strip()
    if not original_sql:
        return sql_error_result("没有可修复的 SQL", error="Missing generated_sql")

    feedback = dict(feedback_json or {})
    execution_error = sql_execute_error.strip()
    if not feedback and not execution_error:
        return sql_error_result(
            "没有可用于修复的校验反馈或执行错误",
            error="Missing feedback_json and sql_execute_error",
        )

    try:
        sql_context = (
            context
            if isinstance(context, SQLGenerationContext)
            else SQLGenerationContext.from_mapping(context)
        )
        system_prompt = render_fix_sql_prompt(
            query,
            original_sql,
            feedback,
            execution_error,
            sql_context.to_prompt_context(),
        )
        repair_model = model or create_deepseek_model(settings)
        response = repair_model.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=f"请根据诊断信息修复以下 MySQL SQL：{original_sql}"),
            ]
        )
    except Exception as exc:
        logger.exception("SQL repair model call failed")
        return sql_error_result("SQL 修复模型调用失败", error=f"{type(exc).__name__}: {exc}")

    sql_fix_text, fix_report = parse_sql_fix_output(message_text(response))
    if not sql_fix_text:
        return sql_error_result(
            "SQL 修复结果为空",
            error="generate_sql_result missing",
            risks_or_todos=fix_report["risks_or_todos"],
        )

    try:
        normalized_sql = normalize_read_only_sql(sql_fix_text)
    except ValueError as exc:
        return sql_error_result(
            "修复后的 SQL 未通过只读安全检查",
            error=str(exc),
            risks_or_todos=fix_report["risks_or_todos"],
        )

    logger.info("Repaired one read-only MySQL statement")
    return {
        "status": "success",
        "dialect": "mysql",
        "sql_fix_text": normalized_sql,
        "fix_report": fix_report,
    }


def mysql_fix_sql(
    user_query: str,
    generated_sql: str,
    feedback_json: dict[str, Any] | None = None,
    sql_execute_error: str = "",
) -> str:
    """Repair MySQL SQL using validation feedback or a database execution error."""

    logger.info("Deep Agent tool called: mysql_fix_sql")
    try:
        context = load_sql_generation_context(user_query, generated_sql)
        result = fix_sql(
            user_query,
            generated_sql,
            feedback_json,
            sql_execute_error,
            context,
        )
    except Exception as exc:
        logger.exception("SQL repair tool failed")
        result = sql_error_result("SQL 修复工具执行异常", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


def parse_sql_fix_output(content: str) -> tuple[str, dict[str, list[str]]]:
    """Parse the expected JSON response, with a fenced SQL fallback."""

    parsed = load_json_object(content)
    if isinstance(parsed, Mapping):
        sql_text = str(
            parsed.get("generate_sql_result")
            or parsed.get("sql_fix_text")
            or parsed.get("fixed_sql")
            or ""
        ).strip()
        return sql_text, normalize_fix_report(parsed.get("fix_report"))
    return strip_code_fence(content), normalize_fix_report(None)


def normalize_fix_report(value: object) -> dict[str, list[str]]:
    report = value if isinstance(value, Mapping) else {}
    return {
        "resolved_issues": normalize_text_list(report.get("resolved_issues")),
        "changes": normalize_text_list(report.get("changes")),
        "risks_or_todos": normalize_text_list(report.get("risks_or_todos")),
    }
