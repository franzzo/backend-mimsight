"""Centralized logging configuration for Market Intelligence Platform.

Railway cloud deployment optimized:
- JSON structured logs in production (Railway-friendly)
- Colored console logs in development (human-friendly)
- Automatic context injection (tenant_id, user_id, request_id)
- Concise single-line logs for cloud log viewers
"""

import logging
import sys
from contextvars import ContextVar
from typing import Any

from pythonjsonlogger import jsonlogger

from app.core.config import settings

# Context variables for automatic log enrichment
log_context: ContextVar[dict[str, Any]] = ContextVar("log_context", default={})


# ─── Custom JSON Formatter ───────────────────────────────────────────────────


class StructuredFormatter(jsonlogger.JsonFormatter):
    """JSON formatter with automatic context injection."""

    def add_fields(self, log_record: dict, record: logging.LogRecord, message_dict: dict) -> None:
        super().add_fields(log_record, record, message_dict)

        # Add standard fields
        log_record["level"] = record.levelname
        log_record["logger"] = record.name
        log_record["module"] = record.module

        # Inject context variables (tenant_id, user_id, request_id, etc.)
        context = log_context.get({})
        log_record.update(context)

        # Always capture exception type + message for filtering/alerting.
        # For ERROR and above also include the full traceback so Railway logs
        # contain enough information to diagnose the bug without local reproduction.
        if record.exc_info:
            log_record["error_type"] = record.exc_info[0].__name__
            log_record["error_msg"] = str(record.exc_info[1])
            if record.levelno >= logging.ERROR:
                log_record["traceback"] = self.formatException(record.exc_info)


# ─── Custom Colored Console Formatter ────────────────────────────────────────


class ColoredConsoleFormatter(logging.Formatter):
    """Colored console formatter for development."""

    COLORS = {
        "DEBUG": "\033[36m",      # Cyan
        "INFO": "\033[32m",       # Green
        "WARNING": "\033[33m",    # Yellow
        "ERROR": "\033[31m",      # Red
        "CRITICAL": "\033[35m",   # Magenta
    }
    RESET = "\033[0m"
    BOLD = "\033[1m"

    def format(self, record: logging.LogRecord) -> str:
        # Get color for level
        color = self.COLORS.get(record.levelname, "")

        # Build concise format with context
        context = log_context.get({})
        context_str = ""
        if context:
            parts = []
            if "tenant_id" in context:
                parts.append(f"tenant={str(context['tenant_id'])[:8]}")
            if "user_id" in context:
                parts.append(f"user={str(context['user_id'])[:8]}")
            if "request_id" in context:
                parts.append(f"req={context['request_id'][:8]}")
            if parts:
                context_str = f" [{', '.join(parts)}]"

        # Format: [LEVEL] module: message [context]
        level_str = f"{color}{self.BOLD}[{record.levelname}]{self.RESET}"
        module_str = f"{self.BOLD}{record.module}{self.RESET}"

        formatted = f"{level_str} {module_str}: {record.getMessage()}{context_str}"

        # Add concise exception info (just type + message, no stack trace)
        if record.exc_info:
            exc_type = record.exc_info[0].__name__
            exc_msg = str(record.exc_info[1])
            formatted += f" | {color}{exc_type}: {exc_msg}{self.RESET}"

        return formatted


# ─── Logging Setup ────────────────────────────────────────────────────────────


def setup_logging() -> None:
    """Configure logging based on environment.

    Production (Railway): JSON structured logs
    Development: Colored console logs
    """
    # Determine log level from LOG_LEVEL env var (e.g. "DEBUG", "INFO", "WARNING")
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    # Remove existing handlers
    root_logger.handlers.clear()

    # Create console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)

    # Choose formatter based on environment
    if settings.app_env == "production":
        # Railway/Production: JSON structured logs
        formatter = StructuredFormatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    else:
        # Development: Colored console logs
        formatter = ColoredConsoleFormatter()

    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Silence noisy third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)

    # SQLAlchemy: Environment-aware logging levels
    # Production: Only log errors (database connection failures, constraint violations)
    # Development: Only log warnings (helps catch issues without query noise)
    if settings.app_env == "production":
        logging.getLogger("sqlalchemy.engine").setLevel(logging.ERROR)
        logging.getLogger("sqlalchemy.pool").setLevel(logging.ERROR)
    else:
        # Development: WARNING level - see problems but not every query
        logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
        logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)

    # uvicorn.access: suppressed here because audit_context_middleware emits
    # structured access logs instead. uvicorn.error (startup/shutdown/exceptions)
    # is left at its default level so those messages reach the root handler.
    # NOTE: uvicorn re-configures its own loggers after app import, so the
    # definitive override happens in the startup lifespan handler in main.py.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


# ─── Context Management ───────────────────────────────────────────────────────


def set_log_context(**kwargs: Any) -> None:
    """Set context variables for log enrichment.

    Example:
        set_log_context(tenant_id=tenant_id, user_id=user_id)
    """
    current = log_context.get({})
    current.update(kwargs)
    log_context.set(current)


def clear_log_context() -> None:
    """Clear all log context variables."""
    log_context.set({})


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance.

    Use this instead of logging.getLogger() to ensure proper configuration.
    """
    return logging.getLogger(name)
