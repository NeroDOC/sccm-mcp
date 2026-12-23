"""Write-tier tools. Each is one tool with two steps, run by ``OperationRunner``.

Call without ``confirmation_token`` to get a plan (nothing changes) and a single-use token; call
again with the same parameters and the token to apply. Every tool is declared with a literal name,
title, annotations and docstring on purpose, so static analysers can see exactly what it is.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.operations import (
    AddMembers,
    CreateCollection,
    Membership,
    RefreshCollection,
    RemoveMembers,
)
from sccm_mcp.tools.common import (
    CollectionId,
    Site,
    register_tool,
    resolve_device_ids,
    two_step,
)

ResourceIds = Annotated[
    list[int] | None,
    Field(min_length=1, max_length=200, description="ResourceIDs of the devices."),
]
DeviceNames = Annotated[
    list[str] | None,
    Field(
        min_length=1,
        max_length=200,
        description="Exact device names, instead of resource_ids (clearer in approval dialogs).",
    ),
]
Token = Annotated[
    str | None,
    Field(
        description="Omit to get a plan and a token; pass that token (with the same other "
        "parameters) to apply the change. Single use."
    ),
]
CollectionName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        description="Name of the new device collection (letters, digits, space, _ . - @).",
    ),
]
Comment = Annotated[str | None, Field(max_length=256, description="Optional description.")]
RefreshKind = Literal["manual", "continuous"]
IncludeSub = Annotated[
    bool, Field(description="Also refresh collections limited to this one (can be slow).")
]


def register(mcp: MCPServer[Any], ctx: AppContext) -> None:
    async def members(
        op_cls: type[Membership],
        collection_id: str,
        resource_ids: list[int] | None,
        device_names: list[str] | None,
        token: str | None,
        site: str | None,
    ) -> dict[str, Any]:
        c = ctx.site(site)
        ids = await resolve_device_ids(c, resource_ids, device_names)
        params = op_cls.normalize(collection_id, ids)
        return await two_step(c.runner, op_cls(c), params, token)

    @register_tool(
        mcp,
        ctx,
        name="add_collection_members",
        title="Add devices to a collection",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def add_collection_members(
        collection_id: CollectionId,
        resource_ids: ResourceIds = None,
        device_names: DeviceNames = None,
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Pass devices as device_names (exact host names, preferred: readable in approval dialogs) or resource_ids. Add devices to a device collection as direct members, in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        return await members(
            AddMembers, collection_id, resource_ids, device_names, confirmation_token, site
        )

    @register_tool(
        mcp,
        ctx,
        name="remove_collection_members",
        title="Remove devices from a collection",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
        ),
    )
    async def remove_collection_members(
        collection_id: CollectionId,
        resource_ids: ResourceIds = None,
        device_names: DeviceNames = None,
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Pass devices as device_names (exact host names, preferred: readable in approval dialogs) or resource_ids. Remove devices from a device collection (direct membership rules only), in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        return await members(
            RemoveMembers, collection_id, resource_ids, device_names, confirmation_token, site
        )

    @register_tool(
        mcp,
        ctx,
        name="refresh_collection",
        title="Refresh a collection",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def refresh_collection(
        collection_id: CollectionId,
        include_subcollections: IncludeSub = False,
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Request an immediate membership re-evaluation of a collection (asynchronous), in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        c = ctx.site(site)
        params = RefreshCollection.normalize(collection_id, include_subcollections)
        return await two_step(c.runner, RefreshCollection(c), params, confirmation_token)

    @register_tool(
        mcp,
        ctx,
        name="create_collection",
        title="Create a device collection",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        ),
        verified=False,  # POST accepted by a live site, but no account with Create rights yet
    )
    async def create_collection(
        name: CollectionName,
        limiting_collection_id: CollectionId,
        comment: Comment = None,
        refresh_type: RefreshKind = "manual",
        confirmation_token: Token = None,
        site: Site = None,
    ) -> dict[str, Any]:
        """Create an empty device collection limited to an existing device collection, in two steps: call without confirmation_token to get a plan (nothing changes) and a token, then call again with the same parameters and the token to apply."""
        c = ctx.site(site)
        params = CreateCollection.normalize(name, limiting_collection_id, comment, refresh_type)
        return await two_step(c.runner, CreateCollection(c), params, confirmation_token)
