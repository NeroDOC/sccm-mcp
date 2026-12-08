"""Destructive-tier tools. Two steps in one tool (plan, then apply with the token), via ``OperationRunner``."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.operations import DeleteDevices
from sccm_mcp.tools.common import Site, register_tool, resolve_device_ids, two_step

DeleteIds = Annotated[
    list[int] | None,
    Field(min_length=1, max_length=200, description="ResourceIDs of the devices to delete."),
]
DeleteNames = Annotated[
    list[str] | None,
    Field(
        min_length=1,
        max_length=200,
        description="Exact names of the devices to delete, instead of resource_ids "
        "(clearer in approval dialogs).",
    ),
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
        resource_ids: DeleteIds = None,
        device_names: DeleteNames = None,
        include_active: IncludeActive = False,
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Pass devices as device_names (exact host names, preferred: readable in approval dialogs) or resource_ids. Delete device records from ConfigMgr (inventory and history go with them; irreversible), in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        c = ctx.site(site)
        ids = await resolve_device_ids(c, resource_ids, device_names)
        params = DeleteDevices.normalize(ids, include_active)
        return await two_step(c.runner, DeleteDevices(c), params, confirmation_token)
