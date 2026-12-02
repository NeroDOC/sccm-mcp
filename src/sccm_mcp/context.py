"""Application context shared by tool modules (built once in ``server.build_context``)."""

from __future__ import annotations

from dataclasses import dataclass

from sccm_mcp.client.read import ReadClient
from sccm_mcp.client.reader import Reader
from sccm_mcp.client.write import WriteClient
from sccm_mcp.config import Settings
from sccm_mcp.safety.audit import AuditLog
from sccm_mcp.safety.plan import PlanService
from sccm_mcp.safety.policy import Policy
from sccm_mcp.safety.runner import OperationRunner


@dataclass
class AppContext:
    settings: Settings
    read_client: ReadClient
    reader: Reader
    audit: AuditLog
    plans: PlanService
    policy: Policy
    runner: OperationRunner
    # None unless SCCM_MCP_ENABLE_WRITE=true: with the write tier off no object able to send a
    # non-GET request exists at all.
    write_client: WriteClient | None = None
