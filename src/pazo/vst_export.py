"""Convert Vital, Surge XT and Reza presets into Steinberg `.vstpreset` files, on any platform."""

from __future__ import annotations

import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .au_render import prepare_reza_kit_au_state, prepare_reza_voice_au_state
from .builders.surge_state import load_surge_fxp_parts
from .state_packers import pack_reza_vstpreset, pack_surge_vstpreset, pack_vital_vstpreset

VSTPRESET_KINDS = {"vital": (".vital",), "surge": (".fxp",), "reza": (".rezakit", ".rezavoice")}


def _pack(kind: str, src: Path) -> bytes:
    if kind == "vital":
        data = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("settings"), dict):
            raise ValueError(f"Not a Vital preset: {src.name}")
        return pack_vital_vstpreset(data)
    if kind == "surge":
        xml_text, wavetables, _ = load_surge_fxp_parts(src)
        if ET.fromstring(xml_text).tag != "patch":
            raise ValueError(f"Not a Surge XT patch: {src.name}")
        return pack_surge_vstpreset(xml_text, wavetables=wavetables or None)
    prepare = prepare_reza_voice_au_state if src.suffix.lower() == ".rezavoice" else prepare_reza_kit_au_state
    state, _ = prepare(src, deterministic_render=False)
    return pack_reza_vstpreset(state.decode("utf-8"))


def export_preset_to_vstpreset(
    kind: str, source_path: str | Path, output_path: str | Path, *, overwrite: bool = False
) -> dict[str, Any]:
    """Write `source_path` as a `.vstpreset`. The sound and its author are kept as they are.

    A `.rezavoice` is placed alone in a neutral 16-voice kit, as in the `.aupreset` export.
    """
    key = kind.strip().lower()
    if key == "arturia":
        raise ValueError("Use export_arturia_preset for Arturia presets")
    if key not in VSTPRESET_KINDS:
        raise ValueError(f"Unsupported kind {kind!r}; choose from {', '.join(VSTPRESET_KINDS)}")
    src = Path(source_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if src.suffix.lower() not in VSTPRESET_KINDS[key]:
        raise ValueError(f"{key} exports {' or '.join(VSTPRESET_KINDS[key])} files, not {src.name}")
    if dst.suffix.lower() != ".vstpreset":
        raise ValueError(f"The output must end with .vstpreset: {dst}")
    if not src.is_file():
        raise FileNotFoundError(f"Source preset not found: {src}")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing .vstpreset: {dst}")

    try:
        blob = _pack(key, src)
    except ET.ParseError as exc:
        raise ValueError(f"Not valid XML: {src.name} ({exc})") from exc
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent, suffix=".tmp", delete=False) as handle:
        handle.write(blob)
    temp = Path(handle.name)
    try:
        temp.chmod(0o644)
        os.replace(temp, dst)
    finally:
        temp.unlink(missing_ok=True)
    return {"ok": True, "path": str(dst), "bytes": len(blob)}
