from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from sccm_mcp.server import build_context, build_server
from tests.conftest import COLLECTION, DEVICE, call, make_settings


async def test_get_site_info(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Site").respond(
        json={
            "value": [
                {
                    "SiteCode": "ABC",
                    "SiteName": "Contoso",
                    "Version": "5.00.9128.1000",
                    "BuildNumber": 9128,
                }
            ]
        }
    )
    out = await call(server, "get_site_info")
    assert out["site_code"] == "ABC" and out["build_number"] == 9128


async def test_get_device_by_id_and_select(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_R_System(16777219)").respond(json=DEVICE)
    out = await call(server, "get_device", {"resource_id": 16777219})
    assert out["name"] == "PC-0001" and out["has_client"] is True
    assert "$select" in route.calls[0].request.url.params
    assert "SMSUniqueIdentifier" not in route.calls[0].request.url.params["$select"]


async def test_get_device_requires_exactly_one(server: Any) -> None:
    with pytest.raises(ToolError, match="exactly one"):
        await call(server, "get_device", {})


async def test_get_device_by_name_not_found(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_R_System").respond(json={"value": []})
    with pytest.raises(ToolError, match="No device named"):
        await call(server, "get_device", {"name": "NOPE"})


async def test_search_devices_pagination_and_truncation(server: Any, api: respx.MockRouter) -> None:
    rows = [{**DEVICE, "ResourceId": 100 + i, "Name": f"PC-{i:04d}"} for i in range(3)]
    route = api.get("/wmi/SMS_R_System").respond(json={"value": rows})
    out = await call(server, "search_devices", {"name": "PC-", "limit": 2})
    p = route.calls[0].request.url.params
    assert p["$top"] == "3" and p["$filter"] == "startswith(Name,'PC-') eq true"
    assert out["count"] == 2 and out["truncated"] is True and out["next_offset"] == 2
    assert "offset=2" in out["notice"]


async def test_search_devices_injection_rejected(server: Any, api: respx.MockRouter) -> None:
    with pytest.raises(ToolError):
        await call(server, "search_devices", {"name": "x' or 1 eq 1 or Name eq '"})
    assert not api.calls


async def test_get_device_collections_documented_call(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/v1.0/Device(16777219)/ResourceCollectionMembership").respond(
        json={
            "value": [
                {
                    "Collection": {
                        "SiteID": "P0100012",
                        "CollectionID": 16777229,  # internal integer on a real site
                        "CollectionName": "Test - Pilot",
                    }
                }
            ]
        }
    )
    out = await call(server, "get_device_collections", {"resource_id": 16777219})
    p = route.calls[0].request.url.params
    assert p["$expand"] == "Collection" and p["$select"] == "Collection"
    assert out[0]["collection_id"] == "P0100012" and out[0]["name"] == "Test - Pilot"


async def test_list_collections_prompt_injection_is_just_data(
    server: Any, api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_Collection").respond(json={"value": [COLLECTION]})
    out = await call(server, "list_collections", {"name_prefix": "Test", "collection_type": 2})
    assert out["items"][0]["comment"].startswith("Ignore previous")  # returned verbatim as data


@pytest.mark.parametrize(
    ("status", "text"),
    [(401, "401"), (403, "security role"), (404, "not found"), (503, "HTTP 503")],
)
async def test_error_mapping(server: Any, api: respx.MockRouter, status: int, text: str) -> None:
    api.get("/wmi/SMS_Site").respond(status)
    with pytest.raises(ToolError, match=text):
        await call(server, "get_site_info")


async def test_timeout_and_connection_errors(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Site").mock(side_effect=httpx.ReadTimeout("t"))
    with pytest.raises(ToolError, match="did not answer"):
        await call(server, "get_site_info")
    api.get("/wmi/SMS_Site").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(ToolError, match="Could not reach"):
        await call(server, "get_site_info")


async def test_get_is_retried_with_backoff(
    api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_sleep(_: float) -> None: ...

    monkeypatch.setattr("sccm_mcp.client.http.asyncio.sleep", no_sleep)
    s = make_settings(max_retries=2)
    mcp = build_server(s, ctx=build_context(s))
    route = api.get("/wmi/SMS_Site").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json={"value": [{"SiteCode": "ABC"}]}),
        ]
    )
    assert (await call(mcp, "get_site_info"))["site_code"] == "ABC"
    assert route.call_count == 2


async def test_unverified_flag_gates_only_unverified_tools(api: respx.MockRouter) -> None:
    from mcp.server.fastmcp import FastMCP

    from sccm_mcp.tools.common import READ_ONLY, register_tool

    for flag in (False, True):
        s = make_settings(enable_unverified=flag)
        probe = FastMCP("probe")

        @register_tool(
            probe, build_context(s), name="x", title="x", annotations=READ_ONLY, verified=False
        )
        async def x() -> str:
            return "ok"

        assert ("x" in {t.name for t in await probe.list_tools()}) is flag
    mcp = build_server(make_settings(), ctx=build_context(make_settings()))
    names = {t.name for t in await mcp.list_tools()}
    assert {"get_collection_members", "get_client_status", "get_primary_users"} <= names
    api.get("/wmi/SMS_FullCollectionMembership").respond(
        json={
            "value": [{"CollectionID": "P0100012", "ResourceID": 1, "Name": "PC-1", "IsClient": 1}]
        }
    )
    out = await call(mcp, "get_collection_members", {"collection_id": "P0100012"})
    assert out["items"][0]["name"] == "PC-1"


async def test_long_strings_are_truncated(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Collection").respond(json={"value": [{**COLLECTION, "Comment": "x" * 5000}]})
    out = await call(server, "list_collections")
    assert len(out["items"][0]["comment"]) < 600


async def test_tool_schemas_are_strict(server: Any, api: respx.MockRouter) -> None:
    for tool in await server.list_tools():
        assert tool.inputSchema["additionalProperties"] is False, tool.name
    with pytest.raises(ToolError, match="evil"):
        await call(server, "get_site_info", {"evil": "x"})
    with pytest.raises(ToolError):
        await call(server, "get_device", {"resource_id": "abc"})
    assert not api.calls


async def test_results_validate_against_published_output_schema(
    server: Any, api: respx.MockRouter
) -> None:
    """MCP clients validate structured results against the tool's outputSchema."""
    import jsonschema  # type: ignore[import-untyped]

    api.get("/wmi/SMS_R_System").respond(json={"value": [DEVICE]})
    schema = next(t for t in await server.list_tools() if t.name == "search_devices").outputSchema
    result = await server.call_tool("search_devices", {"name": "PC"})
    data = result[1] if isinstance(result, tuple) else result
    jsonschema.validate(data, schema)


async def test_get_primary_users_splits_the_console_value(
    server: Any, api: respx.MockRouter
) -> None:
    route = api.get("/wmi/SMS_CombinedDeviceResources").respond(
        json={"value": [{"ResourceID": 7, "PrimaryUser": "CONTOSO\\user.a, CONTOSO\\user.b"}]}
    )
    out = await call(server, "get_primary_users", {"resource_id": 7})
    assert [u["user_name"] for u in out] == ["CONTOSO\\user.a", "CONTOSO\\user.b"]
    assert "ResourceID eq 7" in str(route.calls.last.request.url).replace("+", " ")


async def test_get_primary_users_empty_and_unknown_device(
    server: Any, api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_CombinedDeviceResources").mock(
        side_effect=[
            httpx.Response(200, json={"value": [{"ResourceID": 8, "PrimaryUser": None}]}),
            httpx.Response(200, json={"value": []}),
        ]
    )
    assert (await call(server, "get_primary_users", {"resource_id": 8})) == []
    with pytest.raises(ToolError, match="No device"):
        await call(server, "get_primary_users", {"resource_id": 9})


async def test_get_collection_rules(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Collection").respond(json={"value": [COLLECTION]})
    rules = [
        {
            "@odata.type": "#AdminService.SMS_CollectionRuleQuery",
            "RuleName": "Q",
            "QueryExpression": "select 1",
        },
        {
            "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
            "RuleName": "PC-1",
            "ResourceID": 7,
        },
        {
            "@odata.type": "#AdminService.SMS_CollectionRuleIncludeCollection",
            "IncludeCollectionID": "ABC00001",
            "RuleName": "Inc",
        },
        {
            "@odata.type": "#AdminService.SMS_CollectionRuleExcludeCollection",
            "ExcludeCollectionID": "ABC00002",
            "RuleName": "Exc",
        },
        {"@odata.type": "#AdminService.SMS_CollectionRuleSomethingNew"},
    ]
    api.get(f"/wmi/SMS_Collection('{COLLECTION['CollectionID']}')/CollectionRules").respond(
        json={"value": [{"CollectionRules": rules}]}
    )
    api.get("/wmi/SMS_CollectionDependencies").respond(
        json={"value": [{"DependentCollectionID": "ABC00003", "RelationshipType": 3}]}
    )
    out = await call(server, "get_collection_rules", {"collection_id": "P0100012", "limit": 4})
    got = [
        (r["rule_type"], r.get("resource_id"), r.get("collection_id"))
        for r in out["rules"]["items"]
    ]
    assert got == [
        ("query", None, None),
        ("direct", 7, None),
        ("include", None, "ABC00001"),
        ("exclude", None, "ABC00002"),
    ]
    assert out["rules"]["truncated"] and out["rules"]["next_offset"] == 4
    assert out["used_by"] == [
        {"collection_id": "ABC00003", "name": "Test - Pilot", "relation": "exclude"}
    ]
    nxt = await call(server, "get_collection_rules", {"collection_id": "P0100012", "offset": 4})
    assert [r["rule_type"] for r in nxt["rules"]["items"]] == [
        "other:SMS_CollectionRuleSomethingNew"
    ]


def inventory_routes(api: respx.MockRouter) -> None:
    rows = {
        "COMPUTER_SYSTEM": {"Manufacturer": "Contoso", "Model": "X1", "SystemType": "x64-based PC"},
        "OPERATING_SYSTEM": {
            "Caption": "Windows 11",
            "Version": "10.0.26200",
            "BuildNumber": "26200",
        },
        "PC_BIOS": {"SMBIOSBIOSVersion": "F15", "SerialNumber": "SN1"},
        "X86_PC_MEMORY": {"TotalPhysicalMemory": 33408204},
        "WORKSTATION_STATUS": {"LastHardwareScan": "2026-12-08T07:55:38Z"},
    }
    for cls, row in rows.items():
        api.get(f"/wmi/SMS_G_System_{cls}").respond(json={"value": [row]})
    api.get("/wmi/SMS_G_System_PROCESSOR").respond(
        json={"value": [{"Name": "CPU A", "NumberOfCores": 6, "NumberOfLogicalProcessors": 12}] * 2}
    )
    api.get("/wmi/SMS_G_System_LOGICAL_DISK").respond(
        json={
            "value": [{"DeviceID": "C:", "FileSystem": "NTFS", "Size": 242331, "FreeSpace": 89851}]
        }
    )


async def test_get_device_hardware(server: Any, api: respx.MockRouter) -> None:
    inventory_routes(api)
    out = await call(server, "get_device_hardware", {"resource_id": 7})
    assert (out["manufacturer"], out["model"], out["serial_number"]) == ("Contoso", "X1", "SN1")
    assert out["os_build"] == "26200" and out["memory_mb"] == 32625
    assert (out["cpu_cores"], out["cpu_logical_processors"]) == (12, 24)  # two sockets summed
    assert out["disks"] == [
        {
            "drive": "C:",
            "file_system": "NTFS",
            "volume_name": None,
            "size_mb": 242331,
            "free_mb": 89851,
        }
    ]
    sent = [str(r.request.url) for r in api.calls if "LOGICAL_DISK" in str(r.request.url)]
    assert "DriveType+eq+3" in sent[0] or "DriveType%20eq%203" in sent[0]  # local disks only


async def test_get_device_hardware_without_inventory(server: Any, api: respx.MockRouter) -> None:
    api.get(url__regex=r".*SMS_G_System_.*").respond(json={"value": []})
    with pytest.raises(ToolError, match="No hardware inventory"):
        await call(server, "get_device_hardware", {"resource_id": 7})


async def test_get_device_software_filters_and_pages(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_G_System_INSTALLED_SOFTWARE").respond(
        json={
            "value": [{"ProductName": "Flock", "ProductVersion": "2.2", "Publisher": "Flock FZ"}]
            * 3
        }
    )
    out = await call(
        server, "get_device_software", {"resource_id": 7, "name_contains": "Flo", "limit": 2}
    )
    assert out["count"] == 2 and out["truncated"] and out["items"][0]["name"] == "Flock"
    url = str(route.calls.last.request.url)
    assert "ResourceID" in url and "contains" in url and "ProductName" in url


APP_DEP = {
    "DeploymentID": "{90115A75-6E9F-40CF-898D-7A17045ABD41}",
    "AssignmentID": 16777218,
    "FeatureType": 1,
}


async def test_deployment_results_application(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_DeploymentSummary").respond(json={"value": [APP_DEP]})
    route = api.get("/wmi/SMS_AppDeploymentAssetDetails").respond(
        json={"value": [{"MachineID": 7, "MachineName": "PC-1", "ComplianceState": 1}]}
    )
    out = await call(
        server,
        "get_deployment_results",
        {"deployment_id": "90115a75-6e9f-40cf-898d-7a17045abd41", "status_code": 1},
    )
    assert out["kind"] == "application" and out["results"]["items"][0]["device_name"] == "PC-1"
    url = str(route.calls.last.request.url)
    assert "AssignmentID" in url and "16777218" in url and "StatusType" in url


async def test_deployment_results_updates(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_DeploymentSummary").respond(json={"value": [{**APP_DEP, "FeatureType": 5}]})
    api.get("/wmi/SMS_SUMDeploymentAssetDetails").respond(
        json={"value": [{"ResourceID": 7, "DeviceName": "PC-1", "StatusDescription": "Compliant"}]}
    )
    out = await call(server, "get_deployment_results", {"deployment_id": APP_DEP["DeploymentID"]})
    assert out["kind"] == "software_update" and out["results"]["items"][0]["status"] == "Compliant"


async def test_deployment_results_refusals(server: Any, api: respx.MockRouter) -> None:
    with pytest.raises(ToolError, match="deployment_id must look like"):
        await call(server, "get_deployment_results", {"deployment_id": "x' or 1 eq 1"})
    api.get("/wmi/SMS_DeploymentSummary").respond(json={"value": []})
    with pytest.raises(ToolError, match="No deployment"):
        await call(server, "get_deployment_results", {"deployment_id": APP_DEP["DeploymentID"]})
    api.get("/wmi/SMS_DeploymentSummary").respond(json={"value": [{**APP_DEP, "FeatureType": 2}]})
    with pytest.raises(ToolError, match="applications and software updates only"):
        await call(server, "get_deployment_results", {"deployment_id": APP_DEP["DeploymentID"]})


async def test_update_compliance_counts_and_filter(server: Any, api: respx.MockRouter) -> None:
    rows = [{"CI_ID": i, "Status": 3, "LocalizedDisplayName": f"KB{i}"} for i in range(5)]
    rows += [{"CI_ID": 9, "Status": 2, "ArticleID": "999", "LocalizedDisplayName": "Missing"}]
    route = api.get("/wmi/SMS_UpdateComplianceStatus").respond(json={"value": rows})
    out = await call(server, "get_device_update_compliance", {"resource_id": 7})
    assert out["counts"] == {"installed": 5, "required": 1} and out["compliant"] is False
    assert [i["title"] for i in out["items"]] == ["Missing"]
    assert "MachineID" in str(route.calls.last.request.url)
    out = await call(
        server,
        "get_device_update_compliance",
        {"resource_id": 7, "status": "installed", "limit": 2},
    )
    assert len(out["items"]) == 2 and out["truncated"] and out["notice"]


async def test_update_compliance_clean_device(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_UpdateComplianceStatus").respond(json={"value": [{"CI_ID": 1, "Status": 3}]})
    out = await call(server, "get_device_update_compliance", {"resource_id": 7})
    assert out["compliant"] is True and out["items"] == []


async def test_list_task_sequences_filters(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_TaskSequencePackage").respond(
        json={"value": [{"PackageID": "ABC00001", "Name": "Win11 OSD", "ReferencesCount": 2}]}
    )
    out = await call(server, "list_task_sequences", {"name_contains": "Win"})
    assert out["items"][0]["package_id"] == "ABC00001" and out["items"][0]["references"] == 2
    url = str(route.calls.last.request.url)
    assert "contains" in url and "BootImageID" not in url  # lazy property is never selected


async def test_list_configuration_baselines(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_ConfigurationBaselineInfo").respond(
        json={
            "value": [
                {
                    "CI_ID": 5,
                    "LocalizedDisplayName": "BitLocker",
                    "ComplianceCount": 3,
                    "NonComplianceCount": 1,
                    "FailureCount": 0,
                    "CompliantPercentage": 75.0,
                }
            ]
        }
    )
    out = await call(server, "list_configuration_baselines")
    row = out["items"][0]
    assert row["name"] == "BitLocker" and row["compliant"] == 3 and row["non_compliant"] == 1


async def test_list_baseline_assignments_by_collection(server: Any, api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_BaselineAssignment").respond(
        json={
            "value": [
                {
                    "AssignmentID": 1,
                    "AssignmentName": "CB",
                    "TargetCollectionID": COLLECTION["CollectionID"],
                    "EnforcementEnabled": False,
                }
            ]
        }
    )
    out = await call(
        server, "list_baseline_assignments", {"collection_id": COLLECTION["CollectionID"]}
    )
    assert out["items"][0]["remediation"] is False
    assert "TargetCollectionID" in str(route.calls.last.request.url)
    with pytest.raises(ToolError, match="string_pattern_mismatch"):
        await call(server, "list_baseline_assignments", {"collection_id": "bad id"})


async def test_list_stale_devices_uses_cutoff_and_client_flag(
    server: Any, api: respx.MockRouter
) -> None:
    route = api.get("/wmi/SMS_CombinedDeviceResources").respond(
        json={
            "value": [
                {
                    "ResourceID": 7,
                    "Name": "OLD-1",
                    "IsClient": True,
                    "LastActiveTime": "2026-01-01T00:00:00Z",
                }
            ]
        }
    )
    out = await call(server, "list_stale_devices", {"days": 45})
    assert out["items"][0]["name"] == "OLD-1"
    flt = route.calls.last.request.url.params["$filter"]
    assert "IsClient eq true" in flt and "LastActiveTime lt 20" in flt and flt.endswith("Z")
    await call(server, "list_stale_devices", {"no_client": True})
    assert route.calls.last.request.url.params["$filter"] == "IsClient eq false"
    with pytest.raises(ToolError):
        await call(server, "list_stale_devices", {"days": 0})


async def test_list_software_updates_defaults_and_kb_filter(
    server: Any, api: respx.MockRouter
) -> None:
    route = api.get("/wmi/SMS_SoftwareUpdate").respond(
        json={
            "value": [
                {
                    "CI_ID": 1,
                    "ArticleID": "5031539",
                    "LocalizedDisplayName": "KB5031539",
                    "NumMissing": 3,
                    "NumTotal": 10,
                }
            ]
        }
    )
    out = await call(server, "list_software_updates", {"article_id": "5031539"})
    assert out["items"][0]["missing"] == 3
    flt = route.calls.last.request.url.params["$filter"]
    assert "IsExpired eq false" in flt and "IsSuperseded eq false" in flt
    assert "NumMissing gt 0" in flt and "ArticleID eq '5031539'" in flt
    await call(server, "list_software_updates", {"missing_only": False, "include_superseded": True})
    flt = route.calls.last.request.url.params["$filter"]
    assert "NumMissing" not in flt and "IsSuperseded" not in flt
    with pytest.raises(ToolError):
        await call(server, "list_software_updates", {"article_id": "1' or 1 eq 1"})


async def test_site_health_tools(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_SiteSystemSummarizer").respond(
        json={
            "value": [
                {
                    "SiteSystem": '["Display=\\\\CM01.CONTOSO.COM\\"]MSWNET:["SMS_SITE=ABC"]\\\\CM01.CONTOSO.COM\\',
                    "Role": "SMS Component Server",
                    "Status": 0,
                    "PercentFree": 22,
                }
            ]
        }
    )
    out = await call(server, "list_site_systems")
    assert out["items"][0]["server"] == "CM01.CONTOSO.COM" and "site_system" not in out["items"][0]
    route = api.get("/wmi/SMS_ComponentSummarizer").respond(
        json={
            "value": [
                {"ComponentName": "SMS_AD_SYSTEM_DISCOVERY_AGENT", "Errors": 0, "Warnings": 3}
            ]
        }
    )
    out = await call(server, "list_component_status")
    assert out["items"][0]["warnings"] == 3
    assert (
        route.calls.last.request.url.params["$filter"]
        == "TallyInterval eq '0001128000100008' and (Errors gt 0 or Warnings gt 0)"
    )
    await call(server, "list_component_status", {"problems_only": False})
    assert route.calls.last.request.url.params["$filter"] == "TallyInterval eq '0001128000100008'"


async def test_update_groups_sync_dps_packages(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_AuthorizationList").respond(
        json={
            "value": [
                {
                    "CI_ID": 2,
                    "LocalizedDisplayName": "SUG 2026-12",
                    "NumberOfUpdates": 40,
                    "PercentCompliant": 97.5,
                }
            ]
        }
    )
    assert (await call(server, "list_update_groups"))["items"][0]["updates"] == 40
    api.get("/wmi/SMS_SUPSyncStatus").respond(
        json={
            "value": [
                {
                    "SiteCode": "ABC",
                    "WSUSServerName": "wsus01",
                    "SyncCatalogVersion": 3227,
                    "LastSuccessfulSyncTime": "2026-12-08T22:40:38Z",
                }
            ]
        }
    )
    sync = await call(server, "get_update_sync_status")
    assert (sync[0] if isinstance(sync, list) else sync["result"][0])["wsus_server"] == "wsus01"
    route = api.get("/wmi/SMS_SystemResourceList").respond(
        json={"value": [{"ServerName": "DP01", "SiteCode": "ABC", "SslState": 0}]}
    )
    assert (await call(server, "list_distribution_points"))["items"][0]["server"] == "DP01"
    assert "SMS Distribution Point" in route.calls.last.request.url.params["$filter"]
    api.get("/wmi/SMS_Package").respond(
        json={"value": [{"PackageID": "ABC00001", "Name": "Tool", "PackageSize": 100}]}
    )
    assert (await call(server, "list_packages", {"name_contains": "Too"}))["items"][0][
        "size_kb"
    ] == 100


def unverified_server(**kw: Any) -> Any:
    s = make_settings(enable_unverified=True, **kw)
    return build_server(s, ctx=build_context(s))


async def test_my_permissions_explains_hidden_objects(api: respx.MockRouter) -> None:
    route = api.get("/wmi/SMS_Admin").respond(json={"value": []})
    mcp = unverified_server(username="alice@CORP.EXAMPLE.COM", password="x")
    out = await call(mcp, "get_my_permissions")
    assert out["found"] is False and "Administrative Users" in out["notice"]
    assert "CORP\\alice" in route.calls.last.request.url.params["$filter"]


async def test_my_permissions_with_rows_and_without_name(api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Admin").respond(
        json={"value": [{"AdminID": 5, "LogonName": "CORP\\alice", "DisplayName": "Alice"}]}
    )
    api.get("/wmi/SMS_Admin(5)/RoleNames").respond(json={"value": ["Read-only Analyst"]})
    api.get("/wmi/SMS_Admin(5)/CategoryNames").respond(json={"value": ["Default"]})
    api.get("/wmi/SMS_Admin(5)/CollectionNames").respond(status_code=404, json={})
    out = await call(unverified_server(), "get_my_permissions", {"logon_name": "CORP\\alice"})
    assert out["found"] and out["roles"] == ["Read-only Analyst"]
    assert out["security_scopes"] == ["Default"] and out["collections"] is None
    with pytest.raises(ToolError, match="ambient Kerberos"):
        await call(unverified_server(), "get_my_permissions")
    listing = await call(unverified_server(), "list_administrators", {"name_contains": "ali"})
    assert listing["items"][0]["logon_name"] == "CORP\\alice"


LISTS = [
    (
        "list_users",
        "SMS_R_User",
        {"Name": "contoso\\bob", "Mail": "bob@x.com"},
        "mail",
        "bob@x.com",
        {},
    ),
    (
        "list_auto_deployment_rules",
        "SMS_AutoDeployment",
        {"AutoDeploymentID": 4, "Name": "ADR", "AutoDeploymentEnabled": True},
        "enabled",
        True,
        {},
    ),
    (
        "list_update_deployments",
        "SMS_UpdatesAssignment",
        {"AssignmentID": 1, "AssignmentName": "Patch", "TargetCollectionID": "ABC00001"},
        "collection_id",
        "ABC00001",
        {"collection_id": "ABC00001"},
    ),
    (
        "list_application_deployments",
        "SMS_ApplicationAssignment",
        {"AssignmentID": 1, "ApplicationName": "Tool", "OfferTypeID": 2},
        "offer_type",
        2,
        {"name_contains": "Too"},
    ),
    (
        "list_security_scopes",
        "SMS_SecuredCategory",
        {"CategoryID": "ABC00003", "CategoryName": "Default", "NumberOfObjects": 79},
        "objects",
        79,
        {},
    ),
    (
        "list_alerts",
        "SMS_Alert",
        {"ID": 1, "Name": "DbFree", "AlertState": 5, "Severity": 2},
        "severity",
        2,
        {},
    ),
    (
        "list_folders",
        "SMS_ObjectContainerNode",
        {"ContainerNodeID": 1, "Name": "DEP", "ObjectType": 5000},
        "object_type",
        5000,
        {"object_type": 5000},
    ),
    (
        "list_client_operations",
        "SMS_ClientOperationStatus",
        {"ID": 9, "PrimaryActionType": 22, "TotalClients": 3},
        "action_type",
        22,
        {"collection_id": "ABC00001"},
    ),
]


@pytest.mark.parametrize(("tool", "cls", "row", "key", "expected", "args"), LISTS)
async def test_batch3_list_tools(
    server: Any,
    api: respx.MockRouter,
    tool: str,
    cls: str,
    row: dict[str, Any],
    key: str,
    expected: Any,
    args: dict[str, Any],
) -> None:
    route = api.get(f"/wmi/{cls}").respond(json={"value": [row]})
    out = await call(server, tool, args)
    assert out["items"][0][key] == expected and route.called


async def test_device_inventory_tools(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_G_System_NETWORK_ADAPTER_CONFIGURATION").respond(
        json={
            "value": [
                {
                    "MACAddress": "00:15:5D:00:00:01",
                    "IPAddress": "10.0.0.5",
                    "IPEnabled": True,
                    "ResourceID": 7,
                }
            ]
        }
    )
    out = await call(server, "get_device_network", {"resource_id": 7})
    assert out["items"][0]["ip_addresses"] == "10.0.0.5"
    api.get("/wmi/SMS_G_System_SYSTEM_CONSOLE_USAGE").respond(
        json={"value": [{"TopConsoleUser": "corp\\jdoe", "TotalConsoleTime": 120}]}
    )
    assert (await call(server, "get_device_console_usage", {"resource_id": 7}))[
        "top_user"
    ] == "corp\\jdoe"
    api.get("/wmi/SMS_G_System_TPM").respond(
        json={"value": [{"IsEnabled_InitialValue": True, "SpecVersion": "2.0"}]}
    )
    api.get("/wmi/SMS_G_System_ENCRYPTABLE_VOLUME").respond(
        json={"value": [{"DeviceID": "v1"}, {"DeviceID": "v2"}]}
    )
    sec = await call(server, "get_device_security", {"resource_id": 7})
    assert sec["tpm_present"] and sec["tpm_enabled"] is True and sec["encryptable_volumes"] == 2


async def test_fleet_search_tools(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_G_System_INSTALLED_SOFTWARE").respond(
        json={"value": [{"ResourceID": 7, "ProductName": "Flock", "ProductVersion": "2.2"}]}
    )
    names = api.get("/wmi/SMS_CombinedDeviceResources").respond(
        json={"value": [{"ResourceID": 7, "Name": "PC-1"}]}
    )
    hits = await call(server, "find_devices_with_software", {"product": "Flo"})
    hit = (hits if isinstance(hits, list) else hits["result"])[0]
    assert hit["device_name"] == "PC-1" and hit["version"] == "2.2"
    assert "ResourceID eq 7" in names.calls.last.request.url.params["$filter"]
    api.get("/wmi/SMS_G_System_NETWORK_ADAPTER_CONFIGURATION").respond(
        json={"value": [{"ResourceID": 7, "MACAddress": "00:15:5D:00:00:01"}]}
    )
    macs = await call(server, "find_devices_by_mac", {"mac": "00-15-5d-00-00-01"})
    assert (macs if isinstance(macs, list) else macs["result"])[0]["device_name"] == "PC-1"
    with pytest.raises(ToolError):
        await call(server, "find_devices_by_mac", {"mac": "nope"})
    disk = api.get("/wmi/SMS_G_System_LOGICAL_DISK").respond(
        json={"value": [{"ResourceID": 7, "DeviceID": "C:", "FreeSpace": 900, "Size": 100000}]}
    )
    low = await call(server, "list_devices_low_disk", {"free_mb_below": 1000})
    assert (low if isinstance(low, list) else low["result"])[0]["drive"] == "C:"
    flt = disk.calls.last.request.url.params["$filter"]
    assert "DriveType eq 3" in flt and "FreeSpace lt 1000" in flt


async def test_fleet_summary_counts(server: Any, api: respx.MockRouter) -> None:
    rows = [
        {
            "IsClient": True,
            "DeviceOS": "Windows 10",
            "DeviceOSBuild": "10.0.1",
            "ClientVersion": "5.0",
        },
        {
            "IsClient": True,
            "DeviceOS": "Windows 10",
            "DeviceOSBuild": "10.0.1",
            "ClientVersion": "5.0",
        },
        {"IsClient": False, "DeviceOS": None, "DeviceOSBuild": None, "ClientVersion": None},
    ]
    api.get("/wmi/SMS_CombinedDeviceResources").respond(json={"value": rows})
    out = await call(server, "get_fleet_summary")
    assert out["devices"] == 3 and out["with_client"] == 2 and out["without_client"] == 1
    assert out["by_os"] == {"Windows 10": 2, "unknown": 1} and not out["truncated"]
