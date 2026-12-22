"""Songs and kits that `apply_live_edit` loads from disk, and Reza's Kit Key (SPEC 5.1).

A `path` entry spares the client from reading a whole file and sending it back. Only song and kit files
inside the Pazo workspace or the plugins' own libraries can be loaded; what is loaded is then validated
exactly like a `payload`.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .builders.reza_state import PITCH_CLASS_MAP, compute_macro_tune_for_key
from .paths import casal_songs_dir, pazo_workspace_dir, reza_kits_dir, trado_songs_dir

MAX_LIVE_FILE_BYTES = 4 * 1024 * 1024
_SUFFIXES: dict[str, tuple[str, ...]] = {
    "trado": (".tradosong", ".song", ".json"),
    "casal": (".casalsong", ".json"),
    "reza": (".rezakit",),
}
_LIBRARIES = {"trado": trado_songs_dir, "casal": casal_songs_dir, "reza": reza_kits_dir}


def resolve_live_file(kind: str, raw_path: Any) -> Path:
    """An existing song or kit file for `kind`: relative to the workspace, or absolute inside an allowed folder."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("'path' must be a non-empty string.")
    workspace = pazo_workspace_dir()
    roots = [workspace, _LIBRARIES[kind]().resolve()]
    given = Path(raw_path.strip()).expanduser()
    target = (given if given.is_absolute() else workspace / given).resolve()
    if not any(target.is_relative_to(root) for root in roots):
        raise ValueError(f"'path' must be inside {' or '.join(str(root) for root in roots)}.")
    if target.suffix.lower() not in _SUFFIXES[kind]:
        raise ValueError(f"A {kind} instance loads {', '.join(_SUFFIXES[kind])} files, not {target.name!r}.")
    if not target.is_file():
        raise ValueError(f"File not found: {target}")
    if target.stat().st_size > MAX_LIVE_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_LIVE_FILE_BYTES} bytes: {target}")
    return target


def load_live_file(kind: str, raw_path: Any, *, track: Any = None, live_track: str = "") -> dict[str, Any] | str:
    """The payload held by a file; a Casal song is reduced to the one track an instance plays."""
    target = resolve_live_file(kind, raw_path)
    try:
        text = target.read_text(encoding="utf-8")
        if kind == "reza":
            return text
        song = json.loads(text)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Could not read {target}: {exc}") from exc
    if not isinstance(song, dict):
        raise ValueError(f"{target} does not hold a song object.")
    return _one_casal_track(song, track, live_track) if kind == "casal" else song


def _one_casal_track(song: dict[str, Any], wanted: Any, live_track: str) -> dict[str, Any]:
    tracks = song.get("tracks")
    if not isinstance(tracks, list) or not tracks:
        if wanted is not None:
            raise ValueError("This Casal song has a single unnamed track; leave out 'track'.")
        return song
    names = [str(t.get("name", "")) if isinstance(t, dict) else "" for t in tracks]
    if wanted is None and len(tracks) == 1:
        return song
    label = live_track if wanted is None else wanted
    if isinstance(label, int) and not isinstance(label, bool):
        found = [label - 1] if 1 <= label <= len(tracks) else []
    elif isinstance(label, str) and label.strip():
        found = [i for i, name in enumerate(names) if name.strip().lower() == label.strip().lower()]
    else:
        found = []
    if len(found) != 1:
        raise ValueError(f"Choose one track of this Casal song with 'track' (name, or position from 1): {names}")
    return {**song, "tracks": [tracks[found[0]]]}


def kit_key_op(kit_xml: str, kit_key: Any) -> dict[str, Any]:
    """The op that tunes a valid Reza kit so Kick A lands on `kit_key`, as Reza's own Kit Key menu does."""
    note = kit_key.strip() if isinstance(kit_key, str) else ""
    note = note[:1].upper() + note[1:]
    if note not in PITCH_CLASS_MAP:
        raise ValueError(f"'kit_key' must be a note name such as \"A\", \"F#\" or \"Bb\", got {kit_key!r}.")
    kick = next(v for v in ET.fromstring(kit_xml).iter("VOICE") if v.get("index") == "0")
    model, tune = int(round(float(kick.attrib["model"]))), float(kick.attrib["tune"])
    value = round(compute_macro_tune_for_key(model, tune, PITCH_CLASS_MAP[note]), 1)
    return {"op": "set", "path": "master/master_macro_tune", "value": value}
