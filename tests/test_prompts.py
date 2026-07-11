from pathlib import Path

from query_bridge_engine.prompts import BasePrompt, QueryAgentSystemPrompt


def test_query_agent_prompt_renders_package_template() -> None:
    rendered = QueryAgentSystemPrompt(
        current_time="2026-07-10 16:00:00",
        app_name="Query Bridge Engine",
        model_name="deepseek-v4-flash",
        database_name="query_bridge",
        mysql_query_limit=50,
        tool_specs=[{"name": "mysql_ping", "description": "Check MySQL."}],
    ).to_string()

    assert "Query Bridge Engine" in rendered
    assert "mysql_ping" in rendered
    assert "2026-07-10 16:00:00" in rendered


def test_base_prompt_supports_external_template_path(tmp_path: Path) -> None:
    template = tmp_path / "custom.tmpl"
    template.write_text("hello {{ name }}", encoding="utf-8")

    rendered = BasePrompt(template_path=str(template), name="backend").to_string()

    assert rendered == "hello backend"
