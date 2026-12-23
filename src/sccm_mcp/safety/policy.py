"""Scope allow-lists, protected collections, blast-radius and rate limits."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sccm_mcp.config import Settings
from sccm_mcp.errors import BlastRadiusError, ProtectedTargetError, RateLimitError

# Built-in collection names (defence in depth next to the ID rule below).
# UNVERIFIED: the list is from general ConfigMgr knowledge; the ID rule is the primary guard.
BUILTIN_NAMES = frozenset(
    {
        "all systems",
        "all desktop and server clients",
        "all mobile devices",
        "all unknown computers",
        "all users",
        "all user groups",
        "all users and user groups",
        "all provisioning devices",
        "all windows 10 clients",
    }
)


@dataclass(frozen=True)
class CollectionRef:
    collection_id: str
    name: str
    is_builtin: bool | None = None  # SMS_Collection.IsBuiltIn when known (unverified property)


class Policy:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self._s = settings
        self._clock = clock
        self._writes: deque[float] = deque()
        self._calls: deque[float] = deque()
        self._sem = asyncio.Semaphore(settings.max_concurrent_writes)

    # --- scope ---
    def is_protected(self, c: CollectionRef) -> bool:
        # Built-in collection IDs start with "SMS"; site-created ones start with the site code.
        return bool(
            c.is_builtin
            or c.collection_id.upper().startswith("SMS")
            or c.name.strip().lower() in BUILTIN_NAMES
        )

    def check_collection(self, c: CollectionRef) -> None:
        allow_ids = {i.upper() for i in self._s.allowed_collection_ids}
        explicitly_allowed = c.collection_id.upper() in allow_ids
        if self.is_protected(c) and not explicitly_allowed:
            raise ProtectedTargetError(
                f"Collection {c.collection_id} ({c.name!r}) is built-in/protected. It can only be "
                "modified if its ID is listed in SCCM_MCP_ALLOWED_COLLECTION_IDS."
            )
        if allow_ids or self._s.allowed_collection_prefixes:
            by_prefix = any(c.name.startswith(p) for p in self._s.allowed_collection_prefixes)
            if not (explicitly_allowed or by_prefix):
                raise ProtectedTargetError(
                    f"Collection {c.collection_id} ({c.name!r}) is outside the configured "
                    "allow-list (SCCM_MCP_ALLOWED_COLLECTION_IDS / _PREFIXES)."
                )

    def check_target_count(self, n: int) -> None:
        if n > self._s.max_targets:
            raise BlastRadiusError(
                f"Operation targets {n} objects; the limit is {self._s.max_targets} "
                "(SCCM_MCP_MAX_TARGETS)."
            )

    # --- rate / concurrency ---
    def check_call_rate(self) -> None:
        now = self._clock()
        while self._calls and now - self._calls[0] >= 60:
            self._calls.popleft()
        if len(self._calls) >= self._s.call_rate_per_minute:
            raise RateLimitError(
                f"More than {self._s.call_rate_per_minute} tool calls in the last minute; "
                "wait and try again (SCCM_MCP_CALL_RATE_PER_MINUTE)."
            )
        self._calls.append(now)

    def _check_rate(self) -> None:
        now = self._clock()
        while self._writes and now - self._writes[0] >= 60:
            self._writes.popleft()
        if len(self._writes) >= self._s.write_rate_per_minute:
            raise RateLimitError(
                f"More than {self._s.write_rate_per_minute} write operations in the last minute."
            )
        self._writes.append(now)

    @asynccontextmanager
    async def write_slot(self) -> AsyncIterator[None]:
        self._check_rate()
        async with self._sem:
            yield
