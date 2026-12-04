"""Pluggable authentication strategies for the AdminService."""

from __future__ import annotations

import httpx

from sccm_mcp.auth.negotiate import NegotiateAuth
from sccm_mcp.config import Settings


def build_auth(settings: Settings) -> httpx.Auth | None:
    """Return the ``httpx.Auth`` for the configured strategy (``None`` = no authentication)."""
    if settings.auth == "none":
        return None
    password = settings.password.get_secret_value() if settings.password else None
    return NegotiateAuth(username=settings.username, password=password)


__all__ = ["NegotiateAuth", "build_auth"]
