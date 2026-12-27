"""Configuration via environment variables (``SCCM_MCP_*``). ``.env`` is for local dev only."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from sccm_mcp.errors import ConfigError

_SERVER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,252}(:\d{1,5})?")
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}
_DEMO_TIERS = ("enable_write", "enable_destructive", "enable_unverified")
_CONNECTION_KEYS = ("username", "password", "ca_bundle", "base_path", "insecure_skip_tls_verify")
_BASE_PATH_RE = re.compile(r"/[A-Za-z0-9_./\-]{0,200}")
_HTTP_TOKEN_RE = re.compile(r"[A-Za-z0-9._~+/=\-]{32,512}")


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [p.strip() for p in value.split(",") if p.strip()]
    return value


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SCCM_MCP_", extra="ignore", frozen=True)

    # --- connection ---
    server: str | None = Field(
        None, description="SMS Provider FQDN, e.g. sccm.example.com (optional :port)."
    )
    config: Path | None = Field(
        None, description="TOML file with several site profiles (multi-site); see README."
    )
    demo: bool = Field(
        False, description="Serve a fictional in-memory site: no ConfigMgr and no network needed."
    )
    base_path: str = "/AdminService"
    auth: Literal["negotiate", "none"] = "negotiate"
    username: str | None = None
    password: SecretStr | None = None
    insecure_skip_tls_verify: bool = False
    ca_bundle: Path | None = None
    timeout_seconds: float = Field(30.0, gt=0, le=300)
    max_retries: int = Field(3, ge=0, le=5)

    # --- output shaping ---
    default_page_size: int = Field(50, ge=1, le=1000)
    max_page_size: int = Field(200, ge=1, le=1000)

    # --- tiers ---
    enable_write: bool = False
    enable_destructive: bool = False
    enable_unverified: bool = False

    # --- safety limits ---
    max_targets: int = Field(25, ge=1, le=1000)
    plan_ttl_seconds: int = Field(300, ge=30, le=3600)
    allowed_collection_ids: Annotated[list[str], NoDecode] = Field(default_factory=list)
    allowed_collection_prefixes: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Tool filters (server-wide): names, e.g. "remove_collection_members". Empty enabled_tools
    # = every tool of the active tiers; disabled_tools always wins. Unknown names are an error.
    enabled_tools: Annotated[list[str], NoDecode] = Field(default_factory=list)
    disabled_tools: Annotated[list[str], NoDecode] = Field(default_factory=list)
    write_rate_per_minute: int = Field(30, ge=1, le=600)
    # Every tool call, reads included.
    call_rate_per_minute: int = Field(120, ge=1, le=6000)
    max_concurrent_writes: int = Field(2, ge=1, le=10)

    # --- logging / audit ---
    audit_log_path: Path | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- transport ---
    transport: Literal["stdio", "streamable-http"] = "stdio"
    http_host: str = "127.0.0.1"
    http_port: int = Field(8000, ge=1, le=65535)
    allow_remote_http: bool = False
    # Clients of streamable-http send it as "Authorization: Bearer <token>"; stdio ignores it.
    http_token: SecretStr | None = None
    # Browser origins accepted on a non-loopback bind, e.g. https://mcp.example.com
    http_allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    _split_ids = field_validator(
        "allowed_collection_ids",
        "allowed_collection_prefixes",
        "enabled_tools",
        "disabled_tools",
        "http_allowed_origins",
        mode="before",
    )(_split_csv)

    @field_validator("server")
    @classmethod
    def _check_server(cls, v: str | None) -> str | None:
        if v is not None and not _SERVER_RE.fullmatch(v):
            raise ValueError(
                "must be a bare host name (optionally host:port), without scheme or path"
            )
        return v

    @field_validator("base_path")
    @classmethod
    def _check_base_path(cls, v: str) -> str:
        v = v.rstrip("/")
        if not _BASE_PATH_RE.fullmatch(v) or ".." in v:
            raise ValueError("must be an absolute URL path such as /AdminService")
        return v

    @model_validator(mode="before")
    @classmethod
    def _demo_defaults(cls, data: object) -> object:
        """Demo mode needs no server: fill in an invented one and switch authentication off."""
        if not isinstance(data, dict) or data.get("server") or data.get("config"):
            return data
        flag = str(data.get("demo", "")).lower()
        # Without any connection setting at all the server runs the demo (SCCM_MCP_DEMO=false
        # restores the "missing SCCM_MCP_SERVER" error); a half-configured site stays an error.
        unconfigured = all(data.get(k) is None for k in ("server", "config", *_CONNECTION_KEYS))
        if flag in _TRUE or (flag not in _FALSE and unconfigured):
            # The demo site is fictional and in memory, so every tier is on unless set explicitly.
            tiers = {k: True for k in _DEMO_TIERS if data.get(k) is None}
            return {**tiers, **data, "demo": True, "server": "demo.example.com", "auth": "none"}
        return data

    @model_validator(mode="after")
    def _check_consistency(self) -> Settings:
        if (self.server is None) == (self.config is None):
            raise ValueError("set exactly one of SCCM_MCP_SERVER (one site) or SCCM_MCP_CONFIG")
        if self.enable_destructive and not self.enable_write:
            raise ValueError("SCCM_MCP_ENABLE_DESTRUCTIVE requires SCCM_MCP_ENABLE_WRITE=true")
        if self.insecure_skip_tls_verify and self.ca_bundle is not None:
            raise ValueError(
                "ca_bundle (SCCM_MCP_CA_BUNDLE) and insecure_skip_tls_verify are exclusive"
            )
        if self.ca_bundle is not None and not self.ca_bundle.is_file():
            raise ValueError("ca_bundle (SCCM_MCP_CA_BUNDLE) does not point to an existing file")
        if self.default_page_size > self.max_page_size:
            raise ValueError("default_page_size must not exceed max_page_size")
        if (self.username is None) != (self.password is None):
            raise ValueError("SCCM_MCP_USERNAME and SCCM_MCP_PASSWORD must be set together")
        loopback = self.http_host in LOOPBACK_HOSTS
        if self.transport == "streamable-http" and not self.allow_remote_http and not loopback:
            raise ValueError(
                "binding streamable-http to a non-loopback address requires "
                "SCCM_MCP_ALLOW_REMOTE_HTTP=true and a reverse proxy that terminates TLS"
            )
        if self.transport == "streamable-http" and not (
            self.http_token and _HTTP_TOKEN_RE.fullmatch(self.http_token.get_secret_value())
        ):
            raise ValueError(
                "streamable-http requires SCCM_MCP_HTTP_TOKEN: at least 32 characters without "
                'spaces, e.g. python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        return self

    @property
    def base_url(self) -> str:
        if self.server is None:
            raise ConfigError("No SCCM_MCP_SERVER: this is a multi-site configuration.")
        return f"https://{self.server}{self.base_path}"

    @property
    def secret_values(self) -> list[str]:
        return [s.get_secret_value() for s in (self.password, self.http_token) if s]

    @property
    def tier_names(self) -> list[str]:
        tiers = ["read"]
        if self.enable_write:
            tiers.append("write")
        if self.enable_destructive:
            tiers.append("destructive")
        return tiers


def load_settings(env_file: str | None = None, **overrides: Any) -> Settings:
    """Load settings, converting pydantic errors into a readable ``ConfigError``."""
    from pydantic import ValidationError

    try:
        return Settings(_env_file=env_file, **overrides)
    except ValidationError as exc:
        lines = [
            f"- {'.'.join(str(p) for p in e['loc']) or 'config'}: {e['msg']}" for e in exc.errors()
        ]
        raise ConfigError("Invalid configuration:\n" + "\n".join(lines)) from None
