"""Write-tier tools. All go through ``OperationRunner`` (plan -> confirmation token -> apply)."""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.operations import AddMembers, Membership, RemoveMembers
from sccm_mcp.tools.common import READ_ONLY, CollectionId, Site, register_tool

ResourceIds = Annotated[
    list[int], Field(min_length=1, max_length=200, description="ResourceIDs of the devices.")
]
Token = Annotated[
    str | None, Field(description="confirmation_token from the plan step (single use).")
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
        # verified=False: the request body is not yet confirmed on a live site.
        for fn, prefix, label, hint in (
            (plan, "plan_", f"Plan: {title}", PLAN),
            (apply, "apply_", title, apply_hint),
        ):
            register_tool(
                mcp, ctx, name=prefix + op_cls.name, title=label, annotations=hint, verified=False
            )(fn)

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
