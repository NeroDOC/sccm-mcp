"""Multi-site support: several ConfigMgr sites (domains) behind one MCP server.

Sites are declared in a TOML file (``SCCM_MCP_CONFIG``). Credentials are *never* read from the file
and never inherited from the global settings: a site gets its password only from
``SCCM_MCP_SITE_<NAME>_PASSWORD``, so one domain's credentials cannot be sent to another's server.
A site may also override its own tiers and write limits (``enable_write``, ``enable_destructive``,
``max_targets``, ``allowed_collection_ids``/``_prefixes``); everything else stays global.
"""

from __future__ import annotations

import os
import re
import tomllib
from typing import Any

from pydantic import SecretStr, ValidationError

from sccm_mcp.config import Settings
from sccm_mcp.errors import ConfigError

_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
# Connection fields a site may set; everything else is global (and `password` comes from env).
_SITE_KEYS = frozenset(
    {
        "server",
        "base_path",
        "auth",
        "username",
        "ca_bundle",
        "insecure_skip_tls_verify",
        "timeout_seconds",
        "max_retries",
        "enable_write",
        "enable_destructive",
        "max_targets",
        "allowed_collection_ids",
        "allowed_collection_prefixes",
    }
)
_PER_SITE = ("server", "username", "password", "ca_bundle")  # reset, never inherited


def password_env(name: str) -> str:
    return "SCCM_MCP_SITE_" + name.upper().replace("-", "_") + "_PASSWORD"


def load_sites(base: Settings) -> dict[str, Settings]:
    """One validated ``Settings`` per site; a single-site setup yields ``{"default": base}``."""
    if base.config is None:
        return {"default": base}
    try:
        with base.config.open("rb") as fh:
            raw = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Cannot read SCCM_MCP_CONFIG: {exc}") from None
    sites = raw.get("sites")
    if not isinstance(sites, dict) or not sites:
        raise ConfigError("SCCM_MCP_CONFIG must define at least one [sites.<name>] table.")
    out: dict[str, Settings] = {}
    for name, cfg in sites.items():
        if not _NAME_RE.fullmatch(name) or not isinstance(cfg, dict):
            raise ConfigError(f"Invalid site name or table: {name!r} (use [a-z0-9_-], max 32).")
        if unknown := set(cfg) - _SITE_KEYS:
            hint = (
                " (passwords come from " + password_env(name) + ")" if "password" in unknown else ""
            )
            raise ConfigError(f"Site {name!r}: unsupported keys {sorted(unknown)}{hint}.")
        values: dict[str, Any] = {k: v for k, v in base.model_dump().items() if k not in _PER_SITE}
        values.update(cfg, config=None)
        if pw := os.environ.get(password_env(name)):
            values["password"] = SecretStr(pw)
        try:
            out[name] = Settings.model_validate(values)
        except ValidationError as exc:
            lines = [f"- {'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
            raise ConfigError(f"Invalid site {name!r}:\n" + "\n".join(lines)) from None
    return out
