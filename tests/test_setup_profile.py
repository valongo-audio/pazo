"""Unit tests for the Trado, Trado & Casal, and full setup profiles."""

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
    TRADO_PROFILE_SKILLS,
    build_opencode_mcp_entry,
    build_pazo_mcp_entry,
    install_casal_vital_presets,
    install_casal_surge_presets,
    main as setup_main,
    run_setup,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
NON_TRADO_SKILLS = ("pazo", "casal", "reza", "vital-preset", "surge-preset", "arturia-preset", "mix")


def _make_fake_wheel_root(tmp_path: Path) -> Path:
    """Create a wheel-like package root (has skills/, no pyproject.toml)."""
    pkg = tmp_path / "site-packages" / "pazo"
    for name in ("trado", *NON_TRADO_SKILLS):
        skill_dir = pkg / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name}\n---\n", encoding="utf-8")
    return pkg


def test_mcp_entry_args_checkout_and_wheel_modes(tmp_path: Path) -> None:
    uv_bin = "/usr/local/bin/uv"

    # Checkout mode (REPO_ROOT has pyproject.toml)
    full_std = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=False, profile="full")
    full_vscode = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=True, profile="full")
    full_oc = build_opencode_mcp_entry(REPO_ROOT, uv_bin, profile="full")
    assert full_std["command"] == uv_bin
    assert full_std["args"][-1] == "pazo-mcp"
    assert "--profile" not in full_std["args"]
    assert full_vscode["type"] == "stdio"
    assert full_vscode["args"] == full_std["args"]
    assert full_oc["command"][-1] == "pazo-mcp"
    assert "--profile" not in full_oc["command"]

    trado_std = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=False, profile="trado")
    trado_vscode = build_pazo_mcp_entry(REPO_ROOT, uv_bin, include_stdio_type=True, profile="trado")
    trado_oc = build_opencode_mcp_entry(REPO_ROOT, uv_bin, profile="trado")
    assert trado_std["command"] == uv_bin
    assert trado_std["args"][-3:] == ["pazo-mcp", "--profile", "trado"]
    assert trado_vscode["type"] == "stdio"
    assert trado_vscode["args"][-3:] == ["pazo-mcp", "--profile", "trado"]
    assert trado_oc["command"][-3:] == ["pazo-mcp", "--profile", "trado"]

    # Wheel mode (no pyproject.toml)
    wheel_root = _make_fake_wheel_root(tmp_path)
    wheel_full_std = build_pazo_mcp_entry(wheel_root, uv_bin, profile="full")
    wheel_full_oc = build_opencode_mcp_entry(wheel_root, uv_bin, profile="full")
    assert wheel_full_std["command"] == sys.executable
    assert wheel_full_std["args"] == ["-m", "pazo.mcp_server"]
    assert wheel_full_oc["command"] == [sys.executable, "-m", "pazo.mcp_server"]

    wheel_trado_std = build_pazo_mcp_entry(wheel_root, uv_bin, profile="trado")
    wheel_trado_vscode = build_pazo_mcp_entry(wheel_root, uv_bin, include_stdio_type=True, profile="trado")
    wheel_trado_oc = build_opencode_mcp_entry(wheel_root, uv_bin, profile="trado")
    assert wheel_trado_std["command"] == sys.executable
    assert wheel_trado_std["args"] == ["-m", "pazo.mcp_server", "--profile", "trado"]
    assert wheel_trado_vscode["type"] == "stdio"
    assert wheel_trado_vscode["args"] == ["-m", "pazo.mcp_server", "--profile", "trado"]
    assert wheel_trado_oc["command"] == [sys.executable, "-m", "pazo.mcp_server", "--profile", "trado"]


def test_trado_profile_checkout_all_clients_skills_and_skips_vital_surge(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    rc = run_setup(
        home=home,
        repo_root=REPO_ROOT,
        clients="all",
        profile="trado",
        platform_name="darwin",
        env={},
    )
    assert rc == 0

    # Only the Wave 1 Trado skill is linked across every client skill root
    skill_roots = (
        home / ".gemini/config/skills",
        home / ".claude/skills",
        home / ".copilot/skills",
        home / ".agents/skills",
        home / ".config/opencode/skills",
        home / ".cursor/skills",
    )
    for root in skill_roots:
        names = {p.name for p in root.iterdir()}
        assert names == set(TRADO_PROFILE_SKILLS) == {"trado"}
        assert (root / "trado").resolve() == (REPO_ROOT / "skills/trado").resolve()
        for forbidden in NON_TRADO_SKILLS:
            assert not (root / forbidden).exists() and not (root / forbidden).is_symlink()

    # All 8 MCP clients (JSON + TOML) append --profile trado
    json_std_configs = (
        (home / ".gemini/config/mcp_config.json", "mcpServers"),
        (home / ".claude.json", "mcpServers"),
        (home / "Library/Application Support/Claude/claude_desktop_config.json", "mcpServers"),
        (home / "Library/Application Support/Code/User/mcp.json", "servers"),
        (home / ".cursor/mcp.json", "mcpServers"),
        (home / ".lmstudio/mcp.json", "mcpServers"),
    )
    for cfg_path, container_key in json_std_configs:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        entry = data[container_key]["pazo-mcp"]
        assert entry["args"][-3:] == ["pazo-mcp", "--profile", "trado"], cfg_path
        assert entry["env"]["PAZO_ROOT"] == str(REPO_ROOT)

    codex_data = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex_data["mcp_servers"]["pazo-mcp"]["args"][-3:] == ["pazo-mcp", "--profile", "trado"]
    assert codex_data["mcp_servers"]["pazo-mcp"]["env"]["PAZO_ROOT"] == str(REPO_ROOT)

    opencode_data = json.loads((home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))
    assert opencode_data["mcp"]["pazo-mcp"]["command"][-3:] == ["pazo-mcp", "--profile", "trado"]
    assert opencode_data["mcp"]["pazo-mcp"]["environment"]["PAZO_ROOT"] == str(REPO_ROOT)

    # Vital bank and Surge XT skin are skipped completely
    vital_root = vital_user_presets_root(home, platform_name="darwin", env={})
    surge_skin = surge_pazo_skin_dir(home, platform_name="darwin", env={})
    assert not vital_root.exists()
    assert not (vital_root / "Pazo").exists()
    assert not surge_skin.exists()
    assert not surge_skin.parent.exists()


def test_trado_profile_wheel_mode_json_and_toml(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    wheel_root = _make_fake_wheel_root(tmp_path)

    rc = run_setup(
        home=home,
        repo_root=wheel_root,
        clients="antigravity,vscode,codex,opencode",
        profile="trado",
        platform_name="darwin",
        env={},
    )
    assert rc == 0

    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert agy["mcpServers"]["pazo-mcp"]["command"] == sys.executable
    assert agy["mcpServers"]["pazo-mcp"]["args"] == ["-m", "pazo.mcp_server", "--profile", "trado"]

    vscode = json.loads((home / "Library/Application Support/Code/User/mcp.json").read_text(encoding="utf-8"))
    assert vscode["servers"]["pazo-mcp"]["type"] == "stdio"
    assert vscode["servers"]["pazo-mcp"]["command"] == sys.executable
    assert vscode["servers"]["pazo-mcp"]["args"] == ["-m", "pazo.mcp_server", "--profile", "trado"]

    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["pazo-mcp"]["command"] == sys.executable
    assert codex["mcp_servers"]["pazo-mcp"]["args"] == ["-m", "pazo.mcp_server", "--profile", "trado"]

    opencode = json.loads((home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))
    assert opencode["mcp"]["pazo-mcp"]["command"] == [sys.executable, "-m", "pazo.mcp_server", "--profile", "trado"]

    assert {p.name for p in (home / ".gemini/config/skills").iterdir()} == {"trado"}
    assert not vital_user_presets_root(home, platform_name="darwin", env={}).exists()
    assert not surge_pazo_skin_dir(home, platform_name="darwin", env={}).exists()


def test_trado_profile_dry_run_and_uninstall_preserve_vital_and_surge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    home.mkdir()

    # Dry run touches nothing and does not report Vital/Surge or non-Trado skills
    rc_dry = run_setup(
        home=home,
        repo_root=REPO_ROOT,
        clients="all",
        profile="trado",
        dry_run=True,
        platform_name="darwin",
        env={},
    )
    assert rc_dry == 0
    out_dry = capsys.readouterr().out
    assert "profile=trado" in out_dry
    assert "dry-run" in out_dry
    assert "Vital Pazo Bank" not in out_dry
    assert "Surge Pazo Skin" not in out_dry
    for forbidden in NON_TRADO_SKILLS:
        assert f"skills/{forbidden}" not in out_dry
    assert list(home.iterdir()) == []

    # Real install with --profile trado
    assert (
        run_setup(
            home=home,
            repo_root=REPO_ROOT,
            clients="antigravity,codex,opencode",
            profile="trado",
            platform_name="darwin",
            env={},
        )
        == 0
    )

    # Pre-seed an unrelated/existing Pazo Surge skin and Vital bank to verify uninstall leaves them untouched
    vital_pazo = vital_user_presets_root(home, platform_name="darwin", env={}) / "Pazo"
    vital_pazo.mkdir(parents=True)
    (vital_pazo / "keep.vital").write_text("{}", encoding="utf-8")

    surge_skin = surge_pazo_skin_dir(home, platform_name="darwin", env={})
    surge_skin.mkdir(parents=True)
    (surge_skin / "skin.xml").write_text('<surge-skin version="2" name="Pazo" author="Valongo Audio"/>', encoding="utf-8")

    # Dry-run uninstall leaves installed entries in place
    assert (
        run_setup(
            home=home,
            repo_root=REPO_ROOT,
            clients="antigravity,codex,opencode",
            profile="trado",
            dry_run=True,
            uninstall=True,
            platform_name="darwin",
            env={},
        )
        == 0
    )
    assert (home / ".gemini/config/skills/trado").is_symlink()
    assert "pazo-mcp" in json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]

    # Real uninstall removes Trado skill link and pazo-mcp entries, leaves Vital and Surge untouched
    assert (
        run_setup(
            home=home,
            repo_root=REPO_ROOT,
            clients="antigravity,codex,opencode",
            profile="trado",
            uninstall=True,
            platform_name="darwin",
            env={},
        )
        == 0
    )
    assert not (home / ".gemini/config/skills/trado").exists()
    assert not (home / ".agents/skills/trado").exists()
    assert not (home / ".config/opencode/skills/trado").exists()
    assert "pazo-mcp" not in json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]
    assert "pazo-mcp" not in tomllib.loads((home / ".codex/config.toml").read_text()).get("mcp_servers", {})
    assert "pazo-mcp" not in json.loads((home / ".config/opencode/opencode.json").read_text())["mcp"]
    assert (vital_pazo / "keep.vital").is_file()
    assert (surge_skin / "skin.xml").is_file()


def test_trado_profile_switching_from_full_cleans_non_trado_links(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    assert run_setup(home=home, repo_root=REPO_ROOT, clients="antigravity", profile="full", platform_name="darwin") == 0
    skill_dir = home / ".gemini/config/skills"
    assert {p.name for p in skill_dir.iterdir()} == {"trado", *NON_TRADO_SKILLS}
    assert (vital_user_presets_root(home, platform_name="darwin") / "Pazo").is_dir()
    assert surge_pazo_skin_dir(home, platform_name="darwin").is_dir()

    # Switching to trado cleans non-Trado repo links and updates MCP args to --profile trado
    assert run_setup(home=home, repo_root=REPO_ROOT, clients="antigravity", profile="trado", platform_name="darwin") == 0
    assert {p.name for p in skill_dir.iterdir()} == {"trado"}
    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert agy["mcpServers"]["pazo-mcp"]["args"][-2:] == ["--profile", "trado"]


def test_trado_profile_rejects_surge_extra_content(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home = tmp_path / "home"
    home.mkdir()

    with mock.patch("pazo.setup_env.install_surge_additional_content") as content_mock:
        rc = run_setup(
            home=home,
            repo_root=REPO_ROOT,
            profile="trado",
            surge_extra_content=True,
            platform_name="darwin",
        )
        assert rc == 2
        content_mock.assert_not_called()
        err = capsys.readouterr().err
        assert "--surge-extra-content" in err
        assert "trado" in err
        assert list(home.iterdir()) == []

        rc_main = setup_main(
            [
                "--profile",
                "trado",
                "--surge-extra-content",
                "--home",
                str(home),
                "--repo-root",
                str(REPO_ROOT),
            ]
        )
        assert rc_main == 2
        content_mock.assert_not_called()

        rc_cli = cli_main(["setup", "--profile", "trado", "--surge-extra-content"])
        assert rc_cli == 2
        content_mock.assert_not_called()


def test_cli_setup_profile_dispatch_and_default_full() -> None:
    with mock.patch("pazo.cli.run_setup", return_value=0) as setup_mock:
        assert cli_main(["setup", "--profile", "full", "--dry-run", "--clients", "antigravity"]) == 0
        setup_mock.assert_called_once_with(
            dry_run=True,
            uninstall=False,
            skip_mcp=False,
            clients="antigravity",
            profile="full",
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
            profile="full",
            surge_extra_content=False,
            surge_packs="recommended",
        )

    # Top-level `pazo --profile trado setup` remains rejected with exit code 2
    with pytest.raises(SystemExit) as exc:
        cli_main(["--profile", "trado", "setup"])
    assert exc.value.code == 2


def test_default_full_profile_unchanged(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    rc = run_setup(home=home, repo_root=REPO_ROOT, clients="antigravity,codex", platform_name="darwin", env={})
    assert rc == 0

    assert {p.name for p in (home / ".gemini/config/skills").iterdir()} == {"trado", *NON_TRADO_SKILLS}
    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
    assert agy["mcpServers"]["pazo-mcp"]["args"][-1] == "pazo-mcp"
    assert "--profile" not in agy["mcpServers"]["pazo-mcp"]["args"]

    codex = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["pazo-mcp"]["args"][-1] == "pazo-mcp"
    assert "--profile" not in codex["mcp_servers"]["pazo-mcp"]["args"]

    assert (vital_user_presets_root(home, platform_name="darwin", env={}) / "Pazo").is_dir()
    assert (surge_pazo_skin_dir(home, platform_name="darwin", env={}) / "skin.xml").is_file()


def test_install_sh_trado_profile_dry_run_and_error(tmp_path: Path) -> None:
    installer = REPO_ROOT / "install.sh"
    home = tmp_path / "home"
    home.mkdir()

    proc = subprocess.run(
        [str(installer), "--profile", "trado", "--dry-run", "--home", str(home)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "profile=trado" in proc.stdout
    assert "dry-run" in proc.stdout
    assert "skills/trado" in proc.stdout
    assert "Vital Pazo Bank" not in proc.stdout
    assert "Surge Pazo Skin" not in proc.stdout
    for forbidden in NON_TRADO_SKILLS:
        assert f"skills/{forbidden}" not in proc.stdout
    assert list(home.iterdir()) == []

    bad = subprocess.run(
        [str(installer), "--profile", "trado", "--surge-extra-content", "--home", str(home)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2
    assert "--surge-extra-content" in bad.stderr
    assert list(home.iterdir()) == []


def _fake_casal_presets(tmp_path: Path) -> Path:
    src = tmp_path / "pkg/Casal/Presets/Vital"
    for rel in ("Bass/Casal Sub Mono Bass.vital", "Pad/Casal Wide Analog Pad.vital"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(json.dumps({"preset_name": Path(rel).stem}), encoding="utf-8")
    return src


def test_full_profile_links_everything_and_installs_casal_presets(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    src = _fake_casal_presets(tmp_path)
    env = {"PAZO_CASAL_PRESETS_DIR": str(src)}

    rc = run_setup(
        home=home, repo_root=REPO_ROOT, clients="antigravity,codex", profile="full",
        platform_name="darwin", env=env,
    )
    assert rc == 0

    linked = {p.name for p in (home / ".gemini/config/skills").iterdir()}
    assert linked == {"trado", *NON_TRADO_SKILLS}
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
    assert "not installed" in capsys.readouterr().out
    assert not (vital_user_presets_root(home, platform_name="linux", env={}) / "Casal").exists()


def test_cli_default_profile_renders_reza_like_any_preset(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # No profile block: the render runs and fails only on what is really missing (here, the kit file).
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
