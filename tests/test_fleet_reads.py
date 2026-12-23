"""Fleet-wide read tools: what is sent to the site and how partial data is reported."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from sccm_mcp.safety.audit import AuditLog
from sccm_mcp.server import build_context, build_server
from tests.conftest import COLLECTION, DEVICE, call, make_settings


def _rows(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"value": list(rows)}


async def test_get_devices_reports_missing_names(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_R_System").respond(json=_rows(DEVICE))
    out = await call(server, "get_devices", {"names": ["pc-0001", "PC-0002"]})
    assert (
        route.calls[0].request.url.params["$filter"] == "(Name eq 'pc-0001' or Name eq 'PC-0002')"
    )
    assert [d["name"] for d in out["devices"]] == ["PC-0001"] and out["not_found"] == ["PC-0002"]


async def test_find_duplicate_devices(server: Any, api: respx.MockRouter) -> None:
    rows = [{"ResourceID": i, "Name": n} for i, n in ((1, "A"), (2, "a"), (3, "B"))]
    api.get("/wmi/SMS_CombinedDeviceResources").respond(json=_rows(*rows))
    out = await call(server, "find_duplicate_devices")
    assert out["devices_scanned"] == 3 and len(out["groups"]) == 1
    assert [r["resource_id"] for r in out["groups"][0]["records"]] == [1, 2]


async def test_compare_collections(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Collection").respond(json=_rows(COLLECTION))
    api.get("/wmi/SMS_FullCollectionMembership").mock(
        side_effect=[
            respx.MockResponse(200, json=_rows({"ResourceID": 1}, {"ResourceID": 2})),
            respx.MockResponse(200, json=_rows({"ResourceID": 2}, {"ResourceID": 3})),
        ]
    )
    out = await call(
        server,
        "compare_collections",
        {"first_collection_id": "P0100012", "second_collection_id": "P0100013"},
    )
    assert out["in_both"] == 1
    assert [m["resource_id"] for m in out["only_first"]] == [1]
    assert [m["resource_id"] for m in out["only_second"]] == [3]


async def test_compare_collections_refuses_a_partial_diff(
    server: Any, api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_Collection").respond(json=_rows(COLLECTION))

    def page(request: Any) -> Any:
        skip = int(request.url.params.get("$skip", 0))
        top = int(request.url.params["$top"])
        return respx.MockResponse(200, json=_rows(*({"ResourceID": skip + i} for i in range(top))))

    api.get("/wmi/SMS_FullCollectionMembership").mock(side_effect=page)
    with pytest.raises(ToolError, match="more than 5000"):
        await call(
            server,
            "compare_collections",
            {"first_collection_id": "P0100012", "second_collection_id": "P0100013"},
        )


@pytest.mark.parametrize(
    ("tool", "path", "flt"),
    [
        ("list_empty_collections", "SMS_Collection", "MemberCount eq 0"),
        (
            "list_unused_applications",
            "SMS_ApplicationLatest",
            "NumberOfDeployments eq 0 and IsExpired eq false",
        ),
        ("list_failed_deployments", "SMS_DeploymentSummary", "NumberErrors gt 0"),
    ],
)
async def test_server_side_filters(
    server: Any, api: respx.MockRouter, tool: str, path: str, flt: str
) -> None:
    route = api.get(f"/wmi/{path}").respond(json=_rows())
    await call(server, tool)
    assert route.calls[0].request.url.params["$filter"] == flt


async def test_upcoming_deadlines_merges_sorts_and_skips_disabled(
    server: Any, api: respx.MockRouter
) -> None:
    app = api.get("/wmi/SMS_ApplicationAssignment").respond(
        json=_rows(
            {"AssignmentID": 1, "EnforcementDeadline": "2027-01-05T00:00:00Z", "Enabled": True},
            {"AssignmentID": 2, "EnforcementDeadline": "2027-01-01T00:00:00Z", "Enabled": False},
        )
    )
    api.get("/wmi/SMS_UpdatesAssignment").respond(
        json=_rows({"AssignmentID": 3, "EnforcementDeadline": "2027-01-02T00:00:00Z"})
    )
    out = await call(server, "list_upcoming_deadlines", {"days": 30})
    assert [d["assignment_id"] for d in out["items"]] == [3, 1]
    assert app.calls[0].request.url.params["$filter"].startswith("EnforcementDeadline gt 2")


async def test_audit_log_newest_first_per_site(tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    s = make_settings(audit_log_path=log)
    ctx = build_context(s)
    for site, n in (("a", 1), ("b", 2), ("a", 3)):
        AuditLog(log).record("apply", site=site, n=n)
    log.open("a").write("not json\n" + json.dumps([1]) + "\n")
    mcp = build_server(s, ctx=ctx)
    out = await call(mcp, "get_audit_log", {"limit": 2})
    assert [e["n"] for e in out["entries"]] == [3, 2] and out["truncated"] is True
    # single site: entries carry no `site` binding, so asking for "default" must not hide them
    out = await call(mcp, "get_audit_log", {"site": "default"})
    assert len(out["entries"]) == 3
    found = ctx.audit.tail(10, "a")
    assert found is not None and [e["n"] for e in found[0]] == [3, 1]


async def test_audit_log_on_stderr_is_explained(server: Any) -> None:
    out = await call(server, "get_audit_log")
    assert out["entries"] == [] and "SCCM_MCP_AUDIT_LOG_PATH" in out["notice"]


@pytest.mark.parametrize("second_has_inventory", [True, False])
async def test_compare_devices(
    server: Any, api: respx.MockRouter, second_has_inventory: bool
) -> None:
    other = {**DEVICE, "ResourceId": 2, "Name": "PC-0002", "ClientVersion": "5.0"}
    api.get("/wmi/SMS_R_System").mock(
        side_effect=[
            respx.MockResponse(200, json=_rows(DEVICE)),
            respx.MockResponse(200, json=_rows(other)),
        ]
    )
    api.get(url__regex=r".*ResourceCollectionMembership.*").respond(json=_rows())
    soft = [{"ProductName": "App", "ProductVersion": "2"}, {"ProductName": "Extra"}]
    api.get("/wmi/SMS_G_System_INSTALLED_SOFTWARE").mock(
        side_effect=[
            respx.MockResponse(200, json=_rows({"ProductName": "App", "ProductVersion": "1"})),
            respx.MockResponse(200, json=_rows(*(soft if second_has_inventory else []))),
        ]
    )
    out = await call(server, "compare_devices", {"first_name": "PC-0001", "second_name": "PC-0002"})
    assert "client_version" in out["different_fields"]
    assert out["complete"] is second_has_inventory
    if second_has_inventory:
        assert out["software_only_second"] == ["Extra"]
        assert out["software_versions_differ"][0]["second"] == ["2"]
    else:
        assert "no software inventory" in out["notice"]


async def test_unused_collections_excludes_every_reference(
    server: Any, api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_DeploymentSummary").respond(json=_rows({"CollectionID": "AAA00001"}))
    api.get("/wmi/SMS_CollectionDependencies").respond(
        json=_rows({"SourceCollectionID": "AAA00002"})
    )
    api.get("/wmi/SMS_BaselineAssignment").respond(json=_rows({"TargetCollectionID": "AAA00003"}))
    api.get("/wmi/SMS_AutoDeployment").respond(json=_rows({"CollectionID": "AAA00004"}))
    route = api.get("/wmi/SMS_Collection").respond(
        json=_rows(*({"CollectionID": f"AAA0000{i}"} for i in range(1, 6)))
    )
    out = await call(server, "list_unused_collections")
    assert [c["collection_id"] for c in out["items"]] == ["AAA00005"]
    assert route.calls[0].request.url.params["$filter"] == "IsBuiltIn eq false"


async def test_site_health_does_not_call_unreadable_sections_healthy(
    server: Any, api: respx.MockRouter
) -> None:
    components = api.get("/wmi/SMS_ComponentSummarizer").respond(
        json=_rows({"ComponentName": "A", "Status": 0})
    )
    api.get("/wmi/SMS_SiteSystemSummarizer").respond(json=_rows({"Status": 0}))
    api.get("/wmi/SMS_Alert").respond(403)
    api.get("/wmi/SMS_SUPSyncStatus").respond(json=_rows({"LastSyncErrorCode": 0}))
    out = await call(server, "get_site_health")
    assert out["healthy"] is None and out["unavailable"] == ["alerts"]
    assert "TallyInterval eq" in components.calls[0].request.url.params["$filter"]


async def test_compare_sites_reports_a_failing_site(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Site").respond(503)
    out = await call(server, "compare_sites")
    assert out["sites"][0]["info"] is None and "503" in out["sites"][0]["error"]


async def test_device_deployments_query_by_collection(server: Any, api: respx.MockRouter) -> None:
    api.get(url__regex=r".*ResourceCollectionMembership.*").respond(
        json=_rows({"Collection": {"SiteID": "P0100012"}})
    )
    route = api.get("/wmi/SMS_DeploymentSummary").respond(
        json=_rows({"DeploymentID": "x", "CollectionID": "P0100012"})
    )
    out = await call(server, "get_device_deployments", {"resource_id": 16777219})
    assert out["collections_checked"] == 1 and len(out["deployments"]) == 1
    assert route.calls[0].request.url.params["$filter"] == "(CollectionID eq 'P0100012')"


async def test_device_timeline_sorts_and_names_missing_sources(
    server: Any, api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_R_System(16777219)").respond(
        json={**DEVICE, "CreationDate": "2026-01-01T00:00:00Z"}
    )
    api.get("/wmi/SMS_G_System_CH_ClientSummary").respond(json=_rows())
    api.get("/wmi/SMS_G_System_OPERATING_SYSTEM").respond(
        json=_rows({"LastBootUpTime": "2026-12-01T00:00:00Z"})
    )
    api.get("/wmi/SMS_G_System_INSTALLED_SOFTWARE").respond(
        json=_rows({"ProductName": "App", "InstallDate": "2026-06-01T00:00:00Z"})
    )
    out = await call(server, "get_device_timeline", {"resource_id": 16777219})
    assert [e["event"] for e in out["events"]] == [
        "last_boot",
        "software_installed",
        "record_created",
    ]
    assert out["unavailable"] == ["client health"]


async def test_unused_collections_names_sources_without_rows(
    server: Any, api: respx.MockRouter
) -> None:
    for cls in ("DeploymentSummary", "CollectionDependencies", "BaselineAssignment"):
        api.get(f"/wmi/SMS_{cls}").respond(json=_rows())
    api.get("/wmi/SMS_AutoDeployment").respond(json=_rows({"CollectionID": "AAA00004"}))
    api.get("/wmi/SMS_Collection").respond(json=_rows({"CollectionID": "AAA00001"}))
    out = await call(server, "list_unused_collections")
    assert "SMS_DeploymentSummary" in out["notice"]
    assert "SMS_AutoDeployment" not in out["notice"]


async def test_site_health_reads_every_component_page(server: Any, api: respx.MockRouter) -> None:
    def page(request: Any) -> Any:
        skip = int(request.url.params.get("$skip", 0))
        rows = [
            {"ComponentName": f"C{i}", "Status": 0} for i in range(skip, min(skip + 1000, 1499))
        ]
        if not skip + len(rows) < 1499:
            rows.append({"ComponentName": "BROKEN", "Status": 2})
        return respx.MockResponse(200, json=_rows(*rows))

    api.get("/wmi/SMS_ComponentSummarizer").mock(side_effect=page)
    api.get("/wmi/SMS_SiteSystemSummarizer").respond(json=_rows({"Status": 0}))
    api.get("/wmi/SMS_Alert").respond(json=_rows())
    api.get("/wmi/SMS_SUPSyncStatus").respond(json=_rows({"LastSyncErrorCode": 0}))
    out = await call(server, "get_site_health")
    assert out["healthy"] is False and out["unavailable"] == []
    assert [c["component"] for c in out["components_with_problems"]] == ["BROKEN"]
