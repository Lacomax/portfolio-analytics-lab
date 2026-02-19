"""JSON log formatter for structured logging.

Usage:
    Set `logging.json_format: true` in config.yaml to enable JSON output.
    Each log line becomes a JSON object with timestamp, level, message, etc.
    Useful for piping into jq, ELK, Grafana Loki, or any log aggregator.
"""

from __future__ import annotations

import json
import logging
import traceback
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = traceback.format_exception(*record.exc_info)  # type: ignore[assignment]
        return json.dumps(log_entry, default=str)
