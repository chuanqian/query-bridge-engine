# query-bridge-engine

Python development scaffold managed by `uv`, using the `deepagents` framework
with DeepSeek as the model provider and MySQL as a read-only tool source.

## Project Structure

```text
src/query_bridge_engine/
├── sql/                 # Context, generation, repair, execution, and safety
├── tools/               # Agent-facing tool registry
├── prompts/             # Prompt classes and packaged Jinja templates
├── agent.py             # Deep Agent assembly and synchronous execution
├── sse.py               # Streaming and non-streaming SSE transport
├── db.py                # Read-only MySQL access and live SQL validation
├── settings.py          # Runtime configuration
└── cli.py               # Command-line entry point
```

Import SQL APIs from `query_bridge_engine.sql.*` or from the package root.

## Prerequisites

- `uv`
- MySQL 8.x or compatible service
- DeepSeek API key
- LangSmith API key, optional but recommended for LLM tracing

## Setup

```bash
uv sync
cp .env.example .env
```

Fill in `.env`:

```bash
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_THINKING=disabled
DEEPSEEK_REASONING_EFFORT=medium
PROMPT_TEMPLATE_PATH=query_agent_system.tmpl
LOG_FILE=logs/query-bridge-engine.log
LOG_LEVEL=INFO
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2-...
LANGSMITH_PROJECT=query-bridge-engine-dev
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_TAGS=deepagents,deepseek,mysql
LANGSMITH_RUN_NAME=query-bridge-agent
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=...
MYSQL_DATABASE=query_bridge
MYSQL_QUERY_LIMIT=50
```

The default DeepSeek model is `deepseek-v4-flash`. DeepSeek's current API docs list
`https://api.deepseek.com` as the OpenAI-compatible base URL and mark
`deepseek-chat` / `deepseek-reasoner` for deprecation on 2026-07-24, so this project
does not default to those older names.

## Commands

Logs are written with Loguru to `logs/query-bridge-engine.log` by default.
The file sink rotates at `50 MB` and keeps logs for `14 days`.

LangSmith tracing is controlled by `LANGSMITH_TRACING`. When enabled, Deep Agent
runs are sent to the configured `LANGSMITH_PROJECT` with tags and metadata for
DeepSeek and MySQL.

Prompt templates use the same Jinja2 `.tmpl` pattern as
`smartrtd/text2sql_agent_algo`. The default Deep Agent system prompt lives at
`src/query_bridge_engine/prompts/templates/query_agent_system.tmpl`.
Set `PROMPT_TEMPLATE_PATH` to either a packaged template name or an absolute file
path to override it.

Print sanitized config:

```bash
uv run query-bridge-engine config
```

Check MySQL connectivity:

```bash
uv run query-bridge-engine db-check
```

Validate a read-only SQL statement against syntax, table schema, fields,
condition fields, and a safe trial execution:

```bash
uv run query-bridge-engine sql-validate "SELECT id FROM users WHERE status = 1"
```

Check LangSmith tracing configuration without sending a trace:

```bash
uv run query-bridge-engine langsmith-check
```

Ask the Deep Agent:

```bash
uv run query-bridge-engine ask "用一句话介绍这个项目"
```

Ask the Deep Agent to inspect MySQL with its read-only query tool:

```bash
uv run query-bridge-engine ask "查看当前数据库有哪些表，并总结用途"
```

The agent also includes `mysql_generate_sql`. It uses a dedicated MySQL prompt,
returns `sql_text` plus `risks_or_todos`, and rejects write or multi-statement SQL
before the result reaches the database validator. Its current context loader is an
empty integration hook in `query_bridge_engine.sql.context`; table structures,
relations, semantics, and retrieved examples can be connected there later.

When validation fails, `mysql_fix_sql` repairs the existing SQL from the complete
validator payload or a database execution error. It returns `sql_fix_text` and a
structured `fix_report`; the agent must validate the repaired SQL again before
calling `mysql_execute_sql`.

`mysql_execute_sql` performs a defensive validation before database access and
returns structured columns, rows, row count, configured limit, and truncation state.
Its `preview.headers` and `preview.rows` fields are suitable for direct backend
consumption. Validation and execution failures include `validation_result` and/or
`sql_execute_error`, which can be passed back to `mysql_fix_sql`.

## Backend SSE API

The wheel exposes an asynchronous SSE generator using the same frame shape as
`smartrtd`:

```text
data: {"type": "text", "msg": "..."}

```

Consume incremental model output and tool events:

```python
from query_bridge_engine import SSE_MEDIA_TYPE, astream_agent_sse

async for frame in astream_agent_sse(
    [{"role": "user", "content": "查看当前数据库有哪些表"}],
    stream=True,
):
    yield frame
```

Set `stream=False` to execute the complete agent run first and emit one
`complete_text` frame followed by `stop`:

```python
async for frame in astream_agent_sse("用一句话总结数据库状态", stream=False):
    yield frame
```

Streaming mode emits `text`, `tool_start`, `tool_end`, `error`, and `stop`
event types. Every frame is JSON encoded as `data: {payload}\n\n`; callers should
not append another SSE frame delimiter.

Enable thinking mode when using a model/configuration that supports it:

```bash
DEEPSEEK_MODEL=deepseek-v4-pro
DEEPSEEK_THINKING=enabled
DEEPSEEK_REASONING_EFFORT=high
```

## Development

```bash
uv run ruff check .
uv run pytest
```

## Packaging

Build a wheel and source distribution for backend installation:

```bash
make build_basic_no_upload
```

Install the generated wheel locally:

```bash
make install-local
```

Build and upload the latest wheel to the configured Twine repository:

```bash
make build_basic TWINE_REPOSITORY=nexus
```
