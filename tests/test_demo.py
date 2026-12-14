"""Demo mode: the whole tool surface works against the in-memory fictional site."""

from __future__ import annotations

from typing import Any

import pytest

from sccm_mcp import demo
from sccm_mcp.config import Settings
from sccm_mcp.server import build_context, build_server, main
from tests.conftest import call

DEV = {"resource_id": 16777001}
COLL = {"collection_id": "DEM00010"}

READ_CALLS: dict[str, dict[str, Any]] = {
    "list_sites": {},
    "get_site_info": {},
    "get_device": {"name": "DEMO-PC-001"},
    "search_devices": {"name": "DEMO"},
    "get_device_collections": DEV,
    "list_collections": {},
    "get_collection_members": COLL,
    "get_collection_rules": COLL,
    "get_client_status": DEV,
    "get_primary_users": DEV,
    "get_device_hardware": DEV,
    "get_device_software": DEV,
    "get_device_network": DEV,
    "get_device_console_usage": DEV,
    "get_device_security": DEV,
    "get_device_update_compliance": DEV,
    "list_applications": {},
    "list_application_deployments": {},
    "list_deployments": {},
    "get_deployment_results": {"deployment_id": "{AAAAAAAA-2222-3333-4444-555555555555}"},
    "list_task_sequences": {},
    "list_packages": {},
    "list_software_updates": {},
    "list_update_groups": {},
    "list_update_deployments": {},
    "list_auto_deployment_rules": {},
    "get_update_sync_status": {},
    "list_configuration_baselines": {},
    "list_baseline_assignments": {},
    "list_distribution_points": {},
    "list_site_systems": {},
    "list_component_status": {},
    "list_alerts": {},
    "list_security_scopes": {},
    "list_folders": {},
    "list_client_operations": {},
    "list_users": {},
    "list_stale_devices": {"days": 30},
    "get_fleet_summary": {},
    "find_devices_with_software": {"product": "Browser"},
    "find_devices_by_mac": {"mac": "00:15:5D:00:00:19"},
    "list_devices_low_disk": {"free_mb_below": 10000},
    "get_my_permissions": {"logon_name": "DEMO\\analyst"},
    "list_administrators": {},
}


def demo_settings(**kw: Any) -> Settings:
    demo.reset()
    return Settings(demo=True, **kw)


def test_demo_needs_no_server_and_no_credentials() -> None:
    s = demo_settings()
    assert s.demo and s.server == "demo.example.com" and s.auth == "none"


async def test_every_read_tool_runs_in_demo_mode() -> None:
    s = demo_settings(enable_unverified=True)
    mcp = build_server(s, ctx=build_context(s))
    tools = {t.name for t in await mcp.list_tools() if t.annotations and t.annotations.readOnlyHint}
    assert tools == set(READ_CALLS), tools ^ set(READ_CALLS)
    for name, args in READ_CALLS.items():
        out = await call(mcp, name, args)
        assert out is not None, name


async def test_demo_data_is_coherent() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    assert (await call(mcp, "get_site_info"))["site_code"] == "DEM"
    stale = await call(mcp, "list_stale_devices", {"days": 30})
    assert [d["name"] for d in stale["items"]] == ["DEMO-OLD-003"]
    assert (await call(mcp, "get_collection_members", COLL))["count"] == 2
    summary = await call(mcp, "get_fleet_summary")
    assert summary["devices"] == 4 and summary["without_client"] == 1


async def test_demo_write_flow_changes_only_memory() -> None:
    s = demo_settings(enable_write=True, enable_destructive=True)
    mcp = build_server(s, ctx=build_context(s))
    args = {"collection_id": "DEM00011", "device_names": ["DEMO-PC-002"]}
    plan = await call(mcp, "add_collection_members", args)
    assert plan["status"] == "planned"
    done = await call(
        mcp, "add_collection_members", {**args, "confirmation_token": plan["confirmation_token"]}
    )
    assert done["resulting_state"]["as_expected"] == [16777002]
    assert (await call(mcp, "get_collection_members", {"collection_id": "DEM00011"}))["count"] == 1
    plan = await call(mcp, "delete_devices", {"device_names": ["DEMO-OLD-003"]})
    done = await call(
        mcp,
        "delete_devices",
        {"device_names": ["DEMO-OLD-003"], "confirmation_token": plan["confirmation_token"]},
    )
    assert done["resulting_state"] == {"deleted": [16777003], "still_present": []}
    demo.reset()  # the next test starts from the fixtures again


def test_demo_flag_on_the_command_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("SCCM_MCP_SERVER", raising=False)
    monkeypatch.setenv("SCCM_MCP_DEMO", "false")  # main() sets it; teardown restores "unset"
    started: dict[str, Any] = {}

    class Fake:
        def run(self, transport: str) -> None:
            started["transport"] = transport

    monkeypatch.setattr(
        "sccm_mcp.server.build_server",
        lambda settings: started.update(demo=settings.demo) or Fake(),
    )
    main(["--demo"])
    assert started == {"demo": True, "transport": "stdio"}
