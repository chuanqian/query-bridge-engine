import json
from datetime import datetime

import pytest

from query_bridge_engine.agent import build_default_system_prompt
from query_bridge_engine.db import ReadOnlyQueryResult
from query_bridge_engine.settings import Settings
from query_bridge_engine.sql.execution import execute_sql, mysql_execute_sql
from query_bridge_engine.tools import MYSQL_TOOLS, mysql_read_query
import query_bridge_engine.sql.execution as sql_execution_module


def make_settings() -> Settings:
    return Settings(
        deepseek_api_key="sk-test",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        deepseek_thinking="disabled",
        deepseek_reasoning_effort="medium",
        prompt_template_path="query_agent_system.tmpl",
        log_file="logs/query-bridge-engine.log",
        log_level="INFO",
        langsmith_tracing=False,
        langsmith_api_key=None,
        langsmith_project="query-bridge-engine-test",
        langsmith_endpoint="https://api.smith.langchain.com",
        langsmith_tags="deepagents,deepseek,mysql",
        langsmith_run_name="query-bridge-agent",
        mysql_host="127.0.0.1",
        mysql_port=3306,
        mysql_user="root",
        mysql_password="secret",
        mysql_database="query_bridge",
        mysql_charset="utf8mb4",
        mysql_echo=False,
        mysql_query_limit=50,
    )


def valid_feedback(sql: str) -> dict[str, object]:
    return {
        "valid": True,
        "sql": sql,
        "errors": [],
        "trial_execution": {"ok": True, "skipped": False},
    }


def test_execute_sql_returns_structured_rows_and_preview(monkeypatch) -> None:
    settings = make_settings()

    def fake_validate(sql, received_settings):
        assert sql == "SELECT id, created_at FROM users"
        assert received_settings is settings
        return valid_feedback(sql)

    def fake_execute(sql, received_settings):
        assert sql == "SELECT id, created_at FROM users"
        assert received_settings is settings
        return ReadOnlyQueryResult(
            columns=["id", "created_at"],
            rows=[{"id": 1, "created_at": datetime(2026, 7, 10, 12, 0)}],
            limit=50,
            truncated=False,
        )

    monkeypatch.setattr(sql_execution_module, "validate_sql", fake_validate)
    monkeypatch.setattr(sql_execution_module, "execute_read_only_query", fake_execute)

    result = execute_sql("select id, created_at from users;", settings=settings)

    assert result["status"] == "success"
    assert result["sql_text"] == "SELECT id, created_at FROM users"
    assert result["columns"] == ["id", "created_at"]
    assert result["row_count"] == 1
    assert result["limit"] == 50
    assert not result["truncated"]
    assert result["preview"] == {
        "headers": result["columns"],
        "rows": result["rows"],
    }


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM users",
        "SELECT id FROM users; DROP TABLE users",
        "SELECT id FROM users FOR UPDATE",
        "SELECT SLEEP(10)",
        "SELECT @current_user := 1",
    ],
)
def test_execute_sql_rejects_unsafe_sql_before_validation(monkeypatch, sql) -> None:
    def fail_validation(*args, **kwargs):
        raise AssertionError("validation should not run")

    monkeypatch.setattr(sql_execution_module, "validate_sql", fail_validation)

    result = execute_sql(sql, settings=make_settings())

    assert result["status"] == "error"
    assert result["phase"] == "safety"


def test_execute_sql_rejects_empty_input_before_validation(monkeypatch) -> None:
    monkeypatch.setattr(
        sql_execution_module,
        "validate_sql",
        lambda *args, **kwargs: pytest.fail("validation should not run"),
    )

    result = execute_sql("  ", settings=make_settings())

    assert result["status"] == "error"
    assert result["phase"] == "input"
    assert result["error"] == "Missing generated_sql"


def test_execute_sql_returns_validation_feedback_without_execution(monkeypatch) -> None:
    feedback = {
        "valid": False,
        "errors": ["Unknown column missing"],
        "trial_execution": {
            "ok": False,
            "skipped": False,
            "error": "Trial execution failed: Unknown column missing",
        },
    }
    monkeypatch.setattr(sql_execution_module, "validate_sql", lambda sql, settings: feedback)
    monkeypatch.setattr(
        sql_execution_module,
        "execute_read_only_query",
        lambda *args, **kwargs: pytest.fail("query should not execute"),
    )

    result = execute_sql("SELECT missing FROM users", settings=make_settings())

    assert result["status"] == "error"
    assert result["phase"] == "validation"
    assert result["validation_result"] == feedback
    assert result["error"] == "Unknown column missing"
    assert result["sql_execute_error"] == "Trial execution failed: Unknown column missing"


def test_execute_sql_returns_database_error_for_repair(monkeypatch) -> None:
    feedback = valid_feedback("SELECT id FROM users")
    monkeypatch.setattr(sql_execution_module, "validate_sql", lambda sql, settings: feedback)

    def fail_execution(sql, settings):
        raise RuntimeError("connection closed")

    monkeypatch.setattr(sql_execution_module, "execute_read_only_query", fail_execution)

    result = execute_sql("SELECT id FROM users", settings=make_settings())

    assert result["status"] == "error"
    assert result["phase"] == "execution"
    assert result["validation_result"] == feedback
    assert result["error"] == "RuntimeError: connection closed"
    assert result["sql_execute_error"] == "RuntimeError: connection closed"


def test_mysql_execute_sql_returns_json_serializable_values(monkeypatch) -> None:
    monkeypatch.setattr(
        sql_execution_module,
        "execute_sql",
        lambda generated_sql: {
            "status": "success",
            "sql_text": generated_sql,
            "rows": [{"created_at": datetime(2026, 7, 10, 12, 0)}],
        },
    )

    payload = json.loads(mysql_execute_sql("SELECT created_at FROM users"))

    assert payload["status"] == "success"
    assert payload["rows"] == [{"created_at": "2026-07-10 12:00:00"}]


def test_execute_sql_tool_replaces_legacy_tool_in_agent_flow() -> None:
    assert mysql_execute_sql in MYSQL_TOOLS
    assert mysql_read_query not in MYSQL_TOOLS

    prompt = build_default_system_prompt(make_settings())

    assert prompt.index("mysql_generate_sql") < prompt.index("mysql_validate_sql")
    assert prompt.index("mysql_validate_sql") < prompt.index("mysql_fix_sql")
    assert prompt.index("mysql_fix_sql") < prompt.index("mysql_execute_sql")
    assert "完整 `validation_result` 和 `sql_execute_error`" in prompt
