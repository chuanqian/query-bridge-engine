from __future__ import annotations

import argparse
import json

from loguru import logger

from query_bridge_engine.agent import run_agent
from query_bridge_engine.db import check_mysql_connection, validate_sql
from query_bridge_engine.langsmith_config import configure_langsmith, langsmith_status
from query_bridge_engine.logging_config import configure_logging
from query_bridge_engine.settings import get_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="query-bridge-engine",
        description="Deep Agents scaffold using DeepSeek and MySQL.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ask_parser = subparsers.add_parser("ask", help="Send a prompt to the Deep Agent.")
    ask_parser.add_argument("prompt", help="Prompt text.")
    ask_parser.add_argument(
        "--system",
        default=None,
        help="Override the default Deep Agent system prompt.",
    )

    subparsers.add_parser("db-check", help="Check the MySQL connection with SELECT 1.")
    validate_parser = subparsers.add_parser(
        "sql-validate",
        help="Validate a read-only SQL statement against MySQL schema.",
    )
    validate_parser.add_argument("sql", help="SQL statement to validate.")
    subparsers.add_parser("langsmith-check", help="Print LangSmith tracing configuration.")
    subparsers.add_parser("config", help="Print current configuration without secrets.")

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings)
    configure_langsmith(settings)
    logger.info("Command started: {}", args.command)

    if args.command == "ask":
        logger.info("Running Deep Agent prompt")
        print(run_agent(args.prompt, system_prompt=args.system, settings=settings))
        return

    if args.command == "db-check":
        logger.info("Checking MySQL connection")
        result = check_mysql_connection(settings)
        logger.info("MySQL connection check succeeded")
        print(f"MySQL OK: SELECT 1 -> {result}")
        return

    if args.command == "sql-validate":
        logger.info("Validating SQL")
        result = validate_sql(args.sql, settings)
        print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
        return

    if args.command == "config":
        logger.info("Printing redacted configuration")
        print(json.dumps(settings.redacted(), ensure_ascii=False, indent=2))
        return

    if args.command == "langsmith-check":
        logger.info("Printing LangSmith status")
        print(json.dumps(langsmith_status(settings), ensure_ascii=False, indent=2))
        return

    raise ValueError(f"Unknown command: {args.command}")
