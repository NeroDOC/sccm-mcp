"""Append-only JSON-lines audit log with secret redaction. Never writes to stdout."""

from __future__ import annotations

import copy
import json
import re
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SENSITIVE_KEY = re.compile(r"pass(word)?|secret|token|authorization|credential|api[_-]?key", re.I)
REDACTED = "***REDACTED***"


def redact(value: Any, secrets: list[str] | None = None) -> Any:
    secrets = [s for s in (secrets or []) if s]
    if isinstance(value, dict):
        return {
            k: REDACTED if _SENSITIVE_KEY.search(str(k)) else redact(v, secrets)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        for s in secrets:
            value = value.replace(s, REDACTED)
        return value
    return value


class AuditLog:
    def __init__(self, path: Path | None = None, secrets: list[str] | None = None) -> None:
        self._path = path
        self._secrets = secrets or []
        self._lock = threading.Lock()
        self._bound: dict[str, Any] = {}
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def bind(self, **fields: Any) -> AuditLog:
        """A view writing to the same sink (and lock) with extra fields on every entry."""
        view = copy.copy(self)
        view._bound = {**self._bound, **fields}
        return view

    def record(self, event: str, **fields: Any) -> dict[str, Any]:
        entry = redact(
            {
                "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "event": event,
                **self._bound,
                **fields,
            },
            self._secrets,
        )
        line = json.dumps(entry, sort_keys=True, default=str, ensure_ascii=False)
        with self._lock:
            if self._path is None:
                print(f"AUDIT {line}", file=sys.stderr, flush=True)
            else:
                with self._path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
        return entry  # type: ignore[no-any-return]
