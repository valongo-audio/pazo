"""Pulled Trado and Casal payloads that carry recipes, embedded styles and the steps they generated.

A plugin's Pull holds a part's recipe *and* the rows (Trado) or lanes (Casal) it generated, and a Link
push keeps those as they are: only a part that arrives without them runs its recipe again.
These payloads are what the regression tests start from.
"""

from __future__ import annotations

import copy
from typing import Any

from pazo.builders.trado_state import plan_trado_recipe
from pazo.live_ops import _row_from_cells
from test_live_view import BASS

TRADO_STYLE: dict[str, Any] = {
    "schema": 1,
    "type": "style",
    "id": "pulse-test",
    "name": "Pulse Test",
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


def trado_style(style_id: str, **changes: Any) -> dict[str, Any]:
    style = copy.deepcopy(TRADO_STYLE)
    style.update({"id": style_id, "name": style_id.title(), **changes})
    return style


def trado_rows(song: dict[str, Any], position: int) -> list[dict[str, Any]]:
    """The rows the recipe of part `position` generates: what a plugin writes into its Pull."""
    part = song["parts"][position - 1]
    style = next(s for s in song["styles"] if s["id"] == part["recipe"]["style"])
    return [_row_from_cells(role, cells) for role, cells in plan_trado_recipe(style, part).items()]


def trado_song(*, locks: list[str] | None = None) -> dict[str, Any]:
    """Two recipe parts, each with its own style and the rows of its recipe (`x` 0.2, the low anchor)."""
    song: dict[str, Any] = {
        "schema": 1,
        "type": "song",
        "name": "Recipe Song",
        "styles": [trado_style("pulse-test"), trado_style("second-test")],
        "parts": [
            {
                "name": "Bajada",
                "length": 32,
                "bars": 2,
                "recipe": {"style": style, "x": 0.2, "y": 0.8, "seed": 7301},
            }
            for style in ("pulse-test", "second-test")
        ],
    }
    song["parts"][1]["name"] = "Subida"
    for position, part in enumerate(song["parts"], 1):
        part["rows"] = trado_rows(song, position)
    if locks:
        song["parts"][0]["locks"] = list(locks)
    return song


CASAL_STYLE: dict[str, Any] = {
    "id": "pulse-bass",
    "name": "Pulse Bass",
    "rate": "1/8",
    "kind": "bass",
    "energy": 3,
    "tags": ["bass", "pulse"],
    "variants": [
        {
            "name": "Anchor",
            "voice": "mono",
            "pitchA": "chord",
            "lanes": {
                "gate": {"length": 8, "steps": [1, 1, 1, 1, 1, 1, 1, 1], "weights": [100, 30, 80, 20, 100, 30, 80, 50]},
                "pitchA": {"length": 8, "steps": [0, 0, 0, 0, 0, 0, 0, 2]},
                "octave": {"length": 1, "steps": [1]},
                "velocity": {"length": 4, "steps": [96, 80, 88, 76]},
            },
        }
    ],
}


def casal_song(*, locked_lane: str | None = None) -> dict[str, Any]:
    """The pulled Bass instance with the recipes `pulse-bass` on its first two parts (the lanes stay as pulled)."""
    song = copy.deepcopy(BASS)
    track = song["tracks"][0]
    track["styles"] = [copy.deepcopy(CASAL_STYLE), {**copy.deepcopy(CASAL_STYLE), "id": "second-bass", "name": "Second"}]
    for index, style in enumerate(("pulse-bass", "second-bass")):
        track["patterns"][index]["recipe"] = {"style": style, "seed": 1, "x": 40, "y": 50}
    if locked_lane:
        track["patterns"][0]["lanes"][locked_lane]["locks"] = [0, 2]
    return song
