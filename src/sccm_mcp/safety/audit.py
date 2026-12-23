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

    def tail(self, limit: int, site: str | None = None) -> tuple[list[dict[str, Any]], bool] | None:
        """Newest entries from the last 1 MB of the log file and whether older ones exist.

        None when the log goes to stderr.
        """
        if self._path is None:
            return None
        if not self._path.exists():
            return [], False
        with self._path.open("rb") as fh:
            size = fh.seek(0, 2)
            start = max(0, size - 1_000_000)
            fh.seek(start)
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
        if start:
            lines = lines[1:]  # the first line is cut in the middle
        entries: list[dict[str, Any]] = []
        for line in reversed(lines):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or (site and entry.get("site") != site):
                continue
            if len(entries) == limit:
                return entries, True
            entries.append(redact(entry, self._secrets))
        return entries, start > 0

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
