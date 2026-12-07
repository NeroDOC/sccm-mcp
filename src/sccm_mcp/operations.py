"""Write operations. Each is a ``WriteOperation`` run by ``OperationRunner`` (plan -> token -> apply).

UNVERIFIED against a live site: the request body below follows ``$metadata``
(``SMS_Collection.AddMembershipRules`` / ``DeleteMembershipRules`` taking ``SMS_CollectionRuleDirect``
rules) and a community example, so the tools that use it are gated by SCCM_MCP_ENABLE_UNVERIFIED.
"""

from __future__ import annotations

from typing import Any

from sccm_mcp.client.odata import validate_collection_id, validate_id
from sccm_mcp.context import AppContext
from sccm_mcp.errors import ValidationFailure
from sccm_mcp.safety.plan import Plan
from sccm_mcp.safety.policy import CollectionRef
from sccm_mcp.safety.tiers import Tier

DEVICE_COLLECTION = 2


class Membership:
    tier = Tier.WRITE
    name: str
    action: str  # AdminService action on SMS_Collection
    verb: str  # "add" / "remove"
    expect_member: bool  # state each target must be in after a successful apply

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    @staticmethod
    def normalize(collection_id: str, resource_ids: list[int]) -> dict[str, Any]:
        ids = sorted({validate_id(i) for i in resource_ids})
        if not ids:
            raise ValidationFailure("Provide at least one resource_id.")
        return {"collection_id": validate_collection_id(collection_id), "resource_ids": ids}

    async def plan(self, params: dict[str, Any]) -> Plan:
        ctx = self.ctx
        ctx.policy.check_target_count(len(params["resource_ids"]))  # before any lookups
        coll = await ctx.reader.get_collection(params["collection_id"])
        if coll.collection_type != DEVICE_COLLECTION:
            raise ValidationFailure(f"Collection {coll.collection_id} is not a device collection.")
        ctx.policy.check_collection(
            CollectionRef(coll.collection_id, coll.name or "", coll.is_builtin)
        )
        devices = [await ctx.reader.get_device(resource_id=i) for i in params["resource_ids"]]
        members = await ctx.reader.members_among(coll.collection_id, params["resource_ids"])
        warnings = [
            f"{d.name} ({d.resource_id}) is {'already' if self.expect_member else 'not'} a member."
            for d in devices
            if (d.resource_id in members) == self.expect_member
        ]
        targets = [{"resource_id": d.resource_id, "name": d.name} for d in devices]
        summary = (
            f"{self.verb.capitalize()} {len(targets)} device(s) "
            f"{'to' if self.verb == 'add' else 'from'} {coll.name!r} ({coll.collection_id}) "
            "as direct members."
        )
        return Plan(self.name, params, targets, summary, warnings)

    async def execute(self, plan: Plan) -> dict[str, Any]:
        cid = plan.params["collection_id"]
        rules = [
            {
                "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
                "ResourceClassName": "SMS_R_System",
                "ResourceID": t["resource_id"],
                "RuleName": t["name"],
            }
            for t in plan.targets
        ]
        assert self.ctx.write_client is not None  # noqa: S101 - tier checked by the runner
        await self.ctx.write_client.post(
            f"wmi/SMS_Collection('{cid}')/AdminService.{self.action}", {"collectionRules": rules}
        )
        return {"requested": len(rules)}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        ids = [t["resource_id"] for t in plan.targets]
        members = await self.ctx.reader.members_among(plan.params["collection_id"], ids)
        ok = sorted(i for i in ids if (i in members) == self.expect_member)
        return {
            "as_expected": ok,
            "not_yet": sorted(set(ids) - set(ok)),
            "note": "Membership is evaluated by the site; 'not_yet' may be a delay.",
        }


class AddMembers(Membership):
    name, action, verb, expect_member = (
        "add_collection_members",
        "AddMembershipRules",
        "add",
        True,
    )


class RemoveMembers(Membership):
    name, action, verb, expect_member = (
        "remove_collection_members",
        "DeleteMembershipRules",
        "remove",
        False,
    )
