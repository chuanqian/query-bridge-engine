from pathlib import Path

import query_bridge_engine.logging_config as logging_config
from query_bridge_engine.logging_config import configure_logging
from query_bridge_engine.settings import Settings


def make_settings(log_file: str) -> Settings:
    return Settings(
        deepseek_api_key="sk-test",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        deepseek_thinking="disabled",
        deepseek_reasoning_effort="medium",
        prompt_template_path="query_agent_system.tmpl",
        log_file=log_file,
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


def test_configure_logging_creates_log_directory(tmp_path: Path) -> None:
    settings = make_settings(str(tmp_path / "logs" / "query-bridge-engine.log"))
    logging_config._LOGGER_ADDED = False

    configure_logging(settings)

    assert Path(settings.log_file).parent.exists()
