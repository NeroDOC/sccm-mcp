"""Write operations. Each is a ``WriteOperation`` run by ``OperationRunner`` (plan -> token -> apply).

Live finding: the plural actions (``AddMembershipRules`` / ``DeleteMembershipRules``, a collection
parameter) are rejected by AdminService with HTTP 404 ("ODataParameterReader ... ResourceSet state"),
so one singular ``AddMembershipRule`` / ``DeleteMembershipRule`` call is made per device.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sccm_mcp.client import entities as ent
from sccm_mcp.client.odata import entity_key_path, validate_collection_id, validate_id
from sccm_mcp.context import AppContext
from sccm_mcp.errors import (
    AdminServiceError,
    NotFoundError,
    ProtectedTargetError,
    ValidationFailure,
)
from sccm_mcp.models import Device, StaleDevice
from sccm_mcp.safety.plan import Plan
from sccm_mcp.safety.policy import CollectionRef
from sccm_mcp.safety.tiers import Tier

DEVICE_COLLECTION = 2
_MAX_RELATIONS = 10


class Membership:
    tier = Tier.WRITE
    name: str
    action: str  # AdminService action on SMS_Collection (singular: one rule per call)
    verb: str  # "add" / "remove"
    expect_member: bool  # state each target must be in after a successful apply
    needs_direct_rule: bool = False  # removal only works on direct rules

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
        rules = await ctx.reader.collection_rules(coll.collection_id)
        direct = {
            r.get("ResourceID")
            for r in rules
            if str(r.get("@odata.type", "")).endswith("SMS_CollectionRuleDirect")
        }
        no_rule = [d for d in devices if d.resource_id not in direct]
        warnings: list[str] = []
        if self.needs_direct_rule and no_rule:
            names = ", ".join(f"{d.name} ({d.resource_id})" for d in no_rule)
            raise ValidationFailure(
                f"No direct membership rule in {coll.collection_id} for: {names}. They are not "
                "members, or are members through a query/include rule; this tool only removes "
                "direct rules."
            )
        if not self.needs_direct_rule:
            warnings = [
                f"{d.name} ({d.resource_id}) already has a direct rule."
                for d in devices
                if d.resource_id in direct
            ]
            members = await ctx.reader.members_among(coll.collection_id, params["resource_ids"])
            warnings += [
                f"{d.name} ({d.resource_id}) is already a member through another rule."
                for d in no_rule
                if d.resource_id in members
            ]
        warnings += await self._relation_warnings(coll.collection_id, devices, rules)
        targets = [{"resource_id": d.resource_id, "name": d.name} for d in devices]
        summary = (
            f"{self.verb.capitalize()} {len(targets)} device(s) "
            f"({', '.join(str(d.name) for d in devices)}) "
            f"{'to' if self.verb == 'add' else 'from'} {coll.name!r} ({coll.collection_id}) "
            "as direct members."
        )
        return Plan(self.name, params, targets, summary, warnings)

    async def _relation_warnings(
        self, cid: str, devices: list[Device], rules: list[dict[str, Any]]
    ) -> list[str]:
        """Side effects through other collections (Include/Exclude/limiting relations)."""
        reader = self.ctx.reader
        ids = [d.resource_id for d in devices]
        names = {d.resource_id: d.name for d in devices}
        adding = not self.needs_direct_rule
        out: list[str] = []
        for r in rules:
            if (
                str(r.get("@odata.type", "")).endswith("SMS_CollectionRuleExcludeCollection")
                and adding
            ):
                ex = str(r.get("ExcludeCollectionID", ""))
                stuck = sorted(await reader.members_among(ex, ids)) if ex else []
                if stuck:
                    who = ", ".join(str(names[i]) for i in stuck)
                    out.append(
                        f"{who}: member of {ex}, which this collection excludes - the direct rule will not make it a member."
                    )
        for dep_id, kind in (await reader.collection_dependents(cid))[:_MAX_RELATIONS]:
            label = {1: "is limited to", 2: "includes", 3: "excludes"}.get(kind)
            if label is None:
                continue
            dep = await reader.get_collection(dep_id)
            line = f"Collection {dep.name!r} ({dep_id}) {label} this collection"
            if kind == 3:
                inside = sorted(await reader.members_among(dep_id, ids))
                if inside:
                    who = ", ".join(str(names[i]) for i in inside)
                    line += f"; {who} {'will leave it' if adding else 'may return to it'}"
            out.append(line + ".")
        return out

    async def execute(self, plan: Plan) -> dict[str, Any]:
        cid = plan.params["collection_id"]
        assert self.ctx.write_client is not None  # noqa: S101 - tier checked by the runner
        done: list[int] = []
        for t in plan.targets:
            rule = {
                "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
                "ResourceClassName": "SMS_R_System",
                "ResourceID": t["resource_id"],
                "RuleName": t["name"],
            }
            try:
                await self.ctx.write_client.post(
                    f"wmi/SMS_Collection('{cid}')/AdminService.{self.action}",
                    {"collectionRule": rule},
                )
            except AdminServiceError as exc:
                raise AdminServiceError(
                    f"Done for {done or 'no device'} before failing: {exc}"
                ) from exc
            done.append(t["resource_id"])
        return {"requested": len(done)}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        ids = [t["resource_id"] for t in plan.targets]
        members = await self.ctx.reader.members_among(plan.params["collection_id"], ids)
        ok = sorted(i for i in ids if (i in members) == self.expect_member)
        pending = sorted(set(ids) - set(ok))
        state: dict[str, Any] = {"as_expected": ok, "not_yet": pending}
        if pending:
            state["note"] = (
                "The rule change was accepted, but the site has not re-evaluated the collection "
                "yet; without incremental updates it can stay like this until the next scheduled "
                f"refresh. Run refresh_collection on {plan.params['collection_id']}, then check "
                "the members again."
            )
        return state


class AddMembers(Membership):
    name, action, verb, expect_member = (
        "add_collection_members",
        "AddMembershipRule",
        "add",
        True,
    )


class RemoveMembers(Membership):
    name, action, verb, expect_member = (
        "remove_collection_members",
        "DeleteMembershipRule",
        "remove",
        False,
    )
    needs_direct_rule = True


class RefreshCollection:
    """Ask the site to re-evaluate a collection now (``SMS_Collection.RequestRefresh``)."""

    name = "refresh_collection"
    tier = Tier.WRITE

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    @staticmethod
    def normalize(collection_id: str, include_subcollections: bool = False) -> dict[str, Any]:
        return {
            "collection_id": validate_collection_id(collection_id),
            "include_subcollections": include_subcollections,
        }

    async def plan(self, params: dict[str, Any]) -> Plan:
        coll = await self.ctx.reader.get_collection(params["collection_id"])
        self.ctx.policy.check_collection(
            CollectionRef(coll.collection_id, coll.name or "", coll.is_builtin)
        )
        warnings = (
            ["Also refreshes every collection limited to this one; this can be slow on a big site."]
            if params["include_subcollections"]
            else []
        )
        return Plan(
            self.name,
            params,
            [{"collection_id": coll.collection_id, "name": coll.name}],
            f"Request a membership refresh of {coll.name!r} ({coll.collection_id}).",
            warnings,
        )

    async def execute(self, plan: Plan) -> dict[str, Any]:
        assert self.ctx.write_client is not None  # noqa: S101 - tier checked by the runner
        cid = plan.params["collection_id"]
        await self.ctx.write_client.post(
            f"wmi/SMS_Collection('{cid}')/AdminService.RequestRefresh",
            {"includesubcollections": plan.params["include_subcollections"]},
        )
        return {"requested": True}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        coll = await self.ctx.reader.get_collection(plan.params["collection_id"])
        return {
            "member_count": coll.member_count,
            "last_refresh_time": coll.last_refresh_time,
            "note": "The refresh runs asynchronously; read the collection again in a minute.",
        }


_NAME = re.compile(r"[\w .\-@]{1,128}")  # the charset the OData builder accepts for names
_REFRESH_TYPES = {"manual": 1, "continuous": 4}  # periodic needs a schedule: not offered yet


class CreateCollection:
    """Create an empty device collection (``POST wmi/SMS_Collection``)."""

    name = "create_collection"
    tier = Tier.WRITE

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self._created: str | None = None

    @staticmethod
    def normalize(
        name: str,
        limiting_collection_id: str,
        comment: str | None = None,
        refresh_type: str = "manual",
    ) -> dict[str, Any]:
        name = name.strip()
        if not _NAME.fullmatch(name):
            raise ValidationFailure(
                "Collection name may contain letters, digits, space, '_', '.', '-', '@' "
                "(1-128 characters)."
            )
        if refresh_type not in _REFRESH_TYPES:
            raise ValidationFailure(f"refresh_type must be one of: {', '.join(_REFRESH_TYPES)}.")
        comment = (comment or "").strip()
        if len(comment) > 256 or any(ord(ch) < 32 for ch in comment):
            raise ValidationFailure(
                "comment must be at most 256 characters, without control characters."
            )
        return {
            "name": name,
            "limiting_collection_id": validate_collection_id(limiting_collection_id),
            "comment": comment,
            "refresh_type": refresh_type,
        }

    async def plan(self, params: dict[str, Any]) -> Plan:
        ctx = self.ctx
        limit = await ctx.reader.get_collection(params["limiting_collection_id"])
        if limit.collection_type != DEVICE_COLLECTION:
            raise ValidationFailure(f"Collection {limit.collection_id} is not a device collection.")
        # The new collection must satisfy the same scope rules as any collection we modify.
        ctx.policy.check_collection(CollectionRef("", params["name"]))
        same = await ctx.reader.list_collections(
            name_prefix=params["name"], collection_type=DEVICE_COLLECTION, limit=50
        )
        clash = [c for c in same.items if (c.name or "").lower() == params["name"].lower()]
        if clash:
            raise ValidationFailure(
                f"A device collection named {params['name']!r} already exists ({clash[0].collection_id})."
            )
        warnings = []
        if params["refresh_type"] == "continuous":
            warnings.append("Continuous (incremental) evaluation adds load on the site.")
        target = {
            "name": params["name"],
            "limiting_collection_id": limit.collection_id,
            "limiting_collection_name": limit.name,
        }
        return Plan(
            self.name,
            params,
            [target],
            f"Create the empty device collection {params['name']!r} limited to "
            f"{limit.name!r} ({limit.collection_id}), {params['refresh_type']} refresh.",
            warnings,
        )

    async def execute(self, plan: Plan) -> dict[str, Any]:
        assert self.ctx.write_client is not None  # noqa: S101 - tier checked by the runner
        p = plan.params
        body: dict[str, Any] = {
            "Name": p["name"],
            "CollectionType": DEVICE_COLLECTION,
            "LimitToCollectionID": p["limiting_collection_id"],
            "RefreshType": _REFRESH_TYPES[p["refresh_type"]],
        }
        if p["comment"]:
            body["Comment"] = p["comment"]
        created = await self.ctx.write_client.post("wmi/SMS_Collection", body)
        cid = created.get("CollectionID") if isinstance(created, dict) else None
        if not cid:  # some builds answer with an empty body: find it by its (unique) name
            found = await self.ctx.reader.list_collections(
                name_prefix=p["name"], collection_type=DEVICE_COLLECTION, limit=50
            )
            cid = next(
                (
                    c.collection_id
                    for c in found.items
                    if (c.name or "").lower() == p["name"].lower()
                ),
                None,
            )
        self._created = cid
        return {"collection_id": cid}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        if not self._created:
            return {"note": "Created, but the new CollectionID could not be read back."}
        coll = await self.ctx.reader.get_collection(self._created)
        return {
            "collection_id": coll.collection_id,
            "name": coll.name,
            "limited_to": coll.limiting_collection_id,
            "note": (
                "The collection is empty. To change it with these tools, its ID or name prefix "
                "must be inside the configured allow-list, if one is set."
            ),
        }


class DeleteDevices:
    """Delete device records from the site database (``DELETE wmi/SMS_R_System(<id>)``).

    Verified live by the operator: the route is the WMI instance delete.
    """

    name = "delete_devices"
    tier = Tier.DESTRUCTIVE

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    @staticmethod
    def normalize(resource_ids: list[int], include_active: bool = False) -> dict[str, Any]:
        ids = sorted({validate_id(i) for i in resource_ids})
        if not ids:
            raise ValidationFailure("Provide at least one resource_id.")
        return {"resource_ids": ids, "include_active": include_active}

    async def _in_allowed_scope(self, resource_id: int) -> bool:
        """With an allow-list configured, a device may only go if it sits in an allowed collection."""
        cfg = self.ctx.settings
        if not (cfg.allowed_collection_ids or cfg.allowed_collection_prefixes):
            return True
        for c in await self.ctx.reader.get_device_collections(resource_id):
            try:
                self.ctx.policy.check_collection(
                    CollectionRef(c.collection_id, c.name or "", c.is_builtin)
                )
            except ProtectedTargetError:
                continue
            return True
        return False

    async def plan(self, params: dict[str, Any]) -> Plan:
        ctx = self.ctx
        ctx.policy.check_target_count(len(params["resource_ids"]))  # before any lookups
        devices = [await ctx.reader.get_device(resource_id=i) for i in params["resource_ids"]]
        active = [d for d in devices if d.active]
        if active and not params["include_active"]:
            names = ", ".join(f"{d.name} ({d.resource_id})" for d in active)
            raise ValidationFailure(
                f"Active ConfigMgr clients: {names}. Deleting them is usually pointless (they "
                "register again); pass include_active=true to delete them anyway."
            )
        for d in devices:
            if not await self._in_allowed_scope(d.resource_id):
                raise ProtectedTargetError(
                    f"Device {d.name} ({d.resource_id}) is not a member of any collection in the "
                    "configured allow-list (SCCM_MCP_ALLOWED_COLLECTION_IDS / _PREFIXES)."
                )
        warnings = [
            f"{d.name} ({d.resource_id}) is an active client; it will register again when it next reports."
            for d in active
        ]
        warnings.append(
            "Deleting a device removes its record, inventory and history from the site database "
            "and cannot be undone."
        )
        targets = [
            {
                "resource_id": d.resource_id,
                "name": d.name,
                "has_client": d.has_client,
                "active": d.active,
                "last_logon_user": d.last_logon_user,
                "last_logon_timestamp": d.last_logon_timestamp,
            }
            for d in devices
        ]
        return Plan(
            self.name,
            params,
            targets,
            f"Delete {len(targets)} device record(s) from ConfigMgr: "
            f"{', '.join(str(d.name) for d in devices)}.",
            warnings,
        )

    async def execute(self, plan: Plan) -> dict[str, Any]:
        assert self.ctx.write_client is not None  # noqa: S101 - tier checked by the runner
        done: list[int] = []
        for t in plan.targets:
            try:
                await self.ctx.write_client.delete(entity_key_path(ent.DEVICE, t["resource_id"]))
            except AdminServiceError as exc:
                raise AdminServiceError(
                    f"Deleted {done or 'no device'} before failing on {t['resource_id']}: {exc}"
                ) from exc
            done.append(t["resource_id"])
        return {"requested": len(done)}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        gone: list[int] = []
        still: list[int] = []
        for t in plan.targets:
            try:
                await self.ctx.reader.get_device(resource_id=t["resource_id"])
                still.append(t["resource_id"])
            except NotFoundError:
                gone.append(t["resource_id"])
        return {"deleted": gone, "still_present": still}


_SCAN_LIMIT = 1000  # stale candidates examined per call
_NAMED_SKIPS = 10


class CleanupStaleDevices(DeleteDevices):
    """Delete a batch of ConfigMgr clients not seen for N days. Execution is DeleteDevices'."""

    name = "cleanup_stale_devices"

    @staticmethod
    def normalize(days: int = 90) -> dict[str, Any]:  # type: ignore[override]
        if not 30 <= days <= 3650:
            raise ValidationFailure("days must be between 30 and 3650.")
        return {"days": days}

    async def plan(self, params: dict[str, Any]) -> Plan:
        ctx = self.ctx
        days = params["days"]
        cutoff = datetime.now(UTC) - timedelta(days=days)
        batch: list[tuple[Device, StaleDevice]] = []
        skipped: dict[str, list[str]] = {}
        offset, more = 0, True
        while more and len(batch) < ctx.settings.max_targets and offset < _SCAN_LIMIT:
            page = await ctx.reader.list_stale_devices(days=days, limit=200, offset=offset)
            more = page.truncated
            for found in page.items:
                if len(batch) == ctx.settings.max_targets:
                    more = True
                    break
                offset += 1
                if found.resource_id is None:
                    continue
                label = f"{found.name} ({found.resource_id})"
                # A recent AD logon means the computer is on: the client is broken, not the PC gone.
                if _after(found.last_ad_logon, cutoff):
                    skipped.setdefault("recent Active Directory logon", []).append(label)
                    continue
                if found.active:  # spares a device lookup
                    skipped.setdefault("client marked active", []).append(label)
                    continue
                device = await ctx.reader.get_device(resource_id=found.resource_id)
                if device.active:
                    skipped.setdefault("client marked active", []).append(label)
                elif not await self._in_allowed_scope(device.resource_id):
                    skipped.setdefault("outside the allow-list", []).append(label)
                else:
                    batch.append((device, found))
        warnings = [
            f"Skipped {len(names)}, {why}: {', '.join(names[:_NAMED_SKIPS])}"
            f"{' ...' if len(names) > _NAMED_SKIPS else ''}."
            for why, names in skipped.items()
        ]
        if not batch:
            if more:
                warnings.append(f"Only the first {offset} stale devices were examined.")
            raise ValidationFailure(
                " ".join([f"No device unseen for {days} days can be deleted.", *warnings])
            )
        batch.sort(key=lambda pair: pair[0].resource_id)  # the token hashes the list order
        unchecked = [str(d.name) for d, found in batch if not found.last_ad_logon]
        if unchecked:
            warnings.append(
                "No Active Directory logon data, so that check could not be applied to: "
                f"{', '.join(unchecked)}."
            )
        if more:
            warnings.append(
                f"Only the first {len(batch)} are in this batch; run again for the rest."
            )
        warnings.append(
            "Deleting a device removes its record, inventory and history from the site database "
            "and cannot be undone."
        )
        targets = [
            {
                "resource_id": d.resource_id,
                "name": d.name,
                "last_active": found.last_active,
                "last_ad_logon": found.last_ad_logon,
                "last_logon_user": d.last_logon_user,
            }
            for d, found in batch
        ]
        return Plan(
            self.name,
            params,
            targets,
            f"Delete {len(targets)} device record(s) not seen for {days} days: "
            f"{', '.join(str(d.name) for d, _ in batch)}.",
            warnings,
        )


def _after(timestamp: str | None, cutoff: datetime) -> bool:
    if not timestamp:
        return False
    when = datetime.fromisoformat(timestamp)
    return (when if when.tzinfo else when.replace(tzinfo=UTC)) >= cutoff
