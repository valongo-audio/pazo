"""Edits by path and the whole-payload guard (`pazo.live_ops`) on the real pulled fixtures."""

from __future__ import annotations

import copy
import json
import unittest
import xml.etree.ElementTree as ET
from typing import Any

from pazo.link import validate_live_payload
from pazo.live_ops import MAX_CHANGES, LiveOpError, WouldClearError, apply_ops, check_whole_payload, would_clear
from pazo.live_view import LivePathError, casal_empty_lane, casal_patterns, find_style, part_detail, resolve_path, summarize
from live_recipes import CASAL_STYLE, casal_song, trado_rows, trado_song, trado_style
from test_live_view import BASS, REZA, SESSION, TRADO

CHORDS = SESSION["1000000000000003"][1]


def _set(path: str, value: Any) -> dict[str, Any]:
    return {"op": "set", "path": path, "value": value}


def _copy(source: str, path: str) -> dict[str, Any]:
    return {"op": "copy", "from": source, "path": path}


def _clear(path: str) -> dict[str, Any]:
    return {"op": "clear", "path": path}


def _xml(payload: str) -> list[tuple[str, list[tuple[str, str]]]]:
    return [(e.tag, list(e.attrib.items())) for e in ET.fromstring(payload).iter()]


class CasalOpsTest(unittest.TestCase):
    def test_a_set_changes_only_its_path(self) -> None:
        before = copy.deepcopy(BASS)
        old = resolve_path("casal", BASS, "2/lanes/gate/3")
        result = apply_ops("casal", BASS, [_set("2/lanes/gate/3", old + 1)])
        self.assertEqual(BASS, before)
        expected = copy.deepcopy(BASS)
        casal_patterns(expected)[1]["lanes"]["gate"]["steps"][2] = old + 1
        self.assertEqual(json.loads(json.dumps(result.payload)), expected)
        self.assertEqual(result.changes, [{"path": "2/lanes/gate/3", "before": old, "after": old + 1}])
        self.assertEqual((result.change_count, result.revealed, result.touched), (1, [], ["2"]))
        self.assertEqual(result.warnings, [])

    def test_fields_of_the_song_part_and_the_pattern(self) -> None:
        result = apply_ops("casal", BASS, [_set("2/chord/cells/1/degree", 3), _set("2/voice/registerLow", 60)])
        self.assertEqual(result.payload["parts"][1]["chord"]["cells"][0]["degree"], 3)
        self.assertEqual(casal_patterns(result.payload)[1]["voice"]["registerLow"], 60)
        self.assertEqual([c["path"] for c in result.changes], ["2/chord/cells/1/degree", "2/voice/registerLow"])

    def test_view_and_detail_values_set_back_change_nothing(self) -> None:
        for payload in (BASS, CHORDS):
            for entry in (part_detail("casal", payload, 1), summarize("casal", payload)["parts"][0]):
                result = apply_ops("casal", payload, [_set("1", entry)])
                self.assertEqual(result.payload, payload)
                self.assertEqual(result.change_count, 0)

    def test_copy_and_clear(self) -> None:
        copied = apply_ops("casal", BASS, [_copy("1", "2")])
        self.assertEqual(resolve_path("casal", copied.payload, "2"), resolve_path("casal", BASS, "1"))
        self.assertEqual(copied.payload["parts"][0], BASS["parts"][0])
        lane = apply_ops("casal", BASS, [_copy("1/lanes/gate", "2/lanes/cc1")]).payload
        self.assertEqual(resolve_path("casal", lane, "2/lanes/cc1/steps"), resolve_path("casal", BASS, "1/lanes/gate/steps"))
        self.assertEqual(resolve_path("casal", lane, "2/lanes/cc1/rate"), "x1")
        cleared = apply_ops("casal", BASS, [_clear("1")])
        self.assertEqual(casal_patterns(cleared.payload)[0]["lanes"], casal_patterns(BASS)[5]["lanes"])
        self.assertEqual(cleared.payload["parts"], BASS["parts"])
        both = apply_ops("casal", BASS, [_clear("1"), _clear("2")])
        self.assertGreater(both.change_count, MAX_CHANGES)
        self.assertEqual(len(both.changes), MAX_CHANGES)
        one = apply_ops("casal", BASS, [_clear("1/lanes/gate")]).payload
        self.assertEqual(resolve_path("casal", one, "1/lanes/gate"), casal_empty_lane("gate"))

    def test_a_longer_length_reveals_old_steps(self) -> None:
        hidden = apply_ops("casal", BASS, [_set("1/lanes/gate/20", 1)])
        self.assertEqual(hidden.revealed, [])
        result = apply_ops("casal", hidden.payload, [_set("1/lanes/gate/length", 32)])
        self.assertEqual(result.revealed, [{"path": "1/lanes/gate", "steps": [20]}])
        rewritten = apply_ops("casal", hidden.payload, [_set("1/lanes/gate/length", 32), _set("1/lanes/gate/20", 0)])
        self.assertEqual(rewritten.revealed, [])
        # A short step list keeps the tail, so a lane replaced with a longer length reveals it too.
        lane = {"length": 32, "steps": [1] * 16}
        self.assertEqual(apply_ops("casal", hidden.payload, [_set("1/lanes/gate", lane)]).revealed, result.revealed)

    def test_only_step_writes_past_the_final_lane_length_warn(self) -> None:
        path = "2/lanes/gate"
        payload = copy.deepcopy(BASS)
        lane = casal_patterns(payload)[1]["lanes"]["gate"]
        lane.update(length=16, steps=[0] * 17 + [1] + [0] * 14)

        result = apply_ops("casal", payload, [_set(f"{path}/16", 1), _set(f"{path}/17", 1)])
        self.assertEqual(result.warnings, [{
            "code": "inaudible_steps",
            "path": path,
            "steps": [17],
            "length": 16,
            "message": f"{path}: stored steps beyond lane length 16 are inaudible (17).",
        }])
        self.assertEqual(resolve_path("casal", result.payload, f"{path}/steps")[15:18], [1, 1, 1])
        self.assertEqual(lane["steps"][15:18], [0, 0, 1])

        widened = apply_ops("casal", payload, [_set(f"{path}/17", 1), _set(f"{path}/length", 17)])
        self.assertEqual(widened.warnings, [])
        bulk = apply_ops("casal", payload, [_set(f"{path}/steps", [0] * 16 + [1])])
        self.assertEqual(bulk.warnings, result.warnings)

        moved = apply_ops("casal", payload, [_set(f"{path}/17", 1), {"op": "remove_part", "path": "1"}])
        self.assertEqual([(w["path"], w["steps"]) for w in moved.warnings], [("1/lanes/gate", [17])])

    def test_tracks_active_is_not_a_change(self) -> None:
        playing = copy.deepcopy(BASS)
        playing["tracks"][0]["active"] = 2
        self.assertEqual(would_clear("casal", BASS, playing), [])
        result = apply_ops("casal", playing, [_set("1/swing", 50)])
        self.assertEqual(result.payload["tracks"][0]["active"], 2)
        self.assertEqual([c["path"] for c in result.changes], ["1/swing"])

    def test_bad_ops(self) -> None:
        for path in ("voice/0", "33", "1/nope", "1/lanes/nope", "1/lanes/gate/rate", "3/name", "1/kick/3"):
            with self.subTest(path), self.assertRaises(LivePathError):
                apply_ops("casal", BASS, [_set(path, 1)])
        bad = [
            _set("1/swing", "fast"), _set("1/lanes/gate/3", "x"), _set("1/lanes/gate", {"length": 16}),
            _set("1", {"name": "A"}), _set("3", {"lanes": {}}), _copy("1", "3"), _copy("1/lanes/gate", "2"),
            _copy("1/chord", "2/chord"), _clear("1/swing"), _clear("1/lanes/gate/3"),
            {"op": "move", "path": "1"}, {"op": "set", "path": "1/swing"},
        ]
        for op in bad:
            with self.subTest(op), self.assertRaises(LiveOpError):
                apply_ops("casal", BASS, [op])
        with self.assertRaisesRegex(LivePathError, "op 2"):
            apply_ops("casal", BASS, [_set("1/swing", 50), _set("1/nope", 1)])
        for kind, ops in (("vital", [_clear("1")]), ("casal", [])):
            with self.assertRaises(ValueError):
                apply_ops(kind, BASS, ops)


class TradoOpsTest(unittest.TestCase):
    def test_a_step_changes_only_its_path(self) -> None:
        result = apply_ops("trado", TRADO, [_set("1/kick/2", 1)])
        expected = copy.deepcopy(TRADO)
        row = expected["parts"][0]["rows"][0]
        row["steps"] = row["steps"][0] + "1" + row["steps"][2:]
        self.assertEqual(result.payload, expected)
        self.assertEqual(result.changes, [{"path": "1/kick/2", "before": 0, "after": 1}])
        velocity = apply_ops("trado", TRADO, [_set("1/kick/vel/1", 90)])
        self.assertEqual([c["path"] for c in velocity.changes], ["1/kick/vel/1"])

    def test_setting_a_missing_row_creates_it(self) -> None:
        result = apply_ops("trado", TRADO, [_set("1/ride", {"steps": "1010"})])
        row = resolve_path("trado", result.payload, "1/ride")
        self.assertEqual(row["steps"], "1010" + "0" * 60)
        self.assertEqual(row["vel"], " ".join(["100"] * 64))
        self.assertEqual(set(row), set(TRADO["parts"][0]["rows"][0]))
        self.assertEqual([r["instrument"] for r in result.payload["parts"][0]["rows"]], ["kick", "clap", "hat", "ride"])
        self.assertEqual([c["path"] for c in result.changes], ["1/ride/1", "1/ride/3"])
        for op in (_set("1/ride/3", 1), _set("1/ride/vel", [90]), _clear("1/ride"), _copy("1/ride", "1/kick")):
            with self.subTest(op), self.assertRaises(LivePathError):
                apply_ops("trado", TRADO, [op])

    def test_view_and_detail_values_set_back_change_nothing(self) -> None:
        for entry in (part_detail("trado", TRADO, 2), summarize("trado", TRADO)["parts"][1]):
            result = apply_ops("trado", TRADO, [_set("2", entry)])
            self.assertEqual(result.payload, TRADO)

    def test_copy_and_clear(self) -> None:
        part = apply_ops("trado", TRADO, [_copy("1", "2")]).payload
        self.assertEqual(part["parts"][1], TRADO["parts"][0])
        row = apply_ops("trado", TRADO, [_copy("1/kick", "2/ride")]).payload
        self.assertEqual(resolve_path("trado", row, "2/ride/steps"), resolve_path("trado", TRADO, "1/kick/steps"))
        cleared = apply_ops("trado", TRADO, [_clear("1/kick"), _clear("2")]).payload
        self.assertNotIn("1", resolve_path("trado", cleared, "1/kick/steps"))
        self.assertEqual(cleared["parts"][1]["rows"], [])
        self.assertEqual(cleared["parts"][1]["name"], "B")

    def test_a_longer_part_reveals_old_hits(self) -> None:
        hidden = apply_ops("trado", TRADO, [_set("1/kick/20", 1)]).payload
        result = apply_ops("trado", hidden, [_set("1/length", 32)])
        self.assertEqual(result.revealed, [{"path": "1/kick", "steps": [20]}])

    def test_bad_values(self) -> None:
        for op in (_set("1/kick/1", 2), _set("1/kick/steps", "12"), _set("1/ride", {"vel": "90"}),
                   _set("1/length", "16"), _set("1/ride", {"instrument": "kick", "steps": "1"})):
            with self.subTest(op), self.assertRaises(LiveOpError):
                apply_ops("trado", TRADO, [op])
        with self.assertRaises(LivePathError):
            apply_ops("trado", TRADO, [_set("3/name", "C")])


class RezaOpsTest(unittest.TestCase):
    def test_a_set_changes_only_its_attribute_and_keeps_the_order(self) -> None:
        result = apply_ops("reza", REZA, [_set("voice/3/tune", -2)])
        expected = _xml(REZA)
        got = _xml(result.payload)
        differing = [(a, b) for a, b in zip(expected, got) if a != b]
        self.assertEqual(len(got), len(expected))
        self.assertEqual(len(differing), 1)
        (_, old), (_, new) = differing[0]
        self.assertEqual([k for k, _ in old], [k for k, _ in new])
        self.assertEqual([k for (k, a), (_, b) in zip(old, new) if a != b], ["tune"])
        self.assertEqual((result.change_count, result.changes[0]["after"], result.touched), (1, -2, ["voice/3"]))

    def test_whole_voice_and_copy(self) -> None:
        view = summarize("reza", REZA)["voices"][2]
        self.assertEqual(apply_ops("reza", REZA, [_set("voice/2", view)]).change_count, 0)
        copied = apply_ops("reza", REZA, [_copy("voice/0", "voice/5")]).payload
        source, target = (resolve_path("reza", copied, f"voice/{i}") for i in (0, 5))
        kept = {k: resolve_path("reza", REZA, f"voice/5/{k}") for k in ("index", "midiNote", "outputBus")}
        self.assertEqual({**source, **kept}, target)

    def test_the_declaration_is_kept(self) -> None:
        payload = '<?xml version="1.0" encoding="UTF-8"?>\n' + REZA
        result = apply_ops("reza", payload, [_set("master/master_vol", -3)])
        self.assertTrue(result.payload.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<REZA'))

    def test_bad_ops(self) -> None:
        for op in (_set("voice/0/nope", 1), _set("1/kick", 1)):
            with self.subTest(op), self.assertRaises(LivePathError):
                apply_ops("reza", REZA, [op])
        for op in (_clear("voice/0"), _set("voice/0/tune", "high"), _set("voice/0/index", 4),
                   _copy("voice/0", "master"), _copy("voice/0/tune", "voice/1/tune")):
            with self.subTest(op), self.assertRaises(LiveOpError):
                apply_ops("reza", REZA, [op])


class WouldClearTest(unittest.TestCase):
    def test_an_unchanged_or_edited_payload_passes(self) -> None:
        for kind, payload in SESSION.values():
            check_whole_payload(kind, payload, copy.deepcopy(payload))
        check_whole_payload("casal", BASS, apply_ops("casal", BASS, [_set("1/lanes/gate/1", 0)]).payload)

    def test_casal_trimmed_to_the_used_patterns(self) -> None:
        trimmed = copy.deepcopy(BASS)
        del casal_patterns(trimmed)[2:]
        with self.assertRaises(WouldClearError) as caught:
            check_whole_payload("casal", BASS, trimmed)
        self.assertEqual(caught.exception.paths, [str(n) for n in range(3, 33)])
        self.assertEqual(caught.exception.code, "would_clear")
        check_whole_payload("casal", BASS, trimmed, replace_all=True)

    def test_casal_lost_content(self) -> None:
        self.assertEqual(would_clear("casal", BASS, apply_ops("casal", BASS, [_clear("2")]).payload), ["2"])
        short = copy.deepcopy(BASS)
        del short["parts"][1]
        self.assertEqual(would_clear("casal", BASS, short), ["2"])
        lane = copy.deepcopy(BASS)
        del casal_patterns(lane)[0]["lanes"]["gate"]
        self.assertEqual(would_clear("casal", BASS, lane), ["1/lanes/gate"])

    def test_trado_and_reza(self) -> None:
        trado = copy.deepcopy(TRADO)
        del trado["parts"][0]["rows"][1]
        self.assertEqual(would_clear("trado", TRADO, trado), ["1/clap"])
        del trado["parts"][1]
        self.assertEqual(would_clear("trado", TRADO, trado), ["1/clap", "2"])
        root = ET.fromstring(REZA)
        root.remove(root.findall("VOICE")[4])
        del root.find("MASTER").attrib["master_vol"]
        self.assertEqual(would_clear("reza", REZA, ET.tostring(root, encoding="unicode")), ["master", "voice/4"])



class ReviewFixesOpsTest(unittest.TestCase):
    """Regressions found reviewing live read and edit."""

    def test_a_voice_copy_keeps_the_target_note_and_output(self) -> None:
        kit = apply_ops("reza", REZA, [_set("voice/1/outputBus", 3)]).payload
        before = resolve_path("reza", kit, "voice/1")
        after = resolve_path("reza", apply_ops("reza", kit, [_copy("voice/0", "voice/1")]).payload, "voice/1")
        self.assertEqual((after["midiNote"], after["outputBus"]), (before["midiNote"], "3"))
        self.assertEqual(after["tune"], resolve_path("reza", kit, "voice/0/tune"))

    def test_casal_creates_the_optional_keys_the_plugin_omits(self) -> None:
        song = copy.deepcopy(BASS)
        for key in ("name", "bars", "chord", "key"):
            song["parts"][1].pop(key, None)
        casal_patterns(song)[1].pop("chord", None)
        key = {"root": "C", "scale": "Dorian"}
        result = apply_ops("casal", song, [_set("2/name", "Drop"), _set("2/bars", 8), _set("2/key", key)])
        self.assertEqual(result.payload["parts"][1], {"name": "Drop", "bars": 8, "key": key})
        self.assertNotIn("name", casal_patterns(result.payload)[1])
        self.assertEqual([c["path"] for c in result.changes], ["2/name", "2/bars", "2/key"])
        self.assertEqual(validate_live_payload("casal", result.payload), [])

        lanes = part_detail("casal", song, 2)["lanes"]
        whole = apply_ops("casal", song, [_set("2", {"name": "Drop", "bars": 8, "lanes": lanes})]).payload
        self.assertEqual((whole["parts"][1], "bars" in casal_patterns(whole)[1]), ({"name": "Drop", "bars": 8}, False))

        stepped = apply_ops("casal", BASS, [_set("2/chord/cells/1/steps", 4)]).payload
        self.assertEqual(stepped["parts"][1]["chord"]["cells"][0]["steps"], 4)

        song["parts"][1] = {}  # a part the plugin wrote nothing for is still a part of the song
        self.assertEqual(apply_ops("casal", song, [_set("2/bars", 2)]).payload["parts"][1], {"bars": 2})
        with self.assertRaises(LivePathError):
            apply_ops("casal", BASS, [_set("2/bogus", 1)])

    def test_trado_creates_the_optional_keys_the_plugin_omits(self) -> None:
        song = copy.deepcopy(TRADO)
        for key in ("name", "bars", "groove"):
            song["parts"][0].pop(key, None)
        result = apply_ops(
            "trado",
            song,
            [_set("1/name", "A"), _set("1/bars", 4), _set("1/groove/swing", 60), _set("1/fillsWheel", 0.5), _set("1/locks", ["kick"])],
        )
        part = result.payload["parts"][0]
        self.assertEqual(
            [part[k] for k in ("name", "bars", "groove", "fillsWheel", "locks")], ["A", 4, {"swing": 60}, 0.5, ["kick"]]
        )
        self.assertEqual(validate_live_payload("trado", result.payload), [])
        rows = part_detail("trado", song, 1)["rows"]
        whole = apply_ops("trado", song, [_set("1", {"bars": 2, "groove": {"swing": 55}, "rows": rows})]).payload
        self.assertEqual((whole["parts"][0]["bars"], whole["parts"][0]["groove"]), (2, {"swing": 55}))
        for path, value in (("1/groove/bogus", 1), ("1/groove/swing", 99), ("1/bars", 65), ("1/fillsWheel", 2)):
            with self.subTest(path):
                self.assertTrue(validate_live_payload("trado", apply_ops("trado", song, [_set(path, value)]).payload))

    def test_casal_cc_controller_and_locks(self) -> None:
        steps = [5] * 16
        lane = {"length": 16, "on": True, "controller": 74, "steps": steps, "locks": [0, 3]}
        set_up = apply_ops("casal", BASS, [_set("1/lanes/cc1", lane)]).payload
        self.assertEqual(validate_live_payload("casal", set_up), [])
        self.assertEqual(apply_ops("casal", set_up, [_set("1", part_detail("casal", set_up, 1))]).change_count, 0)
        added = apply_ops("casal", BASS, [_set("1/lanes/cc2/controller", 71), _set("1/lanes/gate/locks", [1])]).payload
        self.assertEqual(resolve_path("casal", added, "1/lanes/cc2/controller"), 71)
        self.assertEqual(resolve_path("casal", added, "1/lanes/gate/locks"), [1])

        for op in (_clear("1/lanes/cc1"), _clear("1"), _set("1", {"lanes": {}}), _copy("1/lanes/gate", "1/lanes/cc1")):
            with self.subTest(op):
                got = resolve_path("casal", apply_ops("casal", set_up, [op]).payload, "1/lanes/cc1")
                self.assertEqual(got["controller"], 74)
                self.assertNotIn("locks", got)
        replaced = apply_ops("casal", set_up, [_set("1/lanes/cc1", {"steps": steps})]).payload
        self.assertEqual(resolve_path("casal", replaced, "1/lanes/cc1/controller"), 74)
        onto_gate = apply_ops("casal", set_up, [_copy("1/lanes/cc1", "2/lanes/cc2")]).payload
        self.assertEqual(resolve_path("casal", onto_gate, "2/lanes/cc2/controller"), 74)
        plain = apply_ops("casal", set_up, [_copy("1/lanes/cc1", "1/lanes/hold")]).payload
        self.assertNotIn("controller", resolve_path("casal", plain, "1/lanes/hold"))

    def test_a_float_length_is_an_invalid_value(self) -> None:
        lane = {"length": 32.0, "steps": [1] * 16}
        for kind, payload, op in (
            ("casal", BASS, _set("1/lanes/gate/length", 32.0)),
            ("casal", BASS, _set("1/lanes/gate/length", 12.5)),
            ("casal", BASS, _set("1/lanes/gate", lane)),
            ("trado", TRADO, _set("1/length", 32.0)),
        ):
            with self.subTest(op), self.assertRaises(LiveOpError):
                apply_ops(kind, payload, [op])
        song = copy.deepcopy(BASS)
        casal_patterns(song)[0]["lanes"]["gate"]["length"] = 16.0
        self.assertTrue(validate_live_payload("casal", song))

    def test_would_clear_flags_a_silenced_gate(self) -> None:
        song = copy.deepcopy(BASS)
        casal_patterns(song)[0]["lanes"]["pitchA"]["steps"][0] = 3
        silent = copy.deepcopy(song)
        casal_patterns(silent)[0]["lanes"]["gate"]["steps"] = [0] * 32
        self.assertEqual(would_clear("casal", song, silent), ["1"])
        casal_patterns(silent)[0]["recipe"] = {"style": "x"}
        self.assertEqual(would_clear("casal", song, silent), [])

    def test_trado_locks_and_fills_wheel_are_addressable(self) -> None:
        song = copy.deepcopy(TRADO)
        song["parts"][0].update({"locks": ["kick"], "fillsWheel": 0.25})
        self.assertEqual(resolve_path("trado", song, "1/locks/1"), "kick")
        result = apply_ops("trado", song, [_set("1/fillsWheel", 0.75), _set("1/locks/1", "snare")]).payload
        self.assertEqual((result["parts"][0]["fillsWheel"], result["parts"][0]["locks"]), (0.75, ["snare"]))


if __name__ == "__main__":
    unittest.main()


# --- recipes and embedded styles -------------------------
# A pulled part carries its recipe and the steps it generated, and the plugin keeps those steps as they
# are: a recipe that changes by Link is a silent no-op unless the steps leave with the batch.


def _rows(part: dict[str, Any]) -> dict[str, str]:
    return {row["instrument"]: row["steps"] for row in part.get("rows") or []}


class TradoRecipeOpsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.song = trado_song()

    def test_a_new_recipe_drops_the_old_rows_for_the_plugin_to_regenerate(self) -> None:
        for path, value in (("1/recipe/x", 0.9), ("1/recipe/y", 0.3), ("1/recipe/seed", 99), ("1/recipe/style", "second-test"),
                            ("1/recipe", {"style": "pulse-test", "x": 0.9, "y": 0.8, "seed": 7301}), ("1/fillsWheel", 0.5)):
            with self.subTest(path):
                result = apply_ops("trado", self.song, [_set(path, value)])
                self.assertNotIn("rows", result.payload["parts"][0])
                self.assertEqual(result.payload["parts"][1], self.song["parts"][1])
                self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])
                self.assertEqual(result.touched, ["1"])
                self.assertEqual(validate_live_payload("trado", result.payload), [])
                # The report shows what the batch edited, not every step the plugin will rewrite.
                self.assertEqual(len(result.changes), 1)
                self.assertTrue(result.changes[0]["path"].startswith("1/"))
                self.assertFalse(result.changes[0]["path"].startswith(("1/kick", "1/hat")))

    def test_the_bajada_case_changes_one_field_and_nothing_else_is_reported(self) -> None:
        result = apply_ops("trado", self.song, [_set("1/recipe/x", 0.9)])
        self.assertEqual(result.changes, [{"path": "1/recipe/x", "before": 0.2, "after": 0.9}])
        self.assertEqual({k: v for k, v in result.payload["parts"][0].items() if k != "recipe"},
                         {k: v for k, v in self.song["parts"][0].items() if k not in ("recipe", "rows")})

    def test_a_batch_that_edits_the_steps_of_the_part_keeps_its_rows(self) -> None:
        for edit in (_set("1/kick/2", 1), _set("1/ride", {"steps": "1010"}), _clear("1/hat"),
                     _set("1", {**part_detail("trado", self.song, 1)}), _copy("2", "1")):
            with self.subTest(edit):
                result = apply_ops("trado", self.song, [_set("1/recipe/x", 0.9), edit])
                self.assertEqual(result.regenerated, [])
                self.assertIn("rows", result.payload["parts"][0])

    def test_steps_edited_in_another_part_do_not_stop_the_regeneration(self) -> None:
        result = apply_ops("trado", self.song, [_set("1/recipe/x", 0.9), _set("2/kick/2", 1)])
        self.assertNotIn("rows", result.payload["parts"][0])
        self.assertEqual(_rows(result.payload["parts"][1])["kick"][1], "1")
        self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])

    def test_a_recipe_set_to_what_it_already_is_regenerates_nothing(self) -> None:
        # The rows of a pulled part may hold what the user did by hand since the recipe ran.
        recipe = copy.deepcopy(self.song["parts"][0]["recipe"])
        result = apply_ops("trado", self.song, [_set("1/recipe/x", 0.2), _set("1/recipe", recipe), _set("2/name", "Renamed")])
        self.assertEqual(result.regenerated, [])
        self.assertEqual(result.payload["parts"][0], self.song["parts"][0])

    def test_fields_that_are_not_the_recipe_leave_the_rows_alone(self) -> None:
        result = apply_ops("trado", self.song, [_set("1/name", "A"), _set("1/groove", {"swing": 60}), _set("1/locks", ["kick"])])
        self.assertEqual((result.regenerated, _rows(result.payload["parts"][0])), ([], _rows(self.song["parts"][0])))

    def test_a_part_with_locks_is_rewritten_around_them(self) -> None:
        song = trado_song(locks=["hat"])
        hat = next(r for r in song["parts"][0]["rows"] if r["instrument"] == "hat")
        hat["steps"] = "1" + hat["steps"][1:]  # played by hand since the recipe ran, and locked
        before = copy.deepcopy(song)
        result = apply_ops("trado", song, [_set("1/recipe/x", 0.9)])
        part = result.payload["parts"][0]
        self.assertEqual(song, before)
        self.assertEqual(result.regenerated, [{"path": "1", "by": "pazo", "kept": ["hat"]}])
        self.assertEqual(part["locks"], ["hat"])
        self.assertEqual(next(r for r in part["rows"] if r["instrument"] == "hat"), hat)
        fresh = {r["instrument"]: r for r in trado_rows({**song, "parts": [{**part, "rows": []}, *song["parts"][1:]]}, 1)}
        for row in part["rows"]:
            if row["instrument"] != "hat":
                self.assertEqual(row, fresh[row["instrument"]])
        self.assertNotEqual(_rows(part)["kick"], _rows(song["parts"][0])["kick"])  # the pad's X moved the kick
        self.assertEqual(sorted(_rows(part)), sorted(["hat", *(i for i in fresh if i != "hat")]))
        self.assertEqual(validate_live_payload("trado", result.payload), [])

    def test_locks_freed_in_the_same_batch_leave_it_to_the_plugin(self) -> None:
        result = apply_ops("trado", trado_song(locks=["hat"]), [_set("1/locks", []), _set("1/recipe/x", 0.9)])
        self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertNotIn("rows", result.payload["parts"][0])

    def test_an_unknown_style_is_left_to_the_validators(self) -> None:
        song = trado_song(locks=["hat"])
        result = apply_ops("trado", song, [_set("1/recipe/style", "nowhere")])
        self.assertEqual(result.payload["parts"][0]["rows"], song["parts"][0]["rows"])
        self.assertTrue(validate_live_payload("trado", result.payload))

    def test_positions_follow_added_and_removed_parts(self) -> None:
        moved = apply_ops("trado", self.song, [_set("2/recipe/x", 0.9), {"op": "remove_part", "path": "1"}])
        self.assertEqual(moved.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertNotIn("rows", moved.payload["parts"][0])
        self.assertEqual(moved.touched, ["1"])
        added = apply_ops("trado", self.song, [_set("1/recipe/x", 0.9), {"op": "add_part", "from": "1"}])
        self.assertEqual([p["path"] for p in added.regenerated], ["1", "3"])
        self.assertTrue(all("rows" not in added.payload["parts"][i] for i in (0, 2)))
        self.assertIn("rows", added.payload["parts"][1])


class TradoStyleOpsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.song = trado_song()

    def test_replacing_a_style_regenerates_the_parts_that_use_it(self) -> None:
        richer = trado_style("pulse-test", anchor=[{"id": "all", "x": [0, 1], "pattern": {
            "kick": "|O-o- O-o- O-o- O-o-|", "snare": "|---- O--- ---- O---|"}}])
        result = apply_ops("trado", self.song, [_set("styles/pulse-test", richer)])
        self.assertEqual(find_style("trado", result.payload, "pulse-test"), richer)
        self.assertEqual(find_style("trado", result.payload, "second-test"), self.song["styles"][1])
        self.assertNotIn("rows", result.payload["parts"][0])
        self.assertEqual(result.payload["parts"][1], self.song["parts"][1])
        self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertEqual(result.touched, ["styles/pulse-test", "1"])
        self.assertEqual([c["path"] for c in result.changes], ["styles/pulse-test"])
        self.assertEqual(validate_live_payload("trado", result.payload), [])

    def test_a_style_for_a_part_whose_steps_the_batch_writes_keeps_them(self) -> None:
        result = apply_ops("trado", self.song, [_set("styles/pulse-test", trado_style("pulse-test", name="Renamed")), _set("1/kick/2", 1)])
        self.assertEqual(result.regenerated, [])
        self.assertIn("rows", result.payload["parts"][0])

    def test_a_new_style_is_added_and_nothing_is_regenerated(self) -> None:
        style = trado_style("fresh-one")
        result = apply_ops("trado", self.song, [_set("styles/fresh-one", style)])
        self.assertEqual([s["id"] for s in result.payload["styles"]], ["pulse-test", "second-test", "fresh-one"])
        self.assertEqual((result.regenerated, result.payload["parts"]), ([], self.song["parts"]))
        # A style is long: the change keeps only how many fields it has.
        self.assertEqual(result.changes, [{"path": "styles/fresh-one", "before": None, "after": {"fields": len(style)}}])
        # ... and a part can be pointed at it in the same batch: that part runs its recipe again.
        pointed = apply_ops("trado", self.song, [_set("styles/fresh-one", style), _set("2/recipe/style", "fresh-one")])
        self.assertEqual(pointed.regenerated, [{"path": "2", "by": "plugin"}])
        self.assertEqual(validate_live_payload("trado", pointed.payload), [])

    def test_a_song_without_styles_gets_the_key(self) -> None:
        result = apply_ops("trado", TRADO, [_set("styles/solo", trado_style("solo"))])
        self.assertEqual([s["id"] for s in result.payload["styles"]], ["solo"])
        self.assertEqual(apply_ops("trado", result.payload, [_clear("styles/solo")]).payload, TRADO)

    def test_the_value_must_carry_the_id_of_the_path(self) -> None:
        for value in (trado_style("other"), {k: v for k, v in trado_style("x").items() if k != "id"}, "pulse-test", []):
            with self.subTest(value), self.assertRaisesRegex(LiveOpError, "id|object"):
                apply_ops("trado", self.song, [_set("styles/x", value)])
        for style_id in ("Upper", "has space", "x" * 65):
            with self.subTest(style_id), self.assertRaisesRegex(LiveOpError, "style id"):
                apply_ops("trado", self.song, [_set(f"styles/{style_id}", trado_style(style_id))])

    def test_clear_removes_a_style_and_a_part_that_uses_it_is_rejected(self) -> None:
        spare = apply_ops("trado", self.song, [_set("styles/spare", trado_style("spare"))]).payload
        cleared = apply_ops("trado", spare, [_clear("styles/spare")])
        self.assertEqual(cleared.payload, self.song)
        self.assertEqual(cleared.changes, [{"path": "styles/spare", "before": {"fields": 7}, "after": None}])
        used = apply_ops("trado", self.song, [_clear("styles/second-test")])
        self.assertEqual([s["id"] for s in used.payload["styles"]], ["pulse-test"])
        self.assertTrue(any("not found in song styles" in e for e in validate_live_payload("trado", used.payload)))
        with self.assertRaises(LivePathError):
            apply_ops("trado", self.song, [_clear("styles/nowhere")])

    def test_only_whole_styles_are_addressed_and_none_is_copied(self) -> None:
        for path in ("styles", "styles/pulse-test/name", "styles/"):
            with self.subTest(path), self.assertRaises(LivePathError):
                apply_ops("trado", self.song, [_set(path, 1)])
        with self.assertRaises(LiveOpError):
            apply_ops("trado", self.song, [_copy("styles/pulse-test", "styles/second-test")])
        with self.assertRaises(LiveOpError):
            apply_ops("trado", self.song, [_copy("1", "styles/second-test")])

    def test_the_view_values_set_back_change_nothing(self) -> None:
        detail = part_detail("trado", self.song, "styles/pulse-test")
        self.assertEqual(apply_ops("trado", self.song, [_set("styles/pulse-test", detail)]).payload, self.song)


class CasalRecipeOpsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.song = casal_song()

    def _pattern(self, payload: dict[str, Any], position: int) -> dict[str, Any]:
        return casal_patterns(payload)[position - 1]

    def test_a_new_recipe_drops_the_old_lanes_for_the_plugin_to_regenerate(self) -> None:
        for path, value in (("1/recipe/x", 90), ("1/recipe/y", 10), ("1/recipe/seed", 5), ("1/recipe/style", "second-bass"),
                            ("1/recipe", {"style": "pulse-bass", "seed": 1, "x": 90, "y": 50})):
            with self.subTest(path):
                result = apply_ops("casal", self.song, [_set(path, value)])
                self.assertNotIn("lanes", self._pattern(result.payload, 1))
                self.assertEqual(self._pattern(result.payload, 2), self._pattern(self.song, 2))
                self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])
                self.assertEqual(result.touched, ["1"])
                self.assertEqual(validate_live_payload("casal", result.payload), [])
        one = apply_ops("casal", self.song, [_set("1/recipe/x", 90)])
        self.assertEqual(one.changes, [{"path": "1/recipe/x", "before": 40, "after": 90}])

    def test_a_regenerated_pattern_keeps_the_controller_of_its_cc_lanes(self) -> None:
        numbered = apply_ops("casal", self.song, [_set("1/lanes/cc1/controller", 1), _set("1/lanes/cc2/controller", 74)]).payload
        for path, value in (("1/recipe/x", 90), ("1/recipe/style", "second-bass")):
            with self.subTest(path):
                result = apply_ops("casal", numbered, [_set(path, value)])
                self.assertEqual(self._pattern(result.payload, 1)["lanes"], {"cc1": {"controller": 1}, "cc2": {"controller": 74}})
                self.assertEqual(result.changes, [{"path": path, "before": self._pattern(numbered, 1)["recipe"][path[9:]], "after": value}])
                self.assertEqual(validate_live_payload("casal", result.payload), [])
        together = apply_ops("casal", numbered, [_set("1/recipe/x", 90), _set("1/lanes/cc1/controller", 11)])
        self.assertEqual(together.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertEqual(self._pattern(together.payload, 1)["lanes"], {"cc1": {"controller": 11}, "cc2": {"controller": 74}})

    def _voiced(self) -> dict[str, Any]:
        """Part 1 holds a user strum neither style writes, and what a generated pattern carries."""
        pattern = self._pattern(self.song, 1)
        pattern.update(rate="1/16", seed=7, pitchA="scale", pitchB="scale")
        pattern["voice"] = {"mode": "chord", "voicing": "close", "registerLow": 36, "registerHigh": 60, "strum": "up"}
        second = self.song["tracks"][0]["styles"][1]
        second["voicing"] = "open"
        return self.song

    def test_a_new_recipe_drops_what_the_styles_write_over_the_pattern(self) -> None:
        song = self._voiced()
        for path, value in (("1/recipe/style", "second-bass"), ("1/recipe/x", 90)):
            with self.subTest(path):
                pattern = self._pattern(apply_ops("casal", song, [_set(path, value)]).payload, 1)
                self.assertFalse({"rate", "seed", "pitchA", "pitchB"} & set(pattern))
                # No style of these declares a strum or a register: they are the user's.
                voice = {"registerLow": 36, "registerHigh": 60, "strum": "up"}
                if path.endswith("x"):
                    voice["voicing"] = "close"  # pulse-bass does not write a voicing either
                self.assertEqual(pattern["voice"], voice)

    def test_a_new_recipe_keeps_the_voice_and_rate_the_batch_sets(self) -> None:
        ops = [_set("1/rate", "1/4"), _set("1/voice/voicing", "close"), _set("1/recipe/style", "second-bass")]
        pattern = self._pattern(apply_ops("casal", self._voiced(), ops).payload, 1)
        self.assertEqual((pattern["rate"], pattern["voice"]["voicing"]), ("1/4", "close"))
        self.assertNotIn("mode", pattern["voice"])

    def test_a_new_recipe_leaves_what_a_voice_lock_replaces(self) -> None:
        song = self._voiced()
        song["tracks"][0]["voiceLock"] = {"pitchA": "scale", "voice": dict(self._pattern(song, 1)["voice"])}
        pattern = self._pattern(apply_ops("casal", song, [_set("1/recipe/style", "second-bass")]).payload, 1)
        self.assertEqual((pattern["pitchA"], pattern["voice"]), ("scale", self._pattern(song, 1)["voice"]))

    def test_a_batch_that_edits_the_lanes_of_the_pattern_keeps_them(self) -> None:
        for edit in (_set("1/lanes/gate/3", 1), _clear("1/lanes/gate"), _copy("2", "1"), _copy("2/lanes/gate", "1/lanes/hold")):
            with self.subTest(edit):
                result = apply_ops("casal", self.song, [_set("1/recipe/x", 90), edit])
                self.assertEqual(result.regenerated, [])
                self.assertIn("lanes", self._pattern(result.payload, 1))

    def test_a_recipe_set_to_what_it_already_is_regenerates_nothing(self) -> None:
        result = apply_ops("casal", self.song, [_set("1/recipe/x", 40), _set("2/swing", 55)])
        self.assertEqual(result.regenerated, [])
        self.assertEqual(self._pattern(result.payload, 1), self._pattern(self.song, 1))

    def test_a_pattern_with_locked_steps_is_refused_instead_of_losing_them(self) -> None:
        locked = casal_song(locked_lane="gate")
        with self.assertRaisesRegex(LiveOpError, r"gate.*locked steps"):
            apply_ops("casal", locked, [_set("1/recipe/x", 90)])
        # An edit of its lanes keeps them, as before, and freeing the locks in the same batch regenerates.
        kept = apply_ops("casal", locked, [_set("1/recipe/x", 90), _set("1/lanes/gate/3", 1)])
        self.assertEqual(kept.regenerated, [])
        self.assertEqual(self._pattern(kept.payload, 1)["lanes"]["gate"]["locks"], [0, 2])
        freed = apply_ops("casal", locked, [_set("1/recipe/x", 90), _set("1/lanes/gate/locks", [])])
        self.assertEqual(freed.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertNotIn("lanes", self._pattern(freed.payload, 1))

    def test_a_style_change_regenerates_the_patterns_that_use_it(self) -> None:
        style = {**copy.deepcopy(self.song["tracks"][0]["styles"][0]), "name": "Pulse Bass II"}
        result = apply_ops("casal", self.song, [_set("styles/pulse-bass", style)])
        self.assertEqual(find_style("casal", result.payload, "pulse-bass"), style)
        self.assertEqual(result.regenerated, [{"path": "1", "by": "plugin"}])
        self.assertNotIn("lanes", self._pattern(result.payload, 1))
        self.assertEqual(self._pattern(result.payload, 2), self._pattern(self.song, 2))
        self.assertEqual(result.touched, ["styles/pulse-bass", "1"])
        self.assertEqual(validate_live_payload("casal", result.payload), [])
        locked = casal_song(locked_lane="gate")
        with self.assertRaises(LiveOpError):
            apply_ops("casal", locked, [_set("styles/pulse-bass", style)])

    def test_styles_live_in_the_first_track_and_in_a_song_without_tracks(self) -> None:
        result = apply_ops("casal", self.song, [_set("styles/extra", {**CASAL_STYLE, "id": "extra"}), _clear("styles/second-bass")])
        self.assertEqual([s["id"] for s in result.payload["tracks"][0]["styles"]], ["pulse-bass", "extra"])
        self.assertNotIn("styles", result.payload)
        self.assertEqual(result.regenerated, [{"path": "2", "by": "plugin"}])  # it used second-bass
        flat = {"format": "casal-song", "version": 1, "patterns": [{}], "parts": [{"name": "A"}]}
        added = apply_ops("casal", flat, [_set("styles/extra", {**CASAL_STYLE, "id": "extra"})])
        self.assertEqual([s["id"] for s in added.payload["styles"]], ["extra"])

    def test_the_bass_fixture_without_recipes_is_untouched_by_all_this(self) -> None:
        result = apply_ops("casal", BASS, [_set("1/lanes/gate/3", 1)])
        self.assertEqual((result.regenerated, result.touched), ([], ["1"]))

    def test_casal_track_name_can_be_set_and_validates_bounds(self) -> None:
        result = apply_ops("casal", self.song, [_set("track/name", "Acid Bass")])
        self.assertEqual(result.payload["tracks"][0]["name"], "Acid Bass")
        self.assertEqual(result.changes, [{"path": "track/name", "before": self.song["tracks"][0]["name"], "after": "Acid Bass"}])
        self.assertEqual(result.touched, ["track/name"])
        self.assertEqual(validate_live_payload("casal", result.payload), [])

        renamed = apply_ops("casal", BASS, [_set("track/name", "Sub Bass")])
        self.assertEqual(renamed.payload["tracks"][0]["name"], "Sub Bass")
        self.assertEqual(renamed.changes, [{"path": "track/name", "before": BASS["tracks"][0]["name"], "after": "Sub Bass"}])

        with self.assertRaises(LiveOpError):
            apply_ops("casal", BASS, [_set("track/name", "   ")])
        with self.assertRaises(LiveOpError):
            apply_ops("casal", BASS, [_set("track/name", "x" * 33)])
        with self.assertRaises(LiveOpError):
            apply_ops("casal", BASS, [_clear("track/name")])
