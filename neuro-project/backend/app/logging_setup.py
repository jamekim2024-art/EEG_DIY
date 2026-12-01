"""Process-wide logging configuration (plain text or one-JSON-object-per-line)."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

_CONFIGURED = False


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "info", json_lines: bool = False) -> None:
    """Configure the ``neuro`` logger tree once; safe to call repeatedly."""
    global _CONFIGURED
    numeric = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger("neuro")
    root.setLevel(numeric)
    if _CONFIGURED:
        return
    handler = logging.StreamHandler(sys.stderr)
    if json_lines:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
        )
    root.addHandler(handler)
    root.propagate = False
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a child of the ``neuro`` logger (``backend.app.x`` -> ``neuro.x``)."""
    short = name.removeprefix("backend.app.")
    return logging.getLogger(f"neuro.{short}")
