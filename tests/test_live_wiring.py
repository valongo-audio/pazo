"""Live MCP tools wired to views and ops (SPEC 5.1), on the real fixtures and the fake `pazo-link`."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any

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
        manifest_dir = self.tmp / "workspace" / "example-link"
        manifest_dir.mkdir(parents=True)
        (manifest_dir / "session.pazo.json").write_text(
            json.dumps({"title": "Example Link Song", "tempo": 90, "tracks": [{"name": "Drums"}, {"name": "Bass"}]}),
            encoding="utf-8",
        )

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
        self.assertIn("matched_manifest", session)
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
