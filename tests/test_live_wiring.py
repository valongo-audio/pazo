"""Live MCP tools wired to views and ops (SPEC 5.1), on the real fixtures and the fake `pazo-link`."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from fake_pazo_midi import read_calls, write_fake_pazo_midi
from live_recipes import casal_song, trado_song, trado_style

from pazo.link import LiveSessionManager, _extract_xml_snapshot
from pazo.mcp_server import create_mcp_server, reset_live_session_manager

try:
    from tests.test_link import FakeLinkEnv
except ImportError:
    from test_link import FakeLinkEnv

FIXTURES = Path(__file__).parent / "fixtures" / "live"
BASS = "1000000000000002"
CHORDS = "1000000000000003"
DRUMS = "1000000000000001"
KIT = "reza-1000000000000004-0001"
_ENV = ("PAZO_LINK_BIN", "PAZO_LIVE_DIR", "FAKE_LINK_STATE", "PAZO_WORKSPACE_DIR")


def _fixture_state() -> dict[str, Any]:
    """Link snapshots served by a fake bridge."""
    instances: dict[str, Any] = {}
    for path in sorted(FIXTURES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        instances[data.pop("id")] = data
    for path in FIXTURES.glob("*.xml"):
        inst_id, kind, rev, _, payload, _, meta = _extract_xml_snapshot(path.read_text(encoding="utf-8"), None, path.stem)
        instances[inst_id] = {"kind": kind, "edit_rev": rev, "payload": payload, **meta}
    return {"instances": instances}


def _set(path: str, value: Any) -> dict[str, Any]:
    return {"op": "set", "path": path, "value": value}


class LiveWiringTest(unittest.TestCase):
    def setUp(self) -> None:
        old_env = {k: os.environ.get(k) for k in _ENV}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        def restore() -> None:
            reset_live_session_manager()
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        self.addCleanup(restore)
        reset_live_session_manager()
        self.tmp = Path(tmp.name)
        self.fake = FakeLinkEnv(self.tmp, _fixture_state())
        os.environ["PAZO_LINK_BIN"] = str(self.fake.bin_path)
        os.environ["PAZO_LIVE_DIR"] = str(self.fake.live_dir)
        os.environ["FAKE_LINK_STATE"] = str(self.fake.state_path)
        os.environ["PAZO_WORKSPACE_DIR"] = str(self.tmp / "workspace")
        self.mgr = LiveSessionManager()

    def _poke(self, inst_id: str, **values: Any) -> None:
        state = self.fake.read_state()
        state["instances"][inst_id].update(values)
        self.fake.write_state(state)

    def _live(self, inst_id: str) -> Any:
        return self.fake.read_state()["instances"][inst_id]["payload"]

    def _lane(self, key: str, part: int = 1, inst_id: str = BASS) -> dict[str, Any]:
        return self._live(inst_id)["tracks"][0]["patterns"][part - 1]["lanes"][key]

    def _count(self, key: str) -> int:
        return self.fake.read_state().get(key, 0)

    def _apply(self, inst_id: str, *ops: dict[str, Any]) -> dict[str, Any]:
        return self.mgr.apply_edit([{"id": inst_id, "ops": list(ops)}])

    def test_tool_results_are_compact_text_within_budget(self) -> None:
        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' package not installed in this interpreter")
        def call(name: str, arguments: dict[str, Any]) -> str:
            result = asyncio.run(server.call_tool(name, arguments))
            self.assertIsNone(getattr(result, "structured_content", None))
            content = getattr(result, "content", result)
            self.assertEqual(len(content), 1)
            return content[0].text

        text = call("read_live_session", {})
        self.assertLessEqual(len(text), 10_000, len(text))
        session = json.loads(text)
        self.assertEqual(session["instance_count"], 4)
        for instance in session["instances"]:
            self.assertIn("view", instance)
            self.assertNotIn("payload", instance)
        self.assertEqual(len(session["part_alignment"]), 2)

        for inst_id, part in ((BASS, 1), (DRUMS, "2"), (KIT, "master"), (KIT, 3)):
            text = call("read_live_part", {"id": inst_id, "part": part})
            self.assertNotIn("\n", text)
            self.assertTrue(json.loads(text)["ok"], text)

        applied = call("apply_live_edit", {"edits": [{"id": BASS, "ops": [_set("1/lanes/gate/10", 1)]}]})
        self.assertNotIn("\n", applied)
        self.assertLess(len(applied), 3_000, len(applied))
        edit_id = json.loads(applied)["edit_id"]
        self.assertTrue(json.loads(call("revert_live_edit", {"edit_id": edit_id}))["ok"])

    def test_read_part_reads_memory_only(self) -> None:
        self.assertEqual(self.mgr.read_part(BASS, 1)["status"], "not_pulled")
        self.assertEqual(self._count("pull_gen"), 0)
        self.mgr.read_session()
        detail = self.mgr.read_part(BASS, 1)["detail"]
        self.assertEqual(len(detail["lanes"]), 17)
        self.assertEqual(self.mgr.read_part(BASS, 33)["status"], "invalid_path")
        self.assertEqual(self._count("pull_gen"), 1)

    def test_apply_ops_reports_changes_revealed_and_touched_view_only(self) -> None:
        self.mgr.read_session()
        visible = self._apply(BASS, _set("1/lanes/gate/8", 1 - self._lane("gate")["steps"][7]))
        self.assertTrue(visible["ok"], visible)
        self.assertNotIn("warnings", visible["results"][BASS])
        first = self._apply(BASS, _set("1/lanes/gate/20", 1))
        self.assertTrue(first["ok"], first)
        warning = first["results"][BASS]["warnings"][0]
        self.assertEqual(
            (warning["code"], warning["path"], warning["steps"], warning["length"]),
            ("inaudible_steps", "1/lanes/gate", [20], 8),
        )
        self.assertIn("inaudible", warning["message"])
        self.assertEqual(self._lane("gate")["steps"][19], 1)
        result = self._apply(BASS, _set("1/lanes/gate/length", 32))["results"][BASS]
        self.assertEqual(result["change_count"], 1)
        self.assertEqual(result["changes"], [{"path": "1/lanes/gate/length", "before": 8, "after": 32}])
        self.assertEqual(result["revealed"], [{"path": "1/lanes/gate", "steps": [20]}])
        self.assertEqual([p["path"] for p in result["view"]["parts"]], ["1"])

        kit = self._apply(KIT, _set("voice/3/tune", 7))["results"][KIT]
        self.assertEqual([v["path"] for v in kit["view"]["voices"]], ["voice/3"])
        self.assertNotIn("master", kit["view"])

    def test_chained_edits_without_a_read(self) -> None:
        self._poke(BASS, playing=True, sticky_queued_rev=True)
        self.mgr.read_session()
        first = self._apply(BASS, _set("2/lanes/gate/2", 1))
        second = self._apply(BASS, _set("2/lanes/gate/5", 1))
        self.assertEqual((first["status"], second["status"]), ("queued", "queued"))
        # The queued patch was replaced at the same revision and still holds both edits
        self.assertEqual(first["results"][BASS]["new_edit_rev"], second["results"][BASS]["new_edit_rev"])
        steps = self._lane("gate", 2)["steps"]
        self.assertEqual((steps[1], steps[4]), (1, 1))

    def test_internal_pull_takes_the_pulled_payload(self) -> None:
        self.mgr.read_session()
        held = json.loads(json.dumps(self._live(BASS)))
        held["tracks"][0]["active"] = 2
        held["tracks"][0]["patterns"][0]["lanes"]["gate"]["steps"][5] = 0
        self._poke(BASS, after_push={"payload": held})
        result = self._apply(BASS, _set("1/lanes/gate/10", 1))["results"][BASS]
        self.assertEqual(self.mgr.snapshots[BASS].payload, held)
        self.assertEqual(result["view"]["parts"][0]["lanes"]["gate"]["steps"][5], 0)

    def test_user_edit_right_after_a_push_is_not_adopted(self) -> None:
        self.mgr.read_session()
        self._poke(BASS, after_push={"edit_rev": 9, "ack_rev": 1})
        self.assertTrue(self._apply(BASS, _set("1/lanes/gate/10", 1))["ok"])
        self.assertEqual(self.mgr.snapshots[BASS].edit_rev, 1)
        again = self._apply(BASS, _set("1/lanes/gate/12", 1))
        self.assertEqual((again["status"], again["stage"]), ("conflict", "precheck"))

    def test_internal_pull_reports_cancelled_patches_of_other_instances(self) -> None:
        self.mgr.read_session()
        self._poke(CHORDS, last_patch_cancelled={"part": "B"}, edit_rev=1)
        applied = self._apply(BASS, _set("1/lanes/gate/10", 1))
        self.assertEqual([c["id"] for c in applied["cancelled_patches"]], [CHORDS])
        self.assertEqual(self.mgr.snapshots[CHORDS].edit_rev, 0)  # untouched: keeps what was read

    def test_conflict_after_a_user_edit_writes_nothing(self) -> None:
        self.mgr.read_session()
        self._poke(BASS, edit_rev=1)
        res = self.mgr.apply_edit(
            [
                {"id": BASS, "ops": [_set("1/lanes/gate/10", 1)]},
                {"id": KIT, "ops": [_set("voice/0/tune", 3)]},
            ]
        )
        self.assertEqual((res["status"], res["stage"]), ("conflict", "precheck"))
        self.assertEqual(self._count("push_count"), 0)
        self.assertEqual(list(self.fake.live_dir.iterdir()), [])
        # Nothing to change on a stale snapshot is a conflict too, not "unchanged"
        gate = self.mgr.snapshots[BASS].payload["tracks"][0]["patterns"][0]["lanes"]["gate"]["steps"][0]
        self.assertEqual(self._apply(BASS, _set("1/lanes/gate/1", gate))["status"], "conflict")

    def test_instance_briefly_missing_from_list_is_asked_again(self) -> None:
        self.mgr.read_session()
        self._poke(BASS, list_omit=1)
        self.assertTrue(self._apply(BASS, _set("1/lanes/gate/10", 1))["ok"])
        self.assertEqual(self._count("list_count"), 2)
        self._poke(BASS, gone=True)
        gone = self._apply(BASS, _set("1/lanes/gate/12", 1))
        self.assertEqual(gone["conflicts"][0]["reason"], "instance_gone")

    def test_ops_that_change_nothing_are_not_pushed(self) -> None:
        self.mgr.read_session()
        tune = float(self.mgr.read_part(KIT, 0)["detail"]["tune"])
        gate = self.mgr.read_part(BASS, 1)["detail"]["lanes"]["gate"]["steps"][0]
        res = self.mgr.apply_edit(
            [
                {"id": KIT, "ops": [_set("voice/0/tune", tune)]},
                {"id": BASS, "ops": [_set("1/lanes/gate/1", gate)]},
            ]
        )
        self.assertEqual((res["ok"], res["status"]), (True, "unchanged"))
        self.assertNotIn("edit_id", res)
        self.assertEqual(self._count("push_count"), 0)

        mixed = self.mgr.apply_edit(
            [
                {"id": KIT, "ops": [_set("voice/0/tune", tune)]},
                {"id": BASS, "ops": [_set("1/lanes/gate/10", 1)]},
            ]
        )
        self.assertEqual(mixed["results"][KIT]["status"], "unchanged")
        self.assertEqual(mixed["results"][BASS]["status"], "applied")
        self.assertEqual(self.fake.read_state()["instances"][KIT]["edit_rev"], 1)  # as in the fixture
        self.assertEqual(list(self.mgr.edits[mixed["edit_id"]].entries), [BASS])

    def test_revert_latest_and_older_edit(self) -> None:
        for sticky in (False, True):
            with self.subTest(queued_replacement_keeps_rev=sticky):
                self.fake.write_state(_fixture_state())
                self._poke(BASS, playing=sticky, sticky_queued_rev=sticky)
                self.mgr.reset()
                self.mgr.read_session()
                older = self._apply(BASS, _set("2/lanes/gate/2", 1))
                original = self.mgr.snapshots[BASS].payload["tracks"][0]["patterns"][1]["lanes"]["gate"]["steps"][3]
                latest = self._apply(BASS, _set("2/lanes/gate/4", 1 - original))

                refused = self.mgr.revert_edit(older["edit_id"])
                self.assertEqual((refused["status"], refused["rejected_ids"]), ("conflict", [BASS]))
                self.assertEqual(self._count("push_count"), 2)

                undone = self.mgr.revert_edit(latest["edit_id"])
                self.assertTrue(undone["ok"], undone)
                steps = self._lane("gate", 2)["steps"]
                self.assertEqual((steps[1], steps[3]), (1, original))
                # The base follows the revert, so the next edit needs no read
                self.assertTrue(self._apply(BASS, _set("2/lanes/gate/5", 1))["ok"])

    def test_revert_two_edits_newest_first(self) -> None:
        for sticky in (False, True):
            with self.subTest(queued_replacement_keeps_rev=sticky):
                self.fake.write_state(_fixture_state())
                self._poke(BASS, playing=sticky, sticky_queued_rev=sticky)
                self.mgr.reset()
                self.mgr.read_session()
                original = json.loads(json.dumps(self._live(BASS)))
                edits = [self._apply(BASS, _set(f"2/lanes/gate/{n}", 1)) for n in (2, 5, 9)]
                for edit in reversed(edits):
                    undone = self.mgr.revert_edit(edit["edit_id"])
                    self.assertTrue(undone["ok"], undone)
                self.assertEqual(self._live(BASS), original)

    def test_revert_never_walks_back_over_a_user_edit(self) -> None:
        self.mgr.read_session()
        older = self._apply(BASS, _set("2/lanes/gate/2", 1))
        self._poke(BASS, edit_rev=7)  # the user edits between the two Pazo edits
        self.mgr.read_session()
        latest = self._apply(BASS, _set("2/lanes/gate/5", 1))
        self.assertTrue(self.mgr.revert_edit(latest["edit_id"])["ok"])
        self.assertEqual(self.mgr.revert_edit(older["edit_id"])["status"], "conflict")

    def test_a_float_length_is_a_validation_failure(self) -> None:
        self.mgr.read_session()
        res = self._apply(BASS, _set("1/lanes/gate/length", 32.0))
        self.assertEqual(res["status"], "validation_failed", res)
        self.assertEqual(self._count("push_count"), 0)

    def test_a_part_copy_is_not_an_overridden_edit(self) -> None:
        state = _fixture_state()
        track = state["instances"][BASS]["payload"]["tracks"][0]
        first, second = track["patterns"][0], track["patterns"][1]
        first["voice"]["mode"] = "chord" if first["voice"]["mode"] != "chord" else "single"
        track["voiceLock"] = json.loads(json.dumps({"pitchA": second["pitchA"], "voice": second["voice"]}))
        self.fake.write_state(state)
        self.mgr.read_session()
        refused = self._apply(BASS, {"op": "copy", "from": "1", "path": "2"}, _set("2/voice/registerLow", 40))
        self.assertEqual(refused["status"], "validation_failed", refused)
        copied = self._apply(BASS, {"op": "copy", "from": "1", "path": "2"})
        self.assertTrue(copied["ok"], copied)

    def test_invalid_entries_push_nothing(self) -> None:
        self.mgr.read_session()
        for entry in (
            {"id": BASS, "ops": [_set("1/key/root", "H")]},  # the validator rejects the result
            {"id": BASS, "ops": [_set("1/lanes/nope/1", 1)]},
            {"id": BASS, "ops": [], "payload": {}},
            {"id": BASS},
            {"id": BASS, "ops": [_set("1/lanes/gate/10", 1)], "replace_all": True},
        ):
            res = self.mgr.apply_edit([entry])
            self.assertEqual(res["status"], "validation_failed", res)
            self.assertIn(BASS, res["validation_errors"])
        self.assertEqual(self._count("push_count"), 0)

    def test_values_the_plugin_would_refuse_or_ignore_push_nothing(self) -> None:
        self.mgr.read_session()
        for path, value, expected in (
            ("1/lanes/gate/3", 999, "1/lanes/gate/3"),
            ("1/root", "C", "set 1/key/root"),  # the part's key wins over the pattern's root
        ):
            res = self.mgr.apply_edit([{"id": BASS, "ops": [_set(path, value)]}])
            self.assertEqual(res["status"], "validation_failed", res)
            self.assertIn(expected, res["validation_errors"][BASS][0])
        self.assertEqual(self._count("push_count"), 0)

    def test_whole_new_casal_song_needs_replace_all(self) -> None:
        """Pazo writes one pattern per song part, the live snapshot holds all 32 slots."""
        self.mgr.read_session()
        song = {
            "format": "casal-song",
            "version": 1,
            "parts": [{"name": "A", "bars": 4}],
            "tracks": [{"name": "Bass", "patterns": [{"lanes": {"gate": {"length": 16, "on": True, "steps": [1] * 16}}}]}],
        }
        refused = self.mgr.apply_edit([{"id": BASS, "payload": song}])
        self.assertEqual(refused["status"], "would_clear", refused)
        self.assertIn("32", refused["would_clear"][BASS])
        self.assertIn("replace_all", refused["hint"])
        self.assertEqual(self._count("push_count"), 0)

        applied = self.mgr.apply_edit([{"id": BASS, "payload": song, "replace_all": True}])
        self.assertTrue(applied["ok"], applied)
        self.assertEqual(self._live(BASS), song)


if __name__ == "__main__":
    unittest.main()


class LiveRecipeWiringTest(unittest.TestCase):
    """Recipes and embedded styles over Link, on a pulled Trado and Casal."""

    # The bridge, the fake `pazo-link` and their helpers are those of LiveWiringTest.
    _poke, _live, _count, _apply = (LiveWiringTest._poke, LiveWiringTest._live, LiveWiringTest._count, LiveWiringTest._apply)

    def setUp(self) -> None:
        LiveWiringTest.setUp(self)
        self._poke(DRUMS, payload=trado_song())
        self._poke(BASS, payload=casal_song())
        # A helper of its own: its log holds only what these tests ask.
        binary = write_fake_pazo_midi(self.tmp / "default-bin" / "pazo-midi")
        patcher = unittest.mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(binary)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _part(self, position: int, inst_id: str = DRUMS) -> dict[str, Any]:
        return self._live(inst_id)["parts"][position - 1]

    def _midi_calls(self) -> list[dict[str, Any]]:
        return read_calls(Path(os.environ["PAZO_MIDI_BIN"]))

    def test_trado_recipe_by_link_is_no_longer_a_placebo(self) -> None:
        # Regression: `Bajada` X 0.37 -> 0.90 left the steps as they were.
        self.mgr.read_session()
        result = self._apply(DRUMS, _set("1/recipe/x", 0.9))
        self.assertTrue(result["ok"], result)
        self.assertEqual(self._part(1)["recipe"]["x"], 0.9)
        self.assertNotIn("rows", self._part(1))  # the plugin regenerates them from the recipe it was sent
        self.assertEqual(self._part(2)["rows"], trado_song()["parts"][1]["rows"])
        report = result["results"][DRUMS]
        self.assertEqual(report["regenerated"], [{"path": "1", "by": "plugin"}])
        self.assertIn("plugin", report["regenerated_note"])
        self.assertEqual(report["changes"], [{"path": "1/recipe/x", "before": 0.2, "after": 0.9}])
        self.assertEqual([p["path"] for p in report["view"]["parts"]], ["1"])
        self.assertEqual(self._midi_calls(), [])  # no style changed: the plugin's style parser is not asked

        reverted = self.mgr.revert_edit(result["edit_id"])
        self.assertTrue(reverted["ok"], reverted)
        self.assertEqual(self._live(DRUMS), trado_song())

    def test_trado_recipe_with_locks_pushes_the_locked_rows_untouched(self) -> None:
        song = trado_song(locks=["hat"])
        hat = next(r for r in song["parts"][0]["rows"] if r["instrument"] == "hat")
        hat["steps"] = "1" + hat["steps"][1:]
        self._poke(DRUMS, payload=song)
        self.mgr.read_session()
        result = self._apply(DRUMS, _set("1/recipe/x", 0.9))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["results"][DRUMS]["regenerated"], [{"path": "1", "by": "pazo", "kept": ["hat"]}])
        pushed = {r["instrument"]: r for r in self._part(1)["rows"]}
        self.assertEqual(pushed["hat"], hat)
        self.assertNotEqual(pushed["kick"]["steps"], next(r for r in song["parts"][0]["rows"] if r["instrument"] == "kick")["steps"])
        self.assertEqual(self._part(1)["locks"], ["hat"])

    def test_a_style_goes_into_the_song_and_its_parts_follow_it(self) -> None:
        self.mgr.read_session()
        session = self.mgr.read_session()
        drums = next(i for i in session["instances"] if i["id"] == DRUMS)
        self.assertEqual([s["path"] for s in drums["view"]["styles"]], ["styles/pulse-test", "styles/second-test"])
        detail = self.mgr.read_part(DRUMS, "styles/pulse-test")["detail"]
        self.assertEqual(detail["id"], "pulse-test")

        style = {**{k: v for k, v in detail.items() if k != "path"}, "name": "Pulse Test II"}
        result = self._apply(DRUMS, _set("styles/pulse-test", style))
        self.assertTrue(result["ok"], result)
        live = self._live(DRUMS)
        self.assertEqual(live["styles"][0]["name"], "Pulse Test II")
        self.assertNotIn("rows", live["parts"][0])
        self.assertIn("rows", live["parts"][1])
        report = result["results"][DRUMS]
        self.assertEqual(report["regenerated"], [{"path": "1", "by": "plugin"}])
        self.assertEqual([s["path"] for s in report["view"]["styles"]], ["styles/pulse-test"])
        self.assertEqual([c["path"] for c in report["changes"]], ["styles/pulse-test"])
        self.assertEqual([c["args"][-1] for c in self._midi_calls()], ["trado"])  # the plugin's parser saw the one that changed

    def test_a_style_the_plugin_rejects_is_never_pushed(self) -> None:
        binary = write_fake_pazo_midi(self.tmp / "bin" / "pazo-midi", reject_style="anchor: no level covers X from 0 to 0.1")
        with unittest.mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(binary)}):
            self.mgr.read_session()
            style = trado_style("pulse-test", name="Rejected")
            result = self._apply(DRUMS, _set("styles/pulse-test", style))
            self.assertEqual(result["status"], "validation_failed")
            errors = result["validation_errors"][DRUMS]
            self.assertEqual(errors, ["styles/pulse-test: Trado rejects this style when loading it: anchor: no level covers X from 0 to 0.1"])
            self.assertEqual(self._count("push_count"), 0)
            # A whole payload with that style is held to the same check; one that keeps it as it was is not.
            whole = trado_song()
            whole["styles"][0] = style
            self.assertEqual(self.mgr.apply_edit([{"id": DRUMS, "payload": whole}])["status"], "validation_failed")
            self.assertTrue(self._apply(DRUMS, _set("1/recipe/x", 0.9))["ok"])

    def test_a_pazo_midi_without_style_support_does_not_block_a_style(self) -> None:
        binary = write_fake_pazo_midi(self.tmp / "bin" / "pazo-midi", old_style=True)
        with unittest.mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(binary)}):
            self.mgr.read_session()
            self.assertTrue(self._apply(DRUMS, _set("styles/fresh", trado_style("fresh")))["ok"])
        self.assertEqual([s["id"] for s in self._live(DRUMS)["styles"]][-1], "fresh")

    def test_a_casal_song_the_plugin_rejects_is_never_pushed(self) -> None:
        binary = write_fake_pazo_midi(self.tmp / "bin" / "pazo-midi", reject_song="Track 1 style 1 strum: offsetsMs must be whole numbers from 0 to 250")
        with unittest.mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(binary)}):
            self.mgr.read_session()
            style = {**casal_song()["tracks"][0]["styles"][0], "name": "Rejected"}
            result = self._apply(BASS, _set("styles/pulse-bass", style))
            self.assertEqual(result["status"], "validation_failed")
            self.assertEqual(
                result["validation_errors"][BASS],
                ["Casal rejects this song when loading it: Track 1 style 1 strum: offsetsMs must be whole numbers from 0 to 250"],
            )
            self.assertEqual(self._count("push_count"), 0)

    def test_casal_recipe_by_link_pushes_the_pattern_without_its_old_lanes(self) -> None:
        self.mgr.read_session()
        result = self._apply(BASS, _set("1/recipe/x", 90))
        self.assertTrue(result["ok"], result)
        patterns = self._live(BASS)["tracks"][0]["patterns"]
        self.assertEqual(patterns[0]["recipe"]["x"], 90)
        self.assertNotIn("lanes", patterns[0])
        self.assertEqual(patterns[1], casal_song()["tracks"][0]["patterns"][1])
        self.assertEqual(result["results"][BASS]["regenerated"], [{"path": "1", "by": "plugin"}])

        restored = self.mgr.revert_edit(result["edit_id"])
        self.assertTrue(restored["ok"], restored)
        self.assertEqual(self._live(BASS), casal_song())

    def test_casal_style_by_link_and_locked_lanes(self) -> None:
        self.mgr.read_session()
        style = {**casal_song()["tracks"][0]["styles"][0], "name": "Pulse Bass II"}
        result = self._apply(BASS, _set("styles/pulse-bass", style))
        self.assertTrue(result["ok"], result)
        track = self._live(BASS)["tracks"][0]
        self.assertEqual(track["styles"][0]["name"], "Pulse Bass II")
        self.assertNotIn("lanes", track["patterns"][0])
        self.assertIn("lanes", track["patterns"][1])
        # Casal's Link reads the whole song (its styles may bring their own blocks), so the check does too.
        self.assertIn("--song", self._midi_calls()[-1]["args"])
        self.assertEqual(self._midi_calls()[-1]["args"][-1], "casal")

        self._poke(BASS, payload=casal_song(locked_lane="gate"))
        self.mgr.read_session()
        refused = self._apply(BASS, _set("1/recipe/x", 90))
        self.assertEqual(refused["status"], "validation_failed")
        self.assertIn("locked steps", refused["validation_errors"][BASS][0])
