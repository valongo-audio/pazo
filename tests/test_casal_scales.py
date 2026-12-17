"""Every Casal scale Pazo accepts has its notes and is listed in the skill."""

from pathlib import Path

from pazo.builders import casal_state

SCHEMA = Path(__file__).resolve().parents[1] / "skills/casal/references/SONG-SCHEMA.md"


def test_every_scale_has_intervals_and_is_in_the_skill():
    assert set(casal_state._SCALE_INTERVALS) == set(casal_state.SCALES)
    listed = SCHEMA.read_text(encoding="utf-8")
    assert [name for name in casal_state.SCALES if f'`"{name}"`' not in listed] == []


def test_a_song_in_any_scale_is_checked_without_failing():
    for scale in casal_state.SCALES:
        song = {"key": {"root": "D", "scale": scale}, "parts": [{"chord": {"cells": [{"degree": 0, "quality": "maj"}]}}]}
        casal_state.casal_scale_warnings(song)
