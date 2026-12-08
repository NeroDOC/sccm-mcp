"""Destructive-tier tools. Two steps in one tool (plan, then apply with the token), via ``OperationRunner``."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.operations import DeleteDevices
from sccm_mcp.tools.common import Site, register_tool, two_step

DeleteIds = Annotated[
    list[int],
    Field(min_length=1, max_length=200, description="ResourceIDs of the devices to delete."),
]
IncludeActive = Annotated[
    bool,
    Field(description="Also delete devices whose ConfigMgr client is active (default: refuse)."),
]
Token = Annotated[
    str | None,
    Field(
        description="Omit to get a plan and a token; pass that token (with the same other "
        "parameters) to apply the change. Single use."
    ),
]


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    @register_tool(
        mcp,
        ctx,
        name="delete_devices",
        title="Delete devices",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
        ),
        verified=False,  # WMI instance delete; no live deletion observed yet
    )
    async def delete_devices(
        resource_ids: DeleteIds,
        include_active: IncludeActive = False,
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Delete device records from ConfigMgr (inventory and history go with them; irreversible), in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        c = ctx.site(site)
        params = DeleteDevices.normalize(resource_ids, include_active)
        return await two_step(c.runner, DeleteDevices(c), params, confirmation_token)
