from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI
from loguru import logger

from query_bridge_engine.settings import Settings, get_settings


def create_deepseek_model(settings: Settings | None = None) -> ChatOpenAI:
    settings = settings or get_settings()
    if not settings.deepseek_api_key:
        logger.error("DEEPSEEK_API_KEY is missing")
        raise RuntimeError("DEEPSEEK_API_KEY is required. Copy .env.example to .env and fill it in.")

    extra_body: dict[str, Any] | None = None
    reasoning_effort: str | None = None
    if settings.deepseek_thinking != "disabled":
        extra_body = {"thinking": {"type": settings.deepseek_thinking}}
        reasoning_effort = settings.deepseek_reasoning_effort

    logger.info("Creating DeepSeek chat model: {}", settings.deepseek_model)
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        temperature=0,
        max_retries=2,
        reasoning_effort=reasoning_effort,
        extra_body=extra_body,
    )
