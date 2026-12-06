from __future__ import annotations

import pytest

from sccm_mcp.errors import ExpiredTokenError, InvalidTokenError
from sccm_mcp.safety.plan import Plan, PlanService


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def plan(**over: object) -> Plan:
    base = {"tool": "t", "params": {"a": 1}, "targets": [{"id": 1}], "summary": "s"}
    return Plan(**{**base, **over})  # type: ignore[arg-type]


def test_roundtrip_single_use() -> None:
    svc = PlanService(300, Clock())
    tok = svc.issue(plan()).token
    svc.redeem(plan(), tok)
    with pytest.raises(InvalidTokenError, match="already used"):
        svc.redeem(plan(), tok)


def test_expiry() -> None:
    clk = Clock()
    svc = PlanService(300, clk)
    tok = svc.issue(plan()).token
    clk.t += 300
    with pytest.raises(ExpiredTokenError):
        svc.redeem(plan(), tok)


@pytest.mark.parametrize(
    "changed",
    [{"params": {"a": 2}}, {"targets": [{"id": 2}]}, {"tool": "other"}, {"targets": []}],
)
def test_parameter_or_target_change_invalidates(changed: dict[str, object]) -> None:
    svc = PlanService(300, Clock())
    tok = svc.issue(plan()).token
    with pytest.raises(InvalidTokenError, match="changed"):
        svc.redeem(plan(**changed), tok)
    svc.redeem(plan(), tok)  # a refused attempt does not burn the token


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t[:-2] + "xx",
        lambda t: "x" + t,
        lambda t: t.split(".")[0],
        lambda t: "",
        lambda t: "a.b",
    ],
)
def test_tampering(mutate) -> None:  # type: ignore[no-untyped-def]
    svc = PlanService(300, Clock())
    tok = svc.issue(plan()).token
    with pytest.raises(InvalidTokenError):
        svc.redeem(plan(), mutate(tok))


def test_token_from_other_process_is_rejected() -> None:
    tok = PlanService(300, Clock(), key=b"k" * 32).issue(plan()).token
    with pytest.raises(InvalidTokenError):
        PlanService(300, Clock(), key=b"j" * 32).redeem(plan(), tok)


def test_hash_is_order_independent() -> None:
    assert plan(params={"a": 1, "b": 2}).plan_hash == plan(params={"b": 2, "a": 1}).plan_hash


def test_outstanding_cap() -> None:
    svc = PlanService(300, Clock())
    first = svc.issue(plan()).token
    for _ in range(300):
        svc.issue(plan())
    with pytest.raises(InvalidTokenError):
        svc.redeem(plan(), first)
