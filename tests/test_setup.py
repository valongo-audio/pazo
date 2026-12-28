"""Unit tests for `pazo setup`: MCP registration, skill links and Casal presets."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest import mock

import pytest

from pazo.cli import main as cli_main
from pazo.paths import surge_pazo_skin_dir, vital_user_presets_root
from pazo.setup_env import (
    build_opencode_mcp_entry,
    build_pazo_mcp_entry,
    install_casal_vital_presets,
    install_casal_surge_presets,
    run_setup,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("trado", "pazo", "casal", "reza", "vital-preset", "surge-preset", "arturia-preset")


def _make_fake_wheel_root(tmp_path: Path) -> Path:
    """Create a wheel-like package root (has skills/, no pyproject.toml)."""
    pkg = tmp_path / "site-packages" / "pazo"
    for name in SKILLS:
        skill_dir = pkg / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name}\n---\n", encoding="utf-8")
    return pkg


def test_mcp_entry_args_checkout_and_wheel_modes(tmp_path: Path) -> None:
    uv_bin = "/usr/local/bin/uv"

    # Checkout mode (REPO_ROOT has pyproject.toml)
    full_std = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=False)
    full_vscode = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=True)
    full_oc = build_opencode_mcp_entry(REPO_ROOT, uv_bin)
    assert full_std["command"] == uv_bin
    assert full_std["args"][-1] == "pazo-mcp"
    assert "--profile" not in full_std["args"]
    assert full_vscode["type"] == "stdio"
    assert full_vscode["args"] == full_std["args"]
    assert full_oc["command"][-1] == "pazo-mcp"
    assert "--profile" not in full_oc["command"]

    # Wheel mode (no pyproject.toml)
    wheel_root = _make_fake_wheel_root(tmp_path)
    wheel_full_std = build_pazo_mcp_entry(wheel_root, uv_bin)
    wheel_full_oc = build_opencode_mcp_entry(wheel_root, uv_bin)
    assert wheel_full_std["command"] == sys.executable
    assert wheel_full_std["args"] == ["-m", "pazo.mcp_server"]
    assert wheel_full_oc["command"] == [sys.executable, "-m", "pazo.mcp_server"]


def test_cli_setup_dispatch() -> None:
    with mock.patch("pazo.cli.run_setup", return_value=0) as setup_mock:
        assert cli_main(["setup", "--dry-run", "--clients", "antigravity"]) == 0
        setup_mock.assert_called_once_with(
            dry_run=True,
            uninstall=False,
            skip_mcp=False,
            clients="antigravity",
            surge_extra_content=False,
            surge_packs="recommended",
        )

    with mock.patch("pazo.cli.run_setup", return_value=0) as setup_mock:
        assert cli_main(["setup", "--dry-run"]) == 0
        setup_mock.assert_called_once_with(
            dry_run=True,
            uninstall=False,
            skip_mcp=False,
            clients="auto",
            surge_extra_content=False,
            surge_packs="recommended",
        )


def test_setup_links_every_skill_and_registers_one_server(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    rc = run_setup(home=home, repo_root=REPO_ROOT, clients="antigravity,codex", platform_name="darwin", env={})
    assert rc == 0

    assert {p.name for p in (home / ".gemini/config/skills").iterdir()} == set(SKILLS)
    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert agy["mcpServers"]["pazo-mcp"]["args"][-1] == "pazo-mcp"
    assert "--profile" not in agy["mcpServers"]["pazo-mcp"]["args"]

    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["pazo-mcp"]["args"][-1] == "pazo-mcp"
    assert "--profile" not in codex["mcp_servers"]["pazo-mcp"]["args"]

    assert (vital_user_presets_root(home, platform_name="darwin", env={}) / "Pazo").is_dir()
    assert (surge_pazo_skin_dir(home, platform_name="darwin", env={}) / "skin.xml").is_file()


@pytest.mark.parametrize("blank", ["", "  \r\n\t\n"])
def test_setup_registers_the_server_in_a_blank_client_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], blank: str,
) -> None:
    home = tmp_path / "home"
    config = home / ".gemini/config/mcp_config.json"
    config.parent.mkdir(parents=True)
    config.write_bytes(blank.encode())
    options = {"home": home, "repo_root": _make_fake_wheel_root(tmp_path), "platform_name": "linux", "env": {},
               "clients": "antigravity"}

    assert run_setup(**options) == 0
    assert "pazo-mcp" in json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    assert "could not parse" not in capsys.readouterr().out

    config.write_bytes(blank.encode())
    assert run_setup(uninstall=True, **options) == 0
    assert config.read_bytes() == blank.encode()
    assert "could not parse" not in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="install.sh is a POSIX shell script; Windows has install.ps1")
def test_install_sh_dry_run_touches_nothing(tmp_path: Path) -> None:
    installer = REPO_ROOT / "install.sh"
    home = tmp_path / "home"
    home.mkdir()

    proc = subprocess.run(
        [str(installer), "--dry-run", "--home", str(home)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "dry-run" in proc.stdout and "profile=" not in proc.stdout
    for name in SKILLS:
        assert f"skills/{name}" in proc.stdout
    assert list(home.iterdir()) == []


def _fake_casal_presets(tmp_path: Path) -> Path:
    src = tmp_path / "pkg/Casal/Presets/Vital"
    for rel in ("Bass/Casal Sub Mono Bass.vital", "Pad/Casal Wide Analog Pad.vital"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(json.dumps({"preset_name": Path(rel).stem}), encoding="utf-8")
    return src


def test_setup_links_everything_and_installs_casal_presets(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    src = _fake_casal_presets(tmp_path)
    env = {"PAZO_CASAL_PRESETS_DIR": str(src)}

    rc = run_setup(
        home=home, repo_root=REPO_ROOT, clients="antigravity,codex",
        platform_name="darwin", env=env,
    )
    assert rc == 0

    linked = {p.name for p in (home / ".gemini/config/skills").iterdir()}
    assert linked == set(SKILLS)
    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert "--profile" not in agy["mcpServers"]["pazo-mcp"]["args"]

    bank = vital_user_presets_root(home, platform_name="darwin", env=env) / "Casal"
    assert (bank / "Bass/Casal Sub Mono Bass.vital").read_bytes() == (src / "Bass/Casal Sub Mono Bass.vital").read_bytes()
    assert (bank / "Pad/Casal Wide Analog Pad.vital").is_file()
    assert (vital_user_presets_root(home, platform_name="darwin", env=env) / "Pazo").is_dir()
    assert (surge_pazo_skin_dir(home, platform_name="darwin", env=env) / "skin.xml").is_file()


def test_casal_presets_update_and_uninstall_keep_the_musicians_own_presets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    src = _fake_casal_presets(tmp_path)
    bank = vital_user_presets_root(home, platform_name="darwin", env={}) / "Casal"
    own = bank / "Bass/My Bass.vital"
    own.parent.mkdir(parents=True)
    own.write_text("{}", encoding="utf-8")

    install_casal_vital_presets(home=home, platform_name="darwin", env={}, source_dir=src)
    assert "INSTALLED" in capsys.readouterr().out
    install_casal_vital_presets(home=home, platform_name="darwin", env={}, source_dir=src)
    assert "[OK" in capsys.readouterr().out

    (src / "Pad/Casal Wide Analog Pad.vital").write_text('{"preset_name": "new"}', encoding="utf-8")
    install_casal_vital_presets(home=home, platform_name="darwin", env={}, source_dir=src)
    assert "1 preset(s)" in capsys.readouterr().out
    assert (bank / "Pad/Casal Wide Analog Pad.vital").read_text(encoding="utf-8") == '{"preset_name": "new"}'

    install_casal_vital_presets(home=home, platform_name="darwin", env={}, source_dir=src, uninstall=True)
    assert own.is_file()
    assert not (bank / "Bass/Casal Sub Mono Bass.vital").exists()
    assert not (bank / "Pad").exists()


def test_casal_presets_without_the_installer_only_inform(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home = tmp_path / "home"
    home.mkdir()
    install_casal_vital_presets(home=home, platform_name="linux", env={})
    assert "install Trado & Casal with the Valongo Audio installer" in capsys.readouterr().out
    assert not (vital_user_presets_root(home, platform_name="linux", env={}) / "Casal").exists()


def test_cli_renders_reza_like_any_preset(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # No block: the render runs and fails only on what is really missing (here, the kit file).
    rc = cli_main(["au-render", "reza", str(tmp_path / "kit.rezakit"), str(tmp_path / "out.wav")])
    assert rc != 0
    out = capsys.readouterr()
    assert "kit.rezakit" in out.out + out.err
    assert "release" not in (out.out + out.err).lower()



def test_casal_surge_presets_setup_and_uninstall(tmp_path: Path) -> None:
    home = tmp_path / "home"
    src = tmp_path / "source"
    (src / "Chords").mkdir(parents=True)
    (src / "Chords/Horizon.fxp").write_bytes(b"factory")
    bank = home / "Documents/Surge XT/Patches/Casal"
    own = bank / "Chords/My patch.fxp"
    own.parent.mkdir(parents=True)
    own.write_bytes(b"mine")
    install_casal_surge_presets(home=home, platform_name="darwin", env={}, source_dir=src)
    assert (bank / "Chords/Horizon.fxp").read_bytes() == b"factory"
    install_casal_surge_presets(home=home, platform_name="darwin", env={}, source_dir=src, uninstall=True)
    assert own.read_bytes() == b"mine"
    assert not (bank / "Chords/Horizon.fxp").exists()
    collision = bank / "Chords/Horizon.fxp"
    collision.write_bytes(b"user-modified")
    install_casal_surge_presets(home=home, platform_name="darwin", env={}, source_dir=src)
    install_casal_surge_presets(home=home, platform_name="darwin", env={}, source_dir=src, uninstall=True)
    assert collision.read_bytes() == b"user-modified"
