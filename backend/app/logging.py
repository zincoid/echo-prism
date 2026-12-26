"""Structured logging with contextvars propagation across HTTP, MQ, and Worker."""

import logging
import sys
import uuid
from collections.abc import Mapping
from typing import Any

import structlog


def configure_logging(log_level: str = "INFO", json_logs: bool = False) -> None:
    """Configure stdlib and structlog processors with contextvars merging."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def new_trace_id() -> str:
    """Generate a compact 16-char hex trace identifier."""
    return uuid.uuid4().hex[:16]


def bind_trace_context(
    *,
    trace_id: str | None = None,
    dataset_id: int | None = None,
    task_id: str | None = None,
    user_id: int | None = None,
) -> str:
    """Bind correlation identifiers to the current async context."""
    resolved_trace = trace_id or new_trace_id()
    values: dict[str, Any] = {"trace_id": resolved_trace}
    if dataset_id is not None:
        values["dataset_id"] = dataset_id
    if task_id is not None:
        values["task_id"] = task_id
    if user_id is not None:
        values["user_id"] = user_id
    structlog.contextvars.bind_contextvars(**values)
    return resolved_trace


def clear_trace_context() -> None:
    """Clear bound contextvars at the end of a request or message cycle."""
    structlog.contextvars.clear_contextvars()


def export_trace_headers() -> dict[str, str]:
    """Export current trace context for AMQP message headers."""
    ctx = structlog.contextvars.get_contextvars()
    trace_id = str(ctx.get("trace_id") or new_trace_id())
    return {"x-trace-id": trace_id}


def restore_trace_from_headers(headers: Mapping[str, Any] | None) -> str:
    """Restore trace_id from incoming HTTP or AMQP headers."""
    raw = (headers or {}).get("x-trace-id") or (headers or {}).get("X-Trace-Id")
    trace_id = str(raw) if raw else new_trace_id()
    return bind_trace_context(trace_id=trace_id)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger bound to `name`."""
    return structlog.get_logger(name)
