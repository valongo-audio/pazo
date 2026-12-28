"""Tests for the local rotating run log (`pazo.log`) and the MCP `diagnostics` tool."""

from __future__ import annotations

import logging
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from pazo import runlog
from pazo.diagnostics import build_diagnostics_bundle, mcp_bundle_path
from pazo.mcp_server import create_mcp_server, tool_diagnostics
from pazo.paths import pazo_logs_dir


@pytest.fixture(autouse=True)
def _reset_logging():
    runlog.shutdown_logging()
    yield
    runlog.shutdown_logging()


def _enabled_env(home: Path) -> dict[str, str]:
    return {"HOME": str(home), "PAZO_LOG": "on"}


def test_setup_creates_log_at_the_path_diagnostics_reads(tmp_path: Path) -> None:
    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    assert path == pazo_logs_dir(tmp_path, platform_name="darwin", env=_enabled_env(tmp_path)) / "pazo.log"
    assert path is not None and path.is_file()
    assert " INFO start entry=cli version=" in path.read_text(encoding="utf-8")


def test_disabled_by_env_writes_nothing(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "PAZO_LOG": "off"}
    assert runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=env) is None
    runlog.log_event("tool", tool="doctor")
    assert not (tmp_path / "Library").exists()


def test_unwritable_location_turns_logging_off_without_raising(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the support folder should be", encoding="utf-8")
    assert runlog.setup_logging("cli", home=blocker, platform_name="darwin", env=_enabled_env(blocker)) is None
    runlog.log_event("tool", tool="doctor")  # must be a silent no-op


def test_only_allow_listed_fields_and_no_free_text(tmp_path: Path) -> None:
    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    runlog.log_event("tool", tool="doctor", prompt="make me a secret song", path="/Users/x/secret", ok=True)
    text = path.read_text(encoding="utf-8")
    assert "tool=doctor ok=True" in text
    assert "secret" not in text and "prompt" not in text and "/Users/x" not in text


def test_logged_tool_records_name_outcome_and_error_type_only(tmp_path: Path) -> None:
    path = runlog.setup_logging("mcp", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))

    @runlog.logged_tool
    def fine(relative_path: str) -> dict[str, Any]:
        return {"ok": True}

    @runlog.logged_tool
    def refused(relative_path: str) -> dict[str, Any]:
        return {"ok": False, "errors": ["bad /Users/x/private.song"]}

    @runlog.logged_tool
    def boom(relative_path: str) -> dict[str, Any]:
        raise RuntimeError("could not open /Users/x/private.song")

    assert fine("/Users/x/private.song") == {"ok": True}
    refused("/Users/x/private.song")
    with pytest.raises(RuntimeError):
        boom("/Users/x/private.song")
    text = path.read_text(encoding="utf-8")
    assert "tool tool=fine ok=True" in text
    assert "tool tool=refused ok=False" in text
    assert "ERROR tool tool=boom ok=False error=RuntimeError" in text
    assert "private.song" not in text and "/Users/x" not in text


def _fake_helper(folder: Path, body: str, *, name: str = "pazo-link", contract: int = 1) -> Path:
    """An executable that answers `--version` and runs `body` for any other subcommand."""
    path = folder / "private-folder" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys, time\n"
        "print('private stderr', file=sys.stderr)\n"
        "if '--version' in sys.argv:\n"
        f"    print('{{\"contract\": {contract}, \"version\": \"private-version\"}}')\n"
        "    raise SystemExit(0)\n"
        f"{body}\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def _helper_lines(path: Path, sub: str) -> list[str]:
    text = path.read_text(encoding="utf-8")
    assert "private" not in text and "Traceback" not in text and str(path.parent.parent) not in text
    return [line for line in text.splitlines() if " helper " in line and f" sub={sub} " in line]


_posix_only = pytest.mark.skipif(os.name == "nt", reason="the fake helper is a POSIX script")


@_posix_only
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("print('{\"instances\": [], \"note\": \"private stdout\"}')", "status=ok exit=0"),
        ("raise SystemExit(2)", "status=no_link exit=2"),
        ("print('{\"status\": \"bridge_unavailable\"}')", "status=no_link exit=0"),
        ("raise SystemExit(3)", "status=busy exit=3"),
        ("print('{\"status\": \"busy\"}'); raise SystemExit(1)", "status=busy exit=1"),
        ("print('private stdout'); raise SystemExit(7)", "status=nonzero exit=7"),
        ("os.kill(os.getpid(), signal.SIGKILL)", "status=nonzero signal=9"),
        ("time.sleep(30)", "status=timeout"),
    ],
)
def test_each_link_call_logs_its_status_and_nothing_private(tmp_path: Path, body: str, expected: str) -> None:
    from pazo.link import LiveBridgeClient, LinkBridgeError

    path = runlog.setup_logging("mcp", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    bridge = LiveBridgeClient(binary_path=_fake_helper(tmp_path, body), timeout_seconds=2.0)
    try:
        bridge._run_cli("list")
    except LinkBridgeError:
        assert "status=ok" not in expected
    lines = _helper_lines(path, "list")
    assert len(lines) == 1 and f"helper helper=pazo-link sub=list {expected} ms=" in lines[0]
    assert len(_helper_lines(path, "version")) == 1


def test_a_missing_helper_is_logged_as_spawn_failed(tmp_path: Path) -> None:
    from pazo.link import BridgeUnavailableError, LiveBridgeClient, helper_build_version

    path = runlog.setup_logging("mcp", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    missing = tmp_path / "private-folder" / "pazo-midi"
    with pytest.raises(BridgeUnavailableError):
        LiveBridgeClient(binary_path=missing)._run_cli("pull")
    assert helper_build_version(missing) is None
    assert "helper=pazo-link sub=pull status=spawn_failed ms=" in _helper_lines(path, "pull")[0]
    assert "helper=pazo-midi sub=version status=spawn_failed ms=" in _helper_lines(path, "version")[0]


@_posix_only
def test_version_calls_log_a_contract_mismatch(tmp_path: Path) -> None:
    from pazo.diagnostics import _probe_helper_version
    from pazo.link import helper_build_version, probe_native_helper

    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    helper = _fake_helper(tmp_path, "pass", name="pazo-midi", contract=99)
    assert probe_native_helper(helper)[0] is False
    assert helper_build_version(helper) == "private-version"
    assert _probe_helper_version(helper, home=tmp_path)["status"].startswith("contract_mismatch")
    lines = _helper_lines(path, "version")
    assert len(lines) == 3
    assert all("helper=pazo-midi sub=version status=bad_contract exit=0" in line for line in lines)


@_posix_only
def test_native_song_check_logs_the_midi_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pazo.native_check import check_song_natively

    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    helper = _fake_helper(tmp_path, "raise SystemExit(4)", name="renamed-helper")
    monkeypatch.setenv("PAZO_MIDI_BIN", str(helper))
    assert check_song_natively(tmp_path / "private.tradosong", "trado").status == "failed"
    assert "helper=pazo-midi sub=info status=nonzero exit=4 ms=" in _helper_lines(path, "info")[0]
    assert "helper=other sub=version status=ok" in _helper_lines(path, "version")[0]


def test_helper_values_outside_the_closed_sets_become_other(tmp_path: Path) -> None:
    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    runlog.log_helper("/private/bin/pazo-link", "--private", status="private text", ms=1)
    runlog.log_helper("pazo-link", "list", exit="private", status="ok", ms=1)  # type: ignore[arg-type]
    text = path.read_text(encoding="utf-8")
    assert "helper helper=other sub=other status=other ms=1" in text
    assert "private" not in text


@_posix_only
def test_helper_calls_write_nothing_when_the_log_is_off(tmp_path: Path) -> None:
    from pazo.link import LiveBridgeClient

    env = {"HOME": str(tmp_path), "PAZO_LOG": "off"}
    assert runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=env) is None
    LiveBridgeClient(binary_path=_fake_helper(tmp_path, "print('{}')"))._run_cli("list")
    assert not list(tmp_path.rglob("*.log"))


def test_log_rotates_and_stays_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runlog, "MAX_BYTES", 2000)
    path = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=_enabled_env(tmp_path))
    for _ in range(300):
        runlog.log_event("tool", tool="list_catalog", ok=True, ms=3)
    files = sorted(p.name for p in path.parent.iterdir())
    assert files == ["pazo.log", "pazo.log.1", "pazo.log.2"]
    assert all(p.stat().st_size <= 2200 for p in path.parent.iterdir())


def test_setup_is_idempotent(tmp_path: Path) -> None:
    env = _enabled_env(tmp_path)
    first = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=env)
    second = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=env)
    assert first == second
    file_handlers = [h for h in logging.getLogger(runlog.LOGGER_NAME).handlers if isinstance(h, logging.FileHandler)]
    assert len(file_handlers) == 1
    assert first.read_text(encoding="utf-8").count(" start ") == 1


def test_cli_main_logs_command_name_and_exit_code_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pazo import cli

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PAZO_LOG", "on")
    monkeypatch.setattr(cli, "cmd_doctor", lambda **_: 0)
    assert cli.main(["doctor"]) == 0
    runlog.shutdown_logging()
    logs = list(tmp_path.rglob("pazo.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert "cli command=doctor" in text and "profile" not in text
    assert "exit exit=0" in text


def test_diagnostics_bundle_includes_the_log_written_by_the_run(tmp_path: Path) -> None:
    env = _enabled_env(tmp_path)
    runlog.setup_logging("mcp", home=tmp_path, platform_name="darwin", env=env)
    runlog.log_event("tool", tool="doctor", ok=True, ms=5)
    result = build_diagnostics_bundle(
        out_path=tmp_path / "bundle.zip", home=tmp_path, platform_name="darwin", env=env
    )
    assert "logs/pazo.log" in result.included_logs
    with zipfile.ZipFile(result.out_path) as zf:
        assert "tool tool=doctor ok=True" in zf.read("logs/pazo.log").decode("utf-8")


def test_mcp_bundle_path_prefers_desktop_then_home(tmp_path: Path) -> None:
    assert mcp_bundle_path(home=tmp_path).parent == tmp_path
    (tmp_path / "Desktop").mkdir()
    path = mcp_bundle_path(home=tmp_path)
    assert path.parent == tmp_path / "Desktop"
    assert path.name.startswith("pazo-diagnostics-") and path.suffix == ".zip"


def test_tool_diagnostics_writes_a_zip_at_the_fixed_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Desktop").mkdir()
    result = tool_diagnostics()
    assert result["ok"] is True
    zip_path = Path(result["path"])
    assert zip_path.parent == tmp_path / "Desktop" and zip_path.is_file()
    names = {entry["name"] for entry in result["entries"]}
    assert {"versions.json", "doctor.json"} <= names
    assert "review" in result["note"]
    with zipfile.ZipFile(zip_path) as zf:
        assert "doctor.json" in zf.namelist()


def test_tool_diagnostics_reports_failure_instead_of_raising(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pazo import mcp_server

    def fail(**_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(mcp_server, "build_diagnostics_bundle", fail)
    assert tool_diagnostics() == {"ok": False, "errors": ["disk full"]}


def test_server_registers_diagnostics_without_a_path_argument() -> None:
    try:
        server = create_mcp_server()
    except ImportError:
        pytest.skip("optional 'mcp' package not installed in this interpreter")
    tools = server._tool_manager._tools
    assert "diagnostics" in tools
    assert set(tools["diagnostics"].parameters.get("properties", {})) == set()


def test_instrumented_server_keeps_the_tool_signature() -> None:
    import inspect

    try:
        server = create_mcp_server()
    except ImportError:
        pytest.skip("optional 'mcp' package not installed in this interpreter")
    original = inspect.signature(type(server).tool)
    assert list(inspect.signature(server.tool).parameters) == [p for p in original.parameters if p != "self"]
