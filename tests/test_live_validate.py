"""Limits of the plugin loaders on live payloads (`pazo.live_validate`)."""

from __future__ import annotations

import copy
import unittest
from typing import Any

from pazo.link import validate_live_payload
from pazo.live_ops import apply_ops
from pazo.live_validate import casal_overridden_edits, validate_casal_live, validate_trado_live
from test_live_view import BASS, SESSION, TRADO


def _after(kind: str, payload: Any, path: str, value: Any) -> Any:
    return apply_ops(kind, payload, [{"op": "set", "path": path, "value": value}]).payload


class LiveValidateTest(unittest.TestCase):
    def test_real_fixtures_pass(self) -> None:
        for kind, payload in SESSION.values():
            self.assertEqual(validate_live_payload(kind, payload), [], kind)

    def test_casal_ops_out_of_range_or_unknown(self) -> None:
        for path, value in (
            ("1/lanes/gate/3", 999),
            ("1/lanes/velocity/1", 0),
            ("1/lanes/gate/length", 33),
            ("1/lanes/gate/on", False),
            ("1/lanes/gate/direction", "sideways"),
            ("1/swing", 90),
            ("1/voice/registerLow", 90),
            ("1/voice/voicing", {"name": "Bad", "indices": [0, 0]}),
            ("1/chord/cells", [{"degree": 12}]),
            ("1/chord/shape", "bogus"),
            ("1/bars", 65),
        ):
            errors = validate_live_payload("casal", _after("casal", BASS, path, value))
            self.assertTrue(errors, path)

    def test_casal_whole_payload_names(self) -> None:
        for field, value in (("length", 16), ("voice", {"voicing": "triad"}), ("lanes", {"bogus": {}}),
                             ("lanes", {"gate": {"controller": 1}}), ("lanes", {"gate": {"rate": "x2"}})):
            song = copy.deepcopy(BASS)
            song["tracks"][0]["patterns"][0][field] = value
            self.assertTrue(validate_live_payload("casal", song), value)

    def test_casal_overridden_edits(self) -> None:
        self.assertTrue(casal_overridden_edits(BASS, _after("casal", BASS, "1/scale", "Dorian")))
        self.assertEqual(casal_overridden_edits(BASS, _after("casal", BASS, "1/key/scale", "Dorian")), [])
        locked = copy.deepcopy(BASS)
        first = locked["tracks"][0]["patterns"][0]
        locked["tracks"][0]["voiceLock"] = copy.deepcopy({"pitchA": first["pitchA"], "voice": first["voice"]})
        self.assertEqual(validate_live_payload("casal", locked), [])
        self.assertTrue(casal_overridden_edits(locked, _after("casal", locked, "1/voice/mode", "chord")))
        own = copy.deepcopy(BASS)
        own["tracks"][0]["ownHarmony"] = True
        self.assertTrue(casal_overridden_edits(own, _after("casal", own, "1/chord/stepsPerChord", 8)))

    def test_casal_overridden_edits_batched_with_other_changes(self) -> None:
        locked = copy.deepcopy(BASS)
        first = locked["tracks"][0]["patterns"][0]
        locked["tracks"][0]["voiceLock"] = copy.deepcopy({"pitchA": first["pitchA"], "voice": first["voice"]})
        own = copy.deepcopy(BASS)
        own["tracks"][0]["ownHarmony"] = True
        for song, path, value, other in (
            (locked, "1/voice/mode", "chord", ("1/lanes/gate/10", 1)),
            (own, "1/chord/stepsPerChord", 8, ("1/swing", 55)),
        ):
            after = _after("casal", _after("casal", song, path, value), *other)
            self.assertTrue(casal_overridden_edits(song, after), path)

    def test_trado_ops(self) -> None:
        row = {"steps": "1000"}
        for path, value in (
            ("1/bogus", row),
            ("1/name:A row name far too long", row),
            ("1/kick/vel/1", 200),
            ("1/kick/rep/1", 5),
            ("1/kick/cond/1", 12),
            ("1/kick/ofs/1", -64),
            ("1/groove/flam_ms", 99),
            ("1/name", "A part name longer than 24 bytes"),
        ):
            self.assertTrue(validate_live_payload("trado", _after("trado", TRADO, path, value)), path)
        for path, value in (("1/cowbell", row), ("1/name:Conga", row), ("1/kick/ofs/1", -63)):
            self.assertEqual(validate_live_payload("trado", _after("trado", TRADO, path, value)), [], path)

    def test_trado_whole_payload_keys_and_recipe(self) -> None:
        for field, value in (
            ("swing", 60),
            ("recipe", {"style": "missing"}),
            ("locks", [{}]),
        ):
            song = copy.deepcopy(TRADO)
            song["parts"][0][field] = value
            self.assertTrue(validate_live_payload("trado", song), field)


if __name__ == "__main__":
    unittest.main()


class LiveStylesValidateTest(unittest.TestCase):
    """The styles a song carries are checked whole before a push, by the path of `styles/<id>`."""

    def setUp(self) -> None:
        from live_recipes import casal_song, trado_song

        self.trado = trado_song()
        self.casal = casal_song()

    def test_recipe_songs_pass(self) -> None:
        self.assertEqual(validate_live_payload("trado", self.trado), [])
        self.assertEqual(validate_live_payload("casal", self.casal), [])

    def test_a_trado_style_with_a_bad_content_is_rejected_with_its_path(self) -> None:
        bad = _after("trado", self.trado, "styles/pulse-test", {**self.trado["styles"][0], "start": {"x": 0.5, "y": 0.5, "pieces": ["hat"]}})
        errors = validate_trado_live(bad)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("styles/pulse-test: ") and "unknown piece 'hat'" in errors[0], errors)
        # By the route of a push the song validator speaks first, and it rejects the same style.
        self.assertTrue(any("unknown piece 'hat'" in e for e in validate_live_payload("trado", bad)))

    def test_trado_styles_need_an_id_of_their_own(self) -> None:
        twice = copy.deepcopy(self.trado)
        twice["styles"].append(copy.deepcopy(twice["styles"][0]))
        self.assertEqual(validate_trado_live(twice), ["styles/pulse-test: this id is used by more than one style"])
        for entry in (None, "pulse-test", {"name": "No id"}, {"id": ""}):
            broken = copy.deepcopy(self.trado)
            broken["styles"].append(entry)
            self.assertEqual(validate_trado_live(broken), ["styles[2]: must be an object with a text 'id'"], entry)
        broken = copy.deepcopy(self.trado)
        broken["styles"] = {"pulse-test": {}}
        self.assertEqual(validate_trado_live(broken)[0], "styles: must be a list")

    def test_a_casal_style_with_a_bad_content_is_rejected_with_its_path(self) -> None:
        style = copy.deepcopy(self.casal["tracks"][0]["styles"][0])
        del style["variants"][0]["lanes"]["gate"]
        bad = _after("casal", self.casal, "styles/pulse-bass", style)
        errors = validate_casal_live(bad)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("styles/pulse-bass: ") and "gate" in errors[0], errors)
        self.assertTrue(any("gate" in e for e in validate_live_payload("casal", bad)))

    def test_casal_styles_of_a_song_without_tracks_are_checked_too(self) -> None:
        flat = {"format": "casal-song", "version": 1, "patterns": [{}], "styles": [{"id": "x", "name": "X", "lanes": {}}]}
        errors = validate_casal_live(flat)
        self.assertTrue(errors and all(e.startswith("styles/x: ") for e in errors), errors)
        flat["styles"].append({"id": "x"})
        self.assertIn("styles/x: this id is used by more than one style", validate_casal_live(flat))
        self.assertEqual(validate_casal_live({**flat, "styles": [3]}), ["styles[0]: must be an object with a text 'id'"])

    def test_clearing_a_style_a_pattern_uses_is_rejected_by_name(self) -> None:
        cleared = apply_ops("casal", self.casal, [{"op": "clear", "path": "styles/pulse-bass"}]).payload
        errors = validate_live_payload("casal", cleared)
        self.assertTrue(any("pulse-bass" in e and "not found" in e for e in errors), errors)
