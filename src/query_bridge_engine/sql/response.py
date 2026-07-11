"""Helpers for parsing structured model responses."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any


def message_text(response: object) -> str:
    if isinstance(response, str):
        return response
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, Sequence) and not isinstance(content, str | bytes | bytearray):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return str(content or "")


def load_json_object(content: str) -> Mapping[str, Any] | None:
    cleaned = content.lstrip("\ufeff").strip()
    if not cleaned:
        return None

    candidates = [cleaned]
    fenced = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidates.insert(0, fenced.group(1).strip())

    decoder = json.JSONDecoder()
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, Mapping):
            return parsed

        for index, char in enumerate(candidate):
            if char != "{":
                continue
            try:
                parsed, _ = decoder.raw_decode(candidate[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, Mapping):
                return parsed
    return None


def strip_code_fence(content: str) -> str:
    cleaned = content.lstrip("\ufeff").strip()
    fenced = re.search(
        r"```(?:sql|json)?\s*(.*?)```",
        cleaned,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return (fenced.group(1) if fenced else cleaned).strip()


def normalize_text_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def sql_error_result(
    message: str,
    *,
    error: str,
    risks_or_todos: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "status": "error",
        "message": message,
        "error": error,
        "risks_or_todos": risks_or_todos or [],
    }
