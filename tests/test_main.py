from __future__ import annotations

import pytest

from sccm_mcp.server import main


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ei:
        main(["--version"])
    assert ei.value.code == 0 and "sccm-mcp" in capsys.readouterr().out


def test_bad_config_exits_2_with_message_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("SCCM_MCP_SERVER", raising=False)
    monkeypatch.setenv("SCCM_MCP_DEMO", "false")  # without it the unconfigured server runs the demo
    with pytest.raises(SystemExit) as ei:
        main([])
    cap = capsys.readouterr()
    assert ei.value.code == 2 and "Invalid configuration" in cap.err and cap.out == ""
