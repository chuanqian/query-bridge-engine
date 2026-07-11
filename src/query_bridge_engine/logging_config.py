from __future__ import annotations

from pathlib import Path

from loguru import logger

from query_bridge_engine.settings import Settings, get_settings

_LOGGER_ADDED = False


def configure_logging(settings: Settings | None = None) -> None:
    """Configure the project-wide Loguru file sink once per process."""
    global _LOGGER_ADDED

    if _LOGGER_ADDED:
        return

    settings = settings or get_settings()
    log_file = Path(settings.log_file)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger.remove()
    logger.add(
        str(log_file),
        rotation="50 MB",
        retention="14 days",
        encoding="utf-8",
        enqueue=True,
        level=settings.log_level,
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level:<8} | "
            "{process} | {name}:{function}:{line} - {message}"
        ),
    )
    _LOGGER_ADDED = True
