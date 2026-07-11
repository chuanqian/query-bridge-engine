from langchain_core.messages import AIMessage, HumanMessage

from query_bridge_engine.agent import build_default_system_prompt, extract_final_text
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


def test_extract_final_text_uses_last_ai_message() -> None:
    result = {
        "messages": [
            HumanMessage(content="question"),
            AIMessage(content="answer"),
        ]
    }

    assert extract_final_text(result) == "answer"


def test_default_system_prompt_is_rendered_from_template() -> None:
    rendered = build_default_system_prompt(make_settings())

    assert "Query Bridge Engine" in rendered
    assert "mysql_execute_sql" in rendered
    assert "默认数据库：query_bridge" in rendered
