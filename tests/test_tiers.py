from __future__ import annotations

import contextlib
from typing import Any

import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from starlette.testclient import TestClient

from sccm_mcp import __version__
from sccm_mcp.client.read import ReadClient
from sccm_mcp.client.write import WriteClient
from sccm_mcp.errors import ReadOnlyViolation, TierDisabledError
from sccm_mcp.safety.tiers import Tier
from sccm_mcp.server import build_context, build_server, http_options
from tests.conftest import DEVICE, call, make_settings

READ_TOOLS = {
    "get_site_info",
    "get_device",
    "search_devices",
    "get_device_collections",
    "list_collections",
    "get_collection_members",
    "get_client_status",
    "list_applications",
    "list_deployments",
    "list_sites",
    "get_device_deployments",
    "get_device_timeline",
    "list_unused_collections",
    "get_site_health",
    "compare_sites",
    "get_devices",
    "compare_devices",
    "find_duplicate_devices",
    "compare_collections",
    "list_empty_collections",
    "list_unused_applications",
    "list_failed_deployments",
    "list_upcoming_deadlines",
    "get_audit_log",
    "get_primary_users",
    "get_collection_rules",
    "get_device_hardware",
    "get_device_software",
    "get_deployment_results",
    "get_device_update_compliance",
    "list_task_sequences",
    "list_configuration_baselines",
    "list_baseline_assignments",
    "list_stale_devices",
    "list_software_updates",
    "list_update_groups",
    "get_update_sync_status",
    "list_distribution_points",
    "list_packages",
    "list_site_systems",
    "list_component_status",
    "list_users",
    "get_deployment",
    "list_deployment_types",
    "get_application_dependencies",
    "get_collection_variables",
    "get_update_group",
    "get_distribution_point",
    "get_device_services",
    "get_device_profiles",
    "get_device_defender",
    "get_device_bitlocker",
    "get_user_devices",
    "find_devices_by_serial",
    "find_devices_by_ip",
    "find_devices_by_model",
    "hardware_model_report",
    "software_version_report",
    "find_devices_without_software",
    "find_devices_without_tpm",
    "get_site_maintenance_tasks",
    "list_content_status",
    "get_content_status",
    "get_device_compliance",
    "list_noncompliant_baseline_devices",
    "list_configuration_items",
    "list_queries",
    "get_query",
    "get_application",
    "list_superseded_applications",
    "get_baseline",
    "find_devices_by_os_build",
    "get_software_update",
    "list_noncompliant_devices",
    "get_collection",
    "list_unapproved_or_blocked_devices",
    "get_user",
    "get_user_collections",
    "get_user_deployments",
    "list_auto_deployment_rules",
    "list_update_deployments",
    "list_application_deployments",
    "list_security_scopes",
    "list_alerts",
    "list_folders",
    "list_client_operations",
    "get_device_network",
    "get_device_console_usage",
    "get_device_security",
    "find_devices_by_mac",
    "find_devices_with_software",
    "list_devices_low_disk",
    "get_fleet_summary",
}


def fake_registrar(tool_name: str) -> Any:
    def reg(mcp: Any, ctx: Any) -> None:
        async def fn() -> str:
            return "ok"

        fn.__name__ = tool_name
        mcp.tool(name=tool_name)(fn)

    return reg


REGS = {
    Tier.READ: fake_registrar("r"),
    Tier.WRITE: fake_registrar("w"),
    Tier.DESTRUCTIVE: fake_registrar("d"),
}


async def names(**kw: Any) -> set[str]:
    s = make_settings(**kw)
    return {
        t.name for t in await build_server(s, ctx=build_context(s), registrars=REGS).list_tools()
    }


async def test_disabled_tiers_are_not_registered() -> None:
    assert await names() == {"r"}
    assert await names(enable_write=True) == {"r", "w"}
    assert await names(enable_write=True, enable_destructive=True) == {"r", "w", "d"}


async def test_default_server_lists_only_read_only_annotated_tools() -> None:
    s = make_settings()
    tools = await build_server(s, ctx=build_context(s)).list_tools()
    assert {t.name for t in tools} == READ_TOOLS
    for t in tools:
        assert t.title and t.annotations is not None
        assert t.annotations.read_only_hint is True and t.annotations.destructive_hint is False
        assert t.annotations.idempotent_hint is True


def test_write_client_absent_unless_enabled() -> None:
    assert build_context(make_settings()).write_client is None
    assert build_context(make_settings(enable_write=True)).write_client is not None
    with pytest.raises(TierDisabledError):
        WriteClient.from_settings(make_settings())


def test_read_client_has_no_write_methods() -> None:
    for attr in ("post", "put", "patch", "delete", "request", "send"):
        assert not hasattr(ReadClient, attr)


async def test_no_non_get_request_with_tiers_disabled(api: respx.MockRouter) -> None:
    s = make_settings()
    ctx = build_context(s)
    mcp = build_server(s, ctx=ctx)
    api.route().respond(json={"value": [DEVICE]})
    calls: list[tuple[str, dict[str, Any]]] = [
        ("get_site_info", {}),
        ("get_device", {"resource_id": 1}),
        ("search_devices", {"name": "PC"}),
        ("get_device_collections", {"resource_id": 1}),
        ("list_collections", {}),
    ]
    for name, args in calls:
        with contextlib.suppress(Exception):  # response-shape errors are irrelevant here
            await call(mcp, name, args)
    assert api.calls and all(c.request.method == "GET" for c in api.calls)
    # Even bypassing the public API, the transport guard refuses anything but GET.
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ReadOnlyViolation):
            await ctx.read_client._core.request(method, "wmi/SMS_Collection")
        with pytest.raises(ReadOnlyViolation):
            await ctx.read_client._core._client.request(method, "wmi/SMS_Collection")
    assert all(c.request.method == "GET" for c in api.calls)


async def test_tool_filters() -> None:
    s = make_settings(enable_write=True, disabled_tools=["remove_collection_members"])
    got = {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert "remove_collection_members" not in got and "add_collection_members" in got
    s = make_settings(enabled_tools=["get_device", "list_sites"], disabled_tools=["list_sites"])
    got = {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert got == {"get_device"}  # disabled wins over enabled


def test_unknown_tool_name_is_a_config_error() -> None:
    from sccm_mcp.errors import ConfigError

    for kw in ({"disabled_tools": ["remove_collection_member"]}, {"enabled_tools": ["nope"]}):
        s = make_settings(**kw)
        with pytest.raises(ConfigError, match="Unknown tool name"):
            build_server(s, ctx=build_context(s))
    # names of tools from tiers that are off are valid (they are simply not exposed)
    s = make_settings(disabled_tools=["add_collection_members"])
    build_server(s, ctx=build_context(s))


async def test_unknown_tool_is_a_protocol_error() -> None:
    s = make_settings()
    with pytest.raises(MCPError, match="Unknown tool"):
        await build_server(s, ctx=build_context(s)).call_tool("nope", {})


async def test_every_tool_call_counts_against_one_rate_limit() -> None:
    s = make_settings(call_rate_per_minute=2)
    mcp = build_server(s, ctx=build_context(s))
    await mcp.call_tool("list_sites", {})
    await mcp.call_tool("list_sites", {})
    with pytest.raises(ToolError, match="tool calls in the last minute"):
        await mcp.call_tool("list_sites", {})


def test_server_reports_its_own_version() -> None:
    s = make_settings()
    assert build_server(s, ctx=build_context(s)).version == __version__


@pytest.mark.parametrize(
    "origin,status",
    [("https://mcp.example.com", 200), (None, 200), ("http://evil.example.com", 403)],
)
def test_remote_http_validates_origin(origin: str | None, status: int) -> None:
    s = make_settings(
        transport="streamable-http",
        http_host="0.0.0.0",  # noqa: S104
        allow_remote_http=True,
        http_token="t" * 32,
        http_allowed_origins=["https://mcp.example.com"],
    )
    options = http_options(s)
    options.pop("port")
    app = build_server(s, ctx=build_context(s)).streamable_http_app(**options)
    headers = (
        {"Accept": "application/json, text/event-stream"}
        | {"Authorization": f"Bearer {'t' * 32}"}
        | ({"Origin": origin} if origin else {})
    )
    with TestClient(app, base_url="http://proxy.internal") as client:
        assert client.post("/mcp", json=INIT, headers=headers).status_code == status


INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "c", "version": "1"},
    },
}


@pytest.mark.parametrize(
    "authorization,status",
    [
        (f"Bearer {'t' * 32}", 200),
        (f"bearer {'t' * 32}", 200),
        (None, 401),
        (f"Bearer {'x' * 32}", 401),
        ("t" * 32, 401),
    ],
)
def test_http_requires_the_bearer_token(authorization: str | None, status: int) -> None:
    s = make_settings(transport="streamable-http", http_token="t" * 32)
    app = build_server(s, ctx=build_context(s)).streamable_http_app(host="127.0.0.1")
    headers = {"Accept": "application/json, text/event-stream"} | (
        {"Authorization": authorization} if authorization else {}
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.post("/mcp", json=INIT, headers=headers).status_code == status
