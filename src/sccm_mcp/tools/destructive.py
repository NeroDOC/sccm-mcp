"""Destructive-tier tools. Everything goes through ``OperationRunner`` (plan -> token -> apply)."""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.operations import DeleteDevices
from sccm_mcp.tools.common import Site, register_tool

DeleteIds = Annotated[
    list[int],
    Field(min_length=1, max_length=200, description="ResourceIDs of the devices to delete."),
]
IncludeActive = Annotated[
    bool,
    Field(description="Also delete devices whose ConfigMgr client is active (default: refuse)."),
]
Token = Annotated[
    str | None, Field(description="confirmation_token from the plan step (single use).")
]


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    @register_tool(
        mcp,
        ctx,
        name="plan_delete_devices",
        title="Plan: delete devices",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        verified=False,
    )
    async def plan_delete_devices(
        resource_ids: DeleteIds, include_active: IncludeActive = False, site: Site = None
    ) -> dict[str, Any]:
        """Preview: delete device records from ConfigMgr (inventory and history go with them; irreversible). Changes nothing; returns targets and a confirmation_token."""
        c = ctx.site(site)
        params = DeleteDevices.normalize(resource_ids, include_active)
        return dataclasses.asdict(await c.runner.plan(DeleteDevices(c), params))

    @register_tool(
        mcp,
        ctx,
        name="apply_delete_devices",
        title="Delete devices",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
        ),
        verified=False,  # WMI instance delete; no live deletion observed yet
    )
    async def apply_delete_devices(
        resource_ids: DeleteIds,
        include_active: IncludeActive = False,
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
        """Delete device records from ConfigMgr (inventory and history go with them; irreversible). Requires confirm=true and the token from plan_delete_devices (or dry_run=true to preview)."""
        c = ctx.site(site)
        params = DeleteDevices.normalize(resource_ids, include_active)
        result = await c.runner.apply(
            DeleteDevices(c),
            params,
            confirm=confirm,
            confirmation_token=confirmation_token,
            dry_run=dry_run,
        )
        return dataclasses.asdict(result)
