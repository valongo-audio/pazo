"""Musical invariants of the MIDI the real `pazo-midi` renders for Trado recipes.

A song whose part carries a `recipe` and a style is rendered by Trado's own engine at two separate points of the XY
pad, (0.2, 0.3) and (0.85, 0.85). The files land in /tmp/valongo-e2e-midi/ (removed afterwards) and are parsed back:
not empty, a different pattern at each point, every `note_on` closed by a `note_off` of a length above zero, and
only notes of the map the roles of the style ask for.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from conftest import record_stat

from pazo.builders.trado_state import ROLE_DEFAULTS
from pazo.native_check import check_style_natively
from pazo.smf import read_smf
from pazo.trado_author import validate_trado_asset

OUT_DIR = Path("/tmp/valongo-e2e-midi")
CASAL_TRADO = Path(os.environ.get("PAZO_CASAL_TRADO_DIR") or Path(__file__).resolve().parents[2] / "casal-trado")
POINTS = {"low": (0.2, 0.3), "high": (0.85, 0.85)}
BARS = 4
PPQ_BAR_STEPS = 16

PULSE: dict[str, Any] = {
    "schema": 1, "type": "style", "id": "pulse-test", "name": "Pulse Test",
    "start": {"x": 0.2, "y": 0.25, "pieces": ["kick", "snare", "hihat", "ride"]},
    "anchor": [
        {"id": "low", "x": [0, 0.5], "pattern": {"kick": "|O--- ---- O--- ----|", "snare": "|---- O--- ---- O---|"}},
        {"id": "high", "x": [0.5, 1], "pattern": {"kick": "|O--- ---- O-o- ----|", "snare": "|---- O--- ---- O---|"}},
    ],
    "roles": {
        "hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"}],
        "ride": [{"x": [0, 1], "y": [0.66, 1], "pattern": "|X--- x--- X--- x---|"}],
    },
}

# A new style, as a musician would save it: kick and snare that grow with X, an open hat that needs Y, a rim at the
# low corner and claps at the high one. Its choke group holds, and its hat and open hat never share a step.
NEW_STYLE: dict[str, Any] = {
    "schema": 1, "type": "style", "id": "e2e-new-style", "name": "E2E New Style",
    "start": {"x": 0.2, "y": 0.3, "pieces": ["kick", "snare", "hihat", "rim", "clap"]},
    "choke": [["hat", "hat_open"]],
    "anchor": [
        {"id": "sparse", "x": [0, 0.45], "pattern": {"kick": "|O--- ---- ---- ----|", "snare": "|---- O--- ---- ----|"}},
        {"id": "busy", "x": [0.45, 1], "pattern": {"kick": "|O--- --o- O--- -o--|", "snare": "|---- O--- ---- O--g|"}},
    ],
    "roles": {
        "hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"}],
        "hat_open": [{"x": [0, 1], "y": [0.6, 1], "pattern": "|-x-- -x-- -x-- -x--|"}],
        "rim": [{"x": [0, 0.4], "y": [0, 0.5], "pattern": "|---- ---- ---- O---|"}],
        "clap": [{"x": [0.6, 1], "y": [0.5, 1], "pattern": "|---- O--- ---- O---|"}],
    },
}


def _song(style: dict[str, Any], x: float, y: float) -> dict[str, Any]:
    return {
        "schema": 1, "type": "song", "name": f"E2E {style['id']}", "styles": [style],
        "parts": [{"name": "A", "length": 16 * BARS, "bars": BARS,
                   "recipe": {"style": style["id"], "x": x, "y": y, "seed": 7301}}],
    }


def _roles(style: dict[str, Any]) -> set[str]:
    roles = {r for level in style["anchor"] for r in level["pattern"]}
    roles |= set(style.get("roles", {}))
    return roles


def _expected_notes(style: dict[str, Any]) -> set[int]:
    """The notes of Trado's default map for the roles of the style (`kick_sub` and the like map to 200+: not MIDI notes)."""
    return {ROLE_DEFAULTS[r][0] for r in _roles(style) if r in ROLE_DEFAULTS and ROLE_DEFAULTS[r][0] < 128}


def _render(helpers, song: dict[str, Any], name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    source = OUT_DIR / f"{name}.tradosong"
    source.write_text(json.dumps(song), encoding="utf-8")
    out = OUT_DIR / f"{name}.mid"
    proc = subprocess.run(
        [str(helpers.midi), "render", "--song", str(source), "--out", str(out), "--plugin", "trado", "--bars", str(BARS)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert proc.returncode == 0, f"pazo-midi render failed for {name}: {proc.stdout} {proc.stderr}"
    reply = json.loads(proc.stdout)
    assert reply["status"] == "ok" and reply["bars"] == BARS
    return out


def _notes(path: Path) -> list[tuple[int, int, int, int]]:
    """`(start, length, channel, note)` of every closed note; fails on a note_on never closed or a note_off with no note_on."""
    song = read_smf(path)
    events = sorted(song.events(), key=lambda e: e.tick)
    open_notes: dict[tuple[int, int], list[int]] = {}
    closed: list[tuple[int, int, int, int]] = []
    for event in events:
        key = (event.channel, event.data1)
        if event.kind == 0x90 and event.data2 > 0:
            open_notes.setdefault(key, []).append(event.tick)
        elif event.kind == 0x80 or (event.kind == 0x90 and event.data2 == 0):
            stack = open_notes.get(key)
            assert stack, f"note_off of note {event.data1} at tick {event.tick} with no note_on"
            start = stack.pop(0)
            closed.append((start, event.tick - start, event.channel, event.data1))
    dangling = {k: v for k, v in open_notes.items() if v}
    assert not dangling, f"note_on without note_off: {dangling}"
    return closed


def _pattern(notes: list[tuple[int, int, int, int]], ppq: int) -> frozenset[tuple[int, int]]:
    """`(sixteenth within the loop, note)`: where each note falls, whatever the tick resolution."""
    sixteenth = ppq // 4
    return frozenset((round(start / sixteenth), note) for start, _, _, note in notes)


@pytest.fixture(scope="module", autouse=True)
def _clean_out_dir():
    shutil.rmtree(OUT_DIR, ignore_errors=True)
    yield
    shutil.rmtree(OUT_DIR, ignore_errors=True)


def _styles() -> dict[str, dict[str, Any]]:
    out = {"pulse-test": PULSE, "e2e-new-style": NEW_STYLE}
    factory = CASAL_TRADO / "styles" / "country" / "country-two-step-122.json"
    if factory.is_file():
        out["factory-country-two-step"] = json.loads(factory.read_text(encoding="utf-8"))
    return out


@pytest.mark.parametrize("name", ["pulse-test", "e2e-new-style", "factory-country-two-step"])
def test_two_points_of_the_xy_pad_give_two_valid_patterns(real_helpers, name):
    styles = _styles()
    if name not in styles:
        pytest.skip(f"no casal-trado checkout at {CASAL_TRADO}")
    style = styles[name]
    expected = _expected_notes(style)
    assert expected
    patterns: dict[str, frozenset[tuple[int, int]]] = {}
    stats: dict[str, Any] = {}
    for point, (x, y) in POINTS.items():
        path = _render(real_helpers, _song(style, x, y), f"{name}-{point}")
        assert path.stat().st_size > 0
        song = read_smf(path)
        notes = _notes(path)
        assert notes, f"{name} at {point} rendered no notes"
        assert all(length > 0 for _, length, _, _ in notes), "a note of length zero"
        stray = {n for _, _, _, n in notes} - expected
        assert not stray, f"{name} at {point} plays notes {sorted(stray)} outside its map {sorted(expected)}"
        patterns[point] = _pattern(notes, song.ppq)
        stats[point] = {"notes": len(notes), "distinct_notes": sorted({n for _, _, _, n in notes}), "bytes": path.stat().st_size}
    assert patterns["low"] != patterns["high"], f"{name}: (0.2, 0.3) and (0.85, 0.85) render the same pattern"
    stats["steps_only_in_one_point"] = len(patterns["low"] ^ patterns["high"])
    record_stat(f"midi.{name}", stats)


def test_a_new_style_file_is_valid_for_pazo_and_trado_before_it_is_rendered(real_helpers, tmp_path):
    path = tmp_path / "e2e-new-style.style"
    path.write_text(json.dumps(NEW_STYLE), encoding="utf-8")
    assert check_style_natively(path, "trado").status == "passed"
    assert validate_trado_asset(path) == ("trado-style", [], [])


def test_the_same_point_renders_the_same_midi_twice(real_helpers):
    """The recipe has a seed: the engine is deterministic, or no invariant of the other tests means anything."""
    first = _notes(_render(real_helpers, _song(NEW_STYLE, *POINTS["high"]), "repeat-1"))
    second = _notes(_render(real_helpers, _song(NEW_STYLE, *POINTS["high"]), "repeat-2"))
    assert first == second
