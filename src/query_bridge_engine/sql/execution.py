from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from loguru import logger

from query_bridge_engine.db import execute_read_only_query, validate_sql
from query_bridge_engine.settings import Settings, get_settings
from query_bridge_engine.sql.safety import normalize_read_only_sql


def execute_sql(
    generated_sql: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Validate and execute one safe, read-only MySQL statement."""

    sql_text = generated_sql.strip()
    if not sql_text:
        return _execution_error_result(
            "没有可执行的 SQL",
            error="Missing generated_sql",
            phase="input",
        )

    try:
        normalized_sql = normalize_read_only_sql(sql_text)
    except ValueError as exc:
        return _execution_error_result(
            "SQL 未通过只读安全检查",
            error=str(exc),
            phase="safety",
            sql_text=sql_text,
        )

    resolved_settings = settings or get_settings()
    try:
        validation_result = validate_sql(normalized_sql, resolved_settings)
    except Exception as exc:
        logger.exception("SQL pre-execution validation failed")
        error = f"{type(exc).__name__}: {exc}"
        return _execution_error_result(
            "SQL 执行前校验异常",
            error=error,
            phase="validation",
            sql_text=normalized_sql,
            sql_execute_error=error,
        )

    if not validation_result.get("valid"):
        return _execution_error_result(
            "SQL 未通过执行前校验",
            error=_validation_error_text(validation_result),
            phase="validation",
            sql_text=normalized_sql,
            sql_execute_error=_trial_execution_error(validation_result),
            validation_result=validation_result,
        )

    try:
        query_result = execute_read_only_query(normalized_sql, resolved_settings)
    except Exception as exc:
        logger.exception("Read-only SQL execution failed")
        error = f"{type(exc).__name__}: {exc}"
        return _execution_error_result(
            "SQL 执行失败",
            error=error,
            phase="execution",
            sql_text=normalized_sql,
            sql_execute_error=error,
            validation_result=validation_result,
        )

    logger.info("Executed one validated read-only MySQL statement")
    return {
        "status": "success",
        "dialect": "mysql",
        "sql_text": normalized_sql,
        "columns": query_result.columns,
        "rows": query_result.rows,
        "row_count": len(query_result.rows),
        "limit": query_result.limit,
        "truncated": query_result.truncated,
        "preview": {
            "headers": query_result.columns,
            "rows": query_result.rows,
        },
    }


def mysql_execute_sql(generated_sql: str) -> str:
    """Validate and execute generated read-only MySQL SQL, returning structured JSON."""

    logger.info("Deep Agent tool called: mysql_execute_sql")
    try:
        result = execute_sql(generated_sql)
    except Exception as exc:
        logger.exception("SQL execution tool failed")
        error = f"{type(exc).__name__}: {exc}"
        result = _execution_error_result(
            "SQL 执行工具异常",
            error=error,
            phase="execution",
            sql_text=generated_sql.strip(),
            sql_execute_error=error,
        )
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


def _execution_error_result(
    message: str,
    *,
    error: str,
    phase: str,
    sql_text: str = "",
    sql_execute_error: str = "",
    validation_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "error",
        "dialect": "mysql",
        "message": message,
        "error": error,
        "phase": phase,
        "sql_text": sql_text,
        "sql_execute_error": sql_execute_error,
    }
    if validation_result is not None:
        result["validation_result"] = dict(validation_result)
    return result


def _validation_error_text(validation_result: Mapping[str, Any]) -> str:
    errors = validation_result.get("errors")
    if isinstance(errors, list):
        messages = [str(error) for error in errors if str(error).strip()]
        if messages:
            return "; ".join(messages)
    return "SQL validation failed"


def _trial_execution_error(validation_result: Mapping[str, Any]) -> str:
    trial_execution = validation_result.get("trial_execution")
    if isinstance(trial_execution, Mapping):
        return str(trial_execution.get("error") or "")
    return ""
