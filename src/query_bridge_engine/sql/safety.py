"""Shared read-only MySQL safety checks."""

from __future__ import annotations

from sqlglot import exp, parse
from sqlglot.errors import ParseError

SQL_DIALECT = "mysql"
FORBIDDEN_MYSQL_FUNCTIONS = frozenset(
    {"BENCHMARK", "GET_LOCK", "LOAD_FILE", "RELEASE_LOCK", "SLEEP"}
)


def normalize_read_only_sql(sql: str) -> str:
    """Require exactly one side-effect-free, read-only MySQL statement."""

    if not sql.strip():
        raise ValueError("SQL is empty")

    try:
        expressions = [expression for expression in parse(sql, read=SQL_DIALECT) if expression]
    except ParseError as exc:
        raise ValueError(f"SQL syntax error: {exc}") from exc

    if len(expressions) != 1:
        raise ValueError("SQL must contain exactly one statement")

    expression = expressions[0]
    if not isinstance(expression, exp.Query | exp.Show | exp.Describe):
        raise ValueError("Only SELECT, SHOW, DESCRIBE, DESC, and EXPLAIN are allowed")
    if expression.find(exp.Lock) is not None:
        raise ValueError("Locking reads are not allowed")
    if expression.find(exp.Into) is not None or expression.find(exp.PropertyEQ) is not None:
        raise ValueError("SELECT statements with side effects are not allowed")

    forbidden_functions = {
        function.name.upper()
        for function in expression.find_all(exp.Anonymous)
        if function.name.upper() in FORBIDDEN_MYSQL_FUNCTIONS
    }
    if forbidden_functions:
        names = ", ".join(sorted(forbidden_functions))
        raise ValueError(f"Forbidden MySQL function(s): {names}")

    return expression.sql(dialect=SQL_DIALECT, comments=False).strip()


def is_safe_read_only_sql(sql: str) -> bool:
    try:
        normalize_read_only_sql(sql)
    except ValueError:
        return False
    return True
