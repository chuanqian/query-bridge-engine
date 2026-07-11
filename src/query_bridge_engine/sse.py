from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from loguru import logger

from query_bridge_engine.agent import _content_to_text, create_query_agent, extract_final_text
from query_bridge_engine.langsmith_config import langsmith_runnable_config, langsmith_trace_context
from query_bridge_engine.settings import Settings, get_settings
from query_bridge_engine.tools import MYSQL_TOOLS

SSE_MEDIA_TYPE = "text/event-stream"
MYSQL_TOOL_NAMES = frozenset(tool.__name__ for tool in MYSQL_TOOLS)


@dataclass(frozen=True, slots=True)
class SSEMessageEvent:
    """Message envelope compatible with smartrtd's SSE payload shape."""

    msg: Any
    msg_type: str = "text"

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.msg_type, "msg": self.msg}

    def to_sse(self) -> str:
        return format_sse_event(self)


@dataclass(slots=True)
class _SSEStreamState:
    seen_tool_starts: set[str] = field(default_factory=set)
    seen_tool_ends: set[str] = field(default_factory=set)
    tool_names: dict[str, str] = field(default_factory=dict)


def format_sse_event(event: SSEMessageEvent) -> str:
    """Encode one event as a single SSE data frame."""

    payload = json.dumps(event.to_dict(), ensure_ascii=False, default=str)
    return f"data: {payload}\n\n"


async def astream_agent_sse(
    messages: str | Sequence[Mapping[str, Any]],
    *,
    stream: bool = True,
    system_prompt: str | None = None,
    settings: Settings | None = None,
) -> AsyncIterator[str]:
    """Run the query agent and yield smartrtd-compatible SSE frames.

    Streaming mode emits incremental ``text`` frames and tool lifecycle frames.
    Non-streaming mode emits one ``complete_text`` frame. Both modes finish with
    exactly one ``stop`` frame unless the caller cancels the generator.
    """

    try:
        resolved_settings = settings or get_settings()
        agent = create_query_agent(resolved_settings, system_prompt=system_prompt)
        agent_input = {"messages": _normalize_messages(messages)}
        config = langsmith_runnable_config(resolved_settings)

        with langsmith_trace_context(resolved_settings):
            if stream:
                stream_state = _SSEStreamState()
                async for part in agent.astream(
                    agent_input,
                    config=config,
                    stream_mode=["messages", "updates"],
                    version="v2",
                ):
                    for event in _events_from_stream_part(part, stream_state):
                        yield event.to_sse()
            else:
                result = await agent.ainvoke(agent_input, config=config)
                yield SSEMessageEvent(
                    msg=extract_final_text(result),
                    msg_type="complete_text",
                ).to_sse()
    except asyncio.CancelledError:
        logger.info("SSE agent stream cancelled")
        raise
    except Exception as exc:
        logger.exception("SSE agent stream failed")
        yield SSEMessageEvent(msg=str(exc), msg_type="error").to_sse()

    yield SSEMessageEvent(msg="\n", msg_type="stop").to_sse()


def _normalize_messages(
    messages: str | Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    if isinstance(messages, str):
        return [{"role": "user", "content": messages}]
    return [dict(message) for message in messages]


def _events_from_stream_part(
    part: object,
    stream_state: _SSEStreamState,
) -> list[SSEMessageEvent]:
    if not isinstance(part, Mapping):
        return []

    part_type = part.get("type")
    data = part.get("data")
    if part_type == "messages":
        return _text_events(data)
    if part_type == "updates":
        return _tool_events(data, stream_state)
    return []


def _text_events(data: object) -> list[SSEMessageEvent]:
    if not isinstance(data, tuple) or not data:
        return []

    message = data[0]
    if not isinstance(message, AIMessage | AIMessageChunk):
        return []

    text = _content_to_text(message.content)
    if not text:
        return []
    return [SSEMessageEvent(msg=text, msg_type="text")]


def _tool_events(data: object, stream_state: _SSEStreamState) -> list[SSEMessageEvent]:
    if not isinstance(data, Mapping):
        return []

    events: list[SSEMessageEvent] = []
    for node_update in data.values():
        if not isinstance(node_update, Mapping):
            continue
        node_messages = node_update.get("messages", [])
        if not isinstance(node_messages, Sequence) or isinstance(node_messages, str | bytes):
            continue

        for message in node_messages:
            if isinstance(message, AIMessage):
                events.extend(_tool_start_events(message, stream_state))
            elif isinstance(message, ToolMessage):
                tool_call_id = message.tool_call_id
                tool_name = message.name or stream_state.tool_names.get(tool_call_id)
                if (
                    tool_name not in MYSQL_TOOL_NAMES
                    or tool_call_id in stream_state.seen_tool_ends
                ):
                    continue
                stream_state.seen_tool_ends.add(tool_call_id)
                events.append(
                    SSEMessageEvent(
                        msg={
                            "tool_name": tool_name,
                            "tool_call_id": tool_call_id,
                            "status": _tool_message_status(message),
                            "result": message.content,
                        },
                        msg_type="tool_end",
                    )
                )
    return events


def _tool_message_status(message: ToolMessage) -> str:
    if message.status == "error" or not isinstance(message.content, str):
        return message.status
    try:
        payload = json.loads(message.content)
    except json.JSONDecodeError:
        return message.status
    if isinstance(payload, Mapping) and payload.get("status") == "error":
        return "error"
    return message.status


def _tool_start_events(
    message: AIMessage,
    stream_state: _SSEStreamState,
) -> list[SSEMessageEvent]:
    events: list[SSEMessageEvent] = []
    for tool_call in message.tool_calls:
        if not isinstance(tool_call, Mapping):
            continue
        tool_name = tool_call.get("name")
        tool_call_id = tool_call.get("id")
        if tool_name not in MYSQL_TOOL_NAMES or not isinstance(tool_call_id, str):
            continue
        if tool_call_id in stream_state.seen_tool_starts:
            continue
        stream_state.seen_tool_starts.add(tool_call_id)
        stream_state.tool_names[tool_call_id] = tool_name
        events.append(
            SSEMessageEvent(
                msg={
                    "tool_name": tool_name,
                    "tool_call_id": tool_call_id,
                    "arguments": tool_call.get("args", {}),
                },
                msg_type="tool_start",
            )
        )
    return events
