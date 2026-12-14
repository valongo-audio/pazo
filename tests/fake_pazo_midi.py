"""A fake `pazo-midi` executable that follows contract 1 (SPEC §11.1).

`--version`, `render --state --out --bpm --time-sig`, `info --state` and
`info --song --plugin` print one JSON object and exit 0 ok, 1 input rejected, 2 usage, 3 output I/O, 4 render.
Every call is appended to `<binary>.log` as one JSON line.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT = """\
#!{python}
import json, sys
from pathlib import Path

from pazo.smf import MidiEvent, MidiSong, MidiTrack, tempo_from_bpm, write_smf

CONFIG = json.loads({config!r})


def reply(payload, code=0):
    print(json.dumps(payload))
    sys.exit(code)


def fail(kind, message, code):
    reply({{"status": "error", "code": kind, "message": message}}, code)


args = sys.argv[1:]
if args == ["--version"]:
    reply({{"name": "pazo-midi", "contract": 1, "version": "fake"}})
if not args or args[0] not in ("render", "info") or len(args) % 2 == 0:
    fail("usage", "unknown command", 2)
command, options = args[0], dict(zip(args[1::2], args[2::2]))
if command == "info" and "--song" in options:
    with open(__file__ + ".log", "a", encoding="utf-8") as log:
        log.write(json.dumps({{"args": args}}) + "\\n")
    if CONFIG["reject_song"]:
        fail("invalid_input", CONFIG["reject_song"], 1)
    reply({{"status": "ok", "plugin": options.get("--plugin", "trado"), "parts": CONFIG["parts"]}})
allowed = {{"--state", "--time-sig"}} | ({{"--out", "--bpm"}} if command == "render" else set())
if set(options) - allowed or "--state" not in options:
    fail("usage", "unknown or missing option", 2)
try:
    state = Path(options["--state"]).read_text(encoding="utf-8")
except OSError as exc:
    fail("invalid_input", str(exc), 1)
plugin = "TRADO" if "<TRADO" in state else "CASAL" if "<CASAL" in state else None
if plugin is None:
    fail("invalid_input", "not a Trado or Casal state", 1)
with open(__file__ + ".log", "a", encoding="utf-8") as log:
    log.write(json.dumps({{"args": args, "plugin": plugin, "state": state}}) + "\\n")
if CONFIG["reject_song"] and command == "render":
    fail("invalid_input", "not a valid " + plugin.title() + " state: " + options["--state"], 1)
if CONFIG["fail"] == plugin:
    fail("render", "forced failure", 4)

parts = [dict(part, index=i + 1) for i, part in enumerate(CONFIG["parts"])]
total_bars = sum(part["bars"] for part in parts)
if command == "info":
    reply({{"status": "ok", "plugin": plugin.lower(), "parts": parts,
            "total_bars": total_bars, "channels": [1]}})

numerator, denominator = (int(v) for v in options.get("--time-sig", "4/4").split("/"))
ppq = 960
events = []
for beat, length, channel, key, velocity in CONFIG[plugin]["notes"]:
    events.append(MidiEvent(round(beat * ppq), 0x90 | channel, key, velocity))
    events.append(MidiEvent(round((beat + length) * ppq), 0x80 | channel, key, 0))
for beat, status, data1, data2 in CONFIG[plugin]["messages"]:
    events.append(MidiEvent(round(beat * ppq), status, data1, data2))
end = total_bars * ppq * 4 * numerator // denominator
song = MidiSong(
    tracks=[MidiTrack(plugin.title(), events, end)],
    tempos=[(0, tempo_from_bpm(float(options.get("--bpm", 120))))],
    time_signatures=[(0, numerator, denominator)],
    format=0,
)
try:
    write_smf(options["--out"], song)
except OSError as exc:
    fail("io", str(exc), 3)
reply({{"status": "ok", "out": options["--out"], "bars": total_bars,
        "duration_s": 0.0, "events": len(events), "parts": parts}})
"""


def write_fake_pazo_midi(
    path: Path,
    *,
    parts: list[tuple[str, int]] | None = None,
    trado_notes: list[tuple[float, float, int, int, int]] | None = None,
    casal_notes: list[tuple[float, float, int, int, int]] | None = None,
    casal_messages: list[tuple[float, int, int, int]] | None = None,
    fail: str | None = None,
    reject_song: str | None = None,
) -> Path:
    """Write the fake. Notes are `(beat, beats, channel, key, velocity)`.

    `fail` ("TRADO" or "CASAL") makes calls for that plugin exit 4; `reject_song`
    makes `info --song` reject every song with that message, and `render --state` reject
    every state as "not a valid ... state", as the real helper does with a song its
    plugin refuses.
    """
    config: dict[str, Any] = {
        "parts": [{"name": n, "bars": b} for n, b in parts or [("Intro", 4), ("Drop", 8)]],
        "TRADO": {"notes": trado_notes or [(0, 0.25, 9, 36, 100)], "messages": []},
        "CASAL": {"notes": casal_notes or [(0, 2, 0, 48, 90)], "messages": casal_messages or []},
        "fail": fail,
        "reject_song": reject_song,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _SCRIPT.format(python=sys.executable, config=json.dumps(config)), encoding="utf-8"
    )
    path.chmod(0o755)
    return path


def read_calls(path: Path) -> list[dict[str, Any]]:
    log = Path(f"{path}.log")
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
