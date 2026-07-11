# Repository Guidelines

## Project Structure & Module Organization

Application code lives in `src/query_bridge_engine/`. SQL context, generation, repair, execution, response parsing, and safety logic belong under `sql/`. Agent-facing wrappers and `MYSQL_TOOLS` belong under `tools/`. `agent.py` assembles the DeepSeek agent, `sse.py` implements the backend SSE transport, `db.py` owns read-only MySQL access and live SQL validation, and `cli.py` defines the command-line interface. Runtime configuration, tracing, and logging remain in `settings.py`, `langsmith_config.py`, and `logging_config.py`. Prompt classes and packaged Jinja templates belong under `prompts/` and `prompts/templates/`.

Tests live in `tests/` and generally mirror source modules, for example `tests/test_db.py`. Treat `dist/`, `logs/`, caches, and `__pycache__/` directories as generated output, not source.

## Build, Test, and Development Commands

- `uv sync`: create or update the Python 3.12 development environment from `uv.lock`.
- `uv run query-bridge-engine config`: print sanitized configuration and verify local setup.
- `make check`: run the required Ruff checks and the full pytest suite.
- `uv run pytest tests/test_db.py`: run one focused test module during development.
- `make build_basic_no_upload`: clean, check, build wheel/sdist artifacts, and validate them with Twine.

`make build_basic` also uploads artifacts; reserve it for an intentional release.

## Coding Style & Naming Conventions

Use four-space indentation, Python 3.12 syntax, and type hints for public functions and non-obvious values. Ruff enforces a 100-character line limit. Use `snake_case` for modules, functions, and variables; `PascalCase` for classes; and a leading underscore for private helpers. Keep database operations read-only and route SQL safety checks through the existing validation helpers.

## Testing Guidelines

Pytest is the test framework. Name files `test_<module>.py` and tests `test_<behavior>()`. Add regression tests beside the closest existing module, and use fixtures or `monkeypatch` to isolate databases, model providers, and tracing services. No coverage threshold is configured, so prioritize meaningful tests for changed branches and failure paths.

## Security & Configuration

Copy `.env.example` to `.env` for local configuration. Never commit populated API keys, database passwords, local `auth.json` contents, or log files. Keep examples limited to placeholder credentials.

## Commit & Pull Request Guidelines

Git history and PR templates are not included in this checkout, so no repository-specific commit format can be verified. Use short, imperative subjects such as `Add SQL validation tests` and keep commits focused. PRs should explain behavior and configuration changes, link relevant issues, report `make check` results, and include CLI output when user-visible commands change.
