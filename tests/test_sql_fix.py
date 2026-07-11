import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from query_bridge_engine.agent import build_default_system_prompt
from query_bridge_engine.prompts.sql_prompts import render_fix_sql_prompt
from query_bridge_engine.settings import Settings
from query_bridge_engine.sql.context import SQLGenerationContext
from query_bridge_engine.sql.repair import (
    fix_sql,
    mysql_fix_sql,
    normalize_fix_report,
    parse_sql_fix_output,
)
from query_bridge_engine.tools import MYSQL_TOOLS
import query_bridge_engine.sql.repair as sql_fix_module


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


class FakeModel:
    def __init__(self, content: str) -> None:
        self.content = content
        self.messages = []

    def invoke(self, messages):
        self.messages = messages
        return AIMessage(content=self.content)


def test_fix_sql_prompt_renders_diagnostics_and_context() -> None:
    prompt = render_fix_sql_prompt(
        "查询启用用户",
        "SELECT missing FROM users",
        {"valid": False, "field_validation": {"errors": ["Unknown column missing"]}},
        "Unknown column 'missing'",
        SQLGenerationContext(
            tables=["users"],
            columns=["id", "status"],
            table_structures=[{"table_name": "users", "columns": ["id", "status"]}],
        ).to_prompt_context(),
    )

    assert "SELECT missing FROM users" in prompt
    assert "Unknown column 'missing'" in prompt
    assert "Unknown column missing" in prompt
    assert "最小改动" in prompt
    assert "只读 MySQL SQL" in prompt


def test_fix_sql_parses_json_normalizes_report_and_sql() -> None:
    model = FakeModel(
        """```json
        {
          "generate_sql_result": "select id from users where status = 1",
          "fix_report": {
            "resolved_issues": "修复缺失字段",
            "changes": ["missing 改为 id"],
            "risks_or_todos": null
          }
        }
        ```"""
    )
    result = fix_sql(
        "查询启用用户",
        "SELECT missing FROM users WHERE status = 1",
        {"valid": False, "errors": ["Unknown column missing"]},
        context=SQLGenerationContext(tables=["users"], columns=["id", "status"]),
        model=model,
    )

    assert result == {
        "status": "success",
        "dialect": "mysql",
        "sql_fix_text": "SELECT id FROM users WHERE status = 1",
        "fix_report": {
            "resolved_issues": ["修复缺失字段"],
            "changes": ["missing 改为 id"],
            "risks_or_todos": [],
        },
    }
    assert isinstance(model.messages[0], SystemMessage)
    assert isinstance(model.messages[1], HumanMessage)


def test_parse_sql_fix_output_supports_plain_sql_fallback() -> None:
    sql, report = parse_sql_fix_output("```sql\nSELECT id FROM users\n```")

    assert sql == "SELECT id FROM users"
    assert report == normalize_fix_report(None)


@pytest.mark.parametrize(
    ("user_query", "generated_sql", "feedback", "execution_error", "expected_error"),
    [
        ("", "SELECT 1", {"valid": False}, "", "Missing user query"),
        ("查询用户", "", {"valid": False}, "", "Missing generated_sql"),
        (
            "查询用户",
            "SELECT id FROM users",
            None,
            "",
            "Missing feedback_json and sql_execute_error",
        ),
    ],
)
def test_fix_sql_missing_inputs_do_not_call_model(
    user_query,
    generated_sql,
    feedback,
    execution_error,
    expected_error,
) -> None:
    class FailingModel:
        def invoke(self, messages):
            raise AssertionError("model should not be called")

    result = fix_sql(
        user_query,
        generated_sql,
        feedback,
        execution_error,
        model=FailingModel(),
    )

    assert result["status"] == "error"
    assert result["error"] == expected_error


def test_fix_sql_rejects_unsafe_repair_result() -> None:
    model = FakeModel(
        '{"generate_sql_result":"DELETE FROM users","fix_report":{"changes":[]}}'
    )

    result = fix_sql(
        "修复查询",
        "SELECT missing FROM users",
        {"valid": False},
        model=model,
    )

    assert result["status"] == "error"
    assert result["message"] == "修复后的 SQL 未通过只读安全检查"


def test_fix_sql_model_failure_is_structured(monkeypatch) -> None:
    def fail_model(settings=None):
        raise RuntimeError("repair model unavailable")

    monkeypatch.setattr(sql_fix_module, "create_deepseek_model", fail_model)

    result = fix_sql("查询用户", "SELECT missing FROM users", {"valid": False})

    assert result["status"] == "error"
    assert result["message"] == "SQL 修复模型调用失败"
    assert "repair model unavailable" in result["error"]


def test_mysql_fix_sql_uses_context_loader_and_returns_json(monkeypatch) -> None:
    model = FakeModel(
        """{
          "generate_sql_result": "SELECT id FROM users",
          "fix_report": {
            "resolved_issues": ["字段不存在"],
            "changes": ["missing 改为 id"],
            "risks_or_todos": []
          }
        }"""
    )
    context = SQLGenerationContext(tables=["users"], columns=["id"])
    monkeypatch.setattr(
        sql_fix_module,
        "load_sql_generation_context",
        lambda query, generated_sql: context,
    )
    monkeypatch.setattr(sql_fix_module, "create_deepseek_model", lambda settings=None: model)

    payload = json.loads(
        mysql_fix_sql(
            "查询用户",
            "SELECT missing FROM users",
            {"valid": False, "errors": ["Unknown column missing"]},
        )
    )

    assert payload["status"] == "success"
    assert payload["sql_fix_text"] == "SELECT id FROM users"
    assert payload["fix_report"]["resolved_issues"] == ["字段不存在"]


def test_fix_sql_tool_is_registered_in_validation_loop_order() -> None:
    assert mysql_fix_sql in MYSQL_TOOLS

    prompt = build_default_system_prompt(make_settings())

    assert prompt.index("mysql_generate_sql") < prompt.index("mysql_validate_sql")
    assert prompt.index("mysql_validate_sql") < prompt.index("mysql_fix_sql")
    assert prompt.index("mysql_fix_sql") < prompt.index("mysql_execute_sql")
    assert "每次修复后必须再次调用 `mysql_validate_sql`" in prompt
