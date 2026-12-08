"""Write-tier tools. All go through ``OperationRunner`` (plan -> confirmation token -> apply)."""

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
from sccm_mcp.tools.common import READ_ONLY, CollectionId, Site, register_tool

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

# plan_* changes nothing in ConfigMgr (it only issues a token), hence read-only.
PLAN = READ_ONLY
APPLY_ADD = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
APPLY_REMOVE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
)


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    def membership(
        op_cls: type[Membership], title: str, apply_hint: ToolAnnotations, doc: str
    ) -> None:
        async def plan(
            collection_id: CollectionId, resource_ids: ResourceIds, site: Site = None
        ) -> dict[str, Any]:
            c = ctx.site(site)
            params = op_cls.normalize(collection_id, resource_ids)
            return dataclasses.asdict(await c.runner.plan(op_cls(c), params))

        async def apply(
            collection_id: CollectionId,
            resource_ids: ResourceIds,
            confirm: bool = False,
            confirmation_token: Token = None,
            dry_run: bool = False,
            site: Site = None,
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

        plan.__doc__ = f"Preview: {doc} Changes nothing; returns targets and a confirmation_token."
        apply.__doc__ = (
            f"{doc} Requires confirm=true and the token from plan_{op_cls.name} "
            "(or dry_run=true to preview)."
        )
        for fn, prefix, label, hint in (
            (plan, "plan_", f"Plan: {title}", PLAN),
            (apply, "apply_", title, apply_hint),
        ):
            register_tool(mcp, ctx, name=prefix + op_cls.name, title=label, annotations=hint)(fn)

    membership(
        AddMembers,
        "Add devices to a collection",
        APPLY_ADD,
        "Add devices to a device collection as direct members.",
    )
    membership(
        RemoveMembers,
        "Remove devices from a collection",
        APPLY_REMOVE,
        "Remove devices from a device collection (direct membership rules only).",
    )

    async def plan_refresh(
        collection_id: CollectionId, include_subcollections: IncludeSub = False, site: Site = None
    ) -> dict[str, Any]:
        c = ctx.site(site)
        params = RefreshCollection.normalize(collection_id, include_subcollections)
        return dataclasses.asdict(await c.runner.plan(RefreshCollection(c), params))

    async def apply_refresh(
        collection_id: CollectionId,
        include_subcollections: IncludeSub = False,
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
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

    doc = "Request an immediate membership re-evaluation of a collection."
    plan_refresh.__doc__ = f"Preview: {doc} Changes nothing; returns a confirmation_token."
    apply_refresh.__doc__ = (
        f"{doc} Requires confirm=true and the token from plan_refresh_collection "
        "(or dry_run=true to preview). Evaluation is asynchronous."
    )
    register_tool(
        mcp,
        ctx,
        name="plan_refresh_collection",
        title="Plan: refresh a collection",
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )(plan_refresh)
    register_tool(
        mcp,
        ctx,
        name="apply_refresh_collection",
        title="Refresh a collection",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )(apply_refresh)

    async def plan_create(
        name: CollectionName,
        limiting_collection_id: CollectionId,
        comment: Comment = None,
        refresh_type: RefreshKind = "manual",
        site: Site = None,
    ) -> dict[str, Any]:
        c = ctx.site(site)
        params = CreateCollection.normalize(name, limiting_collection_id, comment, refresh_type)
        return dataclasses.asdict(await c.runner.plan(CreateCollection(c), params))

    async def apply_create(
        name: CollectionName,
        limiting_collection_id: CollectionId,
        comment: Comment = None,
        refresh_type: RefreshKind = "manual",
        confirm: bool = False,
        confirmation_token: Token = None,
        dry_run: bool = False,
        site: Site = None,
    ) -> dict[str, Any]:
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

    doc = "Create an empty device collection limited to an existing device collection."
    plan_create.__doc__ = f"Preview: {doc} Changes nothing; returns a confirmation_token."
    apply_create.__doc__ = (
        f"{doc} Requires confirm=true and the token from plan_create_collection "
        "(or dry_run=true to preview). Add members afterwards with the membership tools."
    )
    register_tool(
        mcp,
        ctx,
        name="plan_create_collection",
        title="Plan: create a device collection",
        verified=False,  # POST accepted by a live site, but no account with Create rights yet
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )(plan_create)
    register_tool(
        mcp,
        ctx,
        name="apply_create_collection",
        title="Create a device collection",
        verified=False,
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        ),
    )(apply_create)
