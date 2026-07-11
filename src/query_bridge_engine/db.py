from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import create_engine, inspect as sqlalchemy_inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlglot import exp, parse
from sqlglot.errors import OptimizeError, ParseError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope
from sqlglot.schema import MappingSchema
from loguru import logger

from query_bridge_engine.settings import Settings, get_settings
from query_bridge_engine.sql.safety import is_safe_read_only_sql, normalize_read_only_sql

READ_ONLY_QUERY_PREFIXES = ("select", "show", "describe", "desc", "explain")
SQL_DIALECT = "mysql"
TRIAL_SAMPLE_ROWS = 3


@dataclass(frozen=True)
class TableReference:
    name: str
    schema: str | None
    aliases: tuple[str, ...] = ()

    @property
    def identifier(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "schema": self.schema,
            "identifier": self.identifier,
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True)
class ReadOnlyQueryResult:
    columns: list[str]
    rows: list[dict[str, object]]
    limit: int
    truncated: bool


def create_mysql_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    logger.debug(
        "Creating MySQL engine for {}:{} / {}",
        settings.mysql_host,
        settings.mysql_port,
        settings.mysql_database,
    )
    return create_engine(
        settings.mysql_url,
        echo=settings.mysql_echo,
        pool_pre_ping=True,
        future=True,
    )


def check_mysql_connection(settings: Settings | None = None) -> int:
    logger.info("Running MySQL SELECT 1 connection check")
    engine = create_mysql_engine(settings)
    with engine.connect() as connection:
        return int(connection.execute(text("SELECT 1")).scalar_one())


def is_read_only_query(sql: str) -> bool:
    return is_safe_read_only_sql(sql)


def run_read_only_query(sql: str, settings: Settings | None = None) -> list[dict[str, object]]:
    """Compatibility API returning only rows from a read-only query."""

    return execute_read_only_query(sql, settings).rows


def execute_read_only_query(
    sql: str,
    settings: Settings | None = None,
) -> ReadOnlyQueryResult:
    """Execute one safe query and retain columns and truncation metadata."""

    settings = settings or get_settings()
    try:
        normalized_sql = normalize_read_only_sql(sql)
    except ValueError as exc:
        allowed = ", ".join(prefix.upper() for prefix in READ_ONLY_QUERY_PREFIXES)
        logger.warning("Rejected non read-only MySQL query: {}", sql)
        raise ValueError(f"Only read-only MySQL queries are allowed: {allowed}. {exc}") from exc

    logger.info("Running read-only MySQL query")
    logger.debug("Read-only MySQL query text: {}", normalized_sql)
    engine = create_mysql_engine(settings)
    with engine.connect() as connection:
        result = connection.execution_options(stream_results=True).execute(text(normalized_sql))
        try:
            columns = [str(column) for column in result.keys()]
            limit = max(1, settings.mysql_query_limit)
            fetched_rows = list(result.mappings().fetchmany(limit + 1))
        finally:
            result.close()

    truncated = len(fetched_rows) > limit
    rows = [dict(row) for row in fetched_rows[:limit]]
    logger.info("Read-only MySQL query returned {} rows", len(rows))
    return ReadOnlyQueryResult(
        columns=columns,
        rows=rows,
        limit=limit,
        truncated=truncated,
    )


def validate_sql(sql: str, settings: Settings | None = None) -> dict[str, object]:
    """Validate a read-only MySQL SQL statement against live table schemas."""
    settings = settings or get_settings()
    normalized_sql = sql.strip().rstrip(";").strip()
    result: dict[str, Any] = {
        "valid": False,
        "dialect": SQL_DIALECT,
        "sql": normalized_sql,
        "tables": [],
        "columns": [],
        "condition_columns": [],
        "syntax_validation": {"ok": False, "errors": []},
        "read_only_validation": {"ok": False, "errors": []},
        "table_validation": {"ok": False, "errors": []},
        "field_validation": {"ok": False, "errors": []},
        "condition_validation": {"ok": False, "errors": []},
        "trial_execution": {"ok": False, "skipped": True, "reason": "Validation did not run."},
        "errors": [],
    }

    if not normalized_sql:
        _add_validation_error(result, "syntax_validation", "SQL is empty.")
        return result

    expression = _parse_single_statement(normalized_sql, result)
    if expression is None:
        return result

    result["syntax_validation"]["ok"] = True
    if not _is_read_only_expression(expression):
        _add_validation_error(
            result,
            "read_only_validation",
            "Only read-only MySQL statements can be validated: SELECT, SHOW, DESCRIBE, DESC, EXPLAIN.",
        )
        return result

    result["read_only_validation"]["ok"] = True
    table_refs = extract_table_references(expression, settings.mysql_database)
    result["tables"] = [table_ref.as_dict() for table_ref in table_refs]
    result["columns"] = _column_reference_dicts(expression)
    result["condition_columns"] = _condition_column_reference_dicts(expression)

    table_schemas, table_errors = load_table_schemas(table_refs, settings)
    if table_errors:
        for error in table_errors:
            _add_validation_error(result, "table_validation", error)
        return result

    result["table_validation"]["ok"] = True
    field_errors = _validate_fields_with_sqlglot(expression, table_schemas, settings)
    for error in field_errors:
        section = (
            "condition_validation"
            if _error_mentions_condition_column(error, result["condition_columns"])
            else "field_validation"
        )
        _add_validation_error(result, section, error)

    result["field_validation"]["ok"] = not result["field_validation"]["errors"]
    result["condition_validation"]["ok"] = not result["condition_validation"]["errors"]
    if result["field_validation"]["errors"] or result["condition_validation"]["errors"]:
        return result

    result["trial_execution"] = _trial_execute_sql(normalized_sql, expression, settings)
    result["valid"] = bool(result["trial_execution"]["ok"])
    if not result["valid"] and result["trial_execution"].get("error"):
        result["errors"].append(result["trial_execution"]["error"])
    return result


def extract_table_references(
    expression: exp.Expression,
    default_schema: str | None = None,
) -> list[TableReference]:
    """Return physical table references, excluding CTE and derived table aliases."""
    references: dict[tuple[str | None, str], set[str]] = {}
    scopes = list(traverse_scope(expression))

    if scopes:
        for scope in scopes:
            for source in scope.sources.values():
                if isinstance(source, exp.Table):
                    _add_table_reference(references, source, default_schema)
    else:
        for table in expression.find_all(exp.Table):
            _add_table_reference(references, table, default_schema)
        _add_show_target_reference(references, expression, default_schema)

    return [
        TableReference(name=name, schema=schema, aliases=tuple(sorted(aliases)))
        for (schema, name), aliases in sorted(references.items(), key=lambda item: item[0])
    ]


def load_table_schemas(
    table_refs: list[TableReference],
    settings: Settings | None = None,
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Load column names and types for every table reference."""
    if not table_refs:
        return {}, []

    settings = settings or get_settings()
    engine = create_mysql_engine(settings)
    inspector = sqlalchemy_inspect(engine)
    schemas: dict[str, dict[str, str]] = {}
    errors: list[str] = []

    for table_ref in table_refs:
        try:
            columns = inspector.get_columns(table_ref.name, schema=table_ref.schema)
        except SQLAlchemyError as exc:
            errors.append(f"Failed to inspect table {table_ref.identifier}: {exc}")
            continue

        if not columns:
            errors.append(f"Table {table_ref.identifier} was not found or has no visible columns.")
            continue

        schemas[table_ref.identifier] = {
            str(column["name"]): str(column.get("type") or "UNKNOWN") for column in columns
        }

    return schemas, errors


def _parse_single_statement(sql: str, result: dict[str, Any]) -> exp.Expression | None:
    try:
        expressions = [expression for expression in parse(sql, read=SQL_DIALECT) if expression]
    except ParseError as exc:
        _add_validation_error(result, "syntax_validation", f"SQL syntax error: {exc}")
        return None

    if len(expressions) != 1:
        _add_validation_error(result, "syntax_validation", "SQL must contain exactly one statement.")
        return None

    return expressions[0]


def _is_read_only_expression(expression: exp.Expression) -> bool:
    return isinstance(expression, exp.Query | exp.Show | exp.Describe)


def _add_table_reference(
    references: dict[tuple[str | None, str], set[str]],
    table: exp.Table,
    default_schema: str | None,
) -> None:
    name = table.name
    if not name:
        return

    schema = table.db or default_schema
    key = (schema, name)
    aliases = references.setdefault(key, set())
    if table.alias:
        aliases.add(table.alias)


def _add_show_target_reference(
    references: dict[tuple[str | None, str], set[str]],
    expression: exp.Expression,
    default_schema: str | None,
) -> None:
    if not isinstance(expression, exp.Show):
        return

    target = expression.args.get("target")
    if not isinstance(target, exp.Identifier):
        return

    schema = _identifier_text(expression.args.get("db")) or default_schema
    references.setdefault((schema, target.name), set())


def _identifier_text(value: object) -> str | None:
    if isinstance(value, exp.Identifier):
        return value.name
    if isinstance(value, str):
        return value
    return None


def _column_reference_dicts(expression: exp.Expression) -> list[dict[str, str | None]]:
    return [_column_reference_dict(column) for column in _unique_columns(expression.find_all(exp.Column))]


def _condition_column_reference_dicts(expression: exp.Expression) -> list[dict[str, str | None]]:
    condition_columns: list[dict[str, str | None]] = []

    for where in expression.find_all(exp.Where):
        condition_columns.extend(
            _column_reference_dict(column, "WHERE")
            for column in _unique_columns(where.find_all(exp.Column))
        )

    for having in expression.find_all(exp.Having):
        condition_columns.extend(
            _column_reference_dict(column, "HAVING")
            for column in _unique_columns(having.find_all(exp.Column))
        )

    for join in expression.find_all(exp.Join):
        join_condition = join.args.get("on")
        if join_condition is None:
            continue
        condition_columns.extend(
            _column_reference_dict(column, "JOIN")
            for column in _unique_columns(join_condition.find_all(exp.Column))
        )

    return condition_columns


def _unique_columns(columns: object) -> list[exp.Column]:
    unique: list[exp.Column] = []
    seen: set[tuple[str, str, str]] = set()
    for column in columns:
        key = (column.db or "", column.table or "", column.name)
        if key in seen:
            continue
        seen.add(key)
        unique.append(column)
    return unique


def _column_reference_dict(
    column: exp.Column,
    clause: str | None = None,
) -> dict[str, str | None]:
    data: dict[str, str | None] = {
        "sql": column.sql(dialect=SQL_DIALECT),
        "name": column.name,
        "table": column.table or None,
        "schema": column.db or None,
    }
    if clause:
        data["clause"] = clause
    return data


def _validate_fields_with_sqlglot(
    expression: exp.Expression,
    table_schemas: dict[str, dict[str, str]],
    settings: Settings,
) -> list[str]:
    if not isinstance(expression, exp.Query):
        return []

    try:
        qualify(
            expression.copy(),
            dialect=SQL_DIALECT,
            db=settings.mysql_database or None,
            schema=MappingSchema(
                _sqlglot_schema_mapping(table_schemas, settings.mysql_database),
                dialect=SQL_DIALECT,
            ),
            validate_qualify_columns=True,
        )
    except OptimizeError as exc:
        return [f"SQL field validation failed: {exc}"]

    return []


def _sqlglot_schema_mapping(
    table_schemas: dict[str, dict[str, str]],
    default_schema: str | None,
) -> dict[str, object]:
    mapping: dict[str, object] = {}
    for identifier, columns in table_schemas.items():
        if "." in identifier:
            schema, table = identifier.rsplit(".", 1)
        else:
            schema, table = default_schema, identifier

        if schema:
            schema_mapping = mapping.setdefault(schema, {})
            if isinstance(schema_mapping, dict):
                schema_mapping[table] = columns
        else:
            mapping[table] = columns
    return mapping


def _error_mentions_condition_column(
    error: str,
    condition_columns: object,
) -> bool:
    for column in condition_columns:
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        sql = column.get("sql")
        if isinstance(name, str) and name in error:
            return True
        if isinstance(sql, str) and sql in error:
            return True
    return False


def _trial_execute_sql(
    sql: str,
    expression: exp.Expression,
    settings: Settings,
) -> dict[str, object]:
    trial_sql = f"EXPLAIN {sql}" if isinstance(expression, exp.Query) else sql
    logger.info("Trial executing validated MySQL SQL")
    logger.debug("Trial SQL text: {}", trial_sql)
    engine = create_mysql_engine(settings)

    try:
        with engine.connect() as connection:
            result = connection.execute(text(trial_sql))
            rows = [dict(row) for row in result.mappings().fetchmany(TRIAL_SAMPLE_ROWS)]
    except SQLAlchemyError as exc:
        logger.warning("Trial SQL execution failed: {}", exc)
        return {
            "ok": False,
            "skipped": False,
            "sql": trial_sql,
            "error": f"Trial execution failed: {exc}",
        }

    return {
        "ok": True,
        "skipped": False,
        "sql": trial_sql,
        "sample_rows": rows,
    }


def _add_validation_error(
    result: dict[str, Any],
    section: str,
    message: str,
) -> None:
    result[section]["ok"] = False
    result[section]["errors"].append(message)
    result["errors"].append(message)
