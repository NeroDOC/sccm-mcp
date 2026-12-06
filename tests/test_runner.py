"""End-to-end plan -> apply flow against mocked HTTP, using a test-only write operation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import respx

from sccm_mcp.errors import (
    BlastRadiusError,
    ConfirmationRequired,
    InvalidTokenError,
    ProtectedTargetError,
    TierDisabledError,
)
from sccm_mcp.safety.plan import Plan
from sccm_mcp.safety.policy import CollectionRef
from sccm_mcp.safety.tiers import Tier
from sccm_mcp.server import build_context
from tests.conftest import make_settings


class AddMembers:
    """Fake operation: POSTs one rule per device, reads back the member count."""

    name = "test_add_members"
    tier = Tier.WRITE

    def __init__(self, ctx: Any, coll: CollectionRef) -> None:
        self.ctx, self.coll = ctx, coll

    async def plan(self, params: dict[str, Any]) -> Plan:
        self.ctx.policy.check_collection(self.coll)
        return Plan(
            self.name,
            params,
            [{"device": d} for d in params["devices"]],
            f"Add {len(params['devices'])} device(s) to {self.coll.name}",
        )

    async def execute(self, plan: Plan) -> dict[str, Any]:
        for t in plan.targets:
            await self.ctx.write_client.post(
                "wmi/SMS_Collection('P0100012')/AdminService.AddMembershipRule", {"id": t["device"]}
            )
        return {"added": len(plan.targets)}

    async def verify(self, plan: Plan) -> dict[str, Any]:
        state: dict[str, Any] = await self.ctx.read_client.get("wmi/SMS_Collection('P0100012')")
        return state


@pytest.fixture
def wctx(tmp_path: Path) -> Any:
    return build_context(
        make_settings(enable_write=True, max_targets=2, audit_log_path=tmp_path / "a.jsonl")
    )


@pytest.fixture
def mocks(api: respx.MockRouter) -> dict[str, respx.Route]:
    return {
        "post": api.post(url__regex=r".*AddMembershipRule").respond(json={}),
        "get": api.get("/wmi/SMS_Collection('P0100012')").respond(json={"MemberCount": 2}),
    }


COLL = CollectionRef("P0100012", "Test - Pilot", False)
P = {"devices": [1, 2]}


async def test_full_flow(wctx: Any, mocks: dict[str, respx.Route], tmp_path: Path) -> None:
    op = AddMembers(wctx, COLL)
    plan = await wctx.runner.plan(op, P)
    assert plan.confirmation_token and plan.expires_in_seconds == 300 and len(plan.targets) == 2
    assert mocks["post"].call_count == 0  # planning changed nothing

    res = await wctx.runner.apply(
        op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=False
    )
    assert res.applied and res.outcome == {"added": 2} and res.resulting_state == {"MemberCount": 2}
    assert mocks["post"].call_count == 2

    events = [json.loads(line)["event"] for line in (tmp_path / "a.jsonl").read_text().splitlines()]
    assert events == ["plan", "apply_start", "apply_done"]
    with pytest.raises(InvalidTokenError):  # replay
        await wctx.runner.apply(
            op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=False
        )
    assert mocks["post"].call_count == 2


async def test_no_write_without_valid_token(wctx: Any, mocks: dict[str, respx.Route]) -> None:
    op = AddMembers(wctx, COLL)
    plan = await wctx.runner.plan(op, P)
    for kw in (
        {"confirm": False, "confirmation_token": plan.confirmation_token},
        {"confirm": True, "confirmation_token": None},
    ):
        with pytest.raises(ConfirmationRequired):
            await wctx.runner.apply(op, P, dry_run=False, **kw)
    with pytest.raises(InvalidTokenError):
        await wctx.runner.apply(
            op, P, confirm=True, confirmation_token="forged.token", dry_run=False
        )
    with pytest.raises(InvalidTokenError):  # parameters changed after planning
        await wctx.runner.apply(
            op,
            {"devices": [1, 3]},
            confirm=True,
            confirmation_token=plan.confirmation_token,
            dry_run=False,
        )
    assert mocks["post"].call_count == 0


async def test_dry_run_never_writes_or_consumes_token(
    wctx: Any, mocks: dict[str, respx.Route]
) -> None:
    op = AddMembers(wctx, COLL)
    plan = await wctx.runner.plan(op, P)
    res = await wctx.runner.apply(
        op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=True
    )
    assert res.dry_run and not res.applied and mocks["post"].call_count == 0
    await wctx.runner.apply(
        op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=False
    )


async def test_protected_collection_refused_at_plan(
    wctx: Any, mocks: dict[str, respx.Route]
) -> None:
    op = AddMembers(wctx, CollectionRef("SMS00001", "All Systems"))
    with pytest.raises(ProtectedTargetError):
        await wctx.runner.plan(op, P)
    with pytest.raises(ProtectedTargetError):
        await wctx.runner.apply(op, P, confirm=True, confirmation_token="x.y", dry_run=False)
    assert mocks["post"].call_count == 0


async def test_blast_radius_refused(wctx: Any, mocks: dict[str, respx.Route]) -> None:
    with pytest.raises(BlastRadiusError):
        await wctx.runner.plan(AddMembers(wctx, COLL), {"devices": [1, 2, 3]})


async def test_tier_disabled_refuses_operation() -> None:
    ctx = build_context(make_settings())  # read only
    with pytest.raises(TierDisabledError):
        await ctx.runner.plan(AddMembers(ctx, COLL), P)


async def test_failure_is_audited_and_token_consumed(
    wctx: Any, api: respx.MockRouter, tmp_path: Path
) -> None:
    api.post(url__regex=r".*AddMembershipRule").respond(500)
    op = AddMembers(wctx, COLL)
    plan = await wctx.runner.plan(op, P)
    with pytest.raises(Exception, match="HTTP 500"):
        await wctx.runner.apply(
            op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=False
        )
    last = json.loads((tmp_path / "a.jsonl").read_text().splitlines()[-1])
    assert last["event"] == "apply_failed"
    with pytest.raises(InvalidTokenError):
        await wctx.runner.apply(
            op, P, confirm=True, confirmation_token=plan.confirmation_token, dry_run=False
        )
