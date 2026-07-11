from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langsmith import Client
from langsmith.run_helpers import tracing_context
from loguru import logger

from query_bridge_engine.settings import Settings, get_settings


def configure_langsmith(settings: Settings | None = None) -> None:
    """Configure LangSmith tracing for LangChain/Deep Agents integrations."""
    settings = settings or get_settings()

    tracing_enabled = is_langsmith_enabled(settings)
    tracing_value = "true" if tracing_enabled else "false"
    os.environ["LANGSMITH_TRACING"] = tracing_value
    os.environ["LANGSMITH_TRACING_V2"] = tracing_value
    os.environ["LANGCHAIN_TRACING_V2"] = tracing_value
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    os.environ["LANGCHAIN_ENDPOINT"] = settings.langsmith_endpoint

    if settings.langsmith_api_key:
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key

    _clear_langsmith_env_caches()

    if settings.langsmith_tracing and not settings.langsmith_api_key:
        logger.warning("LangSmith tracing is enabled but LANGSMITH_API_KEY is missing")
    logger.info(
        "LangSmith tracing configured: requested={}, enabled={}, project={}",
        settings.langsmith_tracing,
        tracing_enabled,
        settings.langsmith_project,
    )


def langsmith_status(settings: Settings | None = None) -> dict[str, object]:
    settings = settings or get_settings()
    return {
        "requested": settings.langsmith_tracing,
        "enabled": is_langsmith_enabled(settings),
        "api_key_configured": bool(settings.langsmith_api_key),
        "project": settings.langsmith_project,
        "endpoint": settings.langsmith_endpoint,
        "tags": settings.langsmith_tag_list,
        "run_name": settings.langsmith_run_name,
    }


def langsmith_metadata(settings: Settings | None = None) -> dict[str, str]:
    settings = settings or get_settings()
    return {
        "app": "query-bridge-engine",
        "model_provider": "deepseek",
        "model": settings.deepseek_model,
        "db": "mysql",
    }


@contextmanager
def langsmith_trace_context(settings: Settings | None = None) -> Iterator[Client | None]:
    settings = settings or get_settings()
    configure_langsmith(settings)

    tracing_enabled = is_langsmith_enabled(settings)
    if not tracing_enabled:
        yield None
        return

    client = None
    if settings.langsmith_api_key:
        client = Client(api_key=settings.langsmith_api_key, api_url=settings.langsmith_endpoint)

    with tracing_context(
        enabled=tracing_enabled,
        project_name=settings.langsmith_project,
        tags=settings.langsmith_tag_list,
        metadata=langsmith_metadata(settings),
        client=client,
    ):
        try:
            yield client
        finally:
            flush_langsmith(client)


def langsmith_runnable_config(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    return {
        "run_name": settings.langsmith_run_name,
        "tags": settings.langsmith_tag_list,
        "metadata": langsmith_metadata(settings),
    }


def is_langsmith_enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return settings.langsmith_tracing and bool(settings.langsmith_api_key)


def flush_langsmith(client: Client | None, *, timeout: float = 5.0) -> None:
    if client is None:
        return
    try:
        client.flush(timeout=timeout)
    except Exception:
        logger.exception("Failed to flush LangSmith traces")


def _clear_langsmith_env_caches() -> None:
    try:
        import langsmith.utils as langsmith_utils

        langsmith_utils.get_env_var.cache_clear()
        langsmith_utils.get_tracer_project.cache_clear()
    except Exception:
        logger.debug("Could not clear LangSmith env caches")
