from __future__ import annotations

import json
from pathlib import Path

import pytest

from sccm_mcp.errors import BlastRadiusError, ProtectedTargetError, RateLimitError
from sccm_mcp.safety.audit import REDACTED, AuditLog, redact
from sccm_mcp.safety.policy import CollectionRef, Policy
from tests.conftest import make_settings


@pytest.mark.parametrize(
    "ref",
    [
        CollectionRef("SMS00001", "All Systems"),
        CollectionRef("SMS00004", "All Desktop and Server Clients"),
        CollectionRef("P0100012", "All Systems"),  # name match even with a site-code ID
        CollectionRef("P0100012", "Whatever", is_builtin=True),
    ],
)
def test_builtin_collections_refused(ref: CollectionRef) -> None:
    with pytest.raises(ProtectedTargetError, match="built-in"):
        Policy(make_settings()).check_collection(ref)


def test_builtin_allowed_only_by_explicit_id() -> None:
    p = Policy(make_settings(allowed_collection_ids=["SMS00001"]))
    p.check_collection(CollectionRef("SMS00001", "All Systems"))
    with pytest.raises(ProtectedTargetError):
        p.check_collection(CollectionRef("SMS00004", "All Desktop and Server Clients"))


def test_prefix_never_unlocks_builtin() -> None:
    p = Policy(make_settings(allowed_collection_prefixes=["All "]))
    with pytest.raises(ProtectedTargetError, match="built-in"):
        p.check_collection(CollectionRef("SMS00001", "All Systems"))


def test_allow_list_scope() -> None:
    p = Policy(
        make_settings(allowed_collection_prefixes=["Test - "], allowed_collection_ids=["P0100099"])
    )
    p.check_collection(CollectionRef("P0100012", "Test - Pilot"))
    p.check_collection(CollectionRef("P0100099", "Other"))
    with pytest.raises(ProtectedTargetError, match="allow-list"):
        p.check_collection(CollectionRef("P0100013", "Production Servers"))


def test_no_allow_list_permits_custom_collection() -> None:
    Policy(make_settings()).check_collection(CollectionRef("P0100012", "Anything"))


def test_blast_radius() -> None:
    p = Policy(make_settings(max_targets=3))
    p.check_target_count(3)
    with pytest.raises(BlastRadiusError):
        p.check_target_count(4)


async def test_rate_limit() -> None:
    now = [0.0]
    p = Policy(make_settings(write_rate_per_minute=2), clock=lambda: now[0])
    for _ in range(2):
        async with p.write_slot():
            pass
    with pytest.raises(RateLimitError):
        async with p.write_slot():
            pass
    now[0] = 61
    async with p.write_slot():
        pass


def test_redaction() -> None:
    out = redact(
        {
            "password": "p",
            "nested": {"Authorization": "Negotiate abc", "x": "has hunter2 inside"},
            "l": ["hunter2"],
        },
        ["hunter2"],
    )
    assert out["password"] == REDACTED
    assert out["nested"]["Authorization"] == REDACTED
    assert "hunter2" not in json.dumps(out)


def test_audit_file_jsonl_append_only(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "audit.jsonl"
    log = AuditLog(path, ["s3cret"])
    log.record("plan", tool="t", plan_hash="h", params={"token": "abc", "note": "s3cret"})
    log.record("apply_done", tool="t", outcome="ok")
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [e["event"] for e in lines] == ["plan", "apply_done"]
    assert (
        {"ts", "tool"} <= set(lines[0])
        and "s3cret" not in path.read_text()
        and "abc" not in path.read_text()
    )


def test_audit_default_goes_to_stderr_not_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    AuditLog().record("plan", tool="t")
    cap = capsys.readouterr()
    assert cap.out == "" and cap.err.startswith("AUDIT ")
