"""delete_devices through the real tools (mocked HTTP)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from sccm_mcp.server import build_context, build_server
from tests.conftest import DEVICE, call, make_settings

RID = DEVICE["ResourceId"]
INACTIVE = {**DEVICE, "Active": 0}
ARGS = {"resource_ids": [RID]}


def serve(tmp_path: Path, **kw: Any) -> Any:
    s = make_settings(
        enable_write=True,
        enable_destructive=True,
        enable_unverified=True,
        audit_log_path=tmp_path / "a.jsonl",
        **kw,
    )
    return build_server(s, ctx=build_context(s))


def device_routes(api: respx.MockRouter, device: dict[str, Any]) -> dict[str, Any]:
    state = {"deleted": False}

    def get(_: Any) -> Any:
        if state["deleted"]:
            return httpx.Response(404, json={})
        return httpx.Response(200, json=device)

    def delete(_: Any) -> Any:
        state["deleted"] = True
        return httpx.Response(204)

    api.get(url__regex=r".*SMS_R_System\(\d+\)").mock(side_effect=get)
    return {
        "state": state,
        "delete": api.delete(url__regex=r".*SMS_R_System\(\d+\)").mock(side_effect=delete),
    }


async def test_delete_flow(tmp_path: Path, api: respx.MockRouter) -> None:
    r = device_routes(api, INACTIVE)
    mcp = serve(tmp_path)
    plan = await call(mcp, "plan_delete_devices", ARGS)
    assert plan["targets"][0]["name"] == "PC-0001" and not r["delete"].called
    assert any("cannot be undone" in w for w in plan["warnings"])
    res = await call(
        mcp,
        "apply_delete_devices",
        {**ARGS, "confirm": True, "confirmation_token": plan["confirmation_token"]},
    )
    assert res["applied"] and res["resulting_state"] == {"deleted": [RID], "still_present": []}
    assert str(r["delete"].calls.last.request.url.path).endswith(f"SMS_R_System({RID})")
    with pytest.raises(ToolError):  # the token is single use
        await call(mcp, "apply_delete_devices", {**ARGS, "confirm": True})


async def test_dry_run_and_missing_confirmation_delete_nothing(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    r = device_routes(api, INACTIVE)
    mcp = serve(tmp_path)
    await call(mcp, "apply_delete_devices", {**ARGS, "dry_run": True})
    with pytest.raises(ToolError, match="confirm"):
        await call(mcp, "apply_delete_devices", ARGS)
    assert not r["delete"].called


async def test_active_clients_refused_unless_included(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    r = device_routes(api, DEVICE)
    mcp = serve(tmp_path)
    with pytest.raises(ToolError, match="Active ConfigMgr clients"):
        await call(mcp, "plan_delete_devices", ARGS)
    plan = await call(mcp, "plan_delete_devices", {**ARGS, "include_active": True})
    assert any("active client" in w for w in plan["warnings"])
    assert not r["delete"].called


async def test_blast_radius_and_allow_list(tmp_path: Path, api: respx.MockRouter) -> None:
    device_routes(api, INACTIVE)
    with pytest.raises(ToolError, match="limit"):
        await call(serve(tmp_path, max_targets=1), "plan_delete_devices", {"resource_ids": [1, 2]})
    api.get(f"/v1.0/Device({RID})/ResourceCollectionMembership").respond(
        json={"value": [{"Collection": {"SiteID": "ABC00001", "CollectionName": "Servers"}}]}
    )
    mcp = serve(tmp_path, allowed_collection_prefixes=["Test"])
    with pytest.raises(ToolError, match="allow-list"):
        await call(mcp, "plan_delete_devices", ARGS)
    api.get(f"/v1.0/Device({RID})/ResourceCollectionMembership").respond(
        json={"value": [{"Collection": {"SiteID": "ABC00002", "CollectionName": "Test - Pilot"}}]}
    )
    plan = await call(mcp, "plan_delete_devices", ARGS)
    assert plan["confirmation_token"]


async def test_tools_hidden_without_destructive_tier_and_unverified(api: respx.MockRouter) -> None:
    async def names(**kw: Any) -> set[str]:
        s = make_settings(**kw)
        return {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}

    assert not any("delete" in n for n in await names(enable_write=True, enable_unverified=True))
    assert not any("delete" in n for n in await names(enable_write=True, enable_destructive=True))
    s = make_settings(enable_write=True, enable_destructive=True, enable_unverified=True)
    tools = {t.name: t for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert {"plan_delete_devices", "apply_delete_devices"} <= set(tools)
    hint = tools["apply_delete_devices"].annotations
    assert hint and hint.destructiveHint is True and hint.readOnlyHint is False
    plan_hint = tools["plan_delete_devices"].annotations
    assert plan_hint and plan_hint.readOnlyHint is True
