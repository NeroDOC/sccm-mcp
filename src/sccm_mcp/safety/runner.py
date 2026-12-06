"""Generic plan -> apply orchestration for write and destructive operations.

Tool functions stay thin: they build a ``WriteOperation`` and hand it to ``OperationRunner``.
All safety checks (tier, policy, token, rate limit, audit, read-back) live here, once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from sccm_mcp.config import Settings
from sccm_mcp.errors import ConfirmationRequired, SccmMcpError
from sccm_mcp.safety.audit import AuditLog
from sccm_mcp.safety.plan import Plan, PlanService
from sccm_mcp.safety.policy import Policy
from sccm_mcp.safety.tiers import Tier, require_tier


class WriteOperation(Protocol):
    name: str
    tier: Tier

    async def plan(self, params: dict[str, Any]) -> Plan:
        """Resolve targets (read-only) and run policy checks. Must not change anything."""

    async def execute(self, plan: Plan) -> dict[str, Any]:
        """Perform the change. Called only after a valid token was redeemed."""

    async def verify(self, plan: Plan) -> dict[str, Any]:
        """Read back the actual resulting state."""


@dataclass(frozen=True)
class PlanResult:
    plan_hash: str
    summary: str
    targets: list[dict[str, Any]]
    warnings: list[str]
    confirmation_token: str | None
    expires_in_seconds: int | None
    next_step: str


@dataclass(frozen=True)
class ApplyResult:
    applied: bool
    dry_run: bool
    plan_hash: str
    summary: str
    outcome: dict[str, Any]
    resulting_state: dict[str, Any]


class OperationRunner:
    def __init__(
        self, settings: Settings, plans: PlanService, policy: Policy, audit: AuditLog
    ) -> None:
        self._settings = settings
        self._plans = plans
        self._policy = policy
        self._audit = audit

    async def _build_plan(self, op: WriteOperation, params: dict[str, Any]) -> Plan:
        require_tier(self._settings, op.tier)
        plan = await op.plan(params)
        self._policy.check_target_count(len(plan.targets))
        return plan

    async def plan(self, op: WriteOperation, params: dict[str, Any]) -> PlanResult:
        try:
            plan = await self._build_plan(op, params)
        except SccmMcpError as exc:
            self._audit.record("plan_refused", tool=op.name, params=params, error=str(exc))
            raise
        issued = self._plans.issue(plan)
        self._audit.record(
            "plan", tool=op.name, params=params, targets=plan.targets, plan_hash=plan.plan_hash
        )
        return PlanResult(
            plan_hash=plan.plan_hash,
            summary=plan.summary,
            targets=plan.targets,
            warnings=plan.warnings,
            confirmation_token=issued.token,
            expires_in_seconds=issued.expires_in_seconds,
            next_step=(
                f"Review the targets, then call the apply tool with the same parameters, "
                f"confirm=true and this confirmation_token (valid {issued.expires_in_seconds}s, "
                "single use)."
            ),
        )

    async def apply(
        self,
        op: WriteOperation,
        params: dict[str, Any],
        *,
        confirm: bool,
        confirmation_token: str | None,
        dry_run: bool,
    ) -> ApplyResult:
        try:
            plan = await self._build_plan(op, params)
            if dry_run:
                self._audit.record(
                    "dry_run",
                    tool=op.name,
                    params=params,
                    targets=plan.targets,
                    plan_hash=plan.plan_hash,
                    outcome="not_executed",
                )
                return ApplyResult(False, True, plan.plan_hash, plan.summary, {}, {})
            if not confirm or not confirmation_token:
                raise ConfirmationRequired(
                    "Apply requires confirm=true and the confirmation_token from the plan step "
                    "(or dry_run=true to preview)."
                )
            self._plans.redeem(plan, confirmation_token)
        except SccmMcpError as exc:
            self._audit.record("apply_refused", tool=op.name, params=params, error=str(exc))
            raise

        self._audit.record(
            "apply_start",
            tool=op.name,
            params=params,
            targets=plan.targets,
            plan_hash=plan.plan_hash,
        )
        try:
            async with self._policy.write_slot():
                outcome = await op.execute(plan)
                state = await op.verify(plan)
        except Exception as exc:
            self._audit.record(
                "apply_failed",
                tool=op.name,
                plan_hash=plan.plan_hash,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise
        self._audit.record(
            "apply_done",
            tool=op.name,
            targets=plan.targets,
            plan_hash=plan.plan_hash,
            outcome=outcome,
            resulting_state=state,
        )
        return ApplyResult(True, False, plan.plan_hash, plan.summary, outcome, state)
