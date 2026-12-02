"""MCP server for Microsoft Configuration Manager (AdminService)."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("sccm-mcp")
except PackageNotFoundError:  # pragma: no cover - running from a bare checkout
    __version__ = "0.0.0"
