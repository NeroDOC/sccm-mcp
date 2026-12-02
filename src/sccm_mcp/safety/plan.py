"""Plan / confirmation-token lifecycle.

A *plan* describes exactly what an operation would do. Its SHA-256 hash covers the tool name, the
parameters and the resolved targets. ``issue`` returns a short-lived, single-use token bound to
that hash (HMAC with an in-memory key, so tokens die with the process). At apply time the plan is
rebuilt from scratch and ``redeem`` only succeeds if the rebuilt plan hashes identically - so a
changed parameter, a changed world, a replayed or a forged token are all refused.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sccm_mcp.errors import ExpiredTokenError, InvalidTokenError

_MAX_OUTSTANDING = 256


def canonical_hash(tool: str, params: dict[str, Any], targets: list[dict[str, Any]]) -> str:
    blob = json.dumps(
        {"tool": tool, "params": params, "targets": targets},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        ensure_ascii=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass(frozen=True)
class Plan:
    tool: str
    params: dict[str, Any]
    targets: list[dict[str, Any]]
    summary: str
    warnings: list[str] = field(default_factory=list)

    @property
    def plan_hash(self) -> str:
        return canonical_hash(self.tool, self.params, self.targets)


@dataclass(frozen=True)
class IssuedToken:
    token: str
    expires_in_seconds: int


class PlanService:
    def __init__(
        self,
        ttl_seconds: int = 300,
        clock: Callable[[], float] = time.monotonic,
        key: bytes | None = None,
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._key = key or os.urandom(32)
        self._outstanding: dict[str, tuple[str, float]] = {}  # nonce -> (plan_hash, expires)

    def _mac(self, nonce: str, plan_hash: str) -> str:
        digest = hmac.new(self._key, f"{nonce}:{plan_hash}".encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def _purge(self) -> None:
        now = self._clock()
        for n in [n for n, (_, exp) in self._outstanding.items() if exp <= now]:
            del self._outstanding[n]

    def issue(self, plan: Plan) -> IssuedToken:
        self._purge()
        if len(self._outstanding) >= _MAX_OUTSTANDING:
            oldest = min(self._outstanding, key=lambda n: self._outstanding[n][1])
            del self._outstanding[oldest]
        nonce = secrets.token_urlsafe(16)
        self._outstanding[nonce] = (plan.plan_hash, self._clock() + self._ttl)
        return IssuedToken(f"{nonce}.{self._mac(nonce, plan.plan_hash)}", self._ttl)

    def redeem(self, plan: Plan, token: str) -> None:
        """Validate and consume ``token`` for ``plan``. Raises ``InvalidTokenError`` otherwise."""
        nonce, _, mac = token.partition(".")
        entry = self._outstanding.get(nonce)
        if entry is None or not mac:
            raise InvalidTokenError(
                "Unknown or already used confirmation token. Request a new plan."
            )
        bound_hash, expires = entry
        if not hmac.compare_digest(mac, self._mac(nonce, bound_hash)):
            raise InvalidTokenError("Confirmation token is invalid.")
        if self._clock() >= expires:
            del self._outstanding[nonce]
            raise ExpiredTokenError("Confirmation token has expired. Request a new plan.")
        if not hmac.compare_digest(bound_hash, plan.plan_hash):
            raise InvalidTokenError(
                "The plan changed since the token was issued (different parameters or the "
                "targets changed). Request a new plan and review it."
            )
        del self._outstanding[nonce]  # single use
