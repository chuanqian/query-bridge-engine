from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy.engine import URL


def _bool_from_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    deepseek_api_key: str | None
    deepseek_base_url: str
    deepseek_model: str
    deepseek_thinking: str
    deepseek_reasoning_effort: str
    prompt_template_path: str
    log_file: str
    log_level: str
    langsmith_tracing: bool
    langsmith_api_key: str | None
    langsmith_project: str
    langsmith_endpoint: str
    langsmith_tags: str
    langsmith_run_name: str
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str
    mysql_charset: str
    mysql_echo: bool
    mysql_query_limit: int

    @property
    def mysql_url(self) -> URL:
        return URL.create(
            "mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password,
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
            query={"charset": self.mysql_charset},
        )

    @property
    def langsmith_tag_list(self) -> list[str]:
        return [tag.strip() for tag in self.langsmith_tags.split(",") if tag.strip()]

    def redacted(self) -> dict[str, object]:
        data = asdict(self)
        data["deepseek_api_key"] = "***" if self.deepseek_api_key else None
        data["langsmith_api_key"] = "***" if self.langsmith_api_key else None
        data["mysql_password"] = "***" if self.mysql_password else ""
        return data


@lru_cache
def get_settings() -> Settings:
    load_dotenv()
    return Settings(
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY"),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        deepseek_thinking=os.getenv("DEEPSEEK_THINKING", "disabled"),
        deepseek_reasoning_effort=os.getenv("DEEPSEEK_REASONING_EFFORT", "medium"),
        prompt_template_path=os.getenv("PROMPT_TEMPLATE_PATH", "query_agent_system.tmpl"),
        log_file=os.getenv("LOG_FILE", "logs/query-bridge-engine.log"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        langsmith_tracing=_bool_from_env("LANGSMITH_TRACING"),
        langsmith_api_key=os.getenv("LANGSMITH_API_KEY"),
        langsmith_project=os.getenv("LANGSMITH_PROJECT", "query-bridge-engine-dev"),
        langsmith_endpoint=os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"),
        langsmith_tags=os.getenv("LANGSMITH_TAGS", "deepagents,deepseek,mysql"),
        langsmith_run_name=os.getenv("LANGSMITH_RUN_NAME", "query-bridge-agent"),
        mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        mysql_port=int(os.getenv("MYSQL_PORT", "3306")),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mysql_database=os.getenv("MYSQL_DATABASE", "query_bridge"),
        mysql_charset=os.getenv("MYSQL_CHARSET", "utf8mb4"),
        mysql_echo=_bool_from_env("MYSQL_ECHO"),
        mysql_query_limit=int(os.getenv("MYSQL_QUERY_LIMIT", "50")),
    )
