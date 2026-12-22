"""`save_to_library`: copy a finished workspace file into the library of the plug-in that uses it (SPEC 1.1).

Pazo works in its workspace. A song, kit, voice, style, note map or synth preset only goes to a plug-in's own
folder when the musician asks for it or accepts the offer. The file is validated like `validate_asset` does,
placed where that plug-in's browser looks, and a different file is never replaced without `overwrite`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .builders.trado_state import TradoValidationError
from .library_files import publish_file
from .paths import (
    casal_songs_dir,
    reza_kits_dir,
    reza_voices_dir,
    surge_pazo_bank_dir,
    trado_songs_dir,
    vital_pazo_bank_dir,
)
from .style_library import save_style
from .trado_author import stage_trado_note_map

Validator = Callable[[Path], tuple[str, list[str], list[str]]]

_MAX_BYTES = 16 * 1024 * 1024  # a Surge XT patch or Vital preset can carry its wavetable
_FOLDER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 _-]{0,62}[A-Za-z0-9])?")
_STYLES = {"trado-style": "trado", "casal-style": "casal"}
# kind: (folder, suffix, what the user does to see it). Trado, Casal and Reza list only the top of these folders.
_FILES: dict[str, tuple[Callable[[], Path], str, str]] = {
    "trado-song": (trado_songs_dir, ".tradosong", "It is listed when the user opens Trado's song browser."),
    "casal-song": (casal_songs_dir, ".casalsong", "It is listed when the user opens Casal's song browser."),
    "reza": (reza_kits_dir, ".rezakit", "It is listed when the user opens Reza's kit browser."),
    "reza-voice": (reza_voices_dir, ".rezavoice", "It is listed when the user opens a voice's preset menu in Reza."),
    "vital": (vital_pazo_bank_dir, ".vital", "It is in the Pazo folder of Vital's preset browser. If an open Vital does not list it, the user reopens its window or loads the file."),
    "surge": (surge_pazo_bank_dir, ".fxp", "It is in the Pazo folder of Surge XT's user patches. If an open Surge XT does not list it, the user reopens the plug-in or loads the file."),
}
_BANKS = frozenset({"vital", "surge"})


def _refused(*errors: str, warnings: list[str] | None = None) -> dict[str, Any]:
    return {"ok": False, "errors": list(errors), "warnings": warnings or []}


def _check_name(name: str) -> None:
    if (not name or len(name) > 64 or name != name.strip() or name.startswith(".")
            or any(char in '/\\:*?"<>|' or ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ValueError(f"The file name {name!r} is not safe for a plug-in library; rename it (up to 64 characters).")


def save_to_library(
    source: Path,
    validate: Validator,
    *,
    folder: str = "",
    overwrite: bool = False,
    instance_channel: int | None = None,
) -> dict[str, Any]:
    """Copy `source` to the library its content belongs to. The caller has checked that it is a workspace file."""
    if not source.is_file():
        return _refused(f"File not found: {source}")
    if source.stat().st_size > _MAX_BYTES:
        return _refused(f"File exceeds {_MAX_BYTES} bytes: {source}")
    kind, errors, warnings = validate(source)
    known = kind == "trado-note-map" or kind in _STYLES or kind in _FILES
    # A note map is checked again below with its channel, so its routing errors are the ones reported.
    if (errors and kind != "trado-note-map") or not known:
        return _refused(*(errors or [f"There is no plug-in library for {source.name}."]), warnings=warnings)
    if instance_channel is not None and kind != "trado-note-map":
        return _refused("instance_channel only applies to a Trado note map.")
    if folder and kind not in _STYLES and kind not in _BANKS:
        return _refused(f"folder does not apply here: this plug-in only lists the top of its library ({kind}).")
    try:
        if kind == "trado-note-map":
            staged = stage_trado_note_map(source, overwrite=overwrite, instance_channel=instance_channel)
            status = "saved" if staged["status"] == "staged" else "already_saved"
            path, following = staged["destination"], f"The user selects it in Trado: {staged['menu_action']}."
        elif kind in _STYLES:
            style = json.loads(source.read_text(encoding="utf-8"))
            result = save_style(_STYLES[kind], folder, style, overwrite=overwrite)
            return {**result, "kind": kind} if result["ok"] else result
        else:
            root, suffix, following = _FILES[kind]
            _check_name(source.stem)
            if folder and not _FOLDER.fullmatch(folder):
                raise ValueError(f"folder must be one plain folder name such as 'Bass', got {folder!r}.")
            target = root() / folder / f"{source.stem}{suffix}"
            status = publish_file(target, source.read_bytes(), overwrite=overwrite)
            path = str(target)
    except TradoValidationError as exc:
        return _refused(*exc.errors, warnings=warnings)
    except (OSError, ValueError, RuntimeError) as exc:
        return _refused(str(exc), warnings=warnings)
    return {"ok": True, "kind": kind, "status": status, "path": path, "warnings": warnings, "next": following}
