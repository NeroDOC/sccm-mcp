"""Read-only client. It structurally exposes ``get`` and nothing else."""

from __future__ import annotations

from typing import Any

from sccm_mcp.client.http import HttpCore, build_httpx_client
from sccm_mcp.config import Settings


class ReadClient:
    """GET-only. No ``post``/``put``/``patch``/``delete`` exist, and the underlying httpx client
    additionally rejects non-GET requests with a request hook (defence in depth)."""

    __slots__ = ("_core",)

    def __init__(self, core: HttpCore) -> None:
        self._core = core

    @classmethod
    def from_settings(cls, settings: Settings) -> ReadClient:
        client = build_httpx_client(settings, get_only=True)
        return cls(HttpCore(client, get_only=True, max_retries=settings.max_retries))

    async def get(self, path: str, params: dict[str, str] | None = None) -> Any:
        return await self._core.request("GET", path, params=params)

    async def aclose(self) -> None:
        await self._core.aclose()
