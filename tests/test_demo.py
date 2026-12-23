"""Demo mode: the whole tool surface works against the in-memory fictional site."""

from __future__ import annotations

from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from sccm_mcp import demo
from sccm_mcp.config import Settings
from sccm_mcp.server import build_context, build_server, main
from tests.conftest import call

DEV = {"resource_id": 16777001}
COLL = {"collection_id": "DEM00010"}

READ_CALLS: dict[str, dict[str, Any]] = {
    "list_sites": {},
    "get_device_deployments": DEV,
    "get_device_timeline": DEV,
    "list_unused_collections": {},
    "get_site_health": {},
    "compare_sites": {},
    "get_devices": {"names": ["DEMO-PC-001", "NOPE"]},
    "compare_devices": {"first_name": "DEMO-PC-001", "second_name": "DEMO-PC-002"},
    "find_duplicate_devices": {},
    "compare_collections": {"first_collection_id": "DEM00010", "second_collection_id": "DEM00011"},
    "list_empty_collections": {},
    "list_unused_applications": {},
    "list_failed_deployments": {},
    "list_upcoming_deadlines": {},
    "get_audit_log": {},
    "get_site_info": {},
    "list_deployment_types": {"ci_id": 100},
    "get_application_dependencies": {"ci_id": 100},
    "get_collection_variables": {"collection_id": "DEM00010"},
    "get_update_group": {"group_id": 7001},
    "get_distribution_point": {"server_name": "DP01.DEMO.EXAMPLE.COM"},
    "get_package": {"package_id": "DEM00002"},
    "get_task_sequence": {"package_id": "DEM00001"},
    "get_maintenance_windows": {"collection_id": "DEM00010"},
    "get_device_maintenance_windows": {"resource_id": 16777001},
    "get_device_variables": {"resource_id": 16777001},
    "get_device_services": {"resource_id": 16777001},
    "get_device_profiles": {"resource_id": 16777001},
    "get_device_defender": {"resource_id": 16777001},
    "get_device_bitlocker": {"resource_id": 16777001},
    "get_user_devices": {"user": "contoso\\jdoe"},
    "find_devices_by_serial": {"serial": "DEMO-SN-16777001"},
    "find_devices_by_ip": {"address": "10.0.0.1"},
    "find_devices_by_model": {"model": "Laptop"},
    "hardware_model_report": {},
    "software_version_report": {"product": "Office"},
    "find_devices_without_software": {"product": "Nothing Like This"},
    "find_devices_without_tpm": {},
    "get_site_maintenance_tasks": {},
    "list_content_status": {},
    "get_content_status": {"package_id": "DEM00100"},
    "get_device_compliance": {"resource_id": 16777002},
    "list_noncompliant_baseline_devices": {"ci_id": 8001},
    "list_configuration_items": {},
    "list_queries": {},
    "get_query": {"query_id": "DEM00001"},
    "get_application": {"ci_id": 100},
    "list_superseded_applications": {},
    "get_baseline": {"ci_id": 8001},
    "find_devices_by_os_build": {"build": "10.0.26100"},
    "get_deployment": {"deployment_id": "{AAAAAAAA-2222-3333-4444-555555555555}"},
    "get_software_update": {"article_id": "KB5000001"},
    "list_noncompliant_devices": {"update_id": 9000},
    "get_collection": {"collection_id": "DEM00010"},
    "list_unapproved_or_blocked_devices": {},
    "get_user": {"name": "contoso\\jdoe"},
    "get_user_collections": {"resource_id": 2063000001},
    "get_user_deployments": {"resource_id": 2063000001},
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
    tools = {
        t.name for t in await mcp.list_tools() if t.annotations and t.annotations.read_only_hint
    }
    assert tools == set(READ_CALLS), tools ^ set(READ_CALLS)
    for name, args in READ_CALLS.items():
        out = await call(mcp, name, args)
        assert out is not None, name


async def test_demo_enables_every_tier_by_default() -> None:
    s = demo_settings()
    assert s.enable_write and s.enable_destructive and s.enable_unverified
    mcp = build_server(s, ctx=build_context(s))
    names = {t.name for t in await mcp.list_tools()}
    assert len(names) == 105 and {"delete_devices", "create_collection"} <= names
    # the unverified tools answer from the fixtures too
    plan = await call(
        mcp, "create_collection", {"name": "Demo - new", "limiting_collection_id": "DEM00010"}
    )
    assert plan["status"] == "planned"


async def test_demo_tiers_can_still_be_switched_off() -> None:
    s = demo_settings(enable_write=False, enable_destructive=False, enable_unverified=False)
    mcp = build_server(s, ctx=build_context(s))
    names = {t.name for t in await mcp.list_tools()}
    assert len(names) == 93 and "delete_devices" not in names


def test_tiers_stay_off_without_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCCM_MCP_DEMO", "false")
    s = Settings(server="sccm.example.com")
    assert not (s.enable_write or s.enable_destructive or s.enable_unverified)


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


async def test_demo_user_and_approval_reads() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    user = await call(mcp, "get_user", {"name": "jdoe"})
    assert user["resource_id"] == 2063000001 and user["disabled"] is False
    assert user["user_name"] == "jdoe"  # inherited from User
    schema = {t.name: t for t in await mcp.list_tools()}["get_user"].output_schema
    assert schema and set(schema["properties"]) == set(user)
    col = await call(mcp, "get_collection", {"collection_id": "DEM00012"})
    assert col["name"] == "Demo - Staff" and col["refresh_type"] == 4
    assert col["refresh_schedule"] is None  # incremental only
    pilot = await call(mcp, "get_collection", {"collection_id": "DEM00010"})
    token = pilot["refresh_schedule"][0]
    assert token["kind"] == "RecurInterval" and token["day_span"] == 1
    cols = await call(mcp, "get_user_collections", {"resource_id": 2063000001})
    assert [c["collection_id"] for c in cols] == ["DEM00012"]
    blocked = await call(mcp, "list_unapproved_or_blocked_devices", {})
    assert [d["name"] for d in blocked["items"]] == ["DEMO-OLD-003"]
    with pytest.raises(ToolError, match="No user"):
        await call(mcp, "get_user_collections", {"resource_id": 16777001})


async def test_names_with_parentheses_and_domain_pass_the_tool_schema() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    await call(mcp, "list_applications", {"name_contains": "Tool (x64) C++"})
    user = await call(mcp, "get_user", {"name": "contoso\\jdoe"})
    assert user["user_name"] == "jdoe"


async def test_demo_update_and_deployment_reads() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    out = await call(mcp, "list_noncompliant_devices", {"update_id": 9000})
    assert out["items"] and all(d["device_name"].startswith("DEMO-") for d in out["items"])
    [update] = await call(mcp, "get_software_update", {"article_id": "KB5000001"})
    assert update["ci_id"] == 9000 and update["title"] and update["percent_compliant"] == 50.0
    dep = await call(
        mcp, "get_deployment", {"deployment_id": "AAAAAAAA-2222-3333-4444-555555555555"}
    )
    assert dep["software_name"] == "Contoso Office"
    for guid in ("AAAAAAAA-2222-3333-4444-555555555555", "11111111-2222-3333-4444-555555555555"):
        res = await call(
            mcp, "get_deployment_results", {"deployment_id": guid, "resource_id": 16777002}
        )
        assert [r["device_id"] for r in res["results"]["items"]] == [16777002]


async def test_demo_detail_reads_and_os_build() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    assert (await call(mcp, "get_application", {"ci_id": 101}))["is_superseded"] is True
    old = await call(mcp, "list_superseded_applications", {})
    assert [a["ci_id"] for a in old["items"]] == [101]
    assert (await call(mcp, "get_baseline", {"ci_id": 8001}))["description"] == "Demo baseline"
    every = await call(mcp, "find_devices_by_os_build", {"build": "10.0.26100"})
    builds = {d["os_build"] for d in every["items"]}
    assert builds and all(b.startswith("10.0.26100.") for b in builds)
    one = await call(mcp, "find_devices_by_os_build", {"build": sorted(builds)[0]})
    assert {d["os_build"] for d in one["items"]} == {sorted(builds)[0]}
    assert not (await call(mcp, "find_devices_by_os_build", {"build": "10.0.2610"}))["items"]


async def test_demo_content_compliance_and_queries() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    failed = await call(mcp, "list_content_status", {"failed_only": True})
    assert [c["package_id"] for c in failed["items"]] == ["DEM00100"]
    one = await call(mcp, "get_content_status", {"package_id": "DEM00100"})
    assert [(d["server"], d["state"]) for d in one["distribution_points"]] == [
        ("dp01.demo.local", 0),
        ("dp02.demo.local", 3),
    ]
    device = await call(mcp, "get_device_compliance", {"resource_id": 16777002})
    assert [(b["baseline_name"], b["state"]) for b in device["baselines"]] == [
        ("Demo - Disk encryption", 3)
    ]
    items = await call(mcp, "list_configuration_items", {})
    assert [i["ci_id"] for i in items["items"]] == [8101]
    assert (await call(mcp, "get_query", {"query_id": "DEM00001"}))["expression"]
    listed = await call(mcp, "list_queries", {})
    assert "expression" not in listed["items"][0]


async def test_demo_inventory_search_and_reports() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    [hit] = (await call(mcp, "find_devices_by_serial", {"serial": "DEMO-SN-16777001"}))["items"]
    assert hit["device_name"] == "DEMO-PC-001"
    one = await call(mcp, "find_devices_by_ip", {"address": f"10.0.0.{16777001 % 250}"})
    assert [h["resource_id"] for h in one] == [16777001]
    hardware = await call(mcp, "hardware_model_report", {})
    assert hardware["models"][0]["devices"] == hardware["devices"] > 1
    office = await call(mcp, "software_version_report", {"product": "Office"})
    assert [v["version"] for v in office["versions"]] == ["16.0.1"]
    none = await call(mcp, "find_devices_without_software", {"product": "Office"})
    assert none["total"] == 0 and none["checked"] > 1
    every = await call(mcp, "find_devices_without_software", {"product": "Nothing Like This"})
    assert every["total"] == every["checked"]
    assert (await call(mcp, "find_devices_without_tpm", {}))["total"] == 1


async def test_demo_application_relations_variables_and_user_devices() -> None:
    s = demo_settings()
    mcp = build_server(s, ctx=build_context(s))
    [dt] = await call(mcp, "list_deployment_types", {"ci_id": 100})
    assert dt["ci_id"] == 200
    new = await call(mcp, "get_application_dependencies", {"ci_id": 100})
    assert [a["ci_id"] for a in new["depends_on"]] == [101]
    assert [a["ci_id"] for a in new["supersedes"]] == [101]
    assert new["required_by"] == new["superseded_by"] == []
    old = await call(mcp, "get_application_dependencies", {"ci_id": 101})
    assert [a["ci_id"] for a in old["required_by"]] == [100]
    assert [a["ci_id"] for a in old["superseded_by"]] == [100]
    variables = await call(mcp, "get_collection_variables", {"collection_id": "DEM00010"})
    assert [v["is_masked"] for v in variables["variables"]] == [False, True]
    assert "not-returned" not in str(variables) and "pilot" not in str(variables)
    empty = await call(mcp, "get_collection_variables", {"collection_id": "DEM00011"})
    assert empty["variables"] == []
    assert await call(mcp, "get_user_devices", {"user": "jdoe"})
    assert await call(mcp, "get_user_devices", {"user": "jdo"}) == []


async def test_update_group_distribution_point_and_unverified_reads() -> None:
    s = demo_settings(enable_unverified=True)
    mcp = build_server(s, ctx=build_context(s))
    did = "{11111111-2222-3333-4444-555555555555}"
    group = await call(mcp, "get_update_group", {"deployment_id": did, "limit": 1})
    assert group["group_id"] == 7001 and group["name"] == "Demo SUG 2026-11"
    assert [u["ci_id"] for u in group["updates"]["items"]] == [9000]
    assert group["updates"]["next_offset"] == 1
    assert group["deployments"][0]["collection_id"] == "DEM00010"
    dp = await call(mcp, "get_distribution_point", {"server_name": "DP01.DEMO.EXAMPLE.COM"})
    assert dp["content_items"] == 1
    package = await call(mcp, "get_package", {"package_id": "DEM00002"})
    assert package["name"] == "Demo - Tools"
    sequence = await call(mcp, "get_task_sequence", {"package_id": "DEM00001"})
    assert sequence["references"] == 1
    for tool, args in (
        ("get_maintenance_windows", {"collection_id": "DEM00010"}),
        ("get_device_maintenance_windows", {"resource_id": 16777001}),
    ):
        windows = (await call(mcp, tool, args))["windows"]
        assert [w["duration_minutes"] for w in windows] == [120]
    variables = await call(mcp, "get_device_variables", {"resource_id": 16777001})
    assert variables["variables"] == [{"name": "DemoRole", "is_masked": True}]
    none = await call(mcp, "get_device_variables", {"resource_id": 16777002})
    assert none["variables"] == []
