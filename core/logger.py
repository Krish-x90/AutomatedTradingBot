"""
Centralized logging for the Trading Bot.
Uses loguru for structured, colored, and rotated logging.
"""

import sys
from pathlib import Path
from loguru import logger

from config.settings import LOG_DIR, LOG_LEVEL


def setup_logging():
    """Configure loguru logging with console and file outputs."""
    # Remove default handler
    logger.remove()

    # ─── Console Handler (colored, concise) ────────────────────
    logger.add(
        sys.stdout,
        level=LOG_LEVEL,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    # ─── General Log File (rotated daily, kept 30 days) ────────
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    logger.add(
        LOG_DIR / "bot_{time:YYYY-MM-DD}.log",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message}",
        rotation="00:00",    # Rotate at midnight
        retention="30 days",
        compression="zip",
    )

    # ─── Trade-specific Log File ───────────────────────────────
    logger.add(
        LOG_DIR / "trades_{time:YYYY-MM-DD}.log",
        level="INFO",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {message}",
        rotation="00:00",
        retention="90 days",
        filter=lambda record: "trade" in record["extra"],
    )

    # ─── Error Log File ────────────────────────────────────────
    logger.add(
        LOG_DIR / "errors_{time:YYYY-MM-DD}.log",
        level="ERROR",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level} | {name}:{function}:{line} | {message}\n{exception}",
        rotation="00:00",
        retention="60 days",
    )

    logger.info("Logging initialized")
    return logger


def get_trade_logger():
    """Get a logger bound with trade context for trade-specific logging."""
    return logger.bind(trade=True)


# Initialize on import
setup_logging()
