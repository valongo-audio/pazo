"""What earlier Pazo sessions used, and compact fingerprints of session assets.

`list_catalog(category="pazo_sessions")` uses `summarize_sessions` so an agent can avoid
repeating titles, synth architectures, kits, grooves and progressions across sessions
(`skills/pazo/references/CREATIVE-DIRECTION.md`). The fingerprint helpers are shared with
`variety.py`, which checks one session at build time. Everything here is read-only and
tolerant: a broken or foreign file yields fewer fields, never an exception.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MANIFEST_NAME = "session.pazo.json"

VITAL_FILTER_MODELS = ("Analog", "Dirty", "Ladder", "Digital", "Diode", "Formant", "Comb", "Phaser")
VITAL_WARPS = (
    "none", "sync", "formant", "quantize", "bend", "squeeze", "pulse", "fm<osc", "fm<osc",
    "fm<sample", "rm<osc", "rm<osc", "rm<sample",
)
VITAL_MORPHS = (
    "none", "vocode", "formant scale", "harmonic stretch", "inharmonic stretch", "smear",
    "random amplitudes", "low pass", "high pass", "phase disperse", "shepard tone", "spectral time skew",
)
REZA_ENGINES = {0: "CLUB", 1: "WARM", 2: "PCM", 3: "SNAP", 4: "REZA"}
REZA_DRIVE_MODES = {0: "soft", 1: "crunch", 2: "hard"}

# Words that say nothing about a session; never reported as "used title words".
_STOP_WORDS = frozenset(
    {"the", "and", "for", "with", "from", "into", "pazo", "demo", "song", "track", "session", "mix", "test"}
)
_SURGE_DEFAULT_RACK = frozenset({"Send 1 (Reverb)", "Send 2 (Delay)", "Global 1 (EQ)", "Global 2 (Conditioner)"})


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def resolve_asset(raw: Any, base_dir: Path) -> Path | None:
    """Resolve a manifest asset path (relative to the manifest folder, `~` expanded)."""
    if not isinstance(raw, (str, Path)) or not str(raw).strip():
        return None
    p = Path(str(raw)).expanduser()
    return p if p.is_absolute() else (base_dir / p)


def title_words(title: str) -> list[str]:
    """Lower-case content words of a title (3+ letters, stop words removed)."""
    words = re.findall(r"[a-záéíóúñüç]{3,}", (title or "").lower())
    return [w for w in words if w not in _STOP_WORDS]


# ---------------------------------------------------------------------------
# Synth preset fingerprints
# ---------------------------------------------------------------------------


def _vital_fingerprint(path: Path) -> dict[str, Any] | None:
    from .vital_author import describe_vital_preset

    try:
        info = describe_vital_preset(path)
    except Exception:  # noqa: BLE001 - a foreign or broken preset only loses its fingerprint
        return None
    kp = info.get("key_parameters", {}) or {}
    sources: list[str] = []
    for osc in info.get("active_oscillators", []) or []:
        parts = [str(osc.get("wavetable") or "wavetable")]
        warp = int(osc.get("warp") or 0)
        morph = int(osc.get("spectral_morph") or 0)
        if 0 < warp < len(VITAL_WARPS):
            parts.append(f"warp {VITAL_WARPS[warp]}")
        if 0 < morph < len(VITAL_MORPHS):
            parts.append(f"morph {VITAL_MORPHS[morph]}")
        if int(osc.get("unison") or 1) > 1:
            parts.append(f"unison {osc.get('unison')}")
        sources.append(" ".join(parts))
    if str(kp.get("sample_on", "off")) == "on":
        sources.append("sample")
    filters: list[str] = []
    for n in (1, 2):
        if str(kp.get(f"filter_{n}_on", "off")) == "on":
            try:
                filters.append(VITAL_FILTER_MODELS[int(float(kp.get(f"filter_{n}_model", 0)))])
            except (ValueError, IndexError):
                filters.append("filter")
    return _fingerprint("vital", info, sources, filters, [])


def _surge_fingerprint(path: Path) -> dict[str, Any] | None:
    from .surge_author import describe_surge_preset

    try:
        info = describe_surge_preset(path)
    except Exception:  # noqa: BLE001
        return None
    kp = info.get("key_parameters", {}) or {}
    sources = [str(o.get("type", "osc")) for o in info.get("active_oscillators", []) or []]
    if str(kp.get("noise_mute", "1")) == "0":
        sources.append("noise")
    for ring in ("ring12", "ring23"):
        if str(kp.get(f"{ring}_mute", "1")) == "0":
            sources.append(ring)
    if str(kp.get("fm_routing", "0")) not in ("0", ""):
        sources.append("scene fm")
    filters = [
        str(kp.get(k)) for k in ("filter1_type", "filter2_type") if str(kp.get(k, "off")) not in ("off", "", "None")
    ]
    shaper = str(kp.get("waveshaper_type", "off"))
    extras = [f"shaper {shaper}"] if shaper not in ("off", "", "None") else []
    extras += [
        str(fx) for slot, fx in (info.get("fx_rack", {}) or {}).items() if slot not in _SURGE_DEFAULT_RACK and fx
    ]
    return _fingerprint("surge", info, sources, filters, extras)


def _fingerprint(
    synth: str, info: dict[str, Any], sources: list[str], filters: list[str], extras: list[str]
) -> dict[str, Any]:
    arch = f"{synth}: {' + '.join(sources) or 'no oscillator'} -> {' / '.join(filters) or 'no filter'}"
    if extras:
        arch += f" ({', '.join(extras)})"
    return {
        "synth": synth,
        "preset_name": info.get("preset_name"),
        "sources": sources,
        "filters": filters,
        "extras": extras,
        "architecture": arch,
        "comment": (info.get("comments") or "")[:160],
    }


def preset_fingerprint(path: Path | None) -> dict[str, Any] | None:
    """Synth, oscillator sources, filters and one `architecture` line of a `.vital` / `.fxp`."""
    if path is None or not path.is_file():
        return None
    suffix = path.suffix.lower()
    if suffix == ".vital":
        return _vital_fingerprint(path)
    if suffix == ".fxp":
        return _surge_fingerprint(path)
    return None


def architecture_key(fp: dict[str, Any]) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """What makes two presets "the same architecture": synth, source kinds and filter models."""
    kinds = tuple(sorted(re.sub(r"\s+unison \d+$", "", s) for s in fp.get("sources", [])))
    return (str(fp.get("synth")), kinds, tuple(sorted(fp.get("filters", []))))


# ---------------------------------------------------------------------------
# Reza, Trado and Casal summaries
# ---------------------------------------------------------------------------


def reza_summary(path: Path | None) -> dict[str, Any] | None:
    """Kit name, engines used by unmuted voices, master drive mode."""
    if path is None or not path.is_file():
        return None
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
    except (OSError, ET.ParseError, UnicodeDecodeError):
        return None
    glob = root.find("GLOBAL")
    master = root.find("MASTER")
    engines: Counter[str] = Counter()
    for voice in root.findall("VOICE"):
        if voice.get("mute", "0") == "1":
            continue
        try:
            engines[REZA_ENGINES.get(int(float(voice.get("model", "0"))), "?")] += 1
        except ValueError:
            continue
    drive = None
    if master is not None:
        try:
            drive = REZA_DRIVE_MODES.get(int(float(master.get("master_drive_mode", "0"))))
        except ValueError:
            drive = None
    return {
        "kit": (glob.get("kitName") if glob is not None else None) or path.stem,
        "file": path.name,
        "path": str(path.resolve()),
        "engines": dict(engines.most_common()),
        "drive_mode": drive,
    }


def _span(values: list[float]) -> float | None:
    return round(max(values) - min(values), 3) if len(values) >= 2 else None


def trado_summary(path: Path | None) -> dict[str, Any] | None:
    """Style ids, names, tags, swing values and the recipe `x` / `y` travel of a Trado song."""
    data = _read_json(path) if path is not None and path.is_file() else None
    if data is None:
        return None
    styles = [s for s in data.get("styles", []) or [] if isinstance(s, dict)]
    parts = [p for p in data.get("parts", []) or [] if isinstance(p, dict)]
    xs = [float(p["recipe"]["x"]) for p in parts if isinstance(p.get("recipe"), dict) and isinstance(p["recipe"].get("x"), (int, float))]
    ys = [float(p["recipe"]["y"]) for p in parts if isinstance(p.get("recipe"), dict) and isinstance(p["recipe"].get("y"), (int, float))]
    swings = sorted({int(p["groove"]["swing"]) for p in parts if isinstance(p.get("groove"), dict) and isinstance(p["groove"].get("swing"), (int, float))})
    return {
        "song": data.get("name") or path.stem,
        "file": path.name,
        "path": str(path.resolve()),
        "styles": [{"id": s.get("id"), "name": s.get("name"), "tags": s.get("tags", [])} for s in styles],
        "tags": data.get("tags", []),
        "swing": swings,
        "parts": len(parts),
        "x_travel": _span(xs),
        "y_travel": _span(ys),
    }


def _style_weight_tiers(style: dict[str, Any]) -> int:
    """How many distinct `gate.weights` levels a Casal style uses (across its variants)."""
    lane_sets = [style.get("lanes")] + [v.get("lanes") for v in style.get("variants", []) or [] if isinstance(v, dict)]
    levels: set[int] = set()
    for lanes in lane_sets:
        if not isinstance(lanes, dict):
            continue
        gate = lanes.get("gate")
        if isinstance(gate, dict):
            for w in gate.get("weights", []) or []:
                if isinstance(w, (int, float)):
                    levels.add(int(w) // 10)
    return len(levels)


def casal_summary(path: Path | None, track: str | None = None) -> dict[str, Any] | None:
    """Key, chord progressions, and per-track styles (kind, rate, weight tiers, recipe travel)."""
    data = _read_json(path) if path is not None and path.is_file() else None
    if data is None:
        return None
    key = data.get("key") if isinstance(data.get("key"), dict) else {}
    progressions: list[str] = []
    for part in data.get("parts", []) or []:
        chord = part.get("chord") if isinstance(part, dict) else None
        if not isinstance(chord, dict):
            continue
        cells = [c for c in chord.get("cells", []) or [] if isinstance(c, dict)]
        text = " ".join(f"{c.get('degree', '?')}{'' if c.get('quality', 'auto') == 'auto' else c.get('quality')}" for c in cells)
        if chord.get("harmonize") == "fixedShape":
            text = f"fixed {chord.get('shape', '?')}: {text}"
        if text and text not in progressions:
            progressions.append(text)
    tracks: list[dict[str, Any]] = []
    for tr in data.get("tracks", []) or []:
        if not isinstance(tr, dict) or (track and tr.get("name") != track):
            continue
        styles = [s for s in tr.get("styles", []) or [] if isinstance(s, dict)]
        recipes = [p["recipe"] for p in tr.get("patterns", []) or [] if isinstance(p, dict) and isinstance(p.get("recipe"), dict)]
        xs = [float(r["x"]) for r in recipes if isinstance(r.get("x"), (int, float))]
        ys = [float(r["y"]) for r in recipes if isinstance(r.get("y"), (int, float))]
        tracks.append(
            {
                "track": tr.get("name"),
                "styles": [
                    {"id": s.get("id"), "kind": s.get("kind"), "rate": s.get("rate"), "weight_tiers": _style_weight_tiers(s)}
                    for s in styles
                ],
                "recipes": len(recipes),
                "x_travel": _span(xs),
                "y_travel": _span(ys),
            }
        )
    return {
        "song": data.get("name") or path.stem,
        "file": path.name,
        "key": f"{key.get('root', '')} {key.get('scale', '')}".strip() or None,
        "progressions": progressions[:4],
        "tracks": tracks,
    }


# ---------------------------------------------------------------------------
# Session summaries
# ---------------------------------------------------------------------------


def find_session_manifests(workspace: Path, *, exclude: Path | None = None) -> list[Path]:
    """`session.pazo.json` files one or two folders below `workspace`, newest first."""
    if not workspace.is_dir():
        return []
    found: set[Path] = set()
    for pattern in (f"*/{MANIFEST_NAME}", f"*/*/{MANIFEST_NAME}"):
        for p in workspace.glob(pattern):
            if any(part.startswith(".") for part in p.relative_to(workspace).parts):
                continue
            found.add(p.resolve())
    if exclude is not None:
        found.discard(exclude.resolve())

    def mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    return sorted(found, key=mtime, reverse=True)


def summarize_session(manifest_path: Path) -> dict[str, Any] | None:
    """One earlier session: title, genre, tempo, key and what each track used."""
    data = _read_json(manifest_path)
    if data is None:
        return None
    base = manifest_path.parent
    try:
        modified = datetime.fromtimestamp(manifest_path.stat().st_mtime, tz=timezone.utc).date().isoformat()
    except OSError:
        modified = None
    key = data.get("key")
    if isinstance(key, dict):
        key = f"{key.get('root', '')} {key.get('scale', '')}".strip()
    tracks: list[dict[str, Any]] = []
    harmony: dict[str, Any] | None = None
    for tr in data.get("tracks", []) or []:
        if not isinstance(tr, dict):
            continue
        entry: dict[str, Any] = {"name": tr.get("name"), "role": tr.get("role")}
        for synth_key in ("vital", "surge"):
            block = tr.get(synth_key)
            if isinstance(block, dict):
                fp = preset_fingerprint(resolve_asset(block.get("preset"), base))
                entry["synth"] = synth_key
                entry["preset"] = Path(str(block.get("preset", ""))).name or None
                if fp:
                    entry["architecture"] = fp["architecture"]
        if isinstance(tr.get("reza"), dict):
            entry["kit"] = reza_summary(resolve_asset(tr["reza"].get("kit"), base))
        if isinstance(tr.get("trado"), dict):
            entry["groove"] = trado_summary(resolve_asset(tr["trado"].get("song"), base))
        if isinstance(tr.get("casal"), dict):
            song = resolve_asset(tr["casal"].get("song"), base)
            summary = casal_summary(song, tr["casal"].get("track") or tr.get("name"))
            if summary:
                if harmony is None:
                    harmony = {"key": summary["key"], "progressions": summary["progressions"]}
                if summary["tracks"]:
                    entry["line"] = summary["tracks"][0]
        tracks.append(entry)
    return {
        "slug": base.name,
        "title": data.get("title"),
        "genre": data.get("genre") or None,
        "tempo": data.get("tempo"),
        "key": key or None,
        "modified": modified,
        "harmony": harmony,
        "tracks": tracks,
        "path": str(manifest_path),
    }


def aggregate_history(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """What to avoid repeating: title words, synth and architecture per role, kits, grooves, keys."""
    words: Counter[str] = Counter()
    synth_by_role: dict[str, Counter[str]] = {}
    arch_by_role: dict[str, list[str]] = {}
    engines: Counter[str] = Counter()
    kits: Counter[str] = Counter()
    grooves: Counter[str] = Counter()
    keys: Counter[str] = Counter()
    progressions: Counter[str] = Counter()
    for s in sessions:
        words.update(set(title_words(str(s.get("title") or ""))))
        if s.get("key"):
            keys[str(s["key"])] += 1
        for prog in (s.get("harmony") or {}).get("progressions", []) or []:
            progressions[prog] += 1
        for tr in s.get("tracks", []):
            role = str(tr.get("role") or tr.get("name") or "?").lower()
            if tr.get("synth"):
                synth_by_role.setdefault(role, Counter())[tr["synth"]] += 1
            if tr.get("architecture"):
                arch_by_role.setdefault(role, [])
                if tr["architecture"] not in arch_by_role[role]:
                    arch_by_role[role].append(tr["architecture"])
            kit = tr.get("kit")
            if isinstance(kit, dict):
                kits[str(kit.get("kit"))] += 1
                engines.update(kit.get("engines", {}))
            groove = tr.get("groove")
            if isinstance(groove, dict):
                for st in groove.get("styles", []):
                    grooves[str(st.get("name") or st.get("id"))] += 1
    return {
        "sessions": len(sessions),
        "title_words": [w for w, _ in words.most_common(40)],
        "synth_by_role": {r: dict(c) for r, c in synth_by_role.items()},
        "architectures_by_role": {r: a[:8] for r, a in arch_by_role.items()},
        "kits": dict(kits.most_common(10)),
        "kit_engines": dict(engines.most_common()),
        "groove_styles": dict(grooves.most_common(10)),
        "keys": dict(keys.most_common(10)),
        "progressions": dict(progressions.most_common(10)),
    }


def summarize_sessions(workspace: Path, *, query: str = "", limit: int = 15) -> dict[str, Any]:
    """Newest-first summaries of earlier sessions under `workspace`, plus `history` to avoid repeating."""
    manifests = find_session_manifests(workspace)
    q = (query or "").strip().lower()
    sessions: list[dict[str, Any]] = []
    for path in manifests:
        if len(sessions) >= max(1, limit):
            break
        summary = summarize_session(path)
        if summary is None:
            continue
        if q and q not in json.dumps(summary, ensure_ascii=False).lower():
            continue
        sessions.append(summary)
    return {"installed": len(manifests), "sessions": sessions, "history": aggregate_history(sessions)}
