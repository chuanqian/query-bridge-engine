from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SQLGenerationContext:
    """Structured inputs shared by SQL generation and repair prompts."""

    tables: list[Any] = field(default_factory=list)
    columns: list[Any] = field(default_factory=list)
    conditions: list[Any] = field(default_factory=list)
    table_structures: list[Any] = field(default_factory=list)
    table_relations: list[Any] = field(default_factory=list)
    clean_entities: dict[str, Any] = field(default_factory=dict)
    semantics: str = ""
    retrieval_contents: list[Any] = field(default_factory=list)
    business_context: str = ""

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> SQLGenerationContext:
        value = value or {}
        clean_entities = value.get("clean_entities", {})
        return cls(
            tables=_as_list(value.get("tables")),
            columns=_as_list(value.get("columns")),
            conditions=_as_list(value.get("conditions")),
            table_structures=_as_list(value.get("table_structures")),
            table_relations=_as_list(value.get("table_relations")),
            clean_entities=dict(clean_entities) if isinstance(clean_entities, Mapping) else {},
            semantics=str(value.get("semantics") or ""),
            retrieval_contents=_as_list(value.get("retrieval_contents")),
            business_context=str(value.get("business_context") or ""),
        )

    def to_prompt_context(self) -> dict[str, Any]:
        return {
            "tables": self.tables,
            "columns": self.columns,
            "conditions": self.conditions,
            "table_structures": self.table_structures,
            "table_relations": self.table_relations,
            "clean_entities": self.clean_entities,
            "semantics": self.semantics,
            "retrieval_contents": self.retrieval_contents,
            "business_context": self.business_context,
        }


def load_sql_generation_context(
    user_query: str,
    generated_sql: str = "",
) -> SQLGenerationContext:
    """Load SQL context; future data-source integration belongs here."""

    return SQLGenerationContext()


def _as_list(value: object) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return list(value)
    return [value]
