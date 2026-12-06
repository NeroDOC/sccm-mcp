"""Destructive-tier tools.

Intentionally empty in v0.1: tools land here only after their AdminService call has been
verified (see docs/DECISIONS.md and the roadmap). Every tool added here must go through
`OperationRunner` (plan -> confirmation token -> apply) and never talk to the client directly.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from sccm_mcp.context import AppContext


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    del mcp, ctx  # no destructive-tier tools in this release
