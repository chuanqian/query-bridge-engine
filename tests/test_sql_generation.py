import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from query_bridge_engine.agent import build_default_system_prompt
from query_bridge_engine.prompts.sql_prompts import render_generate_sql_prompt
from query_bridge_engine.settings import Settings
from query_bridge_engine.sql.context import SQLGenerationContext
from query_bridge_engine.sql.generation import (
    generate_sql,
    mysql_generate_sql,
    normalize_generated_sql,
    parse_sql_generation_output,
)
from query_bridge_engine.tools import MYSQL_TOOLS
import query_bridge_engine.sql.generation as sql_generation_module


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


def test_generate_sql_prompt_renders_mysql_context() -> None:
    prompt = render_generate_sql_prompt(
        "查询启用用户",
        SQLGenerationContext(
            tables=["users"],
            columns=["id", "status"],
            conditions=[{"status": 1}],
            table_structures=[{"table_name": "users", "columns": ["id", "status"]}],
        ).to_prompt_context(),
    )

    assert "查询启用用户" in prompt
    assert '"users"' in prompt
    assert "只读 MySQL SQL" in prompt
    assert "TO_DATE" in prompt
    assert "不要使用 Oracle" in prompt


def test_generate_sql_parses_json_and_normalizes_mysql() -> None:
    model = FakeModel(
        """```json
        {"generate_sql_result": "select id from users where status = 1", "risks_or_todos": []}
        ```"""
    )
    result = generate_sql(
        "查询启用用户",
        SQLGenerationContext(tables=["users"], columns=["id", "status"]),
        model=model,
    )

    assert result == {
        "status": "success",
        "dialect": "mysql",
        "sql_text": "SELECT id FROM users WHERE status = 1",
        "risks_or_todos": [],
    }
    assert isinstance(model.messages[0], SystemMessage)
    assert isinstance(model.messages[1], HumanMessage)


def test_parse_sql_generation_output_supports_plain_sql_fallback() -> None:
    sql, risks = parse_sql_generation_output("```sql\nSELECT id FROM users\n```")

    assert sql == "SELECT id FROM users"
    assert risks == []


def test_normalize_generated_sql_rejects_writes_and_multiple_statements() -> None:
    for sql in (
        "DELETE FROM users",
        "SELECT 1; SELECT 2",
        "SELECT * FROM users FOR UPDATE",
        "SELECT LOAD_FILE('/etc/passwd')",
    ):
        try:
            normalize_generated_sql(sql)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected unsafe SQL to be rejected: {sql}")


def test_normalize_generated_sql_removes_comments() -> None:
    sql = normalize_generated_sql("SELECT /* internal */ id FROM users -- trailing")

    assert sql == "SELECT id FROM users"


def test_generate_sql_empty_query_does_not_call_model() -> None:
    class FailingModel:
        def invoke(self, messages):
            raise AssertionError("model should not be called")

    result = generate_sql("  ", model=FailingModel())

    assert result["status"] == "error"
    assert result["error"] == "Missing user query"


def test_generate_sql_model_initialization_failure_is_structured(monkeypatch) -> None:
    def fail_model(settings=None):
        raise RuntimeError("missing model configuration")

    monkeypatch.setattr(sql_generation_module, "create_deepseek_model", fail_model)

    result = generate_sql("查询用户")

    assert result["status"] == "error"
    assert result["message"] == "SQL 生成模型调用失败"
    assert "missing model configuration" in result["error"]


def test_mysql_generate_sql_uses_context_loader_and_returns_json(monkeypatch) -> None:
    model = FakeModel(
        '{"generate_sql_result":"SELECT id FROM users","risks_or_todos":["确认状态口径"]}'
    )
    context = SQLGenerationContext(tables=["users"], columns=["id"])
    monkeypatch.setattr(
        sql_generation_module,
        "load_sql_generation_context",
        lambda user_query: context,
    )
    monkeypatch.setattr(
        sql_generation_module,
        "create_deepseek_model",
        lambda settings=None: model,
    )

    payload = json.loads(mysql_generate_sql("查询用户"))

    assert payload["status"] == "success"
    assert payload["sql_text"] == "SELECT id FROM users"
    assert payload["risks_or_todos"] == ["确认状态口径"]


def test_generate_sql_tool_is_registered_and_ordered_before_validation() -> None:
    assert mysql_generate_sql in MYSQL_TOOLS

    prompt = build_default_system_prompt(make_settings())

    assert "mysql_generate_sql" in prompt
    assert prompt.index("mysql_generate_sql") < prompt.index("mysql_validate_sql")
    assert prompt.index("mysql_validate_sql") < prompt.index("mysql_execute_sql")
