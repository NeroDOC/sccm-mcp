from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from sccm_mcp.config import Settings
from sccm_mcp.errors import ConfigError
from sccm_mcp.server import build_contexts, build_server
from sccm_mcp.sites import load_sites
from tests.conftest import call

TOML = """
[sites.prod]
server = "sccm-a.example.com"
auth = "none"

[sites.lab]
server = "sccm-b.example.org"
auth = "none"
"""


def settings_for(tmp_path: Path, toml: str = TOML, **kw: Any) -> Settings:
    cfg = tmp_path / "sites.toml"
    cfg.write_text(toml)
    return Settings(config=cfg, max_retries=0, **kw)


def test_single_site_without_config() -> None:
    s = Settings(server="sccm.example.com", auth="none")
    assert list(load_sites(s)) == ["default"]


def test_server_and_config_are_exclusive(tmp_path: Path) -> None:
    cfg = tmp_path / "s.toml"
    cfg.write_text(TOML)
    with pytest.raises(ValueError, match="exactly one"):
        Settings(server="x.example.com", config=cfg)


def test_sites_load(tmp_path: Path) -> None:
    sites = load_sites(settings_for(tmp_path))
    assert {n: s.server for n, s in sites.items()} == {
        "prod": "sccm-a.example.com",
        "lab": "sccm-b.example.org",
    }


def test_credentials_are_never_inherited_or_read_from_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCCM_MCP_SITE_LAB_PASSWORD", "lab-secret")
    toml = TOML.replace(
        'server = "sccm-b.example.org"', 'server = "sccm-b.example.org"\nusername = "svc@LAB"'
    )
    base = settings_for(tmp_path, toml, username="svc@PROD", password="prod-secret")
    sites = load_sites(base)
    assert sites["prod"].username is None and sites["prod"].password is None
    assert sites["lab"].username == "svc@LAB"
    assert sites["lab"].password is not None
    assert sites["lab"].password.get_secret_value() == "lab-secret"


def test_password_in_file_is_rejected(tmp_path: Path) -> None:
    toml = TOML.replace('auth = "none"', 'auth = "none"\npassword = "x"', 1)
    with pytest.raises(ConfigError, match="SCCM_MCP_SITE_PROD_PASSWORD"):
        load_sites(settings_for(tmp_path, toml))


@pytest.mark.parametrize(
    "toml",
    [
        "",
        '[sites.BAD_NAME]\nserver = "x.example.com"',
        '[sites.a]\nserver = "x.example.com"\nenable_destructive = true',  # needs write
        '[sites.a]\nserver = "x.example.com"\nmax_targets = 0',
        '[sites.a]\nserver = "https://x.example.com/"',
        '[sites.a]\nserver = "x.example.com"\nusername = "only-user"',
    ],
)
def test_invalid_site_files(tmp_path: Path, toml: str) -> None:
    with pytest.raises(ConfigError):
        load_sites(settings_for(tmp_path, toml))


async def test_tools_route_by_site(tmp_path: Path) -> None:
    mcp = build_server(settings_for(tmp_path), ctx=build_contexts(settings_for(tmp_path)))
    with respx.mock(assert_all_called=False) as router:
        router.get("https://sccm-a.example.com/AdminService/wmi/SMS_Site").respond(
            json={"value": [{"SiteCode": "AAA"}]}
        )
        router.get("https://sccm-b.example.org/AdminService/wmi/SMS_Site").respond(
            json={"value": [{"SiteCode": "BBB"}]}
        )
        assert (await call(mcp, "get_site_info", {"site": "prod"}))["site_code"] == "AAA"
        assert (await call(mcp, "get_site_info", {"site": "lab"}))["site_code"] == "BBB"
        assert [r["name"] for r in await call(mcp, "list_sites")] == ["prod", "lab"]


async def test_site_is_required_with_several_and_must_exist(tmp_path: Path) -> None:
    mcp = build_server(settings_for(tmp_path), ctx=build_contexts(settings_for(tmp_path)))
    with pytest.raises(ToolError, match=r"'site' is required.*prod, lab"):
        await call(mcp, "get_site_info")
    with pytest.raises(ToolError, match=r"Unknown site"):
        await call(mcp, "get_site_info", {"site": "nope"})
    with pytest.raises(ToolError):  # pattern guards the name before it reaches any lookup
        await call(mcp, "get_site_info", {"site": "../x"})


async def test_site_optional_with_single_site(server: Any, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Site").respond(json={"value": [{"SiteCode": "ABC"}]})
    assert (await call(server, "get_site_info"))["site_code"] == "ABC"
    assert (await call(server, "list_sites"))[0]["name"] == "default"


def test_audit_entries_carry_the_site(tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    ctx = build_contexts(settings_for(tmp_path, audit_log_path=log))
    ctx.sites["lab"].audit.record("probe")
    assert json.loads(log.read_text().splitlines()[-1])["site"] == "lab"


WRITE_TOML = TOML.replace(
    'server = "sccm-b.example.org"\nauth = "none"',
    'server = "sccm-b.example.org"\nauth = "none"\nenable_write = true\nmax_targets = 3',
)


def test_site_overrides_tiers_and_limits(tmp_path: Path) -> None:
    sites = load_sites(settings_for(tmp_path, WRITE_TOML))
    assert (sites["prod"].enable_write, sites["lab"].enable_write) == (False, True)
    assert (sites["prod"].max_targets, sites["lab"].max_targets) == (25, 3)


async def test_write_tools_exist_if_any_site_enables_write_but_each_site_enforces_its_tier(
    tmp_path: Path, api: respx.MockRouter
) -> None:
    ctx = build_contexts(settings_for(tmp_path, WRITE_TOML))
    assert ctx.sites["prod"].write_client is None and ctx.sites["lab"].write_client is not None
    mcp = build_server(settings_for(tmp_path, WRITE_TOML), ctx=ctx)
    assert "plan_add_collection_members" in {t.name for t in await mcp.list_tools()}
    args = {"collection_id": "P0100012", "resource_ids": [1], "site": "prod"}
    with pytest.raises(ToolError, match="write tier is not enabled"):
        await call(mcp, "plan_add_collection_members", args)
