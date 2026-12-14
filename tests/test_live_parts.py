import copy
import unittest
from unittest.mock import Mock

from pazo.link import LiveBridgeClient, LiveSessionManager, LiveSnapshot, compute_part_alignment
from pazo.live_ops import LiveOpError, LivePathError, apply_ops


def casal(n=2):
    pattern = lambda i: {"lanes": {"gate": {"length": 16, "on": True, "steps": [int(i < n)] + [i % 2] * 31}}}
    return {
        "format": "casal-song",
        "version": 1,
        "parts": [{"name": f"P{i}", "bars": 4} for i in range(n)],
        "tracks": [{"name": "Bass", "patterns": [pattern(i) for i in range(32)]}],
    }


def trado():
    return {
        "schema": 1,
        "type": "song",
        "name": "Drums",
        "parts": [{"name": n, "length": 16, "bars": 4, "rows": []} for n in ("A", "B")],
    }


class PartOps(unittest.TestCase):
    def test_add_copies_and_appends(self):
        for kind, payload in (("casal", casal()), ("trado", trado())):
            before = copy.deepcopy(payload)
            out = apply_ops(kind, payload, [{"op": "add_part", "from": "2", "name": "New"}])
            self.assertEqual(payload, before)
            self.assertEqual([p["name"] for p in out.payload["parts"]][2:], ["New"])
            self.assertEqual(out.touched, ["3"])
            self.assertEqual(out.changes[0], {"path": "parts", "before": 2, "after": 3})
        patterns = apply_ops("casal", casal(), [{"op": "add_part", "from": "2"}]).payload["tracks"][0]["patterns"]
        self.assertEqual((len(patterns), patterns[2]), (32, patterns[1]))

    def test_remove_moves_later_parts_up(self):
        payload = casal(3)
        old = payload["tracks"][0]["patterns"]
        out = apply_ops("casal", payload, [{"op": "remove_part", "path": "2"}])
        self.assertEqual([p["name"] for p in out.payload["parts"]], ["P0", "P2"])
        new = out.payload["tracks"][0]["patterns"]
        self.assertEqual((len(new), new[1], out.touched), (32, old[2], ["2"]))

    def test_full_song_frees_an_empty_slot(self):
        out = apply_ops("casal", casal(32), [{"op": "remove_part", "path": "1"}])
        self.assertEqual(set(out.payload["tracks"][0]["patterns"][31]["lanes"]["gate"]["steps"]), {0})

    def test_limits(self):
        for kind, payload, op in (
            ("casal", casal(32), {"op": "add_part", "from": "1"}),
            ("casal", casal(1), {"op": "remove_part", "path": "1"}),
            ("trado", trado(), {"op": "remove_part", "path": "3"}),
            ("trado", trado(), {"op": "add_part"}),
        ):
            with self.assertRaises((LiveOpError, LivePathError)):
                apply_ops(kind, payload, [op])

    def test_alignment_flags_missing_parts_independently_of_mismatches(self):
        long_song, short_song = casal(3), casal()
        short_song["parts"][1] = {"name": "Drop", "bars": 8}
        rows = compute_part_alignment([
            LiveSnapshot("long", "casal", 1, None, long_song),
            LiveSnapshot("short", "casal", 1, None, short_song),
            LiveSnapshot("shortest", "casal", 1, None, casal(1)),
        ])
        self.assertEqual(
            [(r["position"], r["missing"], r["name_mismatch"], r["bars_mismatch"]) for r in rows],
            [(1, False, False, False), (2, True, True, True), (3, True, False, False)],
        )
        self.assertTrue(rows[2]["instances"]["short"]["missing"])
        self.assertTrue(rows[2]["instances"]["shortest"]["missing"])

    def test_edit_errors_use_one_based_paths(self):
        bridge = Mock(spec=LiveBridgeClient)
        manager = LiveSessionManager(bridge)
        for kind, song in (("casal", casal()), ("trado", trado())):
            manager.snapshots[kind] = LiveSnapshot(kind, kind, 1, None, song)
            for path, value, message in (
                ("3/name", "New", "op 1: '3/name': no part 3"),
                ("2/bars", 65, "2/bars: must be integer 1..64, got 65"),
            ):
                with self.subTest(kind=kind, path=path):
                    result = manager.apply_edit([{"id": kind, "ops": [{"op": "set", "path": path, "value": value}]}])
                    self.assertEqual(result["status"], "validation_failed")
                    self.assertEqual(result["validation_errors"], {kind: [message]})
        self.assertEqual(bridge.mock_calls, [])

    def test_existing_pattern_name_can_still_be_edited_past_song_parts(self):
        song = casal()
        song["tracks"][0]["patterns"][2]["name"] = "Spare"
        result = apply_ops("casal", song, [{"op": "set", "path": "3/name", "value": "New"}])
        self.assertEqual(result.changes, [{"path": "3/name", "before": "Spare", "after": "New"}])


if __name__ == "__main__":
    unittest.main()
