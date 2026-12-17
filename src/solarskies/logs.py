"""Logging for every SolarSkies process: one run_id per process, shared with the governance tables.

SOLARSKIES_LOG_FORMAT=json (set by the systemd units) prints one JSON object per line:
  {"ts": "...", "level": "INFO", "component": "pipeline", "run_id": "3f2a...", "msg": "..."}
so `journalctl --user -u 'solarskies-*' | grep <run_id>` gives every line of one run, and the same run_id
is in governance/lineage and governance/quality. Otherwise the output is plain text for a terminal.
SOLARSKIES_RUN_ID sets the run_id (to group several processes under one id).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from datetime import UTC, datetime

RUN_ID = os.environ.get("SOLARSKIES_RUN_ID") or uuid.uuid4().hex[:12]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
               "level": record.levelname, "component": record.name, "run_id": RUN_ID, "msg": record.getMessage()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False)


def setup(text_format: str = "%(message)s", fmt: str | None = None, stream=None, level: int = logging.INFO) -> str:
    """Configure the root logger once per process. Returns the run_id."""
    handler = logging.StreamHandler(stream or sys.stdout)
    if (fmt or os.environ.get("SOLARSKIES_LOG_FORMAT", "text")) == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(text_format))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    return RUN_ID
