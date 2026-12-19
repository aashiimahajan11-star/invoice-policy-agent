"""Structured JSON logging for the invoice agent.

Every log line is one JSON object, so logs can be searched and filtered
(e.g. "show every REJECT verdict" or "which tool calls failed").
"""

import json
import logging
import sys
from datetime import datetime, timezone

# Extra fields that callers may attach with logger.info(..., extra={...}).
_EXTRA_FIELDS = (
    "event",
    "invoice_number",
    "vendor_name",
    "tool",
    "tool_args",
    "passed",
    "verdict",
    "tool_calls",
    "steps",
    "duration_ms",
    "citations",
    "cited",
    "unknown",
    "not_retrieved",
    "error",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class _StdoutHandler(logging.StreamHandler):
    """Always writes to the current sys.stdout (works with Docker logs and pytest capture)."""

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, _value):
        pass


def get_logger(name: str = "invoice_agent") -> logging.Logger:
    """Return a logger that writes JSON lines to stdout (set up once)."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = _StdoutHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
