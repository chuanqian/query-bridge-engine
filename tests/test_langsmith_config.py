import os

from query_bridge_engine.langsmith_config import (
    configure_langsmith,
    langsmith_runnable_config,
    langsmith_status,
)
from query_bridge_engine.settings import Settings


def make_settings(
    *,
    langsmith_tracing: bool = False,
    langsmith_api_key: str | None = "lsv2-test",
) -> Settings:
    return Settings(
        deepseek_api_key="sk-test",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        deepseek_thinking="disabled",
        deepseek_reasoning_effort="medium",
        prompt_template_path="query_agent_system.tmpl",
        log_file="logs/query-bridge-engine.log",
        log_level="INFO",
        langsmith_tracing=langsmith_tracing,
        langsmith_api_key=langsmith_api_key,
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


def test_configure_langsmith_sets_environment() -> None:
    settings = make_settings()

    configure_langsmith(settings)

    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGSMITH_TRACING_V2"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
    assert os.environ["LANGSMITH_PROJECT"] == "query-bridge-engine-test"
    assert os.environ["LANGSMITH_API_KEY"] == "lsv2-test"


def test_langsmith_status_redacts_api_key() -> None:
    status = langsmith_status(make_settings())

    assert status["api_key_configured"] is True
    assert "api_key" not in status


def test_langsmith_status_requires_key_to_enable() -> None:
    status = langsmith_status(make_settings(langsmith_tracing=True, langsmith_api_key=None))

    assert status["requested"] is True
    assert status["enabled"] is False
    assert status["api_key_configured"] is False


def test_langsmith_runnable_config_contains_tags_and_metadata() -> None:
    config = langsmith_runnable_config(make_settings())

    assert config["run_name"] == "query-bridge-agent"
    assert config["tags"] == ["deepagents", "deepseek", "mysql"]
    assert config["metadata"]["model_provider"] == "deepseek"
