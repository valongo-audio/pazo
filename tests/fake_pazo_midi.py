"""A fake `pazo-midi` executable that follows contract 1 (SPEC §11.1).

`--version`, `render --state --out --bpm --time-sig`, `info --state` and
`info --song --plugin` and `info --style --plugin` print one JSON object and exit 0 ok, 1 input rejected, 2 usage, 3 output I/O, 4 render.
Every call is appended to `<binary>.log` as one JSON line.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any



def write_fake_executable(path: Path, source: str) -> Path:
    """Write Python `source` as a program at `path` and return what to run.

    Windows cannot start a script, so there the program is a `<path>.cmd` launcher next to `<path>.py`.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
        path.chmod(0o755)
        return path
    script = path.with_name(path.name + ".py")
    script.write_text(source, encoding="utf-8")
    launcher = path.with_name(path.name + ".cmd")
    launcher.write_text(f'@echo off\nset PYTHONUTF8=1\n"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    return launcher


_SCRIPT = """\
import json, sys
from pathlib import Path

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
if command == "info" and "--style" in options:
    with open(__file__ + ".log", "a", encoding="utf-8") as log:
        log.write(json.dumps({{"args": args}}) + "\\n")
    if CONFIG["old_style"]:
        fail("usage", "unknown option --style", 2)
    try:
        style = json.loads(Path(options["--style"]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail("invalid_input", str(exc), 1)
    if CONFIG["reject_style"] and CONFIG["reject_style_id"] in (None, style.get("id")):
        fail("invalid_input", CONFIG["reject_style"], 1)
    reply({{"status": "ok", "id": style.get("id", ""), "name": style.get("name", ""),
            "warnings": CONFIG["style_warnings"]}})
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

fail("usage", "render is not supported by this fake", 2)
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
    reject_style: str | None = None,
    reject_style_id: str | None = None,
    old_style: bool = False,
    style_warnings: list[str] | None = None,
) -> Path:
    """Write the fake. Notes are `(beat, beats, channel, key, velocity)`.

    `fail` ("TRADO" or "CASAL") makes calls for that plugin exit 4; `reject_song`
    makes `info --song` reject every song with that message, and `render --state` reject
    every state as "not a valid ... state", as the real helper does with a song its
    plugin refuses. `reject_style` does the same for `info --style` (only for the style with
    `reject_style_id` when given), `old_style` answers it as a `pazo-midi` that predates the
    option does (usage error, exit 2) and `style_warnings` are what an accepted style reports.
    """
    config: dict[str, Any] = {
        "parts": [{"name": n, "bars": b} for n, b in parts or [("Intro", 4), ("Drop", 8)]],
        "TRADO": {"notes": trado_notes or [(0, 0.25, 9, 36, 100)], "messages": []},
        "CASAL": {"notes": casal_notes or [(0, 2, 0, 48, 90)], "messages": casal_messages or []},
        "fail": fail,
        "reject_song": reject_song,
        "reject_style": reject_style,
        "reject_style_id": reject_style_id,
        "old_style": old_style,
        "style_warnings": style_warnings or [],
    }
    return write_fake_executable(path, _SCRIPT.format(config=json.dumps(config)))


def read_calls(path: Path) -> list[dict[str, Any]]:
    if path.suffix == ".cmd":  # the script behind a Windows launcher logs next to itself
        path = path.with_suffix(".py")
    log = Path(f"{path}.log")
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
