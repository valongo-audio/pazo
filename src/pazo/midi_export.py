"""Trado and Casal songs to Standard MIDI Files through `pazo-midi render`: the plugin's own engine."""

from __future__ import annotations

import json
import math
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .link import pazo_midi_binary, probe_native_helper
from .runlog import log_helper_run

RENDER_TIMEOUT_S = 60.0
PLUGINS = ("trado", "casal")
_SUFFIX_PLUGIN = {".tradosong": "trado", ".song": "trado", ".casalsong": "casal"}
_TIME_SIG = re.compile(r"(\d+)/(\d+)")
_REPLY_FIELDS = ("bars", "duration_s", "events", "parts")


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "code": code, "error": message}


def _option_errors(bpm: float | None, time_sig: str | None, bars: int | None) -> str | None:
    """The limits `pazo-midi` itself applies, checked here to answer without starting it."""
    if bpm is not None and (isinstance(bpm, bool) or not math.isfinite(bpm) or not 20 <= bpm <= 999):
        return "bpm is a number from 20 to 999"
    if bars is not None and (isinstance(bars, bool) or not isinstance(bars, int) or not 1 <= bars <= 9999):
        return "bars is a whole number from 1 to 9999"
    if time_sig is not None:
        match = _TIME_SIG.fullmatch(time_sig)
        if not match or not 1 <= int(match[1]) <= 32 or int(match[2]) not in (1, 2, 4, 8, 16):
            return "time_sig is N/D, for example 4/4 or 7/8"
    return None


def _song_bpm(source: Path) -> float | None:
    """The tempo the song declares, if `pazo-midi` can use it. Whether the song is valid is for the plug-in to say."""
    try:
        song = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    bpm = song.get("bpm") if isinstance(song, dict) else None
    return bpm if isinstance(bpm, int | float) and _option_errors(bpm, None, None) is None else None


def export_song_midi(
    source_path: str | Path,
    output_path: str | Path,
    *,
    plugin: str | None = None,
    track: str | int | None = None,
    kit_path: str | Path | None = None,
    bpm: float | None = None,
    time_sig: str | None = None,
    bars: int | None = None,
    events_json_path: str | Path | None = None,
    overwrite: bool = False,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Render a `.tradosong` / `.song` / `.casalsong` to `.mid`, optionally with the raw events as JSON.

    `track` picks a Casal track by name or number; `kit_path` applies a Trado note map. Without `bpm`, the
    song's own tempo is used, or 120 if it has none.
    """
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        return _error("invalid_input", f"No such song file: {source}")
    plugin = plugin or _SUFFIX_PLUGIN.get(source.suffix.lower())
    if plugin not in PLUGINS:
        return _error("invalid_input", "Pass plugin='trado' or plugin='casal': the file extension does not tell")
    if plugin == "trado" and track is not None:
        return _error("usage", "track is for Casal songs")
    if plugin == "casal" and kit_path is not None:
        return _error("usage", "kit_path is for Trado songs")
    problem = _option_errors(bpm, time_sig, bars)
    if problem:
        return _error("usage", problem)

    inputs = [source]
    if kit_path is not None:
        kit = Path(kit_path).expanduser().resolve()
        if not kit.is_file():
            return _error("invalid_input", f"No such kit file: {kit}")
        inputs.append(kit)
    outputs = [(Path(output_path).expanduser().resolve(), ".mid")]
    if events_json_path is not None:
        outputs.append((Path(events_json_path).expanduser().resolve(), ".json"))
    for target, suffix in outputs:
        if target.suffix.lower() != suffix:
            return _error("usage", f"Output must end in {suffix}: {target}")
        if target in inputs:
            return _error("usage", f"Output would overwrite an input file: {target}")
        if target.is_dir() or (target.exists() and not overwrite):
            return _error("output_exists", f"Output already exists: {target}")

    binary = pazo_midi_binary(env=env)
    available, reason = probe_native_helper(binary)
    if not available:
        return _error("midi_export_unavailable", f"{reason}. Install Trado & Casal, then run `pazo doctor`.")

    command = [str(binary), "render", "--song", str(source), "--out", str(outputs[0][0]), "--plugin", plugin]
    if track is not None:
        command += ["--track", str(track)]
    if kit_path is not None:
        command += ["--kit", str(inputs[1])]
    if bpm is None:
        bpm = _song_bpm(source)
    if bpm is not None:
        command += ["--bpm", f"{bpm:.6f}".rstrip("0").rstrip(".")]
    if time_sig is not None:
        command += ["--time-sig", time_sig]
    if bars is not None:
        command += ["--bars", str(bars)]
    if events_json_path is not None:
        command += ["--events-json", str(outputs[1][0])]

    started = time.monotonic()
    try:
        proc = subprocess.run(
            command, capture_output=True, encoding="utf-8", errors="replace", timeout=RENDER_TIMEOUT_S,
            check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log_helper_run("pazo-midi", "render", started, error=exc)
        code = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "midi_export_unavailable"
        return _error(code, str(exc))
    log_helper_run("pazo-midi", "render", started, returncode=proc.returncode)

    try:
        reply = json.loads(proc.stdout)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        return _error("render", f"pazo-midi gave no JSON answer (exit {proc.returncode})")
    if proc.returncode != 0 or reply.get("status") != "ok":
        return _error(str(reply.get("code", "render")), str(reply.get("message", f"exit {proc.returncode}")))
    result: dict[str, Any] = {"ok": True, "path": str(outputs[0][0]), "plugin": plugin}
    result.update({key: reply.get(key) for key in _REPLY_FIELDS})
    if events_json_path is not None:
        result["events_json"] = str(outputs[1][0])
    return result
