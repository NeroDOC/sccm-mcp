"""Write-tier tools. All go through ``OperationRunner`` (plan -> confirmation token -> apply).

Every tool is declared with a literal name, title, annotations and docstring on purpose: static
analysers (and readers) can see exactly what each tool is without running the server.
"""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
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
from sccm_mcp.tools.common import CollectionId, Site, register_tool

ResourceIds = Annotated[
    list[int], Field(min_length=1, max_length=200, description="ResourceIDs of the devices.")
]
Token = Annotated[
    str | None, Field(description="confirmation_token from the plan step (single use).")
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


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    async def plan_members(
        op_cls: type[Membership], collection_id: str, resource_ids: list[int], site: str | None
    ) -> dict[str, Any]:
        c = ctx.site(site)
        params = op_cls.normalize(collection_id, resource_ids)
        return dataclasses.asdict(await c.runner.plan(op_cls(c), params))

    async def apply_members(
        op_cls: type[Membership],
        collection_id: str,
        resource_ids: list[int],
        confirm: bool,
        confirmation_token: str | None,
        dry_run: bool,
        site: str | None,
    ) -> dict[str, Any]:
        c = ctx.site(site)
        params = op_cls.normalize(collection_id, resource_ids)
        result = await c.runner.apply(
            op_cls(c),
            params,
            confirm=confirm,
            confirmation_token=confirmation_token,
            dry_run=dry_run,
        )
        return dataclasses.asdict(result)

    @register_tool(
        mcp,
        ctx,
        name="plan_add_collection_members",
        title="Plan: add devices to a collection",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def plan_add_collection_members(
        collection_id: CollectionId, resource_ids: ResourceIds, site: Site = None
    ) -> dict[str, Any]:
        """Preview: add devices to a device collection as direct members. Changes nothing; returns targets and a confirmation_token."""
        return await plan_members(AddMembers, collection_id, resource_ids, site)

    @register_tool(
        mcp,
        ctx,
        name="apply_add_collection_members",
        title="Add devices to a collection",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def apply_add_collection_members(
        collection_id: CollectionId,
        resource_ids: ResourceIds,
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
        """Add devices to a device collection as direct members. Requires confirm=true and the token from plan_add_collection_members (or dry_run=true to preview)."""
        return await apply_members(
            AddMembers, collection_id, resource_ids, confirm, confirmation_token, dry_run, site
        )

    @register_tool(
        mcp,
        ctx,
        name="plan_remove_collection_members",
        title="Plan: remove devices from a collection",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def plan_remove_collection_members(
        collection_id: CollectionId, resource_ids: ResourceIds, site: Site = None
    ) -> dict[str, Any]:
        """Preview: remove devices from a device collection (direct membership rules only). Changes nothing; returns targets and a confirmation_token."""
        return await plan_members(RemoveMembers, collection_id, resource_ids, site)

    @register_tool(
        mcp,
        ctx,
        name="apply_remove_collection_members",
        title="Remove devices from a collection",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
        ),
    )
    async def apply_remove_collection_members(
        collection_id: CollectionId,
        resource_ids: ResourceIds,
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
        """Remove devices from a device collection (direct membership rules only). Requires confirm=true and the token from plan_remove_collection_members (or dry_run=true to preview)."""
        return await apply_members(
            RemoveMembers, collection_id, resource_ids, confirm, confirmation_token, dry_run, site
        )

    @register_tool(
        mcp,
        ctx,
        name="plan_refresh_collection",
        title="Plan: refresh a collection",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def plan_refresh_collection(
        collection_id: CollectionId, include_subcollections: IncludeSub = False, site: Site = None
    ) -> dict[str, Any]:
        """Preview: request an immediate membership re-evaluation of a collection. Changes nothing; returns a confirmation_token."""
        c = ctx.site(site)
        params = RefreshCollection.normalize(collection_id, include_subcollections)
        return dataclasses.asdict(await c.runner.plan(RefreshCollection(c), params))

    @register_tool(
        mcp,
        ctx,
        name="apply_refresh_collection",
        title="Refresh a collection",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def apply_refresh_collection(
        collection_id: CollectionId,
        include_subcollections: IncludeSub = False,
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
        """Request an immediate membership re-evaluation of a collection. Requires confirm=true and the token from plan_refresh_collection (or dry_run=true to preview). Evaluation is asynchronous."""
        c = ctx.site(site)
        params = RefreshCollection.normalize(collection_id, include_subcollections)
        result = await c.runner.apply(
            RefreshCollection(c),
            params,
            confirm=confirm,
            confirmation_token=confirmation_token,
            dry_run=dry_run,
        )
        return dataclasses.asdict(result)

    @register_tool(
        mcp,
        ctx,
        name="plan_create_collection",
        title="Plan: create a device collection",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        verified=False,  # POST accepted by a live site, but no account with Create rights yet
    )
    async def plan_create_collection(
        name: CollectionName,
        limiting_collection_id: CollectionId,
        comment: Comment = None,
        refresh_type: RefreshKind = "manual",
        site: Site = None,
    ) -> dict[str, Any]:
        """Preview: create an empty device collection limited to an existing device collection. Changes nothing; returns a confirmation_token."""
        c = ctx.site(site)
        params = CreateCollection.normalize(name, limiting_collection_id, comment, refresh_type)
        return dataclasses.asdict(await c.runner.plan(CreateCollection(c), params))

    @register_tool(
        mcp,
        ctx,
        name="apply_create_collection",
        title="Create a device collection",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        ),
        verified=False,
    )
    async def apply_create_collection(
        name: CollectionName,
        limiting_collection_id: CollectionId,
        comment: Comment = None,
        refresh_type: RefreshKind = "manual",
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
        """Create an empty device collection limited to an existing device collection. Requires confirm=true and the token from plan_create_collection (or dry_run=true to preview). Add members afterwards with the membership tools."""
        c = ctx.site(site)
        params = CreateCollection.normalize(name, limiting_collection_id, comment, refresh_type)
        result = await c.runner.apply(
            CreateCollection(c),
            params,
            confirm=confirm,
            confirmation_token=confirmation_token,
            dry_run=dry_run,
        )
        return dataclasses.asdict(result)
