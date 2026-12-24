"""delete_devices through the real tools (mocked HTTP)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from sccm_mcp import demo
from sccm_mcp.config import Settings
from sccm_mcp.server import build_context, build_server
from tests.conftest import DEVICE, call, make_settings

RID = DEVICE["ResourceId"]
INACTIVE = {**DEVICE, "Active": 0}
ARGS = {"resource_ids": [RID]}


def serve(tmp_path: Path, **kw: Any) -> Any:
    s = make_settings(
        enable_write=True,
        enable_destructive=True,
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
    plan = await call(mcp, "delete_devices", ARGS)
    assert plan["targets"][0]["name"] == "PC-0001" and not r["delete"].called
    assert any("cannot be undone" in w for w in plan["warnings"])
    res = await call(
        mcp,
        "delete_devices",
        {**ARGS, "confirmation_token": plan["confirmation_token"]},
    )
    assert res["applied"] and res["resulting_state"] == {"deleted": [RID], "still_present": []}
    assert str(r["delete"].calls.last.request.url.path).endswith(f"SMS_R_System({RID})")
    with pytest.raises(ToolError):  # the token is single use
        await call(mcp, "delete_devices", {**ARGS, "confirm": True})


async def test_no_token_or_forged_token_deletes_nothing(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    r = device_routes(api, INACTIVE)
    mcp = serve(tmp_path)
    res = await call(mcp, "delete_devices", ARGS)
    assert res["status"] == "planned" and res["confirmation_token"]
    with pytest.raises(ToolError):
        await call(mcp, "delete_devices", {**ARGS, "confirmation_token": "forged.token"})
    assert not r["delete"].called


async def test_active_clients_refused_unless_included(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    r = device_routes(api, DEVICE)
    mcp = serve(tmp_path)
    with pytest.raises(ToolError, match="Active ConfigMgr clients"):
        await call(mcp, "delete_devices", ARGS)
    plan = await call(mcp, "delete_devices", {**ARGS, "include_active": True})
    assert any("active client" in w for w in plan["warnings"])
    assert not r["delete"].called


async def test_blast_radius_and_allow_list(tmp_path: Path, api: respx.MockRouter) -> None:
    device_routes(api, INACTIVE)
    with pytest.raises(ToolError, match="limit"):
        await call(serve(tmp_path, max_targets=1), "delete_devices", {"resource_ids": [1, 2]})
    api.get(f"/v1.0/Device({RID})/ResourceCollectionMembership").respond(
        json={"value": [{"Collection": {"SiteID": "ABC00001", "CollectionName": "Servers"}}]}
    )
    mcp = serve(tmp_path, allowed_collection_prefixes=["Test"])
    with pytest.raises(ToolError, match="allow-list"):
        await call(mcp, "delete_devices", ARGS)
    api.get(f"/v1.0/Device({RID})/ResourceCollectionMembership").respond(
        json={"value": [{"Collection": {"SiteID": "ABC00002", "CollectionName": "Test - Pilot"}}]}
    )
    plan = await call(mcp, "delete_devices", ARGS)
    assert plan["confirmation_token"]


async def test_tools_hidden_without_destructive_tier(api: respx.MockRouter) -> None:
    async def names(**kw: Any) -> set[str]:
        s = make_settings(**kw)
        return {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}

    assert not any("delete" in n for n in await names(enable_write=True))
    s = make_settings(enable_write=True, enable_destructive=True)
    tools = {t.name: t for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert "delete_devices" in tools
    hint = tools["delete_devices"].annotations
    assert hint and hint.destructive_hint is True and hint.read_only_hint is False


async def test_delete_by_device_name_shows_names(tmp_path: Path, api: respx.MockRouter) -> None:
    r = device_routes(api, INACTIVE)
    by_name = api.get("/wmi/SMS_R_System").respond(json={"value": [INACTIVE]})
    mcp = serve(tmp_path)
    args = {"device_names": ["PC-0001"]}
    plan = await call(mcp, "delete_devices", args)
    assert "PC-0001" in plan["summary"] and plan["targets"][0]["resource_id"] == RID
    assert "Name" in str(by_name.calls.last.request.url) and not r["delete"].called
    res = await call(
        mcp, "delete_devices", {**args, "confirmation_token": plan["confirmation_token"]}
    )
    assert res["status"] == "applied" and res["resulting_state"]["deleted"] == [RID]


async def test_device_ids_or_names_not_both_not_neither(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    device_routes(api, INACTIVE)
    mcp = serve(tmp_path)
    for bad in ({}, {"resource_ids": [RID], "device_names": ["PC-0001"]}):
        with pytest.raises(ToolError, match="exactly one of resource_ids or device_names"):
            await call(mcp, "delete_devices", bad)
    api.get("/wmi/SMS_R_System").respond(json={"value": []})
    with pytest.raises(ToolError, match="No device named"):
        await call(mcp, "delete_devices", {"device_names": ["NOPE"]})
    with pytest.raises(ToolError, match="limit"):  # counted before any lookup
        await call(serve(tmp_path, max_targets=1), "delete_devices", {"device_names": ["A", "B"]})


def demo_server(tmp_path: Path, **kw: Any) -> Any:
    demo.reset()
    s = Settings(demo=True, audit_log_path=tmp_path / "a.jsonl", **kw)
    return build_server(s, ctx=build_context(s))


async def test_cleanup_stale_devices_previews_then_deletes(tmp_path: Path) -> None:
    mcp = demo_server(tmp_path)
    plan = await call(mcp, "cleanup_stale_devices", {})
    assert [t["name"] for t in plan["targets"]] == ["DEMO-OLD-003"]
    assert plan["status"] == "planned"
    token = plan["confirmation_token"]
    with pytest.raises(ToolError, match="plan changed"):
        await call(mcp, "cleanup_stale_devices", {"days": 100, "confirmation_token": token})
    done = await call(mcp, "cleanup_stale_devices", {"confirmation_token": token})
    assert done["resulting_state"]["deleted"] == [16777003]
    with pytest.raises(ToolError, match="No device unseen"):
        await call(mcp, "cleanup_stale_devices", {})


async def test_cleanup_skips_computers_seen_by_active_directory(tmp_path: Path) -> None:
    mcp = demo_server(tmp_path)
    for row in demo._SITE.data["SMS_CombinedDeviceResources"]:
        if row["ResourceID"] == 16777003:
            row["ADLastLogonTime"] = "2099-01-01T00:00:00Z"
    with pytest.raises(ToolError, match="Skipped 1, recent Active Directory logon: DEMO-OLD-003"):
        await call(mcp, "cleanup_stale_devices", {})


async def test_cleanup_refuses_short_windows(tmp_path: Path) -> None:
    with pytest.raises(ToolError):
        await call(demo_server(tmp_path), "cleanup_stale_devices", {"days": 7})


def add_second_stale_device() -> None:
    """A copy of the stale demo device with no Active Directory data."""
    tables = (demo._SITE.data[n] for n in ("SMS_R_System", "SMS_CombinedDeviceResources"))
    for rows in {id(t): t for t in tables}.values():  # both names may share one list
        old = next(r for r in rows if r["ResourceID"] == 16777003)
        rows.append(
            old
            | {"ResourceID": 16777009, "ResourceId": 16777009, "Name": "DEMO-OLD-009"}
            | {"ADLastLogonTime": None}
        )


async def test_cleanup_batches_and_reports_missing_ad_data(tmp_path: Path) -> None:
    mcp = demo_server(tmp_path, max_targets=1)
    add_second_stale_device()
    first = await call(mcp, "cleanup_stale_devices", {})
    assert [t["name"] for t in first["targets"]] == ["DEMO-OLD-003"]
    assert first["targets"][0]["last_active"] and first["targets"][0]["last_ad_logon"]
    assert any("run again" in w for w in first["warnings"])
    both = demo_server(tmp_path)
    add_second_stale_device()
    plan = await call(both, "cleanup_stale_devices", {})
    assert [t["resource_id"] for t in plan["targets"]] == [16777003, 16777009]
    assert any(w.endswith("applied to: DEMO-OLD-009.") for w in plan["warnings"])


async def test_cleanup_respects_the_allow_list(tmp_path: Path) -> None:
    mcp = demo_server(tmp_path, allowed_collection_ids=["DEM00010"])
    with pytest.raises(ToolError, match="outside the allow-list: DEMO-OLD-003"):
        await call(mcp, "cleanup_stale_devices", {})
