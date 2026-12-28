"""Tests for the Pazo multi-editor Agent Plugin bundle, skills, rules, and install.sh."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from pazo.paths import get_plugin_checks, vital_user_presets_root
from pazo.setup_env import run_setup

REPO_ROOT = Path(__file__).resolve().parents[1]


class PluginBundleTest(unittest.TestCase):
    def test_plugin_manifests_and_rules_exist(self) -> None:
        for rel in ("plugin.json", ".claude-plugin/plugin.json", "mcp_config.json"):
            p = REPO_ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)

        rules = REPO_ROOT / "rules/AGENTS.md"
        self.assertTrue(rules.is_file())
        content = rules.read_text(encoding="utf-8")
        self.assertIn("Valongo Audio", content)
        self.assertIn("apply_live_edit", content)

    def test_all_skills_have_valid_frontmatter(self) -> None:
        expected_skills = ("pazo", "trado", "casal", "reza", "vital-preset", "surge-preset", "arturia-preset")
        for skill in expected_skills:
            sdir = REPO_ROOT / "skills" / skill
            md = sdir / "SKILL.md"
            self.assertTrue(md.is_file(), f"Missing skill file {md}")
            text = md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{md} missing YAML frontmatter start")
            parts = text.split("---\n", 2)
            self.assertGreaterEqual(len(parts), 3, f"{md} missing YAML frontmatter end")
            frontmatter = parts[1]
            self.assertIn(f"name: {skill}", frontmatter)
            self.assertIn("description:", frontmatter)
            desc = next(
                line for line in frontmatter.splitlines() if line.startswith("description:")
            )
            value = desc[len("description:"):].strip()
            # YAML breaks on unquoted ": " inside the value; Copilot then skips the skill.
            self.assertTrue(
                (value.startswith('"') and value.endswith('"'))
                or ": " not in value,
                f"{md}: description contains ': ' and must be quoted: {value!r}",
            )
            refs_dir = sdir / "references"
            self.assertTrue(refs_dir.is_dir(), f"Missing references/ dir for skill {skill}")
            self.assertGreaterEqual(len(list(refs_dir.glob("*.md"))), 1, f"Empty references/ for skill {skill}")

    @unittest.skipIf(sys.platform == "win32", "install.sh is a POSIX shell script; Windows has install.ps1")
    def test_install_script_is_executable_and_dry_run_succeeds(self) -> None:
        installer = REPO_ROOT / "install.sh"
        self.assertTrue(installer.is_file())
        self.assertTrue(os.access(installer, os.X_OK), "install.sh must be executable")
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [str(installer), "--dry-run", "--home", tmp],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("dry-run", proc.stdout)
            self.assertIn("Antigravity", proc.stdout)
            self.assertIn("Antigravity MCP", proc.stdout)
            self.assertIn("Claude Code", proc.stdout)
            self.assertIn("VS Code / Copilot", proc.stdout)
            # Default `full` profile: Vital/Surge XT preparation with every skill.
            self.assertNotIn("profile=", proc.stdout)
            self.assertIn("Vital Pazo Bank", proc.stdout)
            self.assertIn("Surge Pazo Skin", proc.stdout)
            self.assertIn("skills/reza", proc.stdout)
            self.assertFalse((Path(tmp) / ".gemini/config/mcp_config.json").exists())

    def test_setup_install_and_uninstall_preserve_existing_mcp_configs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            setup_options = {"home": home, "repo_root": REPO_ROOT, "platform_name": "darwin", "env": {}}
            # Pre-seed Antigravity, Claude Code (0600), VS Code, and a legacy Antigravity symlink
            agy_mcp = home / ".gemini/config/mcp_config.json"
            agy_mcp.parent.mkdir(parents=True, exist_ok=True)
            agy_mcp.write_text(json.dumps({"mcpServers": {"vital-mcp": {"command": "uvx"}}}), encoding="utf-8")

            claude_json = home / ".claude.json"
            claude_json.write_text(
                json.dumps({"userID": "keep-me", "mcpServers": {"vital-mcp": {"command": "uvx"}}}),
                encoding="utf-8",
            )
            os.chmod(claude_json, 0o600)

            vscode_mcp = home / "Library/Application Support/Code/User/mcp.json"
            vscode_mcp.parent.mkdir(parents=True, exist_ok=True)
            vscode_mcp.write_text(
                json.dumps({"servers": {"vital-mcp": {"type": "stdio", "command": "uvx"}}}),
                encoding="utf-8",
            )

            legacy_dir = home / ".gemini/antigravity/skills"
            legacy_dir.mkdir(parents=True, exist_ok=True)
            legacy_pazo = legacy_dir / "pazo"
            os.symlink(REPO_ROOT / "skills/pazo", legacy_pazo)

            # Also seed an obsolete renamed skill symlink (drum-kit -> reza)
            stale_dir = home / ".gemini/config/skills"
            stale_dir.mkdir(parents=True, exist_ok=True)
            stale_drum_kit = stale_dir / "drum-kit"
            os.symlink(REPO_ROOT / "skills/drum-kit", stale_drum_kit)

            # Install
            rc = run_setup(**setup_options)
            self.assertEqual(rc, 0)

            # Skills linked to new Antigravity path and legacy/stale symlinks cleaned
            for skill in ("pazo", "trado", "casal", "vital-preset", "surge-preset", "arturia-preset"):
                self.assertEqual((home / ".gemini/config/skills" / skill).resolve(), (REPO_ROOT / "skills" / skill).resolve())
                self.assertEqual((home / ".claude/skills" / skill).resolve(), (REPO_ROOT / "skills" / skill).resolve())
                self.assertEqual((home / ".copilot/skills" / skill).resolve(), (REPO_ROOT / "skills" / skill).resolve())
            self.assertFalse(legacy_pazo.exists() or legacy_pazo.is_symlink())
            self.assertFalse(stale_drum_kit.exists() or stale_drum_kit.is_symlink())

            # MCP configs merged safely
            agy_data = json.loads(agy_mcp.read_text(encoding="utf-8"))
            self.assertIn("vital-mcp", agy_data["mcpServers"])
            self.assertIn("pazo-mcp", agy_data["mcpServers"])
            self.assertEqual(agy_data["mcpServers"]["pazo-mcp"]["env"]["PAZO_ROOT"], str(REPO_ROOT))
            self.assertNotIn("type", agy_data["mcpServers"]["pazo-mcp"])

            claude_data = json.loads(claude_json.read_text(encoding="utf-8"))
            self.assertEqual(claude_data["userID"], "keep-me")
            self.assertIn("vital-mcp", claude_data["mcpServers"])
            self.assertIn("pazo-mcp", claude_data["mcpServers"])
            if sys.platform != "win32":  # no POSIX modes there
                self.assertEqual(stat.S_IMODE(claude_json.stat().st_mode), 0o600)

            vscode_data = json.loads(vscode_mcp.read_text(encoding="utf-8"))
            self.assertIn("vital-mcp", vscode_data["servers"])
            self.assertIn("pazo-mcp", vscode_data["servers"])
            self.assertEqual(vscode_data["servers"]["pazo-mcp"]["type"], "stdio")

            # Vital Pazo bank created
            self.assertTrue((home / "Music/Vital/User/Presets/Pazo").is_dir())

            # Uninstall cleans only Pazo entries and symlinks
            rc_un = run_setup(uninstall=True, **setup_options)
            self.assertEqual(rc_un, 0)
            self.assertFalse((home / ".gemini/config/skills/pazo").exists())
            self.assertNotIn("pazo-mcp", json.loads(agy_mcp.read_text(encoding="utf-8"))["mcpServers"])
            self.assertIn("vital-mcp", json.loads(agy_mcp.read_text(encoding="utf-8"))["mcpServers"])
            self.assertNotIn("pazo-mcp", json.loads(claude_json.read_text(encoding="utf-8"))["mcpServers"])
            self.assertEqual(json.loads(claude_json.read_text(encoding="utf-8"))["userID"], "keep-me")
            self.assertNotIn("pazo-mcp", json.loads(vscode_mcp.read_text(encoding="utf-8"))["servers"])
            self.assertIn("vital-mcp", json.loads(vscode_mcp.read_text(encoding="utf-8"))["servers"])

    def test_setup_supports_codex_opencode_claude_desktop_and_cursor_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            setup_options = {"home": home, "repo_root": REPO_ROOT, "platform_name": "darwin", "env": {}}
            # Pre-seed Claude Desktop (0600), Codex config.toml (0600), OpenCode JSONC with comment, Cursor
            cd_cfg = home / "Library/Application Support/Claude/claude_desktop_config.json"
            cd_cfg.parent.mkdir(parents=True, exist_ok=True)
            cd_cfg.write_text(json.dumps({"preferences": {"theme": "dark"}}), encoding="utf-8")
            os.chmod(cd_cfg, 0o600)

            codex_toml = home / ".codex/config.toml"
            codex_toml.parent.mkdir(parents=True, exist_ok=True)
            codex_toml.write_text(
                '[desktop]\ntheme = "dark"\n\n[mcp_servers.other]\ncommand = "other-bin"\nargs = []\n',
                encoding="utf-8",
            )
            os.chmod(codex_toml, 0o600)

            oc_cfg = home / ".config/opencode/opencode.jsonc"
            oc_cfg.parent.mkdir(parents=True, exist_ok=True)
            oc_cfg.write_text(
                '{\n  // comment preserved safely on parse\n  "$schema": "https://opencode.ai/config.json",\n}\n',
                encoding="utf-8",
            )

            cursor_dir = home / ".cursor"
            cursor_dir.mkdir(parents=True, exist_ok=True)

            lm_studio_dir = home / ".lmstudio"
            lm_studio_dir.mkdir(parents=True, exist_ok=True)

            rc = run_setup(**setup_options)
            self.assertEqual(rc, 0)

            # Skills linked to shared ~/.agents/skills, OpenCode, and Cursor
            for skill in ("pazo", "trado", "casal", "vital-preset", "surge-preset", "arturia-preset"):
                self.assertEqual((home / ".agents/skills" / skill).resolve(), (REPO_ROOT / "skills" / skill).resolve())
                self.assertEqual(
                    (home / ".config/opencode/skills" / skill).resolve(),
                    (REPO_ROOT / "skills" / skill).resolve(),
                )
                self.assertEqual((home / ".cursor/skills" / skill).resolve(), (REPO_ROOT / "skills" / skill).resolve())

            # Claude Desktop merged safely and mode preserved
            cd_data = json.loads(cd_cfg.read_text(encoding="utf-8"))
            self.assertEqual(cd_data["preferences"]["theme"], "dark")
            self.assertIn("pazo-mcp", cd_data["mcpServers"])
            if sys.platform != "win32":  # no POSIX modes there
                self.assertEqual(stat.S_IMODE(cd_cfg.stat().st_mode), 0o600)

            # Codex TOML merged safely, valid TOML, mode preserved, existing tables intact
            codex_data = tomllib.loads(codex_toml.read_text(encoding="utf-8"))
            self.assertEqual(codex_data["desktop"]["theme"], "dark")
            self.assertIn("other", codex_data["mcp_servers"])
            self.assertIn("pazo-mcp", codex_data["mcp_servers"])
            self.assertEqual(codex_data["mcp_servers"]["pazo-mcp"]["env"]["PAZO_ROOT"], str(REPO_ROOT))
            if sys.platform != "win32":  # no POSIX modes there
                self.assertEqual(stat.S_IMODE(codex_toml.stat().st_mode), 0o600)

            # OpenCode JSONC updated with type=local, command list, environment, enabled=true
            oc_data = json.loads(oc_cfg.read_text(encoding="utf-8"))
            self.assertEqual(oc_data["$schema"], "https://opencode.ai/config.json")
            self.assertEqual(oc_data["mcp"]["pazo-mcp"]["type"], "local")
            self.assertIsInstance(oc_data["mcp"]["pazo-mcp"]["command"], list)
            self.assertEqual(oc_data["mcp"]["pazo-mcp"]["environment"]["PAZO_ROOT"], str(REPO_ROOT))
            self.assertTrue(oc_data["mcp"]["pazo-mcp"]["enabled"])

            # Cursor MCP created
            cursor_data = json.loads((cursor_dir / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("pazo-mcp", cursor_data["mcpServers"])

            # LM Studio MCP created
            lm_studio_data = json.loads((lm_studio_dir / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("pazo-mcp", lm_studio_data["mcpServers"])

            # Idempotent second run
            self.assertEqual(run_setup(**setup_options), 0)

            # Uninstall cleans all 4 cleanly while preserving existing settings
            self.assertEqual(run_setup(uninstall=True, **setup_options), 0)
            self.assertNotIn("pazo-mcp", json.loads(cd_cfg.read_text(encoding="utf-8"))["mcpServers"])
            self.assertEqual(json.loads(cd_cfg.read_text(encoding="utf-8"))["preferences"]["theme"], "dark")
            codex_after = tomllib.loads(codex_toml.read_text(encoding="utf-8"))
            self.assertNotIn("pazo-mcp", codex_after["mcp_servers"])
            self.assertIn("other", codex_after["mcp_servers"])
            self.assertNotIn("pazo-mcp", json.loads(oc_cfg.read_text(encoding="utf-8"))["mcp"])
            self.assertNotIn("pazo-mcp", json.loads((cursor_dir / "mcp.json").read_text(encoding="utf-8"))["mcpServers"])
            self.assertNotIn("pazo-mcp", json.loads((lm_studio_dir / "mcp.json").read_text(encoding="utf-8"))["mcpServers"])
            self.assertFalse((home / ".agents/skills/pazo").exists())
            self.assertFalse((home / ".config/opencode/skills/pazo").exists())
            self.assertFalse((home / ".cursor/skills/pazo").exists())

    def test_setup_cross_platform_paths_linux_and_windows(self) -> None:
        self.assertTrue((REPO_ROOT / "install.ps1").is_file())

        # Linux paths
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share")}
            (home / ".config/Code/User").mkdir(parents=True)
            (home / ".config/Claude").mkdir(parents=True)
            (home / ".config/opencode").mkdir(parents=True)
            rc = run_setup(home=home, repo_root=REPO_ROOT, platform_name="linux", env=env)
            self.assertEqual(rc, 0)
            self.assertTrue((home / ".config/Code/User/mcp.json").is_file())
            self.assertTrue((home / ".config/Claude/claude_desktop_config.json").is_file())
            self.assertTrue((home / ".config/opencode/opencode.json").is_file())
            self.assertTrue((home / ".local/share/vital/User/Presets/Pazo").is_dir())

            checks = dict(get_plugin_checks(home, platform_name="linux", env=env))
            self.assertIn(home / ".vst3/Trado.vst3", checks["Trado VST3"])
            self.assertIn(home / ".clap/Vital.clap", checks["Vital CLAP"])
            self.assertEqual(
                vital_user_presets_root(home, platform_name="linux", env=env),
                home / ".local/share/vital/User/Presets",
            )

        # Windows paths (simulated cleanly on macOS)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            appdata = home / "AppData/Roaming"
            local_appdata = home / "AppData/Local"
            env = {
                "APPDATA": str(appdata),
                "LOCALAPPDATA": str(local_appdata),
                "COMMONPROGRAMFILES": str(home / "Program Files/Common Files"),
            }
            (appdata / "Code/User").mkdir(parents=True)
            (appdata / "Claude").mkdir(parents=True)
            rc = run_setup(home=home, repo_root=REPO_ROOT, platform_name="win32", env=env)
            self.assertEqual(rc, 0)
            self.assertTrue((appdata / "Code/User/mcp.json").is_file())
            self.assertTrue((appdata / "Claude/claude_desktop_config.json").is_file())
            self.assertTrue((home / "Documents/Vital/User/Presets/Pazo").is_dir())

            checks = dict(get_plugin_checks(home, platform_name="win32", env=env))
            self.assertIn(home / "Program Files/Common Files/VST3/Trado.vst3", checks["Trado VST3"])
            self.assertIn(home / "Program Files/Common Files/CLAP/Vital.clap", checks["Vital CLAP"])
            self.assertEqual(
                vital_user_presets_root(home, platform_name="win32", env=env),
                home / "Documents/Vital/User/Presets",
            )


if __name__ == "__main__":
    unittest.main()
