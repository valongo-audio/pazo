"""Compact live views and paths (`pazo.live_view`) on the real pulled fixtures."""

from __future__ import annotations

import copy
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from pazo.live_view import (
    LivePathError,
    casal_empty_lane,
    parse_path,
    part_detail,
    resolve_path,
    summarize,
)

FIXTURES = Path(__file__).parent / "fixtures" / "live"


def _load() -> dict[str, tuple[str, Any]]:
    out: dict[str, tuple[str, Any]] = {}
    for file in sorted(FIXTURES.glob("*.json")):
        data = json.loads(file.read_text())
        out[data["id"]] = (data["kind"], data["payload"])
    for file in FIXTURES.glob("*.xml"):
        root = ET.parse(file).getroot()
        out[root.get("id")] = ("reza", ET.tostring(root.find("REZA"), encoding="unicode"))
    return out


SESSION = _load()
BASS = SESSION["1000000000000002"][1]
TRADO = SESSION["1000000000000001"][1]
REZA = SESSION["reza-1000000000000004-0001"][1]


def _paths(node: Any) -> list[str]:
    if isinstance(node, dict):
        found = [node["path"]] if "path" in node else []
        return found + [p for v in node.values() for p in _paths(v)]
    if isinstance(node, list):
        return [p for v in node for p in _paths(v)]
    return []


def _casal_content(lanes: dict[str, Any]) -> int:
    """Steps that differ from the lane's empty value."""
    return sum(v != casal_empty_lane(k)["steps"][0] for k, lane in lanes.items() for v in lane["steps"])


class LiveViewTest(unittest.TestCase):
    def test_session_views_fit_the_budget(self) -> None:
        self.assertEqual(len(SESSION), 4)
        total = sum(len(json.dumps(summarize(k, p), separators=(",", ":"))) for k, p in SESSION.values())
        self.assertLessEqual(total, 10_000)

    def test_every_printed_path_resolves(self) -> None:
        for kind, payload in SESSION.values():
            view = summarize(kind, payload)
            paths = _paths(view)
            self.assertTrue(paths)
            for path in paths:
                resolve_path(kind, payload, path)
                self.assertEqual(str(parse_path(kind, path)), path)

    def test_views_do_not_mutate_or_alias_the_payload(self) -> None:
        before = copy.deepcopy(BASS)
        view = summarize("casal", BASS)
        view["parts"][0]["voice"]["registerLow"] = 0
        view["parts"][0]["lanes"]["gate"]["steps"].append(9)
        part_detail("casal", BASS, 1)["chord"]["cells"].clear()
        self.assertEqual(BASS, before)

    def test_fixture_empty_patterns_match_the_empty_lane_table(self) -> None:
        for kind, payload in SESSION.values():
            if kind != "casal":
                continue
            for pattern in payload["tracks"][0]["patterns"][2:]:
                self.assertEqual(pattern["lanes"], {k: casal_empty_lane(k) for k in pattern["lanes"]})

    def test_casal_nothing_non_empty_disappears(self) -> None:
        for kind, payload in SESSION.values():
            if kind != "casal":
                continue
            view = summarize(kind, payload)
            self.assertEqual([p["path"] for p in view["parts"]], ["1", "2"])
            total = sum(_casal_content(p["lanes"]) for p in payload["tracks"][0]["patterns"][:2])
            shown = sum(_casal_content(p["lanes"]) for p in view["parts"])
            self.assertEqual(total, shown + view["hidden"].get("steps", 0))
            for part, pattern in zip(view["parts"], payload["tracks"][0]["patterns"]):
                changed = {k for k, lane in pattern["lanes"].items() if lane != casal_empty_lane(k)}
                self.assertEqual(set(part["lanes"]), changed)
                for key, lane in part["lanes"].items():
                    self.assertEqual(lane["steps"], pattern["lanes"][key]["steps"][: lane["length"]])

    def test_casal_hidden_counts_later_patterns_and_steps_past_length(self) -> None:
        payload = copy.deepcopy(BASS)
        patterns = payload["tracks"][0]["patterns"]
        patterns[0]["lanes"]["gate"]["steps"][20] = 1
        patterns[0]["lanes"]["length"]["steps"][31] = 50
        patterns[6]["lanes"]["cc1"]["steps"][3] = 7
        patterns[8]["swing"] = 70  # a field alone plays nothing
        view = summarize("casal", payload)
        self.assertEqual(view["hidden"], {"patterns": ["7"], "steps": 2})
        resolve_path("casal", payload, "7")
        payload["tracks"][0]["active"] = 2  # follows playback, never shown
        self.assertEqual(summarize("casal", payload), view)

    def test_trado_rows_and_hidden_hits(self) -> None:
        view = summarize("trado", TRADO)
        total = sum(r["steps"].count("1") for p in TRADO["parts"] for r in p["rows"])
        shown = sum(r["steps"].count("1") for p in view["parts"] for r in p["rows"].values())
        self.assertEqual(total, shown + view["hidden"].get("steps", 0))
        kick = view["parts"][0]["rows"]["kick"]
        self.assertEqual(kick["steps"], "1000100010001000")
        self.assertEqual(len(kick["vel"].split()), 16)

        payload = copy.deepcopy(TRADO)
        payload["parts"][0]["length"] = 4
        view = summarize("trado", payload)
        rows = view["parts"][0]["rows"]
        total = sum(r["steps"].count("1") for r in payload["parts"][0]["rows"])
        self.assertEqual(view["hidden"]["steps"], total - sum(r["steps"].count("1") for r in rows.values()))

    def test_reza_view(self) -> None:
        view = summarize("reza", REZA)
        self.assertEqual(view["name"], "Example Drum Kit")
        self.assertEqual(len(view["master"]) - 1, 21)
        self.assertEqual(len(view["voices"]), 16)
        self.assertEqual(
            view["voices"][0], {"path": "voice/0", "model": 0, "tune": 0, "decay": 56, "tone": 58, "punch": 82}
        )
        self.assertEqual(view["hidden"], {})

    def test_part_detail(self) -> None:
        casal = part_detail("casal", BASS, 2)
        self.assertEqual(casal["name"], "B")
        self.assertEqual(len(casal["lanes"]), 17)
        self.assertTrue(all(len(lane["steps"]) == 32 for lane in casal["lanes"].values()))
        self.assertNotIn("name", part_detail("casal", BASS, "3"))

        trado = part_detail("trado", TRADO, 2)
        self.assertEqual(set(trado["rows"]), {"kick", "clap", "hat_open", "shaker"})
        self.assertEqual(len(trado["rows"]["kick"]["steps"]), 64)

        self.assertEqual(len(part_detail("reza", REZA, "master")) - 1, 21)
        self.assertEqual(len(part_detail("reza", REZA, 3)) - 1, 55)

        for kind, payload in SESSION.values():
            part = "master" if kind == "reza" else 1
            for path in _paths(part_detail(kind, payload, part)):
                resolve_path(kind, payload, path)

        for kind, payload, part in (("trado", TRADO, 3), ("reza", REZA, 16), ("casal", BASS, "1/lanes/gate")):
            with self.assertRaises(LivePathError):
                part_detail(kind, payload, part)

    def test_paths(self) -> None:
        self.assertEqual(str(parse_path("casal", "2/lanes/gate/3")), "2/lanes/gate/steps/3")
        self.assertEqual(str(parse_path("trado", "1/kick/5")), "1/kick/steps/5")
        self.assertEqual(resolve_path("casal", BASS, "1/velocity"), 100)
        self.assertEqual(resolve_path("casal", BASS, "1/lanes/velocity"), BASS["tracks"][0]["patterns"][0]["lanes"]["velocity"])
        self.assertEqual(resolve_path("casal", BASS, "2/chord/cells/2/degree"), 5)
        self.assertEqual(resolve_path("trado", TRADO, "1/kick/5"), 1)
        self.assertEqual(resolve_path("trado", TRADO, "1/kick/vel/2"), 100)
        self.assertEqual(resolve_path("trado", TRADO, "1/groove/flam_ms"), 25)
        self.assertEqual(resolve_path("reza", REZA, "voice/1/decay"), "46")
        for kind, path in (
            ("casal", ""),
            ("casal", "0"),
            ("casal", "33"),
            ("casal", "1/lanes"),
            ("casal", "1/lanes/gate/33"),
            ("casal", "1/lanes/gate/on/1"),
            ("trado", "1/rows"),
            ("trado", "1/kick/65"),
            ("trado", "1//kick"),
            ("reza", "voice/16"),
            ("reza", "global/kitName"),
            ("vital", "1"),
        ):
            with self.assertRaises(LivePathError, msg=f"{kind} {path!r}"):
                parse_path(kind, path)
        for kind, payload, path in (
            ("trado", TRADO, "1/snare"),
            ("casal", BASS, "1/lanes/nope"),
            ("casal", BASS, "1/nope"),
            ("reza", REZA, "master/nope"),
        ):
            with self.assertRaises(LivePathError, msg=f"{kind} {path!r}"):
                resolve_path(kind, payload, path)


if __name__ == "__main__":
    unittest.main()


class LiveStylesViewTest(unittest.TestCase):
    """Embedded styles: `styles/<id>` paths and their compact listing."""

    def setUp(self) -> None:
        from live_recipes import casal_song, trado_song

        self.songs = {"trado": trado_song(), "casal": casal_song()}

    def test_the_paths_parse_and_print_back(self) -> None:
        for kind in ("trado", "casal"):
            path = parse_path(kind, "styles/pulse-test")
            self.assertEqual((path.level, path.key, path.part, str(path)), ("style", "pulse-test", None, "styles/pulse-test"))
        for bad in ("styles", "styles/a/b", "styles/a/b/c"):
            for kind in ("trado", "casal"):
                with self.subTest(f"{kind} {bad}"), self.assertRaises(LivePathError):
                    parse_path(kind, bad)
        with self.assertRaises(LivePathError):
            parse_path("reza", "styles/x")

    def test_a_style_is_resolved_and_read_whole(self) -> None:
        for kind, style_id in (("trado", "pulse-test"), ("casal", "pulse-bass")):
            payload = self.songs[kind]
            style = resolve_path(kind, payload, f"styles/{style_id}")
            self.assertEqual(style["id"], style_id)
            self.assertEqual(part_detail(kind, payload, f"styles/{style_id}"), {"path": f"styles/{style_id}", **style})
            with self.assertRaises(LivePathError):
                resolve_path(kind, payload, "styles/nowhere")
            with self.assertRaises(LivePathError):
                part_detail(kind, payload, "styles")

    def test_the_view_lists_the_styles_compactly(self) -> None:
        trado = summarize("trado", self.songs["trado"])
        self.assertEqual(trado["styles"], [{"path": "styles/pulse-test", "id": "pulse-test", "name": "Pulse-Test"},
                                           {"path": "styles/second-test", "id": "second-test", "name": "Second-Test"}])
        self.assertEqual([p["recipe"]["style"] for p in trado["parts"]], ["pulse-test", "second-test"])
        casal = summarize("casal", self.songs["casal"])
        self.assertEqual([s["path"] for s in casal["styles"]], ["styles/pulse-bass", "styles/second-bass"])
        self.assertLess(len(json.dumps(trado["styles"])) + len(json.dumps(casal["styles"])), 500)

    def test_songs_without_styles_keep_their_view(self) -> None:
        for kind, payload in (("trado", TRADO), ("casal", BASS)):
            self.assertNotIn("styles", summarize(kind, payload))

    def test_the_views_paths_all_resolve(self) -> None:
        for kind in ("trado", "casal"):
            view = summarize(kind, self.songs[kind])
            for path in _paths(view):
                resolve_path(kind, self.songs[kind], path)
