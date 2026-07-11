from __future__ import annotations

import json

from loguru import logger

from query_bridge_engine.db import check_mysql_connection, run_read_only_query, validate_sql
from query_bridge_engine.sql.execution import mysql_execute_sql
from query_bridge_engine.sql.generation import mysql_generate_sql
from query_bridge_engine.sql.repair import mysql_fix_sql


def mysql_ping() -> str:
    """Check whether MySQL is reachable by running SELECT 1."""
    logger.info("Deep Agent tool called: mysql_ping")
    return f"SELECT 1 -> {check_mysql_connection()}"


def mysql_read_query(sql: str) -> str:
    """Compatibility API that runs a read-only MySQL query and returns row JSON."""
    logger.info("Deep Agent tool called: mysql_read_query")
    rows = run_read_only_query(sql)
    return json.dumps(rows, ensure_ascii=False, default=str, indent=2)


def mysql_validate_sql(sql: str) -> str:
    """Validate read-only MySQL SQL syntax, tables, fields, conditions, and trial execution."""
    logger.info("Deep Agent tool called: mysql_validate_sql")
    result = validate_sql(sql)
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


MYSQL_TOOLS = [
    mysql_ping,
    mysql_generate_sql,
    mysql_validate_sql,
    mysql_fix_sql,
    mysql_execute_sql,
]
