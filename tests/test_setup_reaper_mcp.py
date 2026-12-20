"""Optional third-party REAPER integration."""
import json
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import patch

from pazo.setup_env import REAPER_MCP_PACKAGE, run_setup

ROOT = Path(__file__).resolve().parents[1]


def setup(home, **kwargs):
    return run_setup(home=home, repo_root=ROOT, clients="codex,claude-code,opencode",
                     profile="trado", platform_name="darwin", reaper_mcp=True, env={}, **kwargs)


def test_optional_install_registers_all_clients_and_preserves_existing(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"reaper-mcp": {"command": "custom"}}}))
    with patch("pazo.setup_env.subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run:
        assert setup(home) == 0
        assert run.call_args.args[0][-2:] == ["twelvetake-reaper-mcp", "--install-bridge"]
        assert REAPER_MCP_PACKAGE in run.call_args.args[0]
        assert setup(home) == 0
    assert json.loads((home / ".claude.json").read_text())["mcpServers"]["reaper-mcp"] == {"command": "custom"}
    codex = tomllib.loads((home / ".codex/config.toml").read_text())
    assert REAPER_MCP_PACKAGE in codex["mcp_servers"]["reaper-mcp"]["args"]
    assert "pazo-mcp" in codex["mcp_servers"]
    opencode = json.loads((home / ".config/opencode/opencode.json").read_text())
    assert REAPER_MCP_PACKAGE in opencode["mcp"]["reaper-mcp"]["command"]


def test_dry_run_never_executes_or_writes(tmp_path):
    with patch("pazo.setup_env.subprocess.run") as run:
        assert setup(tmp_path, dry_run=True) == 0
    run.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_failed_install_does_not_register_reaper(tmp_path):
    with patch("pazo.setup_env.subprocess.run", return_value=subprocess.CompletedProcess([], 1)):
        assert run_setup(
            home=tmp_path, repo_root=ROOT, clients="codex",
            profile="full", platform_name="darwin", reaper_mcp=True, env={},
        ) == 1
    codex = tomllib.loads((tmp_path / ".codex/config.toml").read_text())
    assert "reaper-mcp" not in codex["mcp_servers"]
    assert (tmp_path / "Music/Vital/User/Presets/Pazo").is_dir()


def test_conflicting_options_do_not_write(tmp_path):
    assert setup(tmp_path, skip_mcp=True) == 2
    assert setup(tmp_path, uninstall=True) == 2
    assert list(tmp_path.iterdir()) == []
