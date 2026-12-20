"""Local stdio MCP server (`pazo-mcp`) for Valongo Audio (Casal, Trado, Reza), Vital, and Surge XT.

Works only with installed products (checked by `doctor`); it ships no product content and
never reads the product source repositories.

Pure-Python tool functions can be called directly in tests or wrapped by the official
`mcp` SDK (`FastMCP`) when installed via the optional `pazo[mcp]` extra.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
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
from .arturia_catalog import read_arturia_catalog
from .arturia_author import (
    create_arturia_preset,
    describe_arturia_preset,
    export_arturia_preset,
    list_arturia_parameters,
)
from .audio_match import compare_wavs as _compare_wavs
from .audio_validate import (
    compare_preset_to_reference_wav as _compare_preset_to_reference_wav,
    validate_audio_items as _validate_audio_items,
)
from .builders.casal_state import validate_casal_song
from .builders.surge_state import SurgeValidationError, build_surge_vstpreset
from .builders.trado_state import TradoValidationError
from .builders.vital_state import VitalValidationError, build_vital_vstpreset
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
from .style_library import installed_styles, save_style as _save_style
from .paths import (
    casal_songs_dir,
    reza_kits_dir,
    reza_voices_dir,
    surge_user_presets_root,
    surge_user_wavetables_dir,
    trado_songs_dir,
    vital_user_presets_root,
)
from .surge_author import (
    create_surge_preset as _create_surge_preset,
    describe_surge_preset as _describe_surge_preset,
    edit_surge_preset as _edit_surge_preset,
    list_surge_parameters as _list_surge_parameters,
)
from .synth_selector import select_synth as _select_synth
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
    "arturia",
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
    "arturia": (
        "skills/arturia-preset/SKILL.md",
        "skills/arturia-preset/references/AUTHORING.md",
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
        ".vstpreset",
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


def tool_doctor() -> dict[str, Any]:
    """Inspect installed plugins, prerequisites, AI schema compatibility, audio validation, and live bridge."""
    return _run_doctor()


def tool_select_synth(
    role: str = "",
    sound: str = "",
    genre: str = "",
    daw: str = "standalone",
    strategy: str = "auto",
    preference: str = "auto",
    exclude: list[str] | None = None,
    recent_synths: list[str] | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Rank installed synths (Vital, Surge XT, and Arturia) for a sound brief and target DAW."""
    return _select_synth(
        role=role,
        sound=sound,
        genre=genre,
        daw=daw,
        strategy=strategy,
        preference=preference,
        exclude=exclude,
        recent_synths=recent_synths,
        limit=limit,
    )


select_synth = tool_select_synth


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


# Carried by every style listing, so the rule travels with the styles and not in each skill.
_STYLES_USE = (
    "Reuse a style that fits before writing one: get it with id=<id> and embed its content in the song "
    "(Trado: top-level styles; Casal: track.styles). Unchanged, it keeps its id; with any change give it an id "
    "this catalog does not list. Keep a new one for good with save_style only when the user asks or accepts "
    "your one-line offer. Never edit or overwrite an installed style file."
)


def tool_save_style(product: str, genre: str, style: dict[str, Any]) -> dict[str, Any]:
    """Add a Trado or Casal style to the user's own styles."""
    return _save_style(product, genre, style)


def tool_list_catalog(
    category: str = "all",
    query: str = "",
    limit: int = 15,
    summary: bool | None = None,
    *,
    trado: bool = False,
    id: str = "",
) -> dict[str, Any]:
    """Discover installed factory and user assets across Trado, Casal, Reza, Vital, and Surge XT.

    Reads ONLY installed product directories (never sibling source repositories and never
    third-party Vital/Surge XT factory libraries). Each entry reports `origin` (`factory`,
    `user`, `pazo` for files in a product's `Pazo/` folder, i.e. copies synced by an earlier
    session, or `unknown`), and empty categories include an explicit notice in `empty_categories`.
    Styles also report `genre`, and a user style with a factory id `overrides_factory`. `id` (styles
    only, with one style category) returns that style with its `content`.
    Casal songs that `validate_asset` rejects (e.g. `version` not 1) are not listed: they appear
    in `skipped_invalid` (path and first error) and do not count in `counts`.
    """
    home = Path.home()
    cat = (category or "all").strip().lower()
    q = (query or "").strip().lower()
    wanted_id = (id or "").strip()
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
        "arturia_instruments",
        "arturia_presets",
        "pazo_sessions",
    )
    if trado:
        valid_categories = ("all", "trado_songs", "trado_styles")
    if cat not in valid_categories:
        return {"ok": False, "error": f"Unknown category {category!r}; choose from {valid_categories}"}
    if wanted_id and cat not in ("trado_styles", "casal_styles"):
        return {"ok": False, "error": "id needs category 'trado_styles' or 'casal_styles'."}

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

    def record_category(key: str, entries: list[dict[str, Any]], total_installed: int, scanned_path: Path | str) -> None:
        installed_counts[key] = total_installed
        total_counts[key] = len(entries)
        result["items"][key] = entries[:effective_cap]
        if total_installed == 0:
            empty_categories[key] = (
                f"No installed {key} found in {scanned_path}. "
                "Compose this part from scratch (or install the product's library)."
            )
        elif len(entries) == 0 and (q or wanted_id):
            asked = f"id {wanted_id!r}" if wanted_id else f"query {q!r}"
            empty_categories[key] = (
                f"No {key} matched {asked} ({total_installed} installed in {scanned_path})."
            )

    def record_styles(key: str, product: str) -> None:
        styles, folders = installed_styles(product, home)
        if trado:
            styles = [s for s in styles if s.data.get("type") == "style" and "format" not in s.data]
        factory_ids = {s.id for s in styles if s.origin == "factory"}
        entries: list[dict[str, Any]] = []
        for style in styles:
            if wanted_id and style.id != wanted_id:
                continue
            item = {
                "id": style.id,
                "name": style.data.get("name", style.path.stem),
                "genre": style.genre,
                "tags": style.data.get("tags", []),
                "origin": style.origin,
                "path": str(style.path),
            }
            if product == "casal":
                item["kind"] = style.data.get("kind")
                item["energy"] = style.data.get("energy")
            if style.origin != "factory" and style.id in factory_ids:
                item["overrides_factory"] = True
            if not use_summary:
                item["description"] = style.data.get("description", "")
            if not matches(item):
                continue
            if wanted_id:
                item["content"] = style.data
            entries.append(item)
        record_category(key, entries, len(styles), " and ".join(str(f) for f in folders))
        if entries:
            result["styles_use"] = _STYLES_USE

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
        record_styles("trado_styles", "trado")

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
        record_styles("casal_styles", "casal")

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

    if any(key in selected for key in ("arturia_instruments", "arturia_presets")):
        catalog = read_arturia_catalog(home=home)
        for key, items in (("arturia_instruments", catalog.instruments), ("arturia_presets", catalog.presets)):
            if key in selected:
                record_category(key, [item for item in items if matches(item)], len(items), catalog.database or "this platform")
                if catalog.warning:
                    empty_categories[key] = catalog.warning
        result["arturia_license_status"] = "unchecked"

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
    quick: bool = False,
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
    return _validate_audio_items(resolved_items, render=render, fix_level=fix_level, quick=quick)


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


_VSTPRESET_BUILDERS = {
    "vital": build_vital_vstpreset,
    "surge": build_surge_vstpreset,
}


def _export_synth_vstpreset(
    kind: str,
    source_path: str,
    output_path: str,
    *,
    role: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Pack a validated Vital or Surge XT preset into a Steinberg .vstpreset file."""
    try:
        dst = _resolve_vital_tool_path(output_path)
        if dst.suffix.lower() != ".vstpreset":
            return {"ok": False, "error": f"vstpreset_path must end with .vstpreset: {dst}"}
        if dst.exists() and not overwrite:
            return {"ok": False, "error": f"Refusing to overwrite existing .vstpreset: {dst}"}
        builder = _VSTPRESET_BUILDERS[kind]
        _, blob = builder(source_path, role=role)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(blob)
        return {"ok": True, "path": str(dst), "bytes": len(blob)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _attach_optional_synth_exports(
    res: dict[str, Any],
    *,
    kind: str,
    preset_name: str,
    role: str,
    overwrite: bool,
    aupreset_path: str | None,
    vstpreset_path: str | None,
) -> dict[str, Any]:
    """Attach optional .aupreset and .vstpreset exports when preset creation succeeded."""
    if not res.get("ok"):
        return res
    if aupreset_path:
        res["aupreset"] = tool_export_aupreset(
            kind=kind,
            source_path=res["path"],
            output_path=aupreset_path,
            preset_name=preset_name,
            overwrite=overwrite,
        )
    if vstpreset_path:
        res["vstpreset"] = _export_synth_vstpreset(
            kind=kind,
            source_path=res["path"],
            output_path=vstpreset_path,
            role=role,
            overwrite=overwrite,
        )
    return res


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
    aupreset_path: str | None = None,
    vstpreset_path: str | None = None,
) -> dict[str, Any]:
    """Design an original .vital preset from a silent base (author='Valongo Audio'); roles add mix hygiene only."""
    try:
        target = _resolve_vital_tool_path(output_path)
        res = _create_vital_preset(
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
        return _attach_optional_synth_exports(
            res,
            kind="vital",
            preset_name=preset_name,
            role=role,
            overwrite=overwrite,
            aupreset_path=aupreset_path,
            vstpreset_path=vstpreset_path,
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


_ARTURIA_EXPERIMENTAL = (
    "Experimental. Loading generated presets in a DAW or the Arturia "
    "browser, and changing the preset of a running instance, are not verified/supported. "
    "An isolated render or state reload does not establish DAW compatibility."
)


def _mark_arturia_experimental(result: dict[str, Any]) -> dict[str, Any]:
    return {**result, "experimental": True, "experimental_notice": _ARTURIA_EXPERIMENTAL}


_PROJECT_EXPERIMENTAL = "Experimental: DAW project creation."


def _mark_project_experimental(result: dict[str, Any]) -> dict[str, Any]:
    marked = {**result, "experimental": True, "experimental_notice": _PROJECT_EXPERIMENTAL}
    if isinstance(result.get("report"), str):
        marked["report"] = result["report"] + "\n\n" + _PROJECT_EXPERIMENTAL
    return marked


_AUPRESET_EXPERIMENTAL = (
    "Experimental: macOS Audio Unit .aupreset export. Isolated AU reload verifies plist structure, "
    "not DAW playback or listening acceptance."
)


def _mark_aupreset_experimental(result: dict[str, Any]) -> dict[str, Any]:
    return {**result, "experimental": True, "experimental_notice": _AUPRESET_EXPERIMENTAL}


def tool_export_aupreset(
    kind: str,
    source_path: str,
    output_path: str,
    preset_name: str | None = None,
    instrument: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    try:
        from .au_render import AuRenderError, AuUnavailableError, export_preset_to_aupreset

        res = export_preset_to_aupreset(
            kind,
            _resolve_vital_tool_path(source_path),
            _resolve_vital_tool_path(output_path),
            preset_name=preset_name,
            instrument=instrument,
            overwrite=overwrite,
        )
    except (AuUnavailableError, AuRenderError, ValueError, OSError) as exc:
        res = {"ok": False, "error": str(exc)}
    return _mark_aupreset_experimental(res)


def tool_create_arturia_preset(
    instrument: str, output_path: str, preset_name: str, params: dict[str, Any],
    source_path: str | None = None, overwrite: bool = False,
) -> dict[str, Any]:
    try:
        res = create_arturia_preset(
            instrument, _resolve_vital_tool_path(output_path), preset_name, params,
            source_path=_resolve_vital_tool_path(source_path) if source_path else None, overwrite=overwrite,
        )
    except (ValueError, OSError) as exc:
        res = {"ok": False, "error": str(exc)}
    return _mark_arturia_experimental(res)


def tool_describe_arturia_preset(instrument: str, preset_path: str) -> dict[str, Any]:
    try:
        res = describe_arturia_preset(instrument, _resolve_vital_tool_path(preset_path))
    except (ValueError, OSError) as exc:
        res = {"ok": False, "error": str(exc)}
    return _mark_arturia_experimental(res)


def tool_list_arturia_parameters(instrument: str) -> dict[str, Any]:
    try:
        res = list_arturia_parameters(instrument)
    except ValueError as exc:
        res = {"ok": False, "error": str(exc)}
    return _mark_arturia_experimental(res)


def tool_export_arturia_preset(
    instrument: str,
    output_path: str,
    preset_id: int | None = None,
    preset_name: str | None = None,
    preset_path: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    try:
        res = export_arturia_preset(
            instrument,
            _resolve_vital_tool_path(output_path),
            preset_id=preset_id,
            preset_name=preset_name,
            preset_path=preset_path,
            overwrite=overwrite,
        )
    except (ValueError, OSError) as exc:
        res = {"ok": False, "error": str(exc)}
    return _mark_arturia_experimental(res)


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
    aupreset_path: str | None = None,
    vstpreset_path: str | None = None,
) -> dict[str, Any]:
    """Design an original Surge XT .fxp preset (with optional synthesized .wt wavetables) from a neutral base."""
    try:
        target = _resolve_vital_tool_path(output_path)
        res = _create_surge_preset(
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
        return _attach_optional_synth_exports(
            res,
            kind="surge",
            preset_name=preset_name,
            role=role,
            overwrite=overwrite,
            aupreset_path=aupreset_path,
            vstpreset_path=vstpreset_path,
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
    "AppleScript or osascript, Accessibility clicks, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any "
    "plug-in window. Change a live session only with the Link tools (read_live_session, read_live_part, "
    "apply_live_edit, revert_live_edit), validated files, or an optional connected DAW MCP (never bypass Trado/Casal "
    "with DAW MIDI clips, never tweak Trado/Casal/Reza internal FX params via DAW MCP, and never stop or start "
    "transport on your own initiative). If a step needs a human action in the DAW (press Reload in Trado's Drummer "
    "browser, pick a preset in a synth browser, change the BPM without a DAW MCP, insert a plug-in), stop and ask "
    "the user for it in one short sentence. When a DAW MCP is connected, discover its available tools, inspect the "
    "open project, and verify plugin order, routing and edits before reporting success. Follow that MCP’s own "
    "documentation for installation, connection and capabilities; ask the user for help when needed."
)
_LIVE_PATHS = (
    "Instance settings change by path ('note_map' and 'song_mode' on Trado; 'track/name', 'song_mode' and "
    "'synth_profile' on Casal). A recipe changes by path ('<part>/recipe', e.g. '2/recipe/x' or '2/fillsWheel'; "
    "Pazo drops the part's old steps so the plugin regenerates them, keeping Trado locks) and a style by "
    "'styles/<id>': {\"op\": \"set\", \"path\": \"styles/<id>\", \"value\": <style with that id>} adds or replaces "
    "it, {\"op\": \"clear\", \"path\": \"styles/<id>\"} removes it."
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
    "Pazo orchestrates Trado, Reza, Casal, Vital, Surge XT and macOS Arturia: authoring, validation, DAW projects "
    "and live editing of open sessions over Link (plus any optional connected DAW MCP). Use what is "
    "installed (see doctor): if a request needs a plug-in or helper that is missing, say so and continue with the "
    "rest. " + _UI_RULE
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
        id: str = "",
    ) -> dict[str, Any]:
        """Discover installed Trado songs and factory and user Drummer styles. Use 'all' for both. With category 'trado_styles', `id` returns that style's content."""
        return tool_list_catalog(category, query, limit, summary, trado=True, id=id)

    @mcp.tool()
    def save_style(genre: str, style: dict[str, Any]) -> dict[str, Any]:
        """Keep a Drummer style for good in the user's own styles (Trado/Styles/<genre>/<id>.style). Only when the user asks or accepts your offer. Never overwrites; the id must be new."""
        return tool_save_style("trado", genre, style)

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


# `full` (default): every product, using whatever is installed. `trado`: Trado alone.
PROFILES: tuple[str, ...] = ("full", "trado")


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

    instructions = _TRADO_INSTRUCTIONS if profile == "trado" else _SUITE_INSTRUCTIONS
    server = server_cls("pazo", instructions=instructions)
    text_result = _text_result_options(server)
    if profile == "trado":
        _register_trado_maps(server, trado=True)
        _register_trado_profile(server, text_result)
        return server
    mcp = server

    @mcp.tool()
    def doctor() -> dict[str, Any]:
        """Inspect installed products (Trado, Casal, Reza, Vital, Surge XT, Arturia), AI schema compatibility, audio validation status, and live bridge."""
        return tool_doctor()

    @mcp.tool()
    def select_synth(
        role: str = "",
        sound: str = "",
        genre: str = "",
        daw: str = "standalone",
        strategy: str = "auto",
        preference: str = "auto",
        exclude: list[str] | None = None,
        recent_synths: list[str] | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Rank installed Vital, Surge XT and Arturia synths (verified authoring and catalog-exportable) when the user did not choose one. Weighs sound/architecture fit (English or Spanish brief), installed catalog preset quality vs. fresh authoring, DAW/plugin-format compatibility (Bitwig CLAP + experimental Arturia .vstpreset on macOS; REAPER/MorningDAW/Cubase/Studio Pro VST3), and diversity (`exclude`, `recent_synths`). Strategies: auto, author, catalog, hero, supporting. Honor explicit preferences; ask the user whenever `needs_user_choice` is true. Recommendations are metadata-based, not listening or DAW playback evidence."""
        return tool_select_synth(
            role=role,
            sound=sound,
            genre=genre,
            daw=daw,
            strategy=strategy,
            preference=preference,
            exclude=exclude,
            recent_synths=recent_synths,
            limit=limit,
        )

    @mcp.tool()
    def list_catalog(
        category: str = "all",
        query: str = "",
        limit: int = 15,
        summary: bool | None = None,
        id: str = "",
    ) -> dict[str, Any]:
        """Discover installed Trado songs/styles, Casal styles (factory and user; with one style category, `id` returns that style's content), Casal songs (only ones that validate; rejected files are named in `skipped_invalid`), Reza kits/voices, Vital presets, Surge XT user patches & wavetables, and Arturia installed instruments / preset metadata (`arturia_instruments`, `arturia_presets`; licenses unchecked). Compact summary by default. category="pazo_sessions" lists earlier Pazo sessions (title, synth and architecture per track, kit engines, grooves, progressions) plus a `history` digest of what to avoid repeating."""
        return tool_list_catalog(category=category, query=query, limit=limit, summary=summary, id=id)

    @mcp.tool()
    def save_style(product: Literal["trado", "casal"], genre: str, style: dict[str, Any]) -> dict[str, Any]:
        """Keep a Trado Drummer style or a Casal style for good in the user's own styles (<product>/Styles/<genre>/<id>.style). Only when the user asks or accepts your offer. Never overwrites, and the id must be new (not a factory or user one)."""
        return tool_save_style(product, genre, style)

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
        quick: bool = False,
    ) -> dict[str, Any]:
        """Run unified contract + offline macOS AU audio validation on a batch of `.vital`, `.fxp`, `.rezakit`, or `.rezavoice` files (`items=[{path, role?, kit_key?}]`). Returns status 'unavailable' with reason if AU rendering is not available. An item that fails only on level carries `fix` naming fix_level=True. fix_level=True: for a Vital / Surge XT item that fails only on level (RMS window, peaks), sets its output volume in place, renders again and returns `level_fix` {param, from_db, to_db, delta_db, reached, reason}; reached=false means the peaks stop it first (reduce dynamics). quick=True renders only the base note (1 render instead of 5+) for fast prototyping. A file that already passed in this session and is unchanged is not rendered again: its result comes back with `cached: true`, so re-run only failing items."""
        return tool_validate_audio(items=items, render=render, fix_level=fix_level, quick=quick)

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
        aupreset_path: str | None = None,
        vstpreset_path: str | None = None,
    ) -> dict[str, Any]:
        """Design an original .vital preset from a silent, neutral base: you choose every source, wavetable (built-in or custom frames), warp/FM, filter, envelope, LFO and FX. The role (bass, chords, arpeggio, melody, pad) only adds mix hygiene. Enable at least one oscillator with a wavetable, route mod_wheel (CC 1, intensity) and slide (CC 74, character) anywhere, and give the 4 macros names (macro_names) and targets. Accepts _hz/_ms/_s/_pct/_db or raw Vital keys, and optional aupreset_path / vstpreset_path for direct .aupreset / .vstpreset export."""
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
            aupreset_path=aupreset_path,
            vstpreset_path=vstpreset_path,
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
    def list_arturia_parameters(instrument: str) -> dict[str, Any]:
        """EXPERIMENTAL: list normalized Arturia controls and MIDI CC mappings. This does not read or edit an open synth instance; DAW loading is not verified."""
        return tool_list_arturia_parameters(instrument)

    @mcp.tool()
    def create_arturia_preset(
        instrument: str, output_path: str, preset_name: str, params: dict[str, Any],
        source_path: str | None = None, overwrite: bool = False,
    ) -> dict[str, Any]:
        """EXPERIMENTAL: author an Arturia preset offline (.vstpreset or macOS AU .aupreset). An isolated reload/render does not verify DAW or Arturia browser loading; cannot change an open synth's preset."""
        return tool_create_arturia_preset(instrument, output_path, preset_name, params, source_path, overwrite)

    @mcp.tool()
    def describe_arturia_preset(instrument: str, preset_path: str) -> dict[str, Any]:
        """EXPERIMENTAL: inspect an Arturia .vstpreset or .aupreset offline. This does not read an open synth instance."""
        return tool_describe_arturia_preset(instrument, preset_path)

    @mcp.tool()
    def export_arturia_preset(
        instrument: str,
        output_path: str,
        preset_id: int | None = None,
        preset_name: str | None = None,
        preset_path: str | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """EXPERIMENTAL: export an indexed Arturia preset offline (.vstpreset or macOS AU .aupreset). DAW and Arturia browser loading are not verified; cannot change an open synth's preset. License status unchecked."""
        return tool_export_arturia_preset(instrument, output_path, preset_id, preset_name, preset_path, overwrite)

    @mcp.tool()
    def export_aupreset(
        kind: str,
        source_path: str,
        output_path: str,
        preset_name: str | None = None,
        instrument: str | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """EXPERIMENTAL (macOS AU): convert a Vital (.vital), Surge XT (.fxp), Reza (.rezakit/.rezavoice), or Arturia (.vstpreset) preset into a reload-verified Apple .aupreset plist for Audio Unit hosts."""
        return tool_export_aupreset(kind, source_path, output_path, preset_name, instrument, overwrite)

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
        aupreset_path: str | None = None,
        vstpreset_path: str | None = None,
    ) -> dict[str, Any]:
        """Design an original Surge XT .fxp preset from a neutral Scene A (no filter): choose every oscillator algorithm (classic, modern, wavetable, window, fm2, fm3, string, twist, alias, sh_noise, sine), optional synthesized .wt wavetables (built-in names or custom frames embedded directly in the .fxp), FM routing, ring mod, noise, filters, waveshaper, envelopes, LFOs and FX. The role (bass, chords, arpeggio, melody, pad) only adds mix hygiene. Set oscN_type (or pass wavetables) for every unmuted oscillator, route mod_wheel (CC 1, intensity) and macro3 (CC 74, character) anywhere, and name Macros 1-4 (macro_names). Accepts optional aupreset_path / vstpreset_path for direct .aupreset / .vstpreset export."""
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
            aupreset_path=aupreset_path,
            vstpreset_path=vstpreset_path,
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
        """EXPERIMENTAL. Compile a session.pazo.json (by path or inline dict) into a validated .dawproject archive.

        daw: 'bitwig' (CLAP Vital/Surge XT, Trado/Casal chained before the instrument), 'cubase', or
        'studiopro' (alias 'fender'): all-VST3 with Trado/Casal as audioFX devices on the same track (before the instrument in Studio Pro, after it in Cubase).
        DAWproject v1.0 cannot store MIDI routing: the `midi_input_manual` warning says which MIDI Input
        to pick per track. Omit to use the manifest's `daw` field.
        Returns `report` (finished text to copy as is into the answer: project, what plays each track,
        warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing
        sounds) and `warnings` grouped by code ([{code, tracks, message}]).
        """
        return _mark_project_experimental(tool_build_dawproject(
            output_path=output_path,
            manifest_path=manifest_path,
            manifest=manifest,
            daw=daw,
            sync_user_folders=sync_user_folders,
            sync_vstpresets=sync_vstpresets,
        ))

    @mcp.tool()
    def build_reaper_project(
        manifest_path: str | None = None,
        output_path: str | None = None,
        sync_presets: bool = True,
        sync_vstpresets: bool = False,
        manifest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """EXPERIMENTAL. Compile a session.pazo.json (by path or inline dict) into a validated REAPER .rpp project with same-track VST3 FX chains (Trado in front of the drum instrument, Casal->Vital/Surge XT), cue markers and one MIDI item per `midi_clips` clip. Returns `report` (finished text to copy as is into the answer: project, what plays each track, warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing sounds) and `warnings` grouped by code ([{code, tracks, message}])."""
        return _mark_project_experimental(tool_build_reaper_project(
            manifest_path=manifest_path,
            output_path=output_path,
            sync_presets=sync_presets,
            sync_vstpresets=sync_vstpresets,
            manifest=manifest,
        ))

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
        """EXPERIMENTAL. Compile a session.pazo.json (by path or inline dict) into a validated MorningDAW .mdproject (v4 JSON) with same-track VST3 RDV3 chains (Trado in front of the drum instrument, Casal->Vital/Surge XT) and section markers. layout="scenes" (only when the user asks for scenes) adds one scene per section with the Trado/Casal MIDI and bypasses them; it needs pazo-midi. Linear writes `midi_clips` on the timeline. Returns `report` (finished text to copy as is into the answer: project, what plays each track, warnings), `tracks` ([{name, chain, instrument, played_by, mode}]; instrument "none" = nothing sounds) and `warnings` grouped by code ([{code, tracks, message}])."""
        return _mark_project_experimental(tool_build_morningdaw_project(
            manifest_path=manifest_path,
            output_path=output_path,
            sync_presets=sync_presets,
            sync_vstpresets=sync_vstpresets,
            manifest=manifest,
            layout=layout,
        ))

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
        '"master/<attr>", "styles/<id>", "note_map"/"song_mode" on Trado, "track/name"/"song_mode"/"synth_profile" on Casal). '
        'For a whole new song or kit send {"id","payload"} instead; add "replace_all": true '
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
            "'manifest', 'template', 'trado', 'casal', 'reza', 'vital', 'surge', 'mix'), "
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
