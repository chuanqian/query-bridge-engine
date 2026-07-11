from dataclasses import replace

from sqlglot import parse_one

from query_bridge_engine import db
from query_bridge_engine.db import (
    execute_read_only_query,
    extract_table_references,
    is_read_only_query,
)
from query_bridge_engine.settings import Settings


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
        langsmith_api_key="lsv2-test",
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


def test_read_only_queries_are_allowed() -> None:
    assert is_read_only_query("SELECT * FROM users")
    assert is_read_only_query("show tables")
    assert is_read_only_query("DESCRIBE users;")


def test_write_and_multi_statement_queries_are_rejected() -> None:
    assert not is_read_only_query("DELETE FROM users")
    assert not is_read_only_query("SELECT * FROM users; DROP TABLE users")
    assert not is_read_only_query("SELECT * FROM users FOR UPDATE")
    assert not is_read_only_query("SELECT SLEEP(10)")
    assert not is_read_only_query("SELECT @current_user := 1")
    assert not is_read_only_query("")


def test_execute_read_only_query_preserves_columns_and_detects_truncation(monkeypatch) -> None:
    settings = replace(make_settings(), mysql_query_limit=2)

    class FakeResult:
        closed = False

        def keys(self):
            return ["id", "name"]

        def mappings(self):
            return self

        def fetchmany(self, size):
            assert size == 3
            return [
                {"id": 1, "name": "A"},
                {"id": 2, "name": "B"},
                {"id": 3, "name": "C"},
            ]

        def close(self):
            self.closed = True

    result = FakeResult()

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def execution_options(self, **options):
            assert options == {"stream_results": True}
            return self

        def execute(self, statement):
            assert str(statement) == "SELECT id, name FROM users"
            return result

    class FakeEngine:
        def connect(self):
            return FakeConnection()

    monkeypatch.setattr(db, "create_mysql_engine", lambda received_settings: FakeEngine())

    query_result = execute_read_only_query("select id, name from users;", settings)

    assert query_result.columns == ["id", "name"]
    assert query_result.rows == [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}]
    assert query_result.limit == 2
    assert query_result.truncated
    assert result.closed


def test_extract_table_references_ignores_cte_aliases() -> None:
    expression = parse_one(
        """
        WITH recent_users AS (
            SELECT id FROM users WHERE status = 1
        )
        SELECT recent_users.id, orders.amount
        FROM recent_users
        JOIN orders ON recent_users.id = orders.user_id
        """,
        read="mysql",
    )

    references = extract_table_references(expression, default_schema="query_bridge")

    assert {reference.identifier for reference in references} == {
        "query_bridge.users",
        "query_bridge.orders",
    }


def test_validate_sql_checks_fields_conditions_and_trial_execution(monkeypatch) -> None:
    settings = make_settings()

    def fake_load_table_schemas(table_refs, _settings):
        assert [table_ref.identifier for table_ref in table_refs] == ["query_bridge.users"]
        return {"query_bridge.users": {"id": "INT", "status": "INT"}}, []

    def fake_trial_execute_sql(sql, _expression, _settings):
        return {"ok": True, "skipped": False, "sql": f"EXPLAIN {sql}", "sample_rows": []}

    monkeypatch.setattr(db, "load_table_schemas", fake_load_table_schemas)
    monkeypatch.setattr(db, "_trial_execute_sql", fake_trial_execute_sql)

    result = db.validate_sql("SELECT id FROM users WHERE status = 1", settings)

    assert result["valid"]
    assert result["table_validation"]["ok"]
    assert result["field_validation"]["ok"]
    assert result["condition_validation"]["ok"]
    assert result["condition_columns"] == [
        {"sql": "status", "name": "status", "table": None, "schema": None, "clause": "WHERE"}
    ]
    assert result["trial_execution"]["sql"] == "EXPLAIN SELECT id FROM users WHERE status = 1"


def test_validate_sql_reports_invalid_condition_field(monkeypatch) -> None:
    settings = make_settings()

    def fake_load_table_schemas(_table_refs, _settings):
        return {"query_bridge.users": {"id": "INT"}}, []

    monkeypatch.setattr(db, "load_table_schemas", fake_load_table_schemas)

    result = db.validate_sql("SELECT id FROM users WHERE missing = 1", settings)

    assert not result["valid"]
    assert result["field_validation"]["ok"]
    assert not result["condition_validation"]["ok"]
    assert "missing" in result["condition_validation"]["errors"][0]
    assert result["trial_execution"]["skipped"]


def test_validate_sql_rejects_write_statement() -> None:
    result = db.validate_sql("DELETE FROM users", make_settings())

    assert not result["valid"]
    assert not result["read_only_validation"]["ok"]
    assert "Only read-only" in result["read_only_validation"]["errors"][0]
