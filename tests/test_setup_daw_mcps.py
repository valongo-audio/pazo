"""Tests for opt-in --ableton-mcp and --bitwig-mcp setup flows."""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

from pazo import cli, setup_env


def _setup_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "skills" / "pazo").mkdir(parents=True)
    (repo / "skills" / "pazo" / "SKILL.md").write_text("# Pazo\n", encoding="utf-8")
    (repo / "skills" / "trado").mkdir(parents=True)
    (repo / "skills" / "trado" / "SKILL.md").write_text("# Trado\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text('[project]\nname = "pazo"\n', encoding="utf-8")
    return repo


def test_ableton_mcp_dry_run_writes_nothing(tmp_path: Path, monkeypatch) -> None:
    repo = _setup_fake_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(
        setup_env,
        "_download_verified_bytes",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("should not download in dry-run")),
    )

    rc = setup_env.run_setup(
        dry_run=True,
        ableton_mcp=True,
        clients="codex,antigravity",
        home=home,
        repo_root=repo,
        platform_name="darwin",
        env={},
    )
    assert rc == 0
    assert not setup_env.ableton_remote_script_path(home, platform_name="darwin").exists()
    assert not (home / ".codex/config.toml").exists()
    assert not (home / ".gemini/config/mcp_config.json").exists()


def test_ableton_mcp_installs_script_and_registers_clients(tmp_path: Path, monkeypatch) -> None:
    repo = _setup_fake_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    script_bytes = b"# fake AbletonMCP remote script\n"
    script_sha = hashlib.sha256(script_bytes).hexdigest()
    monkeypatch.setattr(setup_env, "ABLETON_MCP_SCRIPT_SHA256", script_sha)
    monkeypatch.setattr(setup_env, "_download_verified_bytes", lambda url, sha: script_bytes)
    monkeypatch.setattr(setup_env, "find_uv", lambda *_a, **_kw: "/opt/bin/uv")

    # Existing differing script should be backed up.
    script_dst = setup_env.ableton_remote_script_path(home, platform_name="darwin")
    script_dst.parent.mkdir(parents=True)
    script_dst.write_bytes(b"# old script\n")

    # Pre-existing ableton-mcp in Cursor must be preserved.
    cursor_cfg = home / ".cursor/mcp.json"
    cursor_cfg.parent.mkdir(parents=True)
    cursor_cfg.write_text(json.dumps({"mcpServers": {"ableton-mcp": {"command": "custom"}}}), encoding="utf-8")

    rc = setup_env.run_setup(
        ableton_mcp=True,
        clients="antigravity,codex,cursor,opencode,vscode",
        home=home,
        repo_root=repo,
        platform_name="darwin",
        env={},
    )
    assert rc == 0
    assert script_dst.read_bytes() == script_bytes
    assert script_dst.with_name("__init__.py.bak").read_bytes() == b"# old script\n"

    ag = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert ag["mcpServers"]["ableton-mcp"]["command"] == "/opt/bin/uv"
    assert setup_env.ABLETON_MCP_PACKAGE in ag["mcpServers"]["ableton-mcp"]["args"]

    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["ableton-mcp"]["command"] == "/opt/bin/uv"

    cursor = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    assert cursor["mcpServers"]["ableton-mcp"] == {"command": "custom"}

    # Uninstall removes pazo-mcp but keeps ableton-mcp and the Remote Script.
    rc_un = setup_env.run_setup(
        uninstall=True,
        clients="antigravity,codex",
        home=home,
        repo_root=repo,
        platform_name="darwin",
        env={},
    )
    assert rc_un == 0
    ag_after = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert "pazo-mcp" not in ag_after["mcpServers"]
    assert "ableton-mcp" in ag_after["mcpServers"]
    assert script_dst.is_file()


def test_bitwig_mcp_installs_extension_and_registers_http_clients(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = _setup_fake_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    ext_bytes = b"PK\x03\x04fake-wigai-bwextension"
    ext_sha = hashlib.sha256(ext_bytes).hexdigest()
    monkeypatch.setattr(setup_env, "BITWIG_MCP_EXTENSION_SHA256", ext_sha)
    monkeypatch.setattr(setup_env, "_download_verified_bytes", lambda url, sha: ext_bytes)

    rc = setup_env.run_setup(
        bitwig_mcp=True,
        clients="antigravity,claude-code,claude-desktop,codex,cursor,opencode,vscode,lm-studio",
        home=home,
        repo_root=repo,
        platform_name="darwin",
        env={},
    )
    assert rc == 0
    ext_dst = setup_env.bitwig_extension_path(home, platform_name="darwin")
    assert ext_dst.read_bytes() == ext_bytes

    ag = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert ag["mcpServers"]["wigai"] == {"serverUrl": setup_env.BITWIG_MCP_URL}

    claude_code = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
    assert claude_code["mcpServers"]["wigai"] == {"type": "http", "url": setup_env.BITWIG_MCP_URL}

    cursor = json.loads((home / ".cursor/mcp.json").read_text(encoding="utf-8"))
    assert cursor["mcpServers"]["wigai"] == {"url": setup_env.BITWIG_MCP_URL}

    lm = json.loads((home / ".lmstudio/mcp.json").read_text(encoding="utf-8"))
    assert lm["mcpServers"]["wigai"] == {"url": setup_env.BITWIG_MCP_URL}

    opencode = json.loads((home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))
    assert opencode["mcp"]["wigai"] == {"type": "remote", "url": setup_env.BITWIG_MCP_URL, "enabled": True}

    vscode = json.loads(
        (home / "Library/Application Support/Code/User/mcp.json").read_text(encoding="utf-8")
    )
    assert vscode["servers"]["wigai"] == {"type": "http", "url": setup_env.BITWIG_MCP_URL}

    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["wigai"] == {"url": setup_env.BITWIG_MCP_URL}

    # Claude Desktop must NOT get an invalid raw url entry in claude_desktop_config.json.
    cd = json.loads(
        (home / "Library/Application Support/Claude/claude_desktop_config.json").read_text(encoding="utf-8")
    )
    assert "wigai" not in cd["mcpServers"]
    assert "Settings > Connectors" in capsys.readouterr().out


def test_failed_download_skips_registration_without_blocking_pazo_setup(tmp_path: Path, monkeypatch) -> None:
    repo = _setup_fake_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(
        setup_env,
        "_download_verified_bytes",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("SHA-256 mismatch")),
    )

    rc = setup_env.run_setup(
        bitwig_mcp=True,
        clients="codex",
        home=home,
        repo_root=repo,
        platform_name="darwin",
        env={},
    )
    assert rc == 1
    assert (home / "Music/Vital/User/Presets/Pazo").is_dir()
    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert "pazo-mcp" in codex["mcp_servers"]
    assert "wigai" not in codex["mcp_servers"]


def test_flags_reject_uninstall_and_skip_mcp(tmp_path: Path) -> None:
    repo = _setup_fake_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    for kwargs in (
        {"ableton_mcp": True, "uninstall": True},
        {"ableton_mcp": True, "skip_mcp": True},
        {"bitwig_mcp": True, "uninstall": True},
        {"bitwig_mcp": True, "skip_mcp": True},
    ):
        assert setup_env.run_setup(home=home, repo_root=repo, env={}, **kwargs) == 2


def test_cli_forwards_ableton_and_bitwig_flags(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_run_setup(**kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(cli, "run_setup", fake_run_setup)
    rc = cli.main(["setup", "--ableton-mcp", "--bitwig-mcp", "--dry-run"])
    assert rc == 0
    assert captured["ableton_mcp"] is True
    assert captured["bitwig_mcp"] is True
    assert captured["dry_run"] is True
