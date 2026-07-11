import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import nullcontext
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from query_bridge_engine import SSEMessageEvent, astream_agent_sse, format_sse_event
from query_bridge_engine.settings import Settings
import query_bridge_engine.sse as sse_module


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
        langsmith_api_key=None,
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


def decode_frame(frame: str) -> dict[str, Any]:
    assert frame.startswith("data: ")
    assert frame.endswith("\n\n")
    return json.loads(frame.removeprefix("data: ").strip())


async def collect_frames(iterator: AsyncIterator[str]) -> list[dict[str, Any]]:
    return [decode_frame(frame) async for frame in iterator]


def patch_runtime(monkeypatch, agent: object) -> None:
    monkeypatch.setattr(sse_module, "create_query_agent", lambda *args, **kwargs: agent)
    monkeypatch.setattr(sse_module, "langsmith_runnable_config", lambda settings: {})
    monkeypatch.setattr(
        sse_module,
        "langsmith_trace_context",
        lambda settings: nullcontext(None),
    )


def test_format_sse_event_preserves_unicode_and_structured_messages() -> None:
    frame = format_sse_event(
        SSEMessageEvent(msg={"sql": "SELECT 名称 FROM 用户"}, msg_type="sql_result")
    )

    assert decode_frame(frame) == {
        "type": "sql_result",
        "msg": {"sql": "SELECT 名称 FROM 用户"},
    }


def test_non_streaming_sse_emits_complete_text_then_stop(monkeypatch) -> None:
    class FakeAgent:
        async def ainvoke(self, agent_input, config):
            assert agent_input == {"messages": [{"role": "user", "content": "question"}]}
            return {"messages": [AIMessage(content="answer")]}

    patch_runtime(monkeypatch, FakeAgent())

    frames = asyncio.run(
        collect_frames(astream_agent_sse("question", stream=False, settings=make_settings()))
    )

    assert frames == [
        {"type": "complete_text", "msg": "answer"},
        {"type": "stop", "msg": "\n"},
    ]


def test_streaming_sse_maps_text_and_tool_events(monkeypatch) -> None:
    class FakeAgent:
        async def astream(self, agent_input, config, stream_mode, version):
            assert stream_mode == ["messages", "updates"]
            assert version == "v2"
            yield {"type": "messages", "ns": (), "data": (AIMessageChunk(content="查"), {})}
            yield {
                "type": "updates",
                "ns": (),
                "data": {
                    "model": {
                        "messages": [
                            AIMessage(
                                content="",
                                tool_calls=[
                                    {
                                        "name": "mysql_ping",
                                        "args": {},
                                        "id": "call-1",
                                        "type": "tool_call",
                                    }
                                ],
                            )
                        ]
                    }
                },
            }
            yield {
                "type": "updates",
                "ns": (),
                "data": {
                    "model": {
                        "messages": [
                            AIMessage(
                                content="",
                                tool_calls=[
                                    {
                                        "name": "mysql_ping",
                                        "args": {},
                                        "id": "call-1",
                                        "type": "tool_call",
                                    },
                                    {
                                        "name": "write_todos",
                                        "args": {"todos": []},
                                        "id": "internal-call",
                                        "type": "tool_call",
                                    },
                                ],
                            )
                        ]
                    }
                },
            }
            yield {
                "type": "updates",
                "ns": (),
                "data": {
                    "tools": {
                        "messages": [
                            ToolMessage(
                                content="SELECT 1 -> 1",
                                name="mysql_ping",
                                tool_call_id="call-1",
                            )
                        ]
                    }
                },
            }
            yield {"type": "messages", "ns": (), "data": (AIMessageChunk(content="询"), {})}

    patch_runtime(monkeypatch, FakeAgent())

    frames = asyncio.run(
        collect_frames(astream_agent_sse("question", stream=True, settings=make_settings()))
    )

    assert frames == [
        {"type": "text", "msg": "查"},
        {
            "type": "tool_start",
            "msg": {
                "tool_name": "mysql_ping",
                "tool_call_id": "call-1",
                "arguments": {},
            },
        },
        {
            "type": "tool_end",
            "msg": {
                "tool_name": "mysql_ping",
                "tool_call_id": "call-1",
                "status": "success",
                "result": "SELECT 1 -> 1",
            },
        },
        {"type": "text", "msg": "询"},
        {"type": "stop", "msg": "\n"},
    ]


def test_streaming_sse_emits_error_then_stop(monkeypatch) -> None:
    class FakeAgent:
        async def astream(self, agent_input, config, stream_mode, version):
            raise RuntimeError("model unavailable")
            yield

    patch_runtime(monkeypatch, FakeAgent())

    frames = asyncio.run(
        collect_frames(astream_agent_sse("question", stream=True, settings=make_settings()))
    )

    assert frames == [
        {"type": "error", "msg": "model unavailable"},
        {"type": "stop", "msg": "\n"},
    ]


def test_tool_end_uses_business_error_status(monkeypatch) -> None:
    class FakeAgent:
        async def astream(self, agent_input, config, stream_mode, version):
            yield {
                "type": "updates",
                "ns": (),
                "data": {
                    "tools": {
                        "messages": [
                            ToolMessage(
                                content='{"status":"error","message":"missing schema"}',
                                name="mysql_execute_sql",
                                tool_call_id="call-generate",
                            )
                        ]
                    }
                },
            }

    patch_runtime(monkeypatch, FakeAgent())

    frames = asyncio.run(
        collect_frames(astream_agent_sse("question", stream=True, settings=make_settings()))
    )

    assert frames == [
        {
            "type": "tool_end",
            "msg": {
                "tool_name": "mysql_execute_sql",
                "tool_call_id": "call-generate",
                "status": "error",
                "result": '{"status":"error","message":"missing schema"}',
            },
        },
        {"type": "stop", "msg": "\n"},
    ]
