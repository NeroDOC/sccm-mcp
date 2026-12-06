"""Write client. Only constructed when the write tier is enabled (see ``server.build_context``).

It never retries (a retried POST could apply a change twice) and is the single place in the code
base that can send a non-GET request.
"""

from __future__ import annotations

from typing import Any

from sccm_mcp.client.http import HttpCore, build_httpx_client
from sccm_mcp.config import Settings
from sccm_mcp.errors import TierDisabledError


class WriteClient:
    __slots__ = ("_core",)

    def __init__(self, core: HttpCore) -> None:
        self._core = core

    @classmethod
    def from_settings(cls, settings: Settings) -> WriteClient:
        if not settings.enable_write:
            raise TierDisabledError("The write tier is not enabled (SCCM_MCP_ENABLE_WRITE).")
        client = build_httpx_client(settings, get_only=False)
        return cls(HttpCore(client, get_only=False, max_retries=0))

    async def post(self, path: str, json: Any) -> Any:
        return await self._core.request("POST", path, json=json)

    async def patch(self, path: str, json: Any) -> Any:
        return await self._core.request("PATCH", path, json=json)

    async def delete(self, path: str) -> Any:
        return await self._core.request("DELETE", path)

    async def aclose(self) -> None:
        await self._core.aclose()
