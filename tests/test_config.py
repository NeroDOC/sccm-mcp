from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sccm_mcp.config import Settings, load_settings
from sccm_mcp.errors import ConfigError


def test_defaults_are_read_only_and_tls_verified() -> None:
    s = Settings(server="sccm.example.com")
    assert s.tier_names == ["read"]
    assert s.insecure_skip_tls_verify is False
    assert s.base_url == "https://sccm.example.com/AdminService"
    assert s.max_targets == 25 and s.plan_ttl_seconds == 300


def test_destructive_requires_write() -> None:
    with pytest.raises(ValidationError, match="requires"):
        Settings(server="a.example.com", enable_destructive=True)
    assert Settings(
        server="a.example.com", enable_write=True, enable_destructive=True
    ).tier_names == [
        "read",
        "write",
        "destructive",
    ]


@pytest.mark.parametrize("bad", ["https://x.example.com", "x.example.com/path", "x y", "", "a@b"])
def test_server_must_be_bare_host(bad: str) -> None:
    with pytest.raises(ValidationError):
        Settings(server=bad)


def test_insecure_and_ca_bundle_exclusive(tmp_path: Path) -> None:
    ca = tmp_path / "ca.pem"
    ca.write_text("x")
    with pytest.raises(ValidationError, match="exclusive"):
        Settings(server="a.example.com", ca_bundle=ca, insecure_skip_tls_verify=True)
    with pytest.raises(ValidationError, match="existing file"):
        Settings(server="a.example.com", ca_bundle=tmp_path / "missing.pem")


def test_credentials_must_be_paired_and_hidden() -> None:
    with pytest.raises(ValidationError, match="together"):
        Settings(server="a.example.com", username="svc")
    s = Settings(server="a.example.com", username="svc", password="hunter2")
    assert "hunter2" not in repr(s) and "hunter2" not in str(s.model_dump())


def test_csv_lists_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCCM_MCP_SERVER", "a.example.com")
    monkeypatch.setenv("SCCM_MCP_ALLOWED_COLLECTION_IDS", "P0100012, P0100013")
    monkeypatch.setenv("SCCM_MCP_ALLOWED_COLLECTION_PREFIXES", "Test - ")
    s = load_settings()
    assert s.allowed_collection_ids == ["P0100012", "P0100013"]
    assert s.allowed_collection_prefixes == ["Test -"] or s.allowed_collection_prefixes == [
        "Test - "
    ]


def test_http_transport_non_loopback_refused() -> None:
    with pytest.raises(ValidationError, match="reverse proxy"):
        Settings(server="a.example.com", transport="streamable-http", http_host="0.0.0.0")  # noqa: S104
    Settings(
        server="a.example.com",
        transport="streamable-http",
        http_host="0.0.0.0",  # noqa: S104
        allow_remote_http=True,
        http_token="t" * 32,
    )


def test_load_settings_friendly_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCCM_MCP_SERVER", raising=False)
    monkeypatch.delenv("SCCM_MCP_CONFIG", raising=False)
    monkeypatch.setenv("SCCM_MCP_DEMO", "false")  # opt out of the no-configuration demo
    with pytest.raises(ConfigError, match="SCCM_MCP_SERVER"):
        load_settings()


def test_no_configuration_means_demo_but_a_half_configured_site_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "SCCM_MCP_SERVER",
        "SCCM_MCP_CONFIG",
        "SCCM_MCP_DEMO",
        "SCCM_MCP_USERNAME",
        "SCCM_MCP_PASSWORD",
        "SCCM_MCP_CA_BUNDLE",
    ):
        monkeypatch.delenv(var, raising=False)
    s = load_settings()
    assert s.demo and s.auth == "none"
    monkeypatch.setenv("SCCM_MCP_USERNAME", "u@EXAMPLE.COM")
    monkeypatch.setenv("SCCM_MCP_PASSWORD", "x")
    with pytest.raises(
        ConfigError, match="SCCM_MCP_SERVER"
    ):  # credentials but no server: a mistake
        load_settings()


@pytest.mark.parametrize("token", [None, "", "short", "with space " * 4])
def test_streamable_http_requires_a_token(token: str | None) -> None:
    with pytest.raises(ValueError, match="SCCM_MCP_HTTP_TOKEN"):
        Settings(server="a.example.com", transport="streamable-http", http_token=token)


def test_stdio_needs_no_token_and_the_transport_flag_is_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCCM_MCP_SERVER", "a.example.com")
    assert load_settings().http_token is None
    with pytest.raises(ConfigError, match="SCCM_MCP_HTTP_TOKEN"):
        load_settings(transport="streamable-http")
