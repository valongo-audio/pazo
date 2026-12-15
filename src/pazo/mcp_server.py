"""Local stdio MCP server (`pazo-mcp`) for Valongo Audio (Casal, Trado, Reza), Vital, and Surge XT.

Works only with installed products (checked by `doctor`); it ships no product content and
never reads the product source repositories.

Pure-Python tool functions can be called directly in tests or wrapped by the official
`mcp` SDK (`FastMCP`) when installed via the optional `pazo[mcp]` extra.
"""

from __future__ import annotations

import functools
import inspect
import json
import os
import subprocess
import sys
import typing
import argparse
import xml.etree.ElementTree as ET
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal

try:
    from pydantic import StrictBool, StrictInt
except ImportError:  # The direct tool functions do not require the MCP SDK.
    StrictBool = bool
    StrictInt = int

from . import __version__
from .audio_match import compare_wavs as _compare_wavs
from .audio_validate import (
    compare_preset_to_reference_wav as _compare_preset_to_reference_wav,
    validate_audio_items as _validate_audio_items,
)
from .builders.casal_state import validate_casal_song
from .builders.surge_state import SurgeValidationError
from .builders.trado_state import TradoValidationError
from .builders.vital_state import VitalValidationError
from .bundle import BundleError
from .bundle import build_session_bundle as _build_session_bundle
from .cli import detect_and_validate_asset_with_warnings
from .dawproject import build_dawproject as _compile_dawproject
from .doctor import run_doctor as _run_doctor
from .doctor import run_trado_doctor
from .link import LiveSessionManager, init_live_session as _init_live_session
from .manifest import validate_manifest
from .morningdaw import MorningDawBuildError
from .morningdaw import build_morningdaw_project as _compile_morningdaw_project
from .reaper import build_reaper_project as _compile_reaper_project
from .session_history import summarize_sessions as _summarize_sessions
from .setup_env import resolve_repo_root
from .paths import (
    casal_songs_dir,
    casal_styles_dir,
    reza_kits_dir,
    reza_voices_dir,
    surge_user_presets_root,
    surge_user_wavetables_dir,
    trado_drummer_dir,
    trado_songs_dir,
    vital_user_presets_root,
)
from .surge_author import (
    create_surge_preset as _create_surge_preset,
    describe_surge_preset as _describe_surge_preset,
    edit_surge_preset as _edit_surge_preset,
    list_surge_parameters as _list_surge_parameters,
)
from .trado_author import (
    TRADO_ASSET_SUFFIXES,
    check_trado_output,
    inspect_trado_asset,
    read_trado_note_map,
    stage_trado_note_map,
    validate_trado_asset,
    write_trado_note_map,
    write_trado_song,
)
from .vital_author import (
    create_vital_preset as _create_vital_preset,
    describe_vital_preset as _describe_vital_preset,
    edit_vital_preset as _edit_vital_preset,
    list_vital_parameters as _list_vital_parameters,
)


# Keep in step with _FORMAT_GUIDE_MAP (plus "list"): the MCP schema lists these as an enum.
FormatGuideKind = Literal[
    "list",
    "pazo",
    "manifest",
    "template",
    "live",
    "trado",
    "casal",
    "reza",
    "vital",
    "surge",
    "mix",
]

_FORMAT_GUIDE_MAP: dict[str, tuple[str, ...]] = {
    "pazo": ("skills/pazo/SKILL.md", "skills/pazo/references/CREATIVE-DIRECTION.md"),
    "manifest": ("skills/pazo/references/MANIFEST.md",),
    "template": ("skills/pazo/references/TEMPLATE-GUIDE.md",),
    "live": ("skills/pazo/references/LIVE-EDITING.md",),
    "trado": (
        "skills/trado/SKILL.md",
        "skills/trado/references/SONG-SCHEMA.md",
        "skills/trado/references/STYLE-AUTHORING.md",
        "skills/trado/references/GROOVE-PALETTE.md",
    ),
    "casal": (
        "skills/casal/SKILL.md",
        "skills/casal/references/SONG-SCHEMA.md",
        "skills/casal/references/BLOCKS-AND-STYLES.md",
        "skills/casal/references/LINE-PALETTE.md",
    ),
    "reza": (
        "skills/reza/SKILL.md",
        "skills/reza/references/KIT-AND-VOICE-SCHEMA.md",
        "skills/reza/references/KIT-PALETTE.md",
    ),
    "vital": (
        "skills/vital-preset/SKILL.md",
        "skills/vital-preset/references/CONTRACT.md",
        "skills/vital-preset/references/AUTHORING.md",
    ),
    "surge": (
        "skills/surge-preset/SKILL.md",
        "skills/surge-preset/references/CONTRACT.md",
        "skills/surge-preset/references/AUTHORING.md",
    ),
    "mix": (
        "skills/mix/SKILL.md",
        "skills/mix/references/MIXING-STOCK-FX.md",
        "skills/mix/references/MASTERING-STOCK-FX.md",
    ),
}

_ALLOWED_WORKSPACE_SUFFIXES: frozenset[str] = frozenset(
    {
        ".json",
        ".song",
        ".tradosong",
        ".casalsong",
        ".style",
        ".rezakit",
        ".rezavoice",
        ".vital",
        ".fxp",
        ".xml",
        ".md",
        ".txt",
    }
)
_MAX_WORKSPACE_FILE_BYTES = 4 * 1024 * 1024  # 4 MiB safety cap
_LIVE_MANAGER = LiveSessionManager()


def reset_live_session_manager() -> None:
    """Clear in-memory live snapshots and edit history (primarily for tests)."""
    _LIVE_MANAGER.reset()


def _workspace_root() -> Path:
    env_ws = os.environ.get("PAZO_WORKSPACE_DIR")
    if env_ws:
        return Path(env_ws).expanduser().resolve()
    return (Path.home() / "Music/Pazo").resolve()


def _resolve_workspace_path(relative_path: str) -> tuple[Path, Path]:
    """Resolve a user-supplied relative path safely inside the Pazo workspace root."""
    raw = (relative_path or "").strip()
    if not raw:
        raise ValueError("relative_path must be non-empty (e.g. 'my-track/session.pazo.json').")
    rel = Path(raw)
    if rel.is_absolute():
        raise ValueError("relative_path must be relative to the Pazo workspace (~/Music/Pazo/).")
    if ".." in rel.parts:
        raise ValueError("relative_path must not contain '..' path segments.")

    ws_root = _workspace_root()
    candidate = (ws_root / rel).resolve()
    try:
        candidate.relative_to(ws_root)
    except ValueError as exc:
        raise ValueError("Resolved path escapes the Pazo workspace root.") from exc

    if candidate == ws_root:
        raise ValueError("relative_path must point to a file inside the workspace, not the root directory.")
    if candidate.suffix.lower() not in _ALLOWED_WORKSPACE_SUFFIXES:
        raise ValueError(
            f"Unsupported file extension {candidate.suffix!r}; allowed: {sorted(_ALLOWED_WORKSPACE_SUFFIXES)}"
        )
    return ws_root, candidate


def tool_doctor(*, include_reza: bool = True) -> dict[str, Any]:
    """Inspect installed plugins, prerequisites, AI schema compatibility, audio validation, and live bridge."""
    return _run_doctor(include_reza=include_reza)


def _safe_json_meta(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _infer_origin(path: Path, root: Path, *, factory_folders: tuple[str, ...] = ("factory",), user_folders: tuple[str, ...] = ("pazo", "user"), default: str = "unknown") -> str:
    try:
        rel_parts = tuple(part.lower() for part in path.relative_to(root).parts[:-1])
    except ValueError:
        rel_parts = ()
    for part in rel_parts:
        if part in factory_folders:
            return "factory"
        if part == "pazo" and "pazo" in user_folders:
            return "pazo"
        if part in user_folders:
            return "user"
    return default


def tool_list_catalog(
    category: str = "all",
    query: str = "",
    limit: int = 15,
    summary: bool | None = None,
    *,
    trado: bool = False,
) -> dict[str, Any]:
    """Discover installed factory and user assets across Trado, Casal, Reza, Vital, and Surge XT.

    Reads ONLY installed product directories (never sibling source repositories and never
    third-party Vital/Surge XT factory libraries). Each entry reports `origin` (`factory`,
    `user`, `pazo` for files in a product's `Pazo/` folder, i.e. copies synced by an earlier
    session, or `unknown`), and empty categories include an explicit notice in `empty_categories`.
    Casal songs that `validate_asset` rejects (e.g. `version` not 1) are not listed: they appear
    in `skipped_invalid` (path and first error) and do not count in `counts`.
    """
    home = Path.home()
    cat = (category or "all").strip().lower()
    q = (query or "").strip().lower()
    use_summary = (cat == "all" and not q) if summary is None else bool(summary)
    cap = max(1, min(int(limit), 500))
    effective_cap = min(cap, 5) if use_summary else cap

    valid_categories = (
        "all",
        "trado_songs",
        "trado_styles",
        "casal_songs",
        "casal_styles",
        "reza_kits",
        "reza_voices",
        "vital_presets",
        "surge_presets",
        "surge_wavetables",
        "pazo_sessions",
    )
    if trado:
        valid_categories = ("all", "trado_songs", "trado_styles")
    if cat not in valid_categories:
        return {"ok": False, "error": f"Unknown category {category!r}; choose from {valid_categories}"}

    selected = valid_categories[1:] if cat == "all" else (cat,)

    def matches(item: dict[str, Any]) -> bool:
        if not q:
            return True
        hay = " ".join(str(v) for v in item.values()).lower()
        return q in hay

    result: dict[str, Any] = {
        "ok": True,
        "category": cat,
        "query": q,
        "summary": use_summary,
        "items": {},
    }
    total_counts: dict[str, int] = {}
    installed_counts: dict[str, int] = {}
    empty_categories: dict[str, str] = {}
    skipped_invalid: dict[str, list[dict[str, str]]] = {}

    def record_category(key: str, entries: list[dict[str, Any]], total_installed: int, scanned_path: Path) -> None:
        installed_counts[key] = total_installed
        total_counts[key] = len(entries)
        result["items"][key] = entries[:effective_cap]
        if total_installed == 0:
            empty_categories[key] = (
                f"No installed {key} found in {scanned_path}. "
                "Compose this part from scratch (or install the product's library)."
            )
        elif len(entries) == 0 and q:
            empty_categories[key] = (
                f"No {key} matched query {q!r} ({total_installed} installed in {scanned_path})."
            )

    if "trado_songs" in selected:
        entries: list[dict[str, Any]] = []
        songs_dir = trado_songs_dir(home)
        installed_n = 0
        if songs_dir.is_dir():
            for p in sorted(songs_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".tradosong", ".song", ".json"):
                    continue
                meta = _safe_json_meta(p)
                if trado and (meta.get("type") != "song" or "format" in meta):
                    continue
                installed_n += 1
                raw_parts = meta.get("parts", [])
                if not isinstance(raw_parts, list):
                    raw_parts = []
                part_names = [
                    str(pt.get("name", f"Part {i + 1}"))
                    for i, pt in enumerate(raw_parts)
                    if isinstance(pt, dict)
                ]
                origin = _infer_origin(p, songs_dir, default="user")
                item = {
                    "name": meta.get("name", p.stem),
                    "bpm": meta.get("bpm"),
                    "energy": meta.get("energy"),
                    "parts": len(part_names),
                    "part_names": part_names,
                    "tags": meta.get("tags", []),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("trado_songs", entries, installed_n, songs_dir)

    if "trado_styles" in selected:
        entries = []
        styles_dir = trado_drummer_dir(home)
        installed_n = 0
        if styles_dir.is_dir():
            for p in sorted(styles_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".json", ".style"):
                    continue
                meta = _safe_json_meta(p)
                if trado and (meta.get("type") != "style" or "format" in meta):
                    continue
                installed_n += 1
                origin = _infer_origin(p, styles_dir, default="unknown")
                item = {
                    "id": meta.get("id", p.stem),
                    "name": meta.get("name", p.stem),
                    "tags": meta.get("tags", []),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("trado_styles", entries, installed_n, styles_dir)

    if "casal_songs" in selected:
        entries = []
        csongs_dir = casal_songs_dir(home)
        installed_n = 0
        if csongs_dir.is_dir():
            for p in sorted(csongs_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".casalsong", ".json"):
                    continue
                installed_n += 1
                meta = _safe_json_meta(p)
                errors = validate_casal_song(meta) if meta else ["not a readable JSON object"]
                if errors:
                    skipped_invalid.setdefault("casal_songs", []).append({"path": str(p), "error": errors[0]})
                    continue
                raw_parts = meta.get("parts", [])
                part_names = [
                    str(pt.get("name", f"Part {i + 1}"))
                    for i, pt in enumerate(raw_parts)
                    if isinstance(pt, dict)
                ]
                default_origin = "factory" if isinstance(meta.get("id"), str) and meta.get("id") else "user"
                origin = _infer_origin(p, csongs_dir, default=default_origin)
                item = {
                    "id": meta.get("id", p.stem),
                    "name": meta.get("name", p.stem),
                    "bpm": meta.get("bpm"),
                    "key": meta.get("key"),
                    "parts": len(part_names),
                    "part_names": part_names,
                    "tracks": [t.get("name") for t in meta.get("tracks", []) if isinstance(t, dict)],
                    "tags": meta.get("tags", []),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("casal_songs", entries, installed_n, csongs_dir)

    if "casal_styles" in selected:
        entries = []
        cstyles_dir = casal_styles_dir(home)
        installed_n = 0
        if cstyles_dir.is_dir():
            for p in sorted(cstyles_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".json", ".style"):
                    continue
                installed_n += 1
                meta = _safe_json_meta(p)
                origin = _infer_origin(p, cstyles_dir, default="unknown")
                item = {
                    "id": meta.get("id", p.stem),
                    "name": meta.get("name", p.stem),
                    "kind": meta.get("kind"),
                    "energy": meta.get("energy"),
                    "tags": meta.get("tags", []),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("casal_styles", entries, installed_n, cstyles_dir)

    if "reza_kits" in selected:
        entries = []
        kits_dir = reza_kits_dir(home)
        installed_n = 0
        if kits_dir.is_dir():
            for p in sorted(kits_dir.rglob("*.rezakit")):
                installed_n += 1
                origin = _infer_origin(p, kits_dir, default="user")
                item = {
                    "name": p.stem,
                    "genre": p.parent.name,
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("reza_kits", entries, installed_n, kits_dir)

    if "reza_voices" in selected:
        entries = []
        voices_dir = reza_voices_dir(home)
        installed_n = 0
        if voices_dir.is_dir():
            for p in sorted(voices_dir.rglob("*.rezavoice")):
                installed_n += 1
                v_name = p.stem
                source_voice = None
                model = None
                try:
                    root_el = ET.fromstring(p.read_text(encoding="utf-8"))
                    if root_el.tag == "REZA_VOICE":
                        v_name = root_el.attrib.get("name", p.stem) or p.stem
                        if "sourceVoice" in root_el.attrib:
                            source_voice = int(root_el.attrib["sourceVoice"])
                        synth_el = root_el.find("SYNTH")
                        if synth_el is not None and "model" in synth_el.attrib:
                            model = int(float(synth_el.attrib["model"]))
                except Exception:  # noqa: BLE001
                    pass
                origin = _infer_origin(p, voices_dir, default="user")
                item = {
                    "name": v_name,
                    "source_voice": source_voice,
                    "model": model,
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("reza_voices", entries, installed_n, voices_dir)

    if "vital_presets" in selected:
        entries = []
        # Strictly scan only Vital's User/Presets tree (Casal factory bank + Pazo/user presets).
        # NEVER scan ~/Music/Vital/Presets/ (third-party presets).
        vroot = vital_user_presets_root(home)
        installed_n = 0
        if vroot.is_dir():
            for p in sorted(vroot.rglob("*.vital")):
                installed_n += 1
                meta = _safe_json_meta(p)
                origin = _infer_origin(p, vroot, factory_folders=("casal", "factory"), user_folders=("pazo", "user"), default="user")
                item = {
                    "name": meta.get("preset_name", p.stem),
                    "role": p.parent.name.lower(),
                    "style": meta.get("preset_style", ""),
                    "author": meta.get("author", ""),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("vital_presets", entries, installed_n, vroot)

    if "surge_presets" in selected:
        entries = []
        # Strictly scan only Surge XT's user Patches tree; NEVER scan patches_factory/patches_3rdparty.
        sroot = surge_user_presets_root(home)
        installed_n = 0
        if sroot.is_dir():
            for p in sorted(sroot.rglob("*.fxp")):
                installed_n += 1
                try:
                    rel_parts = tuple(part.lower() for part in p.relative_to(sroot).parts[:-1])
                except ValueError:
                    rel_parts = ()
                if "additional content" in rel_parts:
                    origin = "additional_content"
                else:
                    origin = _infer_origin(
                        p,
                        sroot,
                        factory_folders=("casal", "factory"),
                        user_folders=("pazo", "user"),
                        default="user",
                    )
                item = {
                    "name": p.stem,
                    "role": p.parent.name.lower(),
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("surge_presets", entries, installed_n, sroot)

    if "surge_wavetables" in selected:
        entries = []
        # Strictly scan only Surge XT's user Wavetables tree (including opt-in Additional Content).
        # NEVER scan factory wavetables/ or wavetables_3rdparty/.
        swt_root = surge_user_wavetables_dir(home)
        installed_n = 0
        if swt_root.is_dir():
            for p in sorted(swt_root.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".wt", ".wav"):
                    continue
                installed_n += 1
                try:
                    rel_parts = tuple(part.lower() for part in p.relative_to(swt_root).parts[:-1])
                except ValueError:
                    rel_parts = ()
                origin = "additional_content" if "additional content" in rel_parts else "user"
                item = {
                    "name": p.stem,
                    "format": p.suffix.lstrip(".").lower(),
                    "folder": p.parent.name,
                    "origin": origin,
                    "path": str(p),
                }
                if matches(item):
                    entries.append(item)
        record_category("surge_wavetables", entries, installed_n, swt_root)

    if cat == "pazo_sessions":
        # Earlier sessions in the Pazo workspace (never part of "all": ask for them explicitly).
        ws_root = _workspace_root()
        history = _summarize_sessions(ws_root, query=q, limit=cap)
        record_category("pazo_sessions", history["sessions"], history["installed"], ws_root)
        if history["installed"] == 0:
            empty_categories["pazo_sessions"] = (
                f"No earlier Pazo sessions in {ws_root}: nothing to avoid repeating yet."
            )
        result["history"] = history["history"]

    result["counts"] = total_counts
    result["installed_counts"] = installed_counts
    result["returned_counts"] = {k: len(v) for k, v in result["items"].items()}
    result["empty_categories"] = empty_categories
    if skipped_invalid:
        result["skipped_invalid"] = {k: v[:10] for k, v in skipped_invalid.items()}
    if use_summary:
        result["hint"] = (
            "Compact summary returned (up to 5 sample items per category). "
            "Call list_catalog(category='<name>', query='<genre/keyword>', limit=15) for focused results."
        )
    return result


_TRADO_GUIDES = {
    "trado": (
        "skills/trado/references/PROFILE.md",
        "skills/trado/references/STYLE-AUTHORING.md",
    ),
    "live": ("skills/trado/references/LIVE-EDITING.md",),
}


def tool_format_guide(kind: str, *, trado: bool = False) -> dict[str, Any]:
    """Return compact, self-contained authoring & schema guides packaged inside Pazo.

    Supported kinds: 'list', 'pazo', 'manifest', 'template', 'live', 'trado', 'casal', 'reza',
    'vital', 'surge', 'mix'. A format key holds its SKILL.md and every reference an authoring run
    needs (SPEC 12.1), so one call per format is enough.
    """
    key = (kind or "list").strip().lower()
    root = resolve_repo_root()
    guides = _TRADO_GUIDES if trado else _FORMAT_GUIDE_MAP

    if key == "list":
        available: dict[str, dict[str, Any]] = {}
        for k, rels in guides.items():
            total_bytes = sum((root / r).stat().st_size for r in rels if (root / r).is_file())
            available[k] = {"files": list(rels), "bytes": total_bytes}
        return {"ok": True, "kind": "list", "guides": available}

    rels = guides.get(key)
    if rels is None:
        return {
            "ok": False,
            "error": f"Unknown guide kind {kind!r}; choose from {['list', *sorted(guides)]}",
        }

    sections: list[str] = []
    missing: list[str] = []
    for rel in rels:
        path = root / rel
        if not path.is_file():
            missing.append(rel)
        else:
            sections.append(path.read_text(encoding="utf-8").strip())

    if missing:
        return {"ok": False, "kind": key, "error": f"Packaged guide file(s) missing: {missing}"}

    content = "\n\n---\n\n".join(sections)
    return {
        "ok": True,
        "kind": key,
        "files": list(rels),
        "bytes": len(content.encode("utf-8")),
        "content": content,
    }


def tool_write_workspace_file(
    relative_path: str,
    content: str,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Write a text asset file inside ~/Music/Pazo/ (for MCP-only clients such as Claude Desktop)."""
    if not isinstance(content, str):
        return {"ok": False, "error": "content must be a UTF-8 string."}
    encoded = content.encode("utf-8")
    if len(encoded) > _MAX_WORKSPACE_FILE_BYTES:
        return {
            "ok": False,
            "error": f"content exceeds maximum workspace file size ({_MAX_WORKSPACE_FILE_BYTES} bytes).",
        }
    try:
        ws_root, target = _resolve_workspace_path(relative_path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if target.exists() and not overwrite:
        return {"ok": False, "error": f"File already exists and overwrite=False: {target}"}

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(encoded)
    except OSError as exc:
        return {"ok": False, "error": f"Failed to write file: {exc}"}

    return {
        "ok": True,
        "workspace_root": str(ws_root),
        "relative_path": str(target.relative_to(ws_root)),
        "path": str(target),
        "bytes": len(encoded),
    }


def tool_read_workspace_file(relative_path: str) -> dict[str, Any]:
    """Read a text asset file inside ~/Music/Pazo/ (for MCP-only clients such as Claude Desktop)."""
    try:
        ws_root, target = _resolve_workspace_path(relative_path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if not target.is_file():
        return {"ok": False, "error": f"Workspace file not found: {target}"}
    size = target.stat().st_size
    if size > _MAX_WORKSPACE_FILE_BYTES:
        return {
            "ok": False,
            "error": f"File exceeds maximum readable size ({_MAX_WORKSPACE_FILE_BYTES} bytes).",
        }
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {"ok": False, "error": f"Failed to read file: {exc}"}

    return {
        "ok": True,
        "workspace_root": str(ws_root),
        "relative_path": str(target.relative_to(ws_root)),
        "path": str(target),
        "bytes": size,
        "content": text,
    }


def _trado_note_map_path(relative_path: str) -> Path:
    _, path = _resolve_workspace_path(relative_path)
    if path.suffix.lower() != ".xml":
        raise ValueError("A Trado note map requires a workspace-relative .xml path.")
    return path


def tool_create_trado_note_map(
    relative_path: str,
    mapping: dict[str, Any],
    instance_channel: int | None = None,
) -> dict[str, Any]:
    """Validate and write a new Trado user note map inside the workspace."""
    try:
        path = _trado_note_map_path(relative_path)
        coverage = write_trado_note_map(path, mapping, instance_channel)
    except TradoValidationError as exc:
        return {"ok": False, "errors": exc.errors}
    except (OSError, ValueError, RuntimeError) as exc:
        return {"ok": False, "errors": [str(exc)]}
    return {"ok": True, "path": str(path), "coverage": coverage}


def tool_validate_trado_note_map(
    relative_path: str,
    instance_channel: int | None = None,
) -> dict[str, Any]:
    """Check a standalone Trado user map and its MIDI routes inside the workspace."""
    try:
        path = _trado_note_map_path(relative_path)
        if not path.is_file():
            raise ValueError(f"Workspace file not found: {path}")
        coverage = read_trado_note_map(path, instance_channel)
    except TradoValidationError as exc:
        return {"valid": False, "errors": exc.errors}
    except (OSError, ValueError, RuntimeError) as exc:
        return {"valid": False, "errors": [str(exc)]}
    return {"valid": True, "path": str(path), "coverage": coverage, "errors": []}


_PROJECT_BUILDERS = {
    "dawproject": "build_dawproject",
    "reaper": "build_reaper_project",
    "morningdaw": "build_morningdaw_project",
}
_AUDIO_FILE_SUFFIXES = frozenset({".wav", ".aif", ".aiff", ".flac", ".mp3"})


def _asset_check(item_path: str, strict_author: bool, *, trado: bool = False) -> dict[str, Any]:
    """One validate_asset result, with `use` when another tool is the right one (SPEC 12.1)."""
    p = Path(item_path).expanduser()
    if trado:
        try:
            ws = _workspace_root()
            rel = p.relative_to(ws) if p.is_absolute() else item_path
            p = _trado_workspace_path(str(rel))
            kind, errors, warnings = validate_trado_asset(p)
        except (ValueError, OSError, RuntimeError) as exc:
            kind, errors, warnings = "unknown", [str(exc)], []
    else:
        kind, errors, warnings = detect_and_validate_asset_with_warnings(item_path, strict_author=strict_author)
        if kind == "unknown" and p.suffix.lower() in _AUDIO_FILE_SUFFIXES and p.is_file():
            errors = [
                f"validate_asset does not check audio files ({p.suffix}); to compare a preset with a "
                "reference recording use compare_preset_audio."
            ]
    result: dict[str, Any] = {
        "path": str(p),
        "kind": kind,
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
    }
    builder = _PROJECT_BUILDERS.get(kind)
    if builder:
        result["use"] = (
            f"{builder} already validated this project when it wrote it; what each track plays and "
            "every warning are in that builder's `report`. Call validate_asset on a project only to "
            "diagnose a builder error."
        )
    return result


def tool_validate_asset(
    path: str | None = None,
    strict_author: bool = False,
    paths: list[str] | None = None,
    *,
    trado: bool = False,
) -> dict[str, Any]:
    """Auto-detect and validate one asset (`path`) or a batch (`paths`) of Pazo assets."""
    if paths is not None:
        if not paths:
            return {"valid": False, "total": 0, "failed": 0, "results": [], "error": "paths must be non-empty."}
        results = [_asset_check(item_path, strict_author, trado=trado) for item_path in paths]
        failed = sum(1 for r in results if not r["valid"])
        return {
            "valid": failed == 0,
            "total": len(results),
            "failed": failed,
            "results": results,
        }

    if not path:
        return {
            "path": "",
            "kind": "unknown",
            "valid": False,
            "errors": ["Provide either 'path' or 'paths'."],
            "warnings": [],
        }

    return _asset_check(path, strict_author, trado=trado)


def tool_validate_audio(
    items: list[dict[str, Any]],
    render: bool = True,
    fix_level: bool = False,
) -> dict[str, Any]:
    """Validate one or more `.vital`, `.fxp`, `.rezakit`, or `.rezavoice` assets with real offline AU audio.

    Each entry in `items` is `{"path": "<file>", "role": "<optional synth role>", "kit_key": "<optional tonic>"}`.
    Returns `status="unavailable"` with a clear reason on non-macOS or when AU tools/plugins are absent.
    `fix_level=True` corrects the output volume of Vital / Surge XT items that fail only on level (SPEC 6.1).
    """
    if not isinstance(items, list) or not items:
        return {
            "ok": False,
            "status": "failed",
            "exit_code": 2,
            "error": "items must be a non-empty list of objects with 'path'.",
        }
    resolved_items: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            return {
                "ok": False,
                "status": "failed",
                "exit_code": 2,
                "error": f"items[{i}] must be an object with 'path'.",
            }
        raw_p = item.get("path") or item.get("preset_path")
        if not raw_p or not isinstance(raw_p, str):
            return {
                "ok": False,
                "status": "failed",
                "exit_code": 2,
                "error": f"items[{i}] missing required 'path'.",
            }
        try:
            resolved_p = _resolve_vital_tool_path(raw_p)
        except ValueError as exc:
            return {"ok": False, "status": "failed", "exit_code": 2, "error": str(exc)}
        entry = dict(item)
        entry["path"] = str(resolved_p)
        resolved_items.append(entry)
    return _validate_audio_items(resolved_items, render=render, fix_level=fix_level)


def tool_compare_preset_audio(
    reference_wav: str,
    preset_path: str | None = None,
    synth: str | None = None,
    render_wav: str | None = None,
    note: int = 60,
    vel: int = 100,
    dur_s: float = 0.25,
    total_s: float = 1.20,
    cc1: int = 0,
    cc74: int = 0,
    off_s: float | None = None,
    save_render_path: str | None = None,
) -> dict[str, Any]:
    """Compare a Vital or Surge XT preset render (or an existing WAV) against a reference WAV.

    Returns weighted timbral distance plus per-term metrics (pitch, drift, envelope,
    adsr, harmonics, 1/3-octave bands, centroid, stereo, noise, gain).
    """
    if render_wav is not None and preset_path is None:
        ref = Path(reference_wav).expanduser().resolve()
        ren = Path(render_wav).expanduser().resolve()
        if not ref.is_file():
            return {"ok": False, "error": f"Reference WAV not found: {ref}"}
        if not ren.is_file():
            return {"ok": False, "error": f"Render WAV not found: {ren}"}
        try:
            res = _compare_wavs(ref, ren, off_s=float(dur_s if off_s is None else off_s))
            return {"ok": True, **res}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    if not preset_path:
        return {"ok": False, "error": "Provide either 'preset_path' (to render via CLAP) or 'render_wav'."}

    p = _resolve_vital_tool_path(preset_path)
    resolved_synth = (synth or "").strip().lower()
    if not resolved_synth:
        resolved_synth = "vital" if p.suffix.lower() == ".vital" else "surge"
    return _compare_preset_to_reference_wav(
        resolved_synth,
        p,
        reference_wav,
        note=note,
        vel=vel,
        dur_s=dur_s,
        total_s=total_s,
        cc1=cc1,
        cc74=cc74,
        off_s=off_s,
        save_render_path=save_render_path,
    )


def _resolve_vital_tool_path(raw_path: str) -> Path:
    """Resolve an absolute/~ path directly, or a relative path under ~/Music/Pazo/."""
    p = Path(raw_path).expanduser()
    if p.is_absolute():
        return p
    _, target = _resolve_workspace_path(raw_path)
    return target


def tool_create_vital_preset(
    output_path: str,
    preset_name: str,
    role: str,
    comments: str = "",
    preset_style: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: dict[str, Any] | list[Any] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Design an original .vital preset from a silent base (author='Valongo Audio'); roles add mix hygiene only."""
    try:
        target = _resolve_vital_tool_path(output_path)
        return _create_vital_preset(
            output_path=target,
            preset_name=preset_name,
            role=role,
            comments=comments,
            preset_style=preset_style,
            params=params,
            wavetables=wavetables,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
            overwrite=overwrite,
        )
    except VitalValidationError as exc:
        return {"ok": False, "error": str(exc), "errors": exc.errors}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_edit_vital_preset(
    preset_path: str,
    role: str | None = None,
    output_path: str | None = None,
    preset_name: str | None = None,
    comments: str | None = None,
    preset_style: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: dict[str, Any] | list[Any] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
) -> dict[str, Any]:
    """Edit an existing Pazo/user .vital preset using display units (_hz/_ms/_s/_pct/_db) or raw Vital keys."""
    try:
        src = _resolve_vital_tool_path(preset_path)
        dst = _resolve_vital_tool_path(output_path) if output_path is not None else None
        return _edit_vital_preset(
            preset_path=src,
            role=role,
            output_path=dst,
            preset_name=preset_name,
            comments=comments,
            preset_style=preset_style,
            params=params,
            wavetables=wavetables,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
        )
    except VitalValidationError as exc:
        return {"ok": False, "error": str(exc), "errors": exc.errors}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_describe_vital_preset(
    preset_path: str,
    role: str | None = None,
) -> dict[str, Any]:
    """Inspect an allowed .vital preset (raw + display units, active oscs, modulations, and JSON contract status)."""
    try:
        src = _resolve_vital_tool_path(preset_path)
        return _describe_vital_preset(src, role=role)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_list_vital_parameters() -> dict[str, Any]:
    """List curated Vital musical parameters, display-unit suffixes (_hz/_ms/_s/_pct/_db), and synthesized wavetables."""
    return _list_vital_parameters()


def tool_create_surge_preset(
    output_path: str,
    preset_name: str,
    role: str,
    comments: str = "",
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: dict[str, Any] | list[Any] | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Design an original Surge XT .fxp preset (with optional synthesized .wt wavetables) from a neutral base."""
    try:
        target = _resolve_vital_tool_path(output_path)
        return _create_surge_preset(
            output_path=target,
            preset_name=preset_name,
            role=role,
            comments=comments,
            category=category,
            params=params,
            wavetables=wavetables,
            fx=fx,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
            overwrite=overwrite,
        )
    except SurgeValidationError as exc:
        return {"ok": False, "error": str(exc), "errors": exc.errors}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_edit_surge_preset(
    preset_path: str,
    role: str | None = None,
    output_path: str | None = None,
    preset_name: str | None = None,
    comments: str | None = None,
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: dict[str, Any] | list[Any] | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
) -> dict[str, Any]:
    """Edit an existing Pazo/user Surge XT .fxp preset (preserving or updating embedded .wt wavetables)."""
    try:
        src = _resolve_vital_tool_path(preset_path)
        dst = _resolve_vital_tool_path(output_path) if output_path is not None else None
        return _edit_surge_preset(
            preset_path=src,
            role=role,
            output_path=dst,
            preset_name=preset_name,
            comments=comments,
            category=category,
            params=params,
            wavetables=wavetables,
            fx=fx,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
        )
    except SurgeValidationError as exc:
        return {"ok": False, "error": str(exc), "errors": exc.errors}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_describe_surge_preset(
    preset_path: str,
    role: str | None = None,
) -> dict[str, Any]:
    """Inspect a Pazo/user Surge XT .fxp preset (display units, embedded wavetables, Macro Front Panel, FX rack, modulations, contract)."""
    try:
        src = _resolve_vital_tool_path(preset_path)
        return _describe_surge_preset(src, role=role)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def tool_list_surge_parameters() -> dict[str, Any]:
    """List curated Surge XT parameters, osc/filter/FX enums, synthesized wavetables, display-unit suffixes, and UI layout conventions."""
    return _list_surge_parameters()


def tool_read_live_session() -> dict[str, Any]:
    """Pull all live Casal/Trado/Reza states over the Link bus into memory and return compact views."""
    return _LIVE_MANAGER.read_session(workspace_root=_workspace_root())


def tool_read_live_part(id: str, part: int | str) -> dict[str, Any]:  # noqa: A002
    """One whole part (or Reza master/voice) of a pulled live instance, from memory."""
    return _LIVE_MANAGER.read_part(id, part)


def tool_apply_live_edit(edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate, pre-check edit_rev, and atomically push one batch of edits to live Casal/Trado/Reza instances."""
    return _LIVE_MANAGER.apply_edit(edits)


def tool_revert_live_edit(edit_id: str) -> dict[str, Any]:
    """Revert all instances touched by a previous apply_live_edit() call if unchanged by the user."""
    return _LIVE_MANAGER.revert_edit(edit_id)


def tool_init_live_session(
    manifest_path: str | None = None,
    manifest: dict[str, Any] | None = None,
    silence_unused: bool = True,
    sync_vstpresets: bool = False,
    prepare_presets: bool = True,
) -> dict[str, Any]:
    """Bootstrap an open DAW template session from session.pazo.json in one atomic pazo-link push."""
    resolved_path: Path | None = None
    if manifest_path is not None:
        try:
            resolved_path = _resolve_vital_tool_path(manifest_path)
        except ValueError as exc:
            return {
                "ok": False,
                "status": "validation_failed",
                "error": str(exc),
                "validation_errors": [str(exc)],
            }
    return _init_live_session(
        manifest_path=resolved_path,
        manifest=manifest,
        silence_unused=silence_unused,
        sync_vstpresets=sync_vstpresets,
        prepare_presets=prepare_presets,
        client=_LIVE_MANAGER.client,
    )


def tool_build_dawproject(
    output_path: str,
    manifest_path: str | None = None,
    manifest: dict[str, Any] | None = None,
    daw: str | None = None,
    sync_user_folders: bool = False,
    sync_vstpresets: bool = False,
) -> dict[str, Any]:
    """Compile a session manifest (by file path or inline dict) into a validated .dawproject.

    `daw` selects the target profile ('bitwig', 'cubase', 'studiopro' / alias 'fender');
    None uses the manifest's `daw` field (default 'bitwig').
    """
    if (manifest_path is None) == (manifest is None):
        return {
            "ok": False,
            "error": "Provide exactly one of 'manifest_path' or 'manifest'.",
        }

    try:
        if manifest is not None:
            spec = validate_manifest(manifest, validate_paths=True)
            res = _compile_dawproject(spec, output_path, daw=daw, sync_user_folders=sync_user_folders, sync_vstpresets=sync_vstpresets)
        else:
            assert manifest_path is not None
            res = _compile_dawproject(manifest_path, output_path, daw=daw, sync_user_folders=sync_user_folders, sync_vstpresets=sync_vstpresets)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    return res.as_tool_result()


def tool_build_reaper_project(
    manifest_path: str | None = None,
    output_path: str | None = None,
    sync_presets: bool = True,
    sync_vstpresets: bool = False,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compile a session manifest into a validated REAPER .rpp project; result per SPEC 10.10."""
    if (manifest_path is None) == (manifest is None):
        return {
            "ok": False,
            "error": "Provide exactly one of 'manifest_path' or 'manifest'.",
        }

    try:
        if manifest is not None:
            spec = validate_manifest(manifest, validate_paths=True)
            res = _compile_reaper_project(spec, output_path, sync_presets=sync_presets, sync_vstpresets=sync_vstpresets)
        else:
            assert manifest_path is not None
            res = _compile_reaper_project(manifest_path, output_path, sync_presets=sync_presets, sync_vstpresets=sync_vstpresets)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    return res.as_tool_result()


build_reaper_project = tool_build_reaper_project


def tool_build_session_bundle(
    manifest_path: str | None = None,
    mode: str = "midi",
    out_dir: str | None = None,
) -> dict[str, Any]:
    """Export the MIDI of every track and part of a session (SPEC §11); only mode="midi" exists."""
    if not manifest_path:
        return {"ok": False, "error": "Provide 'manifest_path'.", "code": "usage"}
    try:
        stage = _build_session_bundle(manifest_path, mode=mode, out_dir=out_dir)
    except BundleError as exc:
        return {"ok": False, "error": str(exc), "code": exc.code, "exit_code": exc.exit_code}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "code": "invalid_manifest", "exit_code": 1}
    return {
        "ok": True,
        "mode": mode,
        "out_dir": str(stage.out_dir),
        "song_path": str(stage.song_path),
        "tracks": [
            {
                "index": t.index,
                "name": t.name,
                "chain": t.chain,
                "path": str(t.path) if t.path else None,
                "renderer": t.renderer,
                "skipped_reason": t.skipped_reason,
                "pitch_classes": list(t.pitch_classes) if t.pitch_classes is not None else None,
            }
            for t in stage.tracks
        ],
        "part_count": len(stage.report.get("parts", [])),
        "report_path": str(stage.out_dir / "bundle.json"),
        "warnings": list(stage.warnings),
    }


build_session_bundle = tool_build_session_bundle


def tool_build_morningdaw_project(
    manifest_path: str | None = None,
    output_path: str | None = None,
    sync_presets: bool = True,
    sync_vstpresets: bool = False,
    manifest: dict[str, Any] | None = None,
    layout: str = "linear",
) -> dict[str, Any]:
    """Compile a session manifest into a validated MorningDAW .mdproject; result per SPEC 10.10."""
    if (manifest_path is None) == (manifest is None):
        return {
            "ok": False,
            "error": "Provide exactly one of 'manifest_path' or 'manifest'.",
        }

    try:
        if manifest is not None:
            spec = validate_manifest(manifest, validate_paths=True)
            res = _compile_morningdaw_project(
                spec, output_path, sync_presets=sync_presets, sync_vstpresets=sync_vstpresets, layout=layout
            )
        else:
            assert manifest_path is not None
            res = _compile_morningdaw_project(
                manifest_path, output_path, sync_presets=sync_presets, sync_vstpresets=sync_vstpresets, layout=layout
            )
    except MorningDawBuildError as exc:
        return {"ok": False, "code": exc.code, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    return res.as_tool_result()


build_morningdaw_project = tool_build_morningdaw_project


def _compact_json(result: dict[str, Any]) -> str:
    """Live results go out as compact text: the MCP SDK indents a returned dict (SPEC 5.1)."""
    return json.dumps(result, separators=(",", ":"), ensure_ascii=False)


def _text_result_options(mcp: Any) -> dict[str, Any]:
    """`mcp.tool()` arguments that stop a structured copy of a text result being added."""
    if "structured_output" in inspect.signature(mcp.tool).parameters:
        return {"structured_output": False}
    return {}  # mcp 1.x releases without the argument


def _trado_workspace_path(relative_path: str) -> Path:
    _, path = _resolve_workspace_path(relative_path)
    if (path.suffix.lower() not in TRADO_ASSET_SUFFIXES | {".md", ".txt"}
            or path.name.lower().endswith(".pazo.json")):
        raise ValueError("Choose a Trado song, style, note map or plain-text evidence file.")
    return path


def _check_trado_workspace_content(path: Path, content: str, *, writing: bool = False) -> None:
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        return
    kind, errors = inspect_trado_asset(content, suffix)
    if writing and kind in {"trado-song", "trado-note-map"}:
        tool = "generate_trado_song" if kind == "trado-song" else "create_trado_note_map"
        raise ValueError(f"Use {tool} to author this asset.")
    if kind == "unknown" or (writing and errors):
        raise TradoValidationError(errors)


def _register_trado_maps(mcp: Any, *, trado: bool) -> None:
    @mcp.tool()
    def create_trado_note_map(
        relative_path: str,
        mapping: dict[str, Any],
        instance_channel: StrictInt | None = None,
    ) -> dict[str, Any]:
        """Create a new Trado user map at an explicit workspace-relative .xml path.

        mapping requires name, target, evidence and rows. target identifies instrument, kit,
        midi_mode, routing and optional version. evidence repeats the exact target and supplies
        kind (official, user or unofficial), source, reference and optional revision.
        Unofficial evidence requires user_confirmed=true and uncertainty.
        Each row requires out (numeric MIDI note) and reference into that evidence. Optional
        fields are name, icon, ch, role (space-separated, primary first), and choice (required
        for folded roles). A subset needs omissions and accept_partial=true.
        Optional mapping.channel sets the kit channel. instance_channel resolves inherited
        routes when the kit leaves the instance channel unchanged. Returns coverage and evidence.
        """
        if trado:
            try:
                check_trado_output(_trado_note_map_path(relative_path))
            except (OSError, ValueError, RuntimeError) as exc:
                return {"ok": False, "errors": [str(exc)]}
        return tool_create_trado_note_map(relative_path, mapping, instance_channel)

    @mcp.tool()
    def validate_trado_note_map(
        relative_path: str,
        instance_channel: StrictInt | None = None,
    ) -> dict[str, Any]:
        """Validate workspace-relative TRADOKIT XML and report row coverage and MIDI routing.

        Provide instance_channel when inherited and channel-specific rows share a note.
        Validation checks file and route validity locally.
        """
        return tool_validate_trado_note_map(relative_path, instance_channel)

    @mcp.tool()
    def load_trado_note_map(
        relative_path: str,
        overwrite: StrictBool = False,
        instance_channel: StrictInt | None = None,
    ) -> dict[str, Any]:
        """Revalidate and stage a workspace-relative .xml map in Trado's user-map folder.

        Call only when the user requests staging. Set overwrite=true only after the user
        confirms replacement of a different file at the destination. Identical bytes are
        already staged. Returns the destination and exact menu action for the user to select.
        Provide instance_channel when inherited and channel-specific rows share a note.
        """
        try:
            path = _trado_note_map_path(relative_path)
            result = stage_trado_note_map(path, overwrite=overwrite, instance_channel=instance_channel)
        except TradoValidationError as exc:
            return {"ok": False, "errors": exc.errors}
        except (OSError, ValueError, RuntimeError) as exc:
            return {"ok": False, "errors": [str(exc)]}
        return {"ok": True, **result}


# Shown to every client in the MCP `instructions`, the `apply_live_edit` description, the live guides and the
# skills (a model with UI automation once stopped the DAW and clicked Trado).
_UI_RULE = (
    "NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI: no Computer Use, "
    "AppleScript or osascript, Accessibility clicks, and no stopping or starting transport, in Logic Pro, LUNA, "
    "REAPER, Bitwig, Cubase, Studio Pro or any plug-in window. Change a live session only with the Link tools "
    "(read_live_session, read_live_part, apply_live_edit, revert_live_edit) or with validated files. If a step "
    "needs a human action in the DAW (press Reload in Trado's Drummer browser, change the BPM, load a preset, "
    "insert a plug-in), stop and ask the user for it in one short sentence."
)
_LIVE_PATHS = (
    "A recipe changes by path ('<part>/recipe', e.g. '2/recipe/x' or '2/fillsWheel'; Pazo drops the part's old steps so the "
    "plugin regenerates them, keeping Trado locks) and a style by 'styles/<id>': "
    "{\"op\": \"set\", \"path\": \"styles/<id>\", \"value\": <style with that id>} adds or replaces it, "
    "{\"op\": \"clear\", \"path\": \"styles/<id>\"} removes it."
)
def _described(text: str) -> Any:
    """Give a tool its description from constants shared with the instructions: a docstring cannot be built."""

    def decorate(function: Any) -> Any:
        function.__doc__ = text
        return function

    return decorate


_TRADO_INSTRUCTIONS = (
    "Pazo for Trado: author and validate .tradosong songs, .style Drummer styles (Trado and Casal also load "
    ".json) and note maps, and edit the open song over Link. " + _UI_RULE
)
_SUITE_INSTRUCTIONS = (
    "Pazo orchestrates Trado, Reza, Casal, Vital and Surge XT: authoring, validation, DAW projects and live "
    "editing of open sessions over Link. " + _UI_RULE
)


def _register_trado_profile(mcp: Any, text_result: dict[str, Any]) -> None:
    live = LiveSessionManager(kind="trado")

    @mcp.tool()
    def doctor() -> dict[str, Any]:
        """Check Trado, its schemas, and optional Link and native validation helpers."""
        return run_trado_doctor()

    @mcp.tool()
    def list_catalog(
        category: Literal["", "all", "trado_songs", "trado_styles"] = "all",
        query: str = "",
        limit: int = 15,
        summary: bool | None = None,
    ) -> dict[str, Any]:
        """Discover installed Trado songs and Drummer styles. Use 'all' for both."""
        return tool_list_catalog(category, query, limit, summary, trado=True)

    @mcp.tool()
    def format_guide(kind: Literal["list", "trado", "live"]) -> dict[str, Any]:
        """Read Trado map, evidence, song, style, or live-edit guidance. Use 'list' for guide kinds."""
        return tool_format_guide(kind, trado=True)

    @mcp.tool()
    def write_workspace_file(relative_path: str, content: str, overwrite: bool = True) -> dict[str, Any]:
        """Write a Trado style or supplied .txt/.md evidence inside the workspace."""
        try:
            path = _trado_workspace_path(relative_path)
            check_trado_output(path)
            if len(content.encode("utf-8")) > _MAX_WORKSPACE_FILE_BYTES:
                raise ValueError("Content exceeds the maximum workspace file size.")
            _check_trado_workspace_content(path, content, writing=True)
        except TradoValidationError as exc:
            return {"ok": False, "errors": exc.errors}
        except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
            return {"ok": False, "error": str(exc)}
        return tool_write_workspace_file(relative_path, content, overwrite)

    @mcp.tool()
    def read_workspace_file(relative_path: str) -> dict[str, Any]:
        """Read a Trado song, style, note map or supplied .txt/.md evidence inside the workspace."""
        try:
            path = _trado_workspace_path(relative_path)
            result = tool_read_workspace_file(relative_path)
            if result["ok"]:
                _check_trado_workspace_content(path, result["content"])
            return result
        except TradoValidationError as exc:
            return {"ok": False, "errors": exc.errors}
        except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def generate_trado_song(
        relative_path: str,
        song: dict[str, Any],
        map_path: str,
        instance_channel: StrictInt | None = None,
    ) -> dict[str, Any]:
        """Write assistant-authored song JSON to a new .tradosong path using an explicit workspace map.

        Checks authored rows and the embedded recipes at the requested settings. Returns
        coverage of the used roles and named rows. This step checks the song locally.
        """
        try:
            path = _trado_workspace_path(relative_path)
            coverage = write_trado_song(path, song, _trado_note_map_path(map_path), instance_channel)
        except TradoValidationError as exc:
            return {"ok": False, "errors": exc.errors}
        except (OSError, ValueError, RuntimeError) as exc:
            return {"ok": False, "errors": [str(exc)]}
        return {"ok": True, "path": str(path), "relative_path": relative_path, "coverage": coverage}

    @mcp.tool()
    def validate_asset(path: str | None = None, paths: list[str] | None = None) -> dict[str, Any]:
        """Validate Trado songs, styles or note maps inside the workspace, individually or in a batch. A .style (or .json with "type": "style") is also parsed by Trado's own loader through pazo-midi, so a style valid here is one Trado accepts; without a pazo-midi that supports it, a warning says it was not checked."""
        return tool_validate_asset(path=path, paths=paths, trado=True)

    @mcp.tool(**text_result)
    def read_live_session() -> str:
        """Pull compact views and edit paths for open Trado instances over Link."""
        return _compact_json(live.read_session())

    @mcp.tool(**text_result)
    def read_live_part(id: str, part: int | str) -> str:  # noqa: A002
        """Inspect the full part of a previously pulled Trado instance."""
        return _compact_json(live.read_part(id, part))

    @mcp.tool(**text_result)
    @_described(
        "Apply a batch of targeted edits to pulled Trado instances. See format_guide('live'). "
        + _LIVE_PATHS + " " + _UI_RULE
    )
    def apply_live_edit(edits: list[dict[str, Any]]) -> str:
        return _compact_json(live.apply_edit(edits))

    @mcp.tool(**text_result)
    def revert_live_edit(edit_id: str) -> str:
        """Revert the latest Trado edit for the affected instances using its edit_id."""
        return _compact_json(live.revert_edit(edit_id))


# `full`: every published product, without Reza (not released yet). `suite`: also Reza.
PROFILES: tuple[str, ...] = ("full", "trado", "suite")

_RELEASED_INSTRUCTIONS = (
    "Pazo orchestrates Trado, Casal, Vital and Surge XT: authoring, validation, DAW projects and live "
    "editing of open sessions over Link. Drums go through Trado to the musician's own drum instrument "
    "(note maps). Reza is not part of this release: never offer, author or load it. " + _UI_RULE
)

# Exact phrases in the suite's tool descriptions, rewritten for the published `full` profile.
_WITHOUT_REZA_PHRASES: tuple[tuple[str, str], ...] = (
    ("(Trado, Casal, Reza, Vital, Surge XT)", "(Trado, Casal, Vital, Surge XT)"),
    (", Reza kits/voices,", ","),
    ("(trado, casal, reza, vital, surge, mix)", "(trado, casal, vital, surge, mix)"),
    ("(.pazo.json, .song, .tradosong, .style, .casalsong, .rezakit, .rezavoice, .vital, .fxp, etc.)",
     "(.pazo.json, .song, .tradosong, .style, .casalsong, .vital, .fxp, etc.)"),
    (".pazo.json, .song, .tradosong, .style, .casalsong, .rezakit, .rezavoice, .vital, .fxp, .dawproject,",
     ".pazo.json, .song, .tradosong, .style, .casalsong, .vital, .fxp, .dawproject,"),
    ("`.vital`, `.fxp`, `.rezakit`, or `.rezavoice` files", "`.vital` or `.fxp` files"),
    ("(Trado->Reza, Casal->Vital/Surge XT)", "(Casal->Vital/Surge XT)"),
    ("Casal, Trado and Reza instances", "Casal and Trado instances"),
    ("Casal/Trado/Reza", "Casal/Trado"),
    ("Trado/Reza/Casal", "Trado/Casal"),
    ("every Casal lane or Trado row uncut; for Reza `part` is \"master\" or a voice index 0..15.",
     "every Casal lane or Trado row uncut."),
)
_REZA_CATALOG_PREFIX = "reza"
_REZA_SUFFIXES = (".rezakit", ".rezavoice")


def _without_reza_text(text: str | None) -> str | None:
    if text is None:
        return None
    for old, new in _WITHOUT_REZA_PHRASES:
        text = text.replace(old, new)
    return text


def _without_reza_annotation(annotation: Any) -> Any:
    """A Literal annotation without its Reza members (enum schemas the client sees)."""
    if typing.get_origin(annotation) is Literal:
        kept = tuple(a for a in typing.get_args(annotation) if not str(a).startswith(_REZA_CATALOG_PREFIX))
        return Literal[kept] if kept else annotation
    return annotation


def _manifest_uses_reza(manifest: Any) -> bool:
    if not isinstance(manifest, dict):
        return False
    tracks = manifest.get("tracks")
    if not isinstance(tracks, list):
        return False
    for track in tracks:
        if isinstance(track, dict) and (track.get("reza") is not None or "reza" in str(track.get("chain", ""))):
            return True
    return False


def _manifest_file_uses_reza(value: str) -> bool:
    path = Path(value).expanduser()
    if not path.is_absolute() and not path.is_file():
        path = _workspace_root() / value
    try:
        return _manifest_uses_reza(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False  # the tool itself reports an unreadable manifest


def _mentions_reza_file(value: Any) -> bool:
    if isinstance(value, str):
        return value.lower().endswith(_REZA_SUFFIXES)
    if isinstance(value, dict):
        return any(_mentions_reza_file(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_mentions_reza_file(v) for v in value)
    return False


def _reza_request(arguments: dict[str, Any]) -> bool:
    """Whether a tool call asks for Reza: its files, guide, catalog or a manifest with a Reza track."""
    for name, value in arguments.items():
        if name in ("kind", "category") and isinstance(value, str) and value.lower().startswith(_REZA_CATALOG_PREFIX):
            return True
        if name == "manifest" and _manifest_uses_reza(value):
            return True
        if name in ("manifest_path", "path", "relative_path") and isinstance(value, str):
            if value.lower().endswith(".pazo.json") and _manifest_file_uses_reza(value):
                return True
        if name == "paths" and isinstance(value, list):
            if any(isinstance(v, str) and v.lower().endswith(".pazo.json") and _manifest_file_uses_reza(v) for v in value):
                return True
        if _mentions_reza_file(value):
            return True
    return False


def _drop_reza_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_reza_keys(v) for k, v in value.items() if not str(k).startswith(_REZA_CATALOG_PREFIX)}
    if isinstance(value, list):
        return [_drop_reza_keys(v) for v in value]
    return value


_REZA_UNAVAILABLE = (
    "Reza is not part of this Pazo release. Drive the musician's own drum instrument with Trado (note maps)."
)


class _WithoutRezaTools:
    """Registers the suite's tools without Reza: descriptions and enums drop it, calls asking for it fail."""

    def __init__(self, mcp: Any) -> None:
        self._mcp = mcp

    def __getattr__(self, name: str) -> Any:
        return getattr(self._mcp, name)

    def tool(self, *args: Any, **kwargs: Any) -> Any:
        register = self._mcp.tool(*args, **kwargs)

        def decorate(function: Any) -> Any:
            signature = inspect.signature(function, eval_str=True)

            @functools.wraps(function)
            def guarded(*call_args: Any, **call_kwargs: Any) -> Any:
                bound = signature.bind(*call_args, **call_kwargs)
                if _reza_request(bound.arguments):
                    error = {"ok": False, "error": _REZA_UNAVAILABLE}
                    return _compact_json(error) if signature.return_annotation is str else error
                return _drop_reza_keys(function(*call_args, **call_kwargs))

            guarded.__doc__ = _without_reza_text(function.__doc__)
            guarded.__signature__ = signature.replace(  # type: ignore[attr-defined]
                parameters=[
                    p.replace(annotation=_without_reza_annotation(p.annotation)) for p in signature.parameters.values()
                ]
            )
            return register(guarded)

        return decorate


def create_mcp_server(profile: str = "full") -> Any:
    """Create and configure the MCP stdio server exposing Pazo tools (supports mcp 2.x and 1.x)."""
    if profile not in PROFILES:
        raise ValueError(f"Unknown Pazo profile: {profile!r}")
    server_cls: Any = None
    try:
        from mcp.server.mcpserver import MCPServer  # mcp >= 2.0

        server_cls = MCPServer
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP  # mcp 1.x

            server_cls = FastMCP
        except ImportError as exc:
            raise ImportError(
                "The optional 'mcp' package is required to run pazo-mcp. "
                "Install it with: pip install 'pazo[mcp]' or run via: uv run --with mcp pazo-mcp"
            ) from exc

    instructions = {
        "trado": _TRADO_INSTRUCTIONS,
        "full": _RELEASED_INSTRUCTIONS,
    }.get(profile, _SUITE_INSTRUCTIONS)
    server = server_cls("pazo", instructions=instructions)
    text_result = _text_result_options(server)
    if profile == "trado":
        _register_trado_maps(server, trado=True)
        _register_trado_profile(server, text_result)
        return server
    include_reza = profile == "suite"
    mcp = server if include_reza else _WithoutRezaTools(server)

    @mcp.tool()
    def doctor() -> dict[str, Any]:
        """Inspect installed products (Trado, Casal, Reza, Vital, Surge XT), AI schema compatibility, audio validation status, and live bridge."""
        return tool_doctor(include_reza=include_reza)

    @mcp.tool()
    def list_catalog(
        category: str = "all",
        query: str = "",
        limit: int = 15,
        summary: bool | None = None,
    ) -> dict[str, Any]:
        """Discover installed Trado songs/styles, Casal songs (only ones that validate; rejected files are named in `skipped_invalid`), Reza kits/voices, Vital presets, and Surge XT user patches & wavetables (compact summary by default). category="pazo_sessions" lists earlier Pazo sessions (title, synth and architecture per track, kit engines, grooves, progressions) plus a `history` digest of what to avoid repeating."""
        return tool_list_catalog(category=category, query=query, limit=limit, summary=summary)

    @mcp.tool()
    def format_guide(kind: FormatGuideKind) -> dict[str, Any]:
        """Return compact self-contained format/authoring guides. `kind` is required; 'list' shows every guide. One call per format: each format key (trado, casal, reza, vital, surge, mix) already holds its schema, authoring and contract references."""
        return tool_format_guide(kind=kind)

    @mcp.tool()
    def write_workspace_file(
        relative_path: str,
        content: str,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        """Write a Pazo asset (.pazo.json, .song, .tradosong, .style, .casalsong, .rezakit, .rezavoice, .vital, .fxp, etc.) inside ~/Music/Pazo/."""
        return tool_write_workspace_file(
            relative_path=relative_path,
            content=content,
            overwrite=overwrite,
        )

    @mcp.tool()
    def read_workspace_file(relative_path: str) -> dict[str, Any]:
        """Read an existing Pazo asset file inside ~/Music/Pazo/."""
        return tool_read_workspace_file(relative_path=relative_path)

    _register_trado_maps(mcp, trado=False)

    @mcp.tool()
    def validate_asset(
        path: str | None = None,
        strict_author: bool = False,
        paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """Validate one Pazo asset (`path`) or a batch (`paths`) of .pazo.json, .song, .tradosong, .style, .casalsong, .rezakit, .rezavoice, .vital, .fxp, .dawproject, .rpp, or .mdproject files. Builders already validate the projects they write (a project result carries `use` saying so); audio and level are checked by validate_audio. A .tradosong or .casalsong is also loaded by its plugin's own loader (pazo-midi), so a song valid here is a song build_session_bundle can export; a standalone Trado style (.style, or .json with "type": "style") goes through `pazo-midi info --style` the same way. Without pazo-midi, or with one that predates it, they carry a warning instead. A valid .casalsong can still carry `warnings` when chord tones or `transpose` shifts leave the key it declares."""
        return tool_validate_asset(path=path, strict_author=strict_author, paths=paths)

    @mcp.tool()
    def validate_audio(
        items: list[dict[str, Any]],
        render: bool = True,
        fix_level: bool = False,
    ) -> dict[str, Any]:
        """Run unified contract + offline macOS AU audio validation on a batch of `.vital`, `.fxp`, `.rezakit`, or `.rezavoice` files (`items=[{path, role?, kit_key?}]`). Returns status 'unavailable' with reason if AU rendering is not available. An item that fails only on level carries `fix` naming fix_level=True. fix_level=True: for a Vital / Surge XT item that fails only on level (RMS window, peaks), sets its output volume in place, renders again and returns `level_fix` {param, from_db, to_db, delta_db, reached, reason}; reached=false means the peaks stop it first (reduce dynamics). A file that already passed in this session and is unchanged is not rendered again: its result comes back with `cached: true`, so re-run only failing items."""
        return tool_validate_audio(items=items, render=render, fix_level=fix_level)

    @mcp.tool()
    def compare_preset_audio(
        reference_wav: str,
        preset_path: str | None = None,
        synth: str | None = None,
        render_wav: str | None = None,
        note: int = 60,
        vel: int = 100,
        dur_s: float = 0.25,
        total_s: float = 1.20,
        cc1: int = 0,
        cc74: int = 0,
        off_s: float | None = None,
        save_render_path: str | None = None,
    ) -> dict[str, Any]:
        """Render a Vital (.vital) or Surge XT (.fxp) preset offline via macOS AU and compare it against a reference WAV (or compare two WAVs directly) using spectral/envelope/stereo distance metrics."""
        return tool_compare_preset_audio(
            reference_wav=reference_wav,
            preset_path=preset_path,
            synth=synth,
            render_wav=render_wav,
            note=note,
            vel=vel,
            dur_s=dur_s,
            total_s=total_s,
            cc1=cc1,
            cc74=cc74,
            off_s=off_s,
            save_render_path=save_render_path,
        )

    @mcp.tool()
    def create_vital_preset(
        output_path: str,
        preset_name: str,
        role: str,
        comments: str = "",
        preset_style: str | None = None,
        params: dict[str, Any] | None = None,
        wavetables: dict[str, Any] | list[Any] | None = None,
        modulations: list[dict[str, Any]] | None = None,
        remove_modulations: list[dict[str, str]] | None = None,
        macro_names: dict[str, str] | list[str] | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        """Design an original .vital preset from a silent, neutral base: you choose every source, wavetable (built-in or custom frames), warp/FM, filter, envelope, LFO and FX. The role (bass, chords, arpeggio, melody, pad) only adds mix hygiene. Enable at least one oscillator with a wavetable, route mod_wheel (CC 1, intensity) and slide (CC 74, character) anywhere, and give the 4 macros names (macro_names) and targets. Accepts _hz/_ms/_s/_pct/_db or raw Vital keys."""
        return tool_create_vital_preset(
            output_path=output_path,
            preset_name=preset_name,
            role=role,
            comments=comments,
            preset_style=preset_style,
            params=params,
            wavetables=wavetables,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
            overwrite=overwrite,
        )

    @mcp.tool()
    def edit_vital_preset(
        preset_path: str,
        role: str | None = None,
        output_path: str | None = None,
        preset_name: str | None = None,
        comments: str | None = None,
        preset_style: str | None = None,
        params: dict[str, Any] | None = None,
        wavetables: dict[str, Any] | list[Any] | None = None,
        modulations: list[dict[str, Any]] | None = None,
        remove_modulations: list[dict[str, str]] | None = None,
        macro_names: dict[str, str] | list[str] | None = None,
    ) -> dict[str, Any]:
        """Edit an existing Pazo/user .vital preset (params, wavetables incl. custom frames, modulations, macro_names) using display units (_hz/_ms/_s/_pct/_db) or raw Vital keys; checks integration and mix hygiene only."""
        return tool_edit_vital_preset(
            preset_path=preset_path,
            role=role,
            output_path=output_path,
            preset_name=preset_name,
            comments=comments,
            preset_style=preset_style,
            params=params,
            wavetables=wavetables,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
        )

    @mcp.tool()
    def describe_vital_preset(
        preset_path: str,
        role: str | None = None,
    ) -> dict[str, Any]:
        """Inspect a Pazo/user .vital preset (human display units, active oscs, modulations, and JSON contract validation)."""
        return tool_describe_vital_preset(preset_path=preset_path, role=role)

    @mcp.tool()
    def list_vital_parameters() -> dict[str, Any]:
        """List Vital parameters (incl. warp/FM, spectral morph, all filter models and FX), display-unit suffixes, role hygiene, built-in wavetables and the custom wavetable frame spec."""
        return tool_list_vital_parameters()

    @mcp.tool()
    def create_surge_preset(
        output_path: str,
        preset_name: str,
        role: str,
        comments: str = "",
        category: str | None = None,
        params: dict[str, Any] | None = None,
        wavetables: dict[str, Any] | list[Any] | None = None,
        fx: dict[str | int, dict[str, Any]] | None = None,
        modulations: list[dict[str, Any]] | None = None,
        remove_modulations: list[dict[str, Any]] | None = None,
        macro_names: dict[str, str] | list[str] | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        """Design an original Surge XT .fxp preset from a neutral Scene A (no filter): choose every oscillator algorithm (classic, modern, wavetable, window, fm2, fm3, string, twist, alias, sh_noise, sine), optional synthesized .wt wavetables (built-in names or custom frames embedded directly in the .fxp), FM routing, ring mod, noise, filters, waveshaper, envelopes, LFOs and FX. The role (bass, chords, arpeggio, melody, pad) only adds mix hygiene. Set oscN_type (or pass wavetables) for every unmuted oscillator, route mod_wheel (CC 1, intensity) and macro3 (CC 74, character) anywhere, and name Macros 1-4 (macro_names)."""
        return tool_create_surge_preset(
            output_path=output_path,
            preset_name=preset_name,
            role=role,
            comments=comments,
            category=category,
            params=params,
            wavetables=wavetables,
            fx=fx,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
            overwrite=overwrite,
        )

    @mcp.tool()
    def edit_surge_preset(
        preset_path: str,
        role: str | None = None,
        output_path: str | None = None,
        preset_name: str | None = None,
        comments: str | None = None,
        category: str | None = None,
        params: dict[str, Any] | None = None,
        wavetables: dict[str, Any] | list[Any] | None = None,
        fx: dict[str | int, dict[str, Any]] | None = None,
        modulations: list[dict[str, Any]] | None = None,
        remove_modulations: list[dict[str, Any]] | None = None,
        macro_names: dict[str, str] | list[str] | None = None,
    ) -> dict[str, Any]:
        """Edit an existing Pazo/user Surge XT .fxp preset (params, embedded .wt wavetables, FX, modulations, macro_names) using display units (_hz/_ms/_s/_pct/_db) or raw Surge XT XML tags; checks integration and mix hygiene only."""
        return tool_edit_surge_preset(
            preset_path=preset_path,
            role=role,
            output_path=output_path,
            preset_name=preset_name,
            comments=comments,
            category=category,
            params=params,
            wavetables=wavetables,
            fx=fx,
            modulations=modulations,
            remove_modulations=remove_modulations,
            macro_names=macro_names,
        )

    @mcp.tool()
    def describe_surge_preset(
        preset_path: str,
        role: str | None = None,
    ) -> dict[str, Any]:
        """Inspect a Pazo/user Surge XT .fxp preset (Macro Front Panel, embedded wavetables, FX rack, active oscs, modulations, and contract validation)."""
        return tool_describe_surge_preset(preset_path=preset_path, role=role)

    @mcp.tool()
    def list_surge_parameters() -> dict[str, Any]:
        """List curated Surge XT parameters, osc/filter/FX enums, built-in & custom .wt wavetable specs, display-unit suffixes, and UI layout conventions."""
        return tool_list_surge_parameters()

    @mcp.tool()
    def build_dawproject(
        output_path: str,
        manifest_path: str | None = None,
        manifest: dict[str, Any] | None = None,
        daw: str | None = None,
        sync_user_folders: bool = False,
        sync_vstpresets: bool = False,
    ) -> dict[str, Any]:
        """Compile a session.pazo.json (by path or inline dict) into a validated .dawproject archive.

        daw: 'bitwig' (CLAP Vital/Surge XT, Trado/Casal chained before the instrument), 'cubase', or
        'studiopro' (alias 'fender'): all-VST3 with Trado/Casal as audioFX inserts on the same track.
        DAWproject v1.0 cannot store MIDI routing: the `midi_input_manual` warning says which MIDI Input
        to pick per track. Omit to use the manifest's `daw` field.
        Returns `report` (finished text to copy as is into the answer: project, what plays each track,
        warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing
        sounds) and `warnings` grouped by code ([{code, tracks, message}]).
        """
        return tool_build_dawproject(
            output_path=output_path,
            manifest_path=manifest_path,
            manifest=manifest,
            daw=daw,
            sync_user_folders=sync_user_folders,
            sync_vstpresets=sync_vstpresets,
        )

    @mcp.tool()
    def build_reaper_project(
        manifest_path: str | None = None,
        output_path: str | None = None,
        sync_presets: bool = True,
        sync_vstpresets: bool = False,
        manifest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compile a session.pazo.json (by path or inline dict) into a validated REAPER .rpp project with same-track VST3 FX chains (Trado->Reza, Casal->Vital/Surge XT), cue markers and one MIDI item per `midi_clips` clip. Returns `report` (finished text to copy as is into the answer: project, what plays each track, warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing sounds) and `warnings` grouped by code ([{code, tracks, message}])."""
        return tool_build_reaper_project(
            manifest_path=manifest_path,
            output_path=output_path,
            sync_presets=sync_presets,
            sync_vstpresets=sync_vstpresets,
            manifest=manifest,
        )

    @mcp.tool()
    def build_session_bundle(
        manifest_path: str,
        mode: str = "midi",
        out_dir: str | None = None,
    ) -> dict[str, Any]:
        """Offline MIDI export of a session.pazo.json without a DAW: midi/song.mid, one file per track and per part, and bundle.json. Returns per-track note-on pitch classes (C=0; null for an unexported track). Needs pazo-midi for Trado/Casal tracks (doctor: midi_export). Only when the user asks for MIDI files; mode must be "midi"; out_dir defaults to the manifest's folder. code "invalid_song" = the plugin refuses that track's song: the message says why; fix it and validate_asset it."""
        return tool_build_session_bundle(manifest_path=manifest_path, mode=mode, out_dir=out_dir)

    @mcp.tool()
    def build_morningdaw_project(
        manifest_path: str | None = None,
        output_path: str | None = None,
        sync_presets: bool = True,
        sync_vstpresets: bool = False,
        manifest: dict[str, Any] | None = None,
        layout: str = "linear",
    ) -> dict[str, Any]:
        """Compile a session.pazo.json (by path or inline dict) into a validated MorningDAW .mdproject (v4 JSON) with same-track VST3 RDV3 chains (Trado->Reza, Casal->Vital/Surge XT) and section markers. layout="scenes" (only when the user asks for scenes) adds one scene per section with the Trado/Casal MIDI and bypasses them; it needs pazo-midi. Linear writes `midi_clips` on the timeline. Returns `report` (finished text to copy as is into the answer: project, what plays each track, warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing sounds) and `warnings` grouped by code ([{code, tracks, message}])."""
        return tool_build_morningdaw_project(
            manifest_path=manifest_path,
            output_path=output_path,
            sync_presets=sync_presets,
            sync_vstpresets=sync_vstpresets,
            manifest=manifest,
            layout=layout,
        )

    @mcp.tool(**text_result)
    def read_live_session() -> str:
        """Pull open Casal, Trado and Reza instances over Link. Returns a compact `view` with edit paths and `hidden` content per received snapshot. If `status` is `partial`, inspect the track errors and pull again before editing."""
        return _compact_json(tool_read_live_session())

    @mcp.tool(**text_result)
    def read_live_part(id: str, part: int | str) -> str:  # noqa: A002
        """One whole part of a pulled instance, only when the view is not enough: every Casal lane or Trado row uncut; for Reza `part` is "master" or a voice index 0..15. Reads memory, never the plugin."""
        return _compact_json(tool_read_live_part(id, part))

    @mcp.tool(**text_result)
    @_described(
        'Edit live instances in one all-or-nothing push: [{"id", "ops": [...]}]. Ops: {"op":"set","path","value"}, '
        '{"op":"copy","from","path"}, {"op":"clear","path"}, {"op":"add_part","from":"2","name"?} (copy appended at the end), '
        '{"op":"remove_part","path":"2"}, with the paths of the views ("2/lanes/gate/3", "1/kick", "voice/0/tune", '
        '"master/<attr>", "styles/<id>"). For a whole new song or kit send {"id","payload"} instead; add "replace_all": true '
        "when it drops live content. Returns edit_id, changes and the views of the touched parts. "
        + _LIVE_PATHS + " " + _UI_RULE
    )
    def apply_live_edit(edits: list[dict[str, Any]]) -> str:
        return _compact_json(tool_apply_live_edit(edits=edits))

    @mcp.tool(**text_result)
    def revert_live_edit(edit_id: str) -> str:
        """Undo one apply_live_edit(edit_id) batch on every instance it touched; never overwrites later user or Pazo edits."""
        return _compact_json(tool_revert_live_edit(edit_id=edit_id))

    @mcp.tool()
    def init_live_session(
        manifest_path: str | None = None,
        manifest: dict[str, Any] | None = None,
        silence_unused: bool = True,
        sync_vstpresets: bool = False,
        prepare_presets: bool = True,
    ) -> dict[str, Any]:
        """Bootstrap an open DAW template (Path 2) from session.pazo.json: deterministically pairs live Trado/Reza/Casal slots, silences unused slots, pushes all patches atomically over pazo-link, exports prepared Pazo/ presets, and returns a concise BPM/preset checklist."""
        return tool_init_live_session(
            manifest_path=manifest_path,
            manifest=manifest,
            silence_unused=silence_unused,
            sync_vstpresets=sync_vstpresets,
            prepare_presets=prepare_presets,
        )

    @mcp.prompt()
    def pazo(request: str = "", daw: str = "bitwig") -> str:
        """Start a Pazo composition and mixing workflow with Valongo Audio plugins, Vital, or Surge XT."""
        guide = tool_format_guide("pazo")
        guide_body = guide.get("content", "") if guide.get("ok") else ""
        header = (
            "You are running the Pazo music-production orchestrator via pazo-mcp.\n"
            f"Target DAW: {daw}.\n"
            "If this client has no local filesystem/shell tools (e.g. Claude Desktop chat), "
            "use write_workspace_file / read_workspace_file to save and edit assets under ~/Music/Pazo/<slug>/, "
            "call format_guide('<kind>') for schemas ("
            + ("'manifest', 'template', 'trado', 'casal', 'reza', 'vital', 'surge', 'mix'" if include_reza
               else "'manifest', 'template', 'trado', 'casal', 'vital', 'surge', 'mix'; Reza is not part of this profile")
            + "), "
            "validate assets with validate_asset and validate_audio, and deliver via Path 1 (Bitwig .dawproject via build_dawproject) "
            "or Path 2 (6-track Universal Live Template via init_live_session). "
            "To edit an already-open DAW session in vivo over Link, use read_live_session (compact views), read_live_part only when needed, apply_live_edit with ops on the views' paths, and revert_live_edit (follow format_guide('live')).\n"
        )
        req_block = f"\nUser musical request:\n{request.strip()}\n" if request.strip() else ""
        return f"{header}{req_block}\n---\n\n{guide_body}".strip()

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pazo-mcp", description="Pazo local stdio MCP server")
    parser.add_argument("--profile", choices=PROFILES, default="full")
    args = parser.parse_args(argv)
    try:
        server = create_mcp_server(profile=args.profile)
    except ImportError as exc:
        print(f"pazo-mcp: {exc}", file=sys.stderr)
        return 1
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
