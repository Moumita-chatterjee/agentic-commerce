"""Audit log (M6): one JSON line per event in logs/audit.jsonl, so every request can be traced afterwards.

Every line has "ts" (UTC), "request_id" and "event"; the other fields depend on the event.
Events: request, llm_call, tool_call, guardrail, decision. See docs/audit_log.md for the format.
The request id lives in a ContextVar, so parallel asyncio tasks of one request log under the same id.
Writing the log must never break shopping: a failed write is only logged as a warning.
"""

import json
import logging
import os
import threading
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_lock = threading.Lock()


def log_path() -> Path:
    """Where the log goes: AUDIT_LOG if set (tests use a temporary file), else logs/audit.jsonl."""
    return Path(os.getenv("AUDIT_LOG") or PROJECT_ROOT / "logs" / "audit.jsonl")


def new_request() -> str:
    """Start a new request: a fresh id that every following event is logged under."""
    request_id = uuid4().hex[:12]
    _request_id.set(request_id)
    return request_id


def use_request(request_id: str | None) -> None:
    """Continue an existing request (the web UI keeps its id across reruns)."""
    _request_id.set(request_id)


def redact(arguments: dict) -> dict:
    """Tool arguments safe to keep: an approval token is shortened to its first characters."""
    safe = dict(arguments)
    if safe.get("approval_token"):
        safe["approval_token"] = str(safe["approval_token"])[:12] + "…"
    return safe


def audit(event: str, **fields) -> None:
    """Append one event to the audit log."""
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
              "request_id": _request_id.get(), "event": event, **fields}
    try:
        line = json.dumps(record, default=str, ensure_ascii=False)
        path = log_path()
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")
    except (OSError, TypeError, ValueError) as error:
        logger.warning("audit log write failed: %s", error)
