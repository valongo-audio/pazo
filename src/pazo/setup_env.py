"""Idempotent cross-platform (macOS, Linux, Windows) setup for Pazo multi-client
skills, MCP registration, and Vital bank.

Used by both ``pazo setup`` and ``./install.sh`` / ``install.ps1`` so skill links
and MCP server registration stay in sync across Antigravity, Claude Code,
Claude Desktop, VS Code / Copilot, OpenAI Codex, OpenCode, and Cursor.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__
from .paths import (
    casal_packaged_vital_presets_dir,
    claude_desktop_config_dir,
    normalize_platform,
    opencode_config_dir,
    surge_pazo_skin_dir,
    vital_casal_bank_dir,
    vital_user_presets_root,
    vscode_user_config_dir,
)
from .surge_content import install_surge_additional_content

ALL_CLIENTS: tuple[str, ...] = (
    "antigravity",
    "claude-code",
    "claude-desktop",
    "vscode",
    "codex",
    "opencode",
    "cursor",
    "lm-studio",
)

# `full` is every product (whatever is installed); `trado` is Trado alone.
VALID_PROFILES: tuple[str, ...] = ("full", "trado")
DEFAULT_SETUP_PROFILE = "full"
REAPER_MCP_PACKAGE = "twelvetake-reaper-mcp==1.16.0"
ABLETON_MCP_PACKAGE = "ableton-mcp==1.5.0"
ABLETON_MCP_SCRIPT_COMMIT = "b13266a772236970ee9b8b7610cbaae58e11863f"
ABLETON_MCP_SCRIPT_URL = (
    f"https://raw.githubusercontent.com/ahujasid/ableton-mcp/{ABLETON_MCP_SCRIPT_COMMIT}"
    "/AbletonMCP_Remote_Script/__init__.py"
)
ABLETON_MCP_SCRIPT_SHA256 = "08aaf95ba296091ec03016eb83f68572fe688a16ca3e3abd1af701f7d8ac4a9b"
BITWIG_MCP_VERSION = "0.10.1"
BITWIG_MCP_EXTENSION_URL = (
    f"https://github.com/fabb/WigAI/releases/download/{BITWIG_MCP_VERSION}/WigAI.bwextension"
)
BITWIG_MCP_EXTENSION_SHA256 = "ac6fd41b8e5cfa4bac9232a13f79c386f7e7fbad71c56df4a91f725f997f3386"
BITWIG_MCP_URL = "http://localhost:61169/mcp"
# The Trado-only profile links only skills/trado (which bundles PROFILE.md,
# LIVE-EDITING.md, SONG-SCHEMA.md, STYLE-AUTHORING.md, and GROOVE-PALETTE.md).
# skills/pazo targets the multi-track suite (Casal/Vital/Surge XT, plus Reza).
TRADO_PROFILE_SKILLS: tuple[str, ...] = ("trado",)
# Profiles that prepare Vital and Surge XT (banks, presets and skin).
SYNTH_PROFILES: tuple[str, ...] = ("full",)


def bundled_surge_skin_dir() -> Path:
    """Return path to the bundled Pazo.surge-skin directory inside the pazo package."""
    return Path(__file__).resolve().parent / "skins" / "Pazo.surge-skin"


def _dirs_have_identical_files(src: Path, dst: Path) -> bool:
    if not dst.is_dir():
        return False
    src_files = {p.relative_to(src): p for p in src.rglob("*") if p.is_file()}
    dst_files = {p.relative_to(dst): p for p in dst.rglob("*") if p.is_file()}
    if set(src_files.keys()) != set(dst_files.keys()):
        return False
    for rel, sp in src_files.items():
        if sp.read_bytes() != dst_files[rel].read_bytes():
            return False
    return True


def install_surge_skin(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    dry_run: bool = False,
    uninstall: bool = False,
    source_dir: Path | None = None,
) -> Path:
    """Idempotently copy (or remove) Pazo.surge-skin in the user's Surge XT Skins directory."""
    resolved_home = (home or Path.home()).expanduser().resolve()
    plat = normalize_platform(platform_name)
    src = (source_dir or bundled_surge_skin_dir()).resolve()
    dst = surge_pazo_skin_dir(resolved_home, platform_name=plat, env=env)

    if uninstall:
        if not dst.exists():
            return dst
        skin_xml = dst / "skin.xml"
        skin_text = skin_xml.read_text(encoding="utf-8", errors="ignore") if skin_xml.is_file() else ""
        is_pazo_skin = 'author="Valongo Audio"' in skin_text
        if not is_pazo_skin:
            print(f"  [SKIP        ] {'Surge Pazo Skin':18s} {dst} is not a Pazo-managed skin (left untouched)")
            return dst
        if dry_run:
            print(f"  [WOULD REMOVE] {'Surge Pazo Skin':18s} {dst}")
        else:
            shutil.rmtree(dst)
            print(f"  [REMOVED     ] {'Surge Pazo Skin':18s} {dst}")
        return dst

    if not (src / "skin.xml").is_file():
        raise FileNotFoundError(f"Bundled Surge XT skin not found at {src}")

    if _dirs_have_identical_files(src, dst):
        print(f"  [OK          ] {'Surge Pazo Skin':18s} {dst}")
        return dst

    action = "WOULD UPDATE" if dst.exists() else "WOULD INSTALL"
    if dry_run:
        print(f"  [{action:12s}] {'Surge Pazo Skin':18s} {dst}")
        return dst

    dst.parent.mkdir(parents=True, exist_ok=True)
    done_label = "UPDATED" if dst.exists() else "INSTALLED"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"  [{done_label:12s}] {'Surge Pazo Skin':18s} {dst}")
    return dst


def install_casal_vital_presets(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    dry_run: bool = False,
    uninstall: bool = False,
    source_dir: Path | None = None,
) -> Path:
    """Copy Casal's factory Vital presets from the installer into the user's Vital "Casal" bank.

    Only files that ship with Casal are written or removed; the musician's own presets in that
    folder are never touched. Returns the bank directory.
    """
    resolved_home = (home or Path.home()).expanduser().resolve()
    plat = normalize_platform(platform_name)
    src = source_dir or casal_packaged_vital_presets_dir(platform_name=plat, env=env)
    dst = vital_casal_bank_dir(resolved_home, platform_name=plat, env=env)
    label = "Vital Casal Presets"

    if src is None or not src.is_dir():
        if not uninstall:
            print(f"  [{'INFO':12s}] {label:18s} not installed: install Trado & Casal with the macOS installer")
        return dst
    presets = sorted(p.relative_to(src) for p in src.rglob("*.vital") if p.is_file())

    if uninstall:
        removed = [rel for rel in presets if (dst / rel).is_file()]
        for rel in removed:
            if not dry_run:
                (dst / rel).unlink()
        if not dry_run:
            for folder in sorted({(dst / rel).parent for rel in removed}, key=lambda d: len(d.parts), reverse=True):
                while folder != dst.parent and folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
                    folder = folder.parent
        if removed:
            action = "WOULD REMOVE" if dry_run else "REMOVED"
            print(f"  [{action:12s}] {label:18s} {len(removed)} preset(s) from {dst}")
        return dst

    changed = [rel for rel in presets if not (dst / rel).is_file() or (dst / rel).read_bytes() != (src / rel).read_bytes()]
    if not changed:
        print(f"  [{'OK':12s}] {label:18s} {dst} ({len(presets)} presets)")
        return dst
    if dry_run:
        print(f"  [{'WOULD COPY':12s}] {label:18s} {len(changed)} preset(s) to {dst}")
        return dst
    for rel in changed:
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, dst / rel)
    print(f"  [{'INSTALLED':12s}] {label:18s} {len(changed)} preset(s) to {dst}")
    return dst


def resolve_repo_root() -> Path:
    """Find the root containing Pazo's skills and rules in a checkout or wheel."""
    env_root = os.environ.get("PAZO_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    package_root = Path(__file__).resolve().parent
    if (package_root / "skills").is_dir():
        return package_root
    return package_root.parents[1]


def find_uv(home: Path, *, platform_name: str | None = None) -> str:
    """Return absolute path to uv if discoverable, falling back to 'uv'."""
    plat = normalize_platform(platform_name)
    which = shutil.which("uv")
    if which:
        return which
    if plat == "win32":
        candidates = [
            home / ".local/bin/uv.exe",
            home / ".cargo/bin/uv.exe",
            home / "AppData/Local/uv/uv.exe",
        ]
    else:
        candidates = [
            home / ".local/bin/uv",
            home / ".cargo/bin/uv",
            Path("/opt/homebrew/bin/uv"),
            Path("/usr/local/bin/uv"),
        ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return "uv"


def _pazo_mcp_command(repo_root: Path, uv_bin: str, *, profile: str = "full") -> list[str]:
    if not (repo_root / "pyproject.toml").is_file():
        cmd = [sys.executable, "-m", "pazo.mcp_server"]
    else:
        cmd = [
            uv_bin,
            "run",
            "--no-project",
            "--python",
            "3.12",
            "--with",
            "mcp>=1.0.0",
            "--with-editable",
            str(repo_root),
            "pazo-mcp",
        ]
    if profile != "full":
        cmd.extend(["--profile", profile])
    return cmd


def build_pazo_mcp_entry(
    repo_root: Path,
    uv_bin: str,
    *,
    include_stdio_type: bool = False,
    profile: str = "full",
) -> dict[str, Any]:
    """Build the standard MCP config for a source checkout or installed wheel."""
    command, *args = _pazo_mcp_command(repo_root, uv_bin, profile=profile)
    entry: dict[str, Any] = {}
    if include_stdio_type:
        entry["type"] = "stdio"
    entry["command"] = command
    entry["args"] = args
    entry["env"] = {
        "PAZO_ROOT": str(repo_root),
    }
    return entry


def build_opencode_mcp_entry(repo_root: Path, uv_bin: str, *, profile: str = "full") -> dict[str, Any]:
    """Build the OpenCode `mcp.pazo-mcp` local stdio config dict."""
    return {
        "type": "local",
        "command": _pazo_mcp_command(repo_root, uv_bin, profile=profile),
        "environment": {
            "PAZO_ROOT": str(repo_root),
        },
        "enabled": True,
    }


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2) + "\n")


def _strip_jsonc(raw: str) -> str:
    """Strip // and /* */ comments and trailing commas outside string literals."""
    out: list[str] = []
    i = 0
    n = len(raw)
    in_str = False
    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(raw[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in ("\n", "\r"):
                i += 1
            continue
        if ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                i += 1
            i = min(n, i + 2)
            continue
        out.append(ch)
        i += 1
    no_comments = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)


def _loads_jsonc(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(_strip_jsonc(raw))


def _is_dir_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _create_dir_link(skill_src: Path, link_path: Path, *, platform_name: str) -> None:
    try:
        os.symlink(skill_src, link_path, target_is_directory=True)
    except OSError:
        if platform_name != "win32":
            raise
        # Fallback to NTFS directory junction on Windows when Developer Mode / admin is disabled.
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(skill_src)],
            check=True,
            capture_output=True,
            text=True,
        )


def _remove_dir_link(link_path: Path) -> None:
    if hasattr(link_path, "is_junction") and link_path.is_junction() and not link_path.is_symlink():
        link_path.rmdir()
    else:
        link_path.unlink()


def _sync_skill_symlink(
    label: str,
    target_dir: Path,
    skill_src: Path,
    *,
    platform_name: str = "darwin",
    dry_run: bool,
    uninstall: bool,
) -> None:
    link_path = target_dir / skill_src.name
    src_resolved = skill_src.resolve()

    if uninstall:
        if _is_dir_link(link_path):
            if link_path.resolve() == src_resolved:
                if dry_run:
                    print(f"  [WOULD UNLINK] {label:18s} {link_path}")
                else:
                    _remove_dir_link(link_path)
                    print(f"  [UNLINKED    ] {label:18s} {link_path}")
            else:
                print(f"  [SKIP        ] {label:18s} {link_path} points elsewhere ({link_path.resolve()})")
        return

    if _is_dir_link(link_path):
        if link_path.resolve() == src_resolved:
            print(f"  [OK          ] {label:18s} {link_path} -> {skill_src}")
            return
        if dry_run:
            print(f"  [WOULD RELINK] {label:18s} {link_path} -> {skill_src}")
        else:
            _remove_dir_link(link_path)
            _create_dir_link(skill_src, link_path, platform_name=platform_name)
            print(f"  [RELINKED    ] {label:18s} {link_path} -> {skill_src}")
        return

    if link_path.exists():
        print(f"  [SKIP        ] {label:18s} {link_path} exists and is not a symlink (left untouched)")
        return

    if dry_run:
        print(f"  [WOULD LINK  ] {label:18s} {link_path} -> {skill_src}")
    else:
        target_dir.mkdir(parents=True, exist_ok=True)
        _create_dir_link(skill_src, link_path, platform_name=platform_name)
        print(f"  [LINKED      ] {label:18s} {link_path} -> {skill_src}")


def _cleanup_stale_repo_skill_links(
    label: str,
    target_dir: Path,
    skills_src: Path,
    active_names: set[str],
    *,
    dry_run: bool,
) -> None:
    """Remove stale symlinks in target_dir that point into this repo's skills/ (e.g., renamed drum-kit -> reza)."""
    if not target_dir.is_dir():
        return
    skills_root = skills_src.resolve()
    for entry in sorted(target_dir.iterdir()):
        if not entry.is_symlink():
            continue
        if entry.name in active_names:
            continue
        try:
            raw_target = Path(os.readlink(entry))
            resolved_target = (entry.parent / raw_target).resolve() if not raw_target.is_absolute() else raw_target.resolve()
        except OSError:
            continue
        if resolved_target.parent == skills_root:
            if dry_run:
                print(f"  [WOULD CLEAN ] {label:18s} {entry}")
            else:
                entry.unlink()
                print(f"  [CLEANED     ] {label:18s} {entry}")


def _cleanup_legacy_antigravity_links(home: Path, skills_src: Path, *, dry_run: bool) -> None:
    """Remove stale symlinks in legacy ~/.gemini/antigravity/skills/ that point into this repo."""
    legacy_dir = home / ".gemini/antigravity/skills"
    _cleanup_stale_repo_skill_links("Antigravity legacy", legacy_dir, skills_src, set(), dry_run=dry_run)


def _sync_mcp_config(
    label: str,
    config_path: Path,
    container_key: str,
    entry: dict[str, Any],
    *,
    require_parent_exists: bool,
    require_file_exists: bool,
    allow_jsonc: bool = False,
    default_root: dict[str, Any] | None = None,
    dry_run: bool,
    uninstall: bool,
    server_name: str = "pazo-mcp",
    preserve_existing: bool = False,
) -> None:
    loader = _loads_jsonc if allow_jsonc else json.loads

    if uninstall:
        if not config_path.is_file():
            return
        try:
            data = loader(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"  [WARN        ] {label:18s} could not parse {config_path}: {exc}")
            return
        if not isinstance(data, dict):
            return
        servers = data.get(container_key)
        if not isinstance(servers, dict) or server_name not in servers:
            return
        if dry_run:
            print(f"  [WOULD REMOVE] {label:18s} {server_name} from {config_path}")
        else:
            del servers[server_name]
            _atomic_write_json(config_path, data)
            print(f"  [REMOVED     ] {label:18s} {server_name} from {config_path}")
        return

    if require_file_exists and not config_path.is_file():
        print(f"  [SKIP        ] {label:18s} {config_path} not found (editor not initialized)")
        return
    if require_parent_exists and not config_path.parent.is_dir():
        print(f"  [SKIP        ] {label:18s} {config_path.parent} not found (editor not installed)")
        return

    if config_path.is_file():
        try:
            data = loader(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"  [WARN        ] {label:18s} could not parse {config_path}: {exc} (left untouched)")
            return
        if not isinstance(data, dict):
            print(f"  [WARN        ] {label:18s} {config_path} root is not a JSON object (left untouched)")
            return
    else:
        data = dict(default_root) if default_root else {}

    servers = data.get(container_key)
    if servers is None:
        servers = {}
        data[container_key] = servers
    elif not isinstance(servers, dict):
        print(f"  [WARN        ] {label:18s} {config_path}['{container_key}'] is not a dict (left untouched)")
        return

    if servers.get(server_name) == entry:
        print(f"  [OK          ] {label:18s} {server_name} in {config_path}")
        return

    if preserve_existing and server_name in servers:
        print(f"  [SKIP        ] {label:18s} {server_name} already exists in {config_path} (left untouched)")
        return

    action = "WOULD UPDATE" if dry_run else "UPDATED"
    if not config_path.is_file():
        action = "WOULD CREATE" if dry_run else "CREATED"

    if dry_run:
        print(f"  [{action:12s}] {label:18s} {server_name} in {config_path}")
    else:
        servers[server_name] = entry
        _atomic_write_json(config_path, data)
        print(f"  [{action:12s}] {label:18s} {server_name} in {config_path}")


_TOML_TABLE_HEADER_RE = re.compile(r"^\s*\[[^\]]+\]\s*(?:#.*)?$")


def _strip_codex_pazo_sections(text: str, server_name: str = "pazo-mcp") -> str:
    """Remove [mcp_servers.pazo-mcp] and [mcp_servers.pazo-mcp.env] sections cleanly."""
    lines = text.splitlines()
    kept: list[str] = []
    skipping = False
    header_re = re.compile(
        r'^\s*\[\s*mcp_servers\.(?:"' + re.escape(server_name)
        + r'"|' + re.escape(server_name) + r')(?:\.env)?\s*\]\s*(?:#.*)?$'
    )
    for line in lines:
        if header_re.match(line):
            skipping = True
            # Trim excess trailing blank lines immediately preceding the removed section.
            while len(kept) >= 2 and not kept[-1].strip() and not kept[-2].strip():
                kept.pop()
            continue
        if skipping and _TOML_TABLE_HEADER_RE.match(line):
            skipping = False
        if not skipping:
            kept.append(line)
    cleaned = "\n".join(kept).rstrip("\n")
    return (cleaned + "\n") if cleaned else ""


def _render_codex_pazo_toml(entry: dict[str, Any], server_name: str = "pazo-mcp") -> str:
    if "url" in entry:
        return f"[mcp_servers.{server_name}]\nurl = {json.dumps(str(entry['url']))}\n"
    args_toml = ", ".join(json.dumps(str(a)) for a in entry["args"])
    lines = [
        f"[mcp_servers.{server_name}]",
        f"command = {json.dumps(str(entry['command']))}",
        f"args = [{args_toml}]",
    ]
    if entry.get("env"):
        lines.extend(["", f"[mcp_servers.{server_name}.env]"])
    for k, v in entry.get("env", {}).items():
        lines.append(f"{k} = {json.dumps(str(v))}")
    return "\n".join(lines) + "\n"


def _sync_codex_toml_mcp(
    label: str,
    config_path: Path,
    entry: dict[str, Any],
    *,
    require_parent_exists: bool,
    dry_run: bool,
    uninstall: bool,
    server_name: str = "pazo-mcp",
    preserve_existing: bool = False,
) -> None:
    if uninstall:
        if not config_path.is_file():
            return
        raw = config_path.read_text(encoding="utf-8")
        try:
            parsed = tomllib.loads(raw)
        except tomllib.TOMLDecodeError as exc:
            print(f"  [WARN        ] {label:18s} could not parse {config_path}: {exc}")
            return
        mcp_servers = parsed.get("mcp_servers")
        if not isinstance(mcp_servers, dict) or server_name not in mcp_servers:
            return
        updated = _strip_codex_pazo_sections(raw, server_name)
        try:
            tomllib.loads(updated)
        except tomllib.TOMLDecodeError as exc:
            print(f"  [WARN        ] {label:18s} refusing to write invalid TOML to {config_path}: {exc}")
            return
        if dry_run:
            print(f"  [WOULD REMOVE] {label:18s} {server_name} from {config_path}")
        else:
            _atomic_write_text(config_path, updated)
            print(f"  [REMOVED     ] {label:18s} {server_name} from {config_path}")
        return

    if require_parent_exists and not config_path.parent.is_dir():
        print(f"  [SKIP        ] {label:18s} {config_path.parent} not found (client not installed)")
        return

    existing_raw = ""
    if config_path.is_file():
        existing_raw = config_path.read_text(encoding="utf-8")
        try:
            parsed = tomllib.loads(existing_raw)
        except tomllib.TOMLDecodeError as exc:
            print(f"  [WARN        ] {label:18s} could not parse {config_path}: {exc} (left untouched)")
            return
        mcp_servers = parsed.get("mcp_servers")
        if isinstance(mcp_servers, dict) and mcp_servers.get(server_name) == entry:
            print(f"  [OK          ] {label:18s} {server_name} in {config_path}")
            return

    if config_path.is_file() and preserve_existing and isinstance(mcp_servers, dict) and server_name in mcp_servers:
        print(f"  [SKIP        ] {label:18s} {server_name} already exists in {config_path} (left untouched)")
        return

    base = _strip_codex_pazo_sections(existing_raw, server_name)
    block = _render_codex_pazo_toml(entry, server_name)
    new_text = (base.rstrip("\n") + "\n\n" + block) if base.strip() else block
    try:
        tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        print(f"  [WARN        ] {label:18s} generated invalid TOML for {config_path}: {exc} (left untouched)")
        return

    action = "WOULD UPDATE" if dry_run else "UPDATED"
    if not config_path.is_file():
        action = "WOULD CREATE" if dry_run else "CREATED"

    if dry_run:
        print(f"  [{action:12s}] {label:18s} {server_name} in {config_path}")
    else:
        _atomic_write_text(config_path, new_text)
        print(f"  [{action:12s}] {label:18s} {server_name} in {config_path}")


def _resolve_opencode_config_path(cfg_dir: Path) -> Path:
    for name in ("opencode.jsonc", "opencode.json"):
        candidate = cfg_dir / name
        if candidate.is_file():
            return candidate
    return cfg_dir / "opencode.json"


def _parse_clients(clients: str | list[str] | None) -> tuple[set[str], bool]:
    """Return (selected_clients, is_auto_mode)."""
    if clients is None:
        return set(ALL_CLIENTS), True
    if isinstance(clients, str):
        raw_tokens = [tok.strip().lower() for tok in clients.split(",") if tok.strip()]
    else:
        raw_tokens = [tok.strip().lower() for tok in clients if tok.strip()]
    if not raw_tokens or "auto" in raw_tokens or "all" in raw_tokens:
        return set(ALL_CLIENTS), "all" not in raw_tokens
    unknown = [tok for tok in raw_tokens if tok not in ALL_CLIENTS]
    if unknown:
        raise ValueError(f"Unknown client(s) {unknown}; choose from 'auto', 'all', or {list(ALL_CLIENTS)}")
    return set(raw_tokens), False


def ableton_remote_script_path(home: Path, *, platform_name: str | None = None) -> Path:
    """Return the standard Ableton Live User Library Remote Script target path."""
    plat = normalize_platform(platform_name)
    if plat == "win32":
        return home / "Documents/Ableton/User Library/Remote Scripts/AbletonMCP/__init__.py"
    return home / "Music/Ableton/User Library/Remote Scripts/AbletonMCP/__init__.py"


def bitwig_extension_path(home: Path, *, platform_name: str | None = None) -> Path:
    """Return the standard Bitwig Studio Extensions target path for WigAI."""
    plat = normalize_platform(platform_name)
    if plat == "linux":
        return home / "Bitwig Studio/Extensions/WigAI.bwextension"
    return home / "Documents/Bitwig Studio/Extensions/WigAI.bwextension"


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _download_verified_bytes(url: str, expected_sha256: str, *, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"pazo/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest.lower() != expected_sha256.lower():
        raise ValueError(f"SHA-256 mismatch for {url}: expected {expected_sha256}, got {digest}")
    return data


def _install_verified_artifact(
    label: str,
    dst: Path,
    url: str,
    expected_sha256: str,
    *,
    dry_run: bool,
    backup_existing: bool = False,
) -> bool:
    if dst.is_file():
        try:
            if hashlib.sha256(dst.read_bytes()).hexdigest().lower() == expected_sha256.lower():
                print(f"  [{'OK':12s}] {label:18s} {dst}")
                return True
        except OSError:
            pass
    if dry_run:
        print(f"  [{'WOULD INSTALL':12s}] {label:18s} download verified artifact to {dst}")
        return True
    try:
        data = _download_verified_bytes(url, expected_sha256)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"error: could not install {label}: {exc}", file=sys.stderr)
        return False
    if backup_existing and dst.is_file():
        backup = dst.with_name(f"{dst.name}.bak")
        shutil.copyfile(dst, backup)
        print(f"  [{'BACKUP':12s}] {label:18s} saved previous file to {backup}")
    _atomic_write_bytes(dst, data)
    print(f"  [{'INSTALLED':12s}] {label:18s} {dst}")
    return True


def _register_external_stdio_mcp(
    label_suffix: str,
    server_name: str,
    command: list[str],
    *,
    resolved_home: Path,
    claude_desktop_dir: Path,
    vscode_user_dir: Path,
    opencode_dir: Path,
    selected_clients: set[str],
    auto_mode: bool,
    dry_run: bool,
) -> None:
    entry = {"command": command[0], "args": command[1:]}
    configs = {
        "antigravity": (resolved_home / ".gemini/config/mcp_config.json", "mcpServers", entry, auto_mode, False),
        "claude-code": (resolved_home / ".claude.json", "mcpServers", entry, False, auto_mode),
        "claude-desktop": (claude_desktop_dir / "claude_desktop_config.json", "mcpServers", entry, auto_mode, False),
        "vscode": (vscode_user_dir / "mcp.json", "servers", {"type": "stdio", **entry}, auto_mode, False),
        "cursor": (resolved_home / ".cursor/mcp.json", "mcpServers", entry, auto_mode, False),
        "lm-studio": (resolved_home / ".lmstudio/mcp.json", "mcpServers", entry, auto_mode, False),
        "opencode": (
            _resolve_opencode_config_path(opencode_dir),
            "mcp",
            {"type": "local", "command": command, "enabled": True},
            auto_mode,
            False,
        ),
    }
    for client, (path, key, config_entry, parent_required, file_required) in configs.items():
        if client in selected_clients:
            _sync_mcp_config(
                f"{client} {label_suffix}",
                path,
                key,
                config_entry,
                require_parent_exists=parent_required,
                require_file_exists=file_required,
                allow_jsonc=client in ("opencode", "vscode"),
                default_root={"$schema": "https://opencode.ai/config.json"} if client == "opencode" else None,
                dry_run=dry_run,
                uninstall=False,
                server_name=server_name,
                preserve_existing=True,
            )
    if "codex" in selected_clients:
        _sync_codex_toml_mcp(
            f"Codex {label_suffix}",
            resolved_home / ".codex/config.toml",
            entry,
            require_parent_exists=auto_mode,
            dry_run=dry_run,
            uninstall=False,
            server_name=server_name,
            preserve_existing=True,
        )


def _register_external_http_mcp(
    label_suffix: str,
    server_name: str,
    url: str,
    *,
    resolved_home: Path,
    claude_desktop_dir: Path,
    vscode_user_dir: Path,
    opencode_dir: Path,
    selected_clients: set[str],
    auto_mode: bool,
    dry_run: bool,
) -> None:
    configs = {
        "antigravity": (
            resolved_home / ".gemini/config/mcp_config.json",
            "mcpServers",
            {"serverUrl": url},
            auto_mode,
            False,
        ),
        "claude-code": (
            resolved_home / ".claude.json",
            "mcpServers",
            {"type": "http", "url": url},
            False,
            auto_mode,
        ),
        "vscode": (
            vscode_user_dir / "mcp.json",
            "servers",
            {"type": "http", "url": url},
            auto_mode,
            False,
        ),
        "cursor": (
            resolved_home / ".cursor/mcp.json",
            "mcpServers",
            {"url": url},
            auto_mode,
            False,
        ),
        "lm-studio": (
            resolved_home / ".lmstudio/mcp.json",
            "mcpServers",
            {"url": url},
            auto_mode,
            False,
        ),
        "opencode": (
            _resolve_opencode_config_path(opencode_dir),
            "mcp",
            {"type": "remote", "url": url, "enabled": True},
            auto_mode,
            False,
        ),
    }
    for client, (path, key, config_entry, parent_required, file_required) in configs.items():
        if client in selected_clients:
            _sync_mcp_config(
                f"{client} {label_suffix}",
                path,
                key,
                config_entry,
                require_parent_exists=parent_required,
                require_file_exists=file_required,
                allow_jsonc=client in ("opencode", "vscode"),
                default_root={"$schema": "https://opencode.ai/config.json"} if client == "opencode" else None,
                dry_run=dry_run,
                uninstall=False,
                server_name=server_name,
                preserve_existing=True,
            )
    if "codex" in selected_clients:
        _sync_codex_toml_mcp(
            f"Codex {label_suffix}",
            resolved_home / ".codex/config.toml",
            {"url": url},
            require_parent_exists=auto_mode,
            dry_run=dry_run,
            uninstall=False,
            server_name=server_name,
            preserve_existing=True,
        )
    if "claude-desktop" in selected_clients and (not auto_mode or claude_desktop_dir.is_dir()):
        print(
            f"  [INFO        ] Claude Desktop {label_suffix}: claude_desktop_config.json supports stdio only; "
            f"add {url} via Settings > Connectors or `npx -y mcp-remote {url}`."
        )


def run_setup(
    *,
    dry_run: bool = False,
    uninstall: bool = False,
    skip_mcp: bool = False,
    clients: str | list[str] | None = None,
    profile: str = "full",
    surge_extra_content: bool = False,
    surge_packs: str | list[str] = "recommended",
    force_extra_content: bool = False,
    reaper_mcp: bool = False,
    ableton_mcp: bool = False,
    bitwig_mcp: bool = False,
    home: Path | None = None,
    repo_root: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """Link multi-client skills, register pazo-mcp, and (with a synth profile) prepare Vital/Surge XT."""
    if profile not in VALID_PROFILES:
        print(
            f"error: unknown profile {profile!r}; choose from {', '.join(VALID_PROFILES)}",
            file=sys.stderr,
        )
        return 2

    if profile == "trado" and surge_extra_content:
        print(
            "error: --surge-extra-content is not supported with --profile trado "
            "(use --profile full or `pazo install-surge-content` for Surge XT packs).",
            file=sys.stderr,
        )
        return 2

    for flag_name, flag_enabled in (
        ("--reaper-mcp", reaper_mcp),
        ("--ableton-mcp", ableton_mcp),
        ("--bitwig-mcp", bitwig_mcp),
    ):
        if flag_enabled and (uninstall or skip_mcp):
            print(f"error: {flag_name} cannot be combined with --uninstall or --skip-mcp", file=sys.stderr)
            return 2

    resolved_home = (home or Path.home()).expanduser().resolve()
    resolved_repo = (repo_root or resolve_repo_root()).expanduser().resolve()
    plat = normalize_platform(platform_name)
    skills_src = resolved_repo / "skills"

    if not skills_src.is_dir():
        print(f"error: skills directory not found at {skills_src}", file=sys.stderr)
        return 1

    try:
        selected_clients, auto_mode = _parse_clients(clients)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    all_skill_dirs = sorted(p for p in skills_src.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    if profile == "trado":
        skill_dirs = [p for p in all_skill_dirs if p.name in TRADO_PROFILE_SKILLS]
        if not skill_dirs:
            print(f"error: required Trado skill not found under {skills_src}", file=sys.stderr)
            return 1
    else:
        skill_dirs = all_skill_dirs

    flags: list[str] = [plat]
    if profile != "full":
        flags.append(f"profile={profile}")
    if dry_run:
        flags.append("dry-run")
    if uninstall:
        flags.append("uninstall")
    if not auto_mode:
        flags.append(f"clients={','.join(sorted(selected_clients))}")
    suffix = f" ({', '.join(flags)})" if flags else ""
    print(f"pazo {__version__} — setup{suffix}")

    opencode_dir = opencode_config_dir(resolved_home, platform_name=plat, env=env)
    claude_desktop_dir = claude_desktop_config_dir(resolved_home, platform_name=plat, env=env)
    vscode_user_dir = vscode_user_config_dir(resolved_home, platform_name=plat, env=env)

    # Core editors always linked when selected; optional clients auto-detected unless explicitly requested.
    editor_skill_roots: list[tuple[str, Path, bool]] = []
    if "antigravity" in selected_clients:
        editor_skill_roots.append(("Antigravity", resolved_home / ".gemini/config/skills", True))
    if "claude-code" in selected_clients:
        editor_skill_roots.append(("Claude Code", resolved_home / ".claude/skills", True))
    if "vscode" in selected_clients:
        editor_skill_roots.append(("VS Code / Copilot", resolved_home / ".copilot/skills", True))
    if "codex" in selected_clients:
        codex_present = (resolved_home / ".codex").is_dir() or (resolved_home / ".agents").is_dir()
        if uninstall or not auto_mode or codex_present:
            editor_skill_roots.append(("Agent Skills", resolved_home / ".agents/skills", True))
    if "opencode" in selected_clients:
        if uninstall or not auto_mode or opencode_dir.is_dir():
            editor_skill_roots.append(("OpenCode", opencode_dir / "skills", True))
    if "cursor" in selected_clients:
        cursor_present = (resolved_home / ".cursor").is_dir()
        if uninstall or not auto_mode or cursor_present:
            editor_skill_roots.append(("Cursor", resolved_home / ".cursor/skills", True))

    active_skill_names = {sdir.name for sdir in skill_dirs}
    all_skill_names = {sdir.name for sdir in all_skill_dirs}
    cleanup_keep_names = all_skill_names if uninstall else active_skill_names
    for label, target_dir, _ in editor_skill_roots:
        for sdir in skill_dirs:
            _sync_skill_symlink(
                label,
                target_dir,
                sdir,
                platform_name=plat,
                dry_run=dry_run,
                uninstall=uninstall,
            )
        _cleanup_stale_repo_skill_links(label, target_dir, skills_src, cleanup_keep_names, dry_run=dry_run)

    if "antigravity" in selected_clients:
        _cleanup_legacy_antigravity_links(resolved_home, skills_src, dry_run=dry_run)

    if not skip_mcp:
        uv_bin = find_uv(resolved_home, platform_name=plat)
        std_entry = build_pazo_mcp_entry(resolved_repo, uv_bin, include_stdio_type=False, profile=profile)
        vscode_entry = build_pazo_mcp_entry(resolved_repo, uv_bin, include_stdio_type=True, profile=profile)
        opencode_entry = build_opencode_mcp_entry(resolved_repo, uv_bin, profile=profile)

        if "antigravity" in selected_clients:
            _sync_mcp_config(
                "Antigravity MCP",
                resolved_home / ".gemini/config/mcp_config.json",
                "mcpServers",
                std_entry,
                require_parent_exists=False,
                require_file_exists=False,
                dry_run=dry_run,
                uninstall=uninstall,
            )

        if "claude-code" in selected_clients:
            _sync_mcp_config(
                "Claude Code MCP",
                resolved_home / ".claude.json",
                "mcpServers",
                std_entry,
                require_parent_exists=False,
                require_file_exists=auto_mode,
                dry_run=dry_run,
                uninstall=uninstall,
            )

        if "claude-desktop" in selected_clients:
            if uninstall or not auto_mode or claude_desktop_dir.is_dir():
                _sync_mcp_config(
                    "Claude Desktop MCP",
                    claude_desktop_dir / "claude_desktop_config.json",
                    "mcpServers",
                    std_entry,
                    require_parent_exists=auto_mode,
                    require_file_exists=False,
                    dry_run=dry_run,
                    uninstall=uninstall,
                )

        if "vscode" in selected_clients:
            _sync_mcp_config(
                "VS Code MCP",
                vscode_user_dir / "mcp.json",
                "servers",
                vscode_entry,
                require_parent_exists=auto_mode,
                require_file_exists=False,
                dry_run=dry_run,
                uninstall=uninstall,
            )

        if "codex" in selected_clients:
            codex_dir = resolved_home / ".codex"
            if uninstall or not auto_mode or codex_dir.is_dir():
                _sync_codex_toml_mcp(
                    "Codex MCP",
                    codex_dir / "config.toml",
                    std_entry,
                    require_parent_exists=auto_mode,
                    dry_run=dry_run,
                    uninstall=uninstall,
                )

        if "opencode" in selected_clients:
            if uninstall or not auto_mode or opencode_dir.is_dir():
                _sync_mcp_config(
                    "OpenCode MCP",
                    _resolve_opencode_config_path(opencode_dir),
                    "mcp",
                    opencode_entry,
                    require_parent_exists=auto_mode,
                    require_file_exists=False,
                    allow_jsonc=True,
                    default_root={"$schema": "https://opencode.ai/config.json"},
                    dry_run=dry_run,
                    uninstall=uninstall,
                )

        if "cursor" in selected_clients:
            cursor_dir = resolved_home / ".cursor"
            if uninstall or not auto_mode or cursor_dir.is_dir():
                _sync_mcp_config(
                    "Cursor MCP",
                    cursor_dir / "mcp.json",
                    "mcpServers",
                    std_entry,
                    require_parent_exists=auto_mode,
                    require_file_exists=False,
                    dry_run=dry_run,
                    uninstall=uninstall,
                )

        if "lm-studio" in selected_clients:
            lm_studio_dir = resolved_home / ".lmstudio"
            if uninstall or not auto_mode or lm_studio_dir.is_dir():
                _sync_mcp_config(
                    "LM Studio MCP",
                    lm_studio_dir / "mcp.json",
                    "mcpServers",
                    std_entry,
                    require_parent_exists=auto_mode,
                    require_file_exists=False,
                    dry_run=dry_run,
                    uninstall=uninstall,
                )

    if profile in SYNTH_PROFILES:
        install_casal_vital_presets(
            home=resolved_home,
            platform_name=plat,
            env=env,
            dry_run=dry_run,
            uninstall=uninstall,
        )
        if not uninstall:
            vital_root = vital_user_presets_root(resolved_home, platform_name=plat, env=env)
            vital_pazo_bank = vital_root / "Pazo"
            if vital_pazo_bank.is_dir():
                print(f"  [{'OK':12s}] {'Vital Pazo Bank':18s} {vital_pazo_bank}")
            elif dry_run:
                print(f"  [{'WOULD MKDIR':12s}] {'Vital Pazo Bank':18s} {vital_pazo_bank}")
            else:
                vital_pazo_bank.mkdir(parents=True, exist_ok=True)
                print(f"  [{'CREATED':12s}] {'Vital Pazo Bank':18s} {vital_pazo_bank}")

        install_surge_skin(
            home=resolved_home,
            platform_name=plat,
            env=env,
            dry_run=dry_run,
            uninstall=uninstall,
        )

        if surge_extra_content:
            try:
                content_res = install_surge_additional_content(
                    packs=surge_packs,
                    home=resolved_home,
                    platform_name=plat,
                    env=env,
                    dry_run=dry_run,
                    force=force_extra_content,
                    uninstall=uninstall,
                )
            except ValueError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            if not uninstall and not dry_run and any(r.get("status") == "installed" for r in content_res["results"]):
                print(f"  [INFO        ] {'Surge Content':18s} {content_res['rescan_hint']}")
            if not content_res["ok"]:
                return 1

    if reaper_mcp:
        uv_bin = find_uv(resolved_home, platform_name=plat)
        command = [uv_bin, "tool", "run", "--python", "3.12", "--from", REAPER_MCP_PACKAGE, "twelvetake-reaper-mcp"]
        if dry_run:
            print("  [WOULD INSTALL] REAPER MCP: download pinned package and install its REAPER bridge")
        else:
            try:
                proc_env = os.environ.copy()
                if home is not None:
                    proc_env["HOME"] = str(resolved_home)
                    proc_env["USERPROFILE"] = str(resolved_home)
                    proc_env["APPDATA"] = str(resolved_home / "AppData/Roaming")
                    proc_env["XDG_CONFIG_HOME"] = str(resolved_home / ".config")
                result = subprocess.run(command + ["--install-bridge"], env=proc_env, check=False)
            except OSError as exc:
                print(f"error: could not install REAPER MCP bridge: {exc}", file=sys.stderr)
                return 1
            if result.returncode:
                print("error: REAPER MCP bridge installation failed; client registration skipped", file=sys.stderr)
                return 1
        _register_external_stdio_mcp(
            "REAPER",
            "reaper-mcp",
            command,
            resolved_home=resolved_home,
            claude_desktop_dir=claude_desktop_dir,
            vscode_user_dir=vscode_user_dir,
            opencode_dir=opencode_dir,
            selected_clients=selected_clients,
            auto_mode=auto_mode,
            dry_run=dry_run,
        )
        print("  [NEXT        ] In REAPER, load and run reaper_mcp_bridge.lua from the Action list; restart your AI client.")
        print("  [INFO        ] REAPER MCP is third-party software by TwelveTake Studios (MIT); its bridge is not removed by Pazo uninstall.")

    if ableton_mcp:
        uv_bin = find_uv(resolved_home, platform_name=plat)
        script_dst = ableton_remote_script_path(resolved_home, platform_name=plat)
        if not _install_verified_artifact(
            "AbletonMCP Script",
            script_dst,
            ABLETON_MCP_SCRIPT_URL,
            ABLETON_MCP_SCRIPT_SHA256,
            dry_run=dry_run,
            backup_existing=True,
        ):
            print("error: AbletonMCP Remote Script installation failed; client registration skipped", file=sys.stderr)
            return 1
        command = [uv_bin, "tool", "run", "--python", "3.12", "--from", ABLETON_MCP_PACKAGE, "ableton-mcp"]
        _register_external_stdio_mcp(
            "Ableton",
            "ableton-mcp",
            command,
            resolved_home=resolved_home,
            claude_desktop_dir=claude_desktop_dir,
            vscode_user_dir=vscode_user_dir,
            opencode_dir=opencode_dir,
            selected_clients=selected_clients,
            auto_mode=auto_mode,
            dry_run=dry_run,
        )
        print("  [NEXT        ] In Ableton Live, enable AbletonMCP under Settings > Link, Tempo & MIDI > Control Surface; restart your AI client.")
        print("  [INFO        ] AbletonMCP is third-party software by Siddharth Ahuja / ahujasid (MIT); it is not removed by Pazo uninstall.")

    if bitwig_mcp:
        ext_dst = bitwig_extension_path(resolved_home, platform_name=plat)
        if not _install_verified_artifact(
            "WigAI Extension",
            ext_dst,
            BITWIG_MCP_EXTENSION_URL,
            BITWIG_MCP_EXTENSION_SHA256,
            dry_run=dry_run,
            backup_existing=False,
        ):
            print("error: WigAI extension installation failed; client registration skipped", file=sys.stderr)
            return 1
        _register_external_http_mcp(
            "Bitwig",
            "wigai",
            BITWIG_MCP_URL,
            resolved_home=resolved_home,
            claude_desktop_dir=claude_desktop_dir,
            vscode_user_dir=vscode_user_dir,
            opencode_dir=opencode_dir,
            selected_clients=selected_clients,
            auto_mode=auto_mode,
            dry_run=dry_run,
        )
        print("  [NEXT        ] In Bitwig Studio, enable WigAI under Settings > Extensions (serves http://localhost:61169/mcp); restart your AI client.")
        print("  [INFO        ] WigAI is third-party software by fabb (MIT); it is not removed by Pazo uninstall.")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pazo-setup",
        description="Link Pazo skills and register pazo-mcp across clients.",
    )
    parser.add_argument(
        "--profile",
        choices=VALID_PROFILES,
        default=DEFAULT_SETUP_PROFILE,
        help="Installation profile (default: full)",
    )
    parser.add_argument("--dry-run", "-n", action="store_true", help="Preview changes without modifying disk")
    parser.add_argument("--uninstall", action="store_true", help="Remove Pazo skill symlinks and pazo-mcp entries")
    parser.add_argument("--skip-mcp", action="store_true", help="Only manage skill symlinks and synth banks")
    parser.add_argument(
        "--clients",
        type=str,
        default="auto",
        help=(
            "Comma-separated clients to configure "
            f"(default: auto; options: auto, all, {', '.join(ALL_CLIENTS)})"
        ),
    )
    parser.add_argument(
        "--surge-extra-content",
        action="store_true",
        help="Opt-in: download and install Surge XT Additional Content packs into your Surge XT user data folder",
    )
    parser.add_argument(
        "--surge-packs",
        type=str,
        default="recommended",
        help="Pack selection for --surge-extra-content: 'recommended', 'all', or comma-separated pack IDs",
    )
    parser.add_argument("--reaper-mcp", action="store_true", help="Opt in to TwelveTake REAPER MCP and its REAPER bridge")
    parser.add_argument("--ableton-mcp", action="store_true", help="Opt in to AbletonMCP (ahujasid) and its Ableton Live Remote Script")
    parser.add_argument("--bitwig-mcp", action="store_true", help="Opt in to WigAI (fabb) and its Bitwig Studio extension")
    parser.add_argument("--home", type=Path, default=None, help="Override target HOME directory (useful for testing)")
    parser.add_argument("--repo-root", type=Path, default=None, help="Override Pazo repository root path")
    args = parser.parse_args(argv)
    return run_setup(
        dry_run=args.dry_run,
        uninstall=args.uninstall,
        skip_mcp=args.skip_mcp,
        clients=args.clients,
        profile=args.profile,
        surge_extra_content=args.surge_extra_content,
        surge_packs=args.surge_packs,
        reaper_mcp=args.reaper_mcp,
        ableton_mcp=args.ableton_mcp,
        bitwig_mcp=args.bitwig_mcp,
        home=args.home,
        repo_root=args.repo_root,
    )


if __name__ == "__main__":
    sys.exit(main())
