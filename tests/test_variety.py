"""Session history (`list_catalog(category="pazo_sessions")`) and build-time variety notes (SPEC 10.11)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from synth_sketch import surge_sketch, vital_sketch  # noqa: E402
from test_reaper import _sample_casal_song, _sample_reza_xml, _sample_trado_song  # noqa: E402

from pazo.manifest import load_manifest  # noqa: E402
from pazo.mcp_server import tool_build_reaper_project, tool_list_catalog  # noqa: E402
from pazo.session_history import architecture_key, preset_fingerprint, summarize_sessions  # noqa: E402
from pazo.surge_author import create_surge_preset  # noqa: E402
from pazo.variety import session_variety  # noqa: E402
from pazo.vital_author import create_vital_preset  # noqa: E402


def _casal_with_styles(flat: bool, xs: list[int]) -> dict[str, Any]:
    weights = [100] * 8 if flat else [100, 40, 80, 35, 95, 55, 70, 50]
    song = _sample_casal_song()
    song["parts"] = [{"name": f"P{i}", "bars": 4} for i in range(len(xs))]
    song["tracks"] = [
        {
            "name": "Bass",
            "styles": [
                {
                    "id": "line",
                    "name": "Line",
                    "rate": "1/8",
                    "kind": "bass",
                    "lanes": {"gate": {"length": 8, "steps": [1] * 8, "weights": weights}},
                }
            ],
            "patterns": [{"recipe": {"style": "line", "seed": 1, "x": x, "y": 50}} for x in xs],
        }
    ]
    return song


def _write_session(
    root: Path,
    slug: str,
    title: str,
    *,
    casal: dict[str, Any] | None = None,
    surge_pad: bool = False,
) -> Path:
    folder = root / slug
    (folder / "presets").mkdir(parents=True)
    casal = casal or _sample_casal_song()
    trado = _sample_trado_song()
    row = trado["parts"][0]["rows"]
    trado["parts"] = [{"name": p["name"], "length": 16, "bars": p["bars"], "rows": row} for p in casal["parts"]]
    (folder / "drums.tradosong").write_text(json.dumps(trado), encoding="utf-8")
    (folder / "drums.rezakit").write_text(_sample_reza_xml(), encoding="utf-8")
    (folder / "harmony.casalsong").write_text(json.dumps(casal), encoding="utf-8")
    create_vital_preset(folder / "presets/bass.vital", "Test Bass", "bass", **vital_sketch("bass"))
    create_vital_preset(
        folder / "presets/keys.vital", "Test Keys", "chords",
        **vital_sketch("chords", wavetables={"osc_1": "vocal"}, params={"osc_1_distortion_type": 0.0}),
    )
    tracks: list[dict[str, Any]] = [
        {"name": "Drums", "role": "drums", "trado": {"song": "drums.tradosong"}, "reza": {"kit": "drums.rezakit"}},
        {"name": "Bass", "role": "bass", "casal": {"song": "harmony.casalsong", "track": "Bass"}, "vital": {"preset": "presets/bass.vital"}},
        {"name": "Keys", "role": "chords", "casal": {"song": "harmony.casalsong", "track": "Pad"}, "vital": {"preset": "presets/keys.vital"}},
    ]
    if surge_pad:
        sketch = surge_sketch("pad")
        create_surge_preset(folder / "presets/pad.fxp", preset_name="Test Pad", role="pad", **sketch)
        tracks.append({"name": "Pad", "role": "pad", "casal": {"song": "harmony.casalsong", "track": "Pad"}, "surge": {"preset": "presets/pad.fxp"}})
    else:
        # Without a Surge XT pad, Pad reuses the Keys preset (the "same_preset" case).
        tracks.append({"name": "Pad", "role": "pad", "casal": {"song": "harmony.casalsong", "track": "Pad"}, "vital": {"preset": "presets/keys.vital"}})
    manifest = folder / "session.pazo.json"
    manifest.write_text(json.dumps({"title": title, "genre": "House", "tempo": 122, "key": "A minor", "tracks": tracks}), encoding="utf-8")
    return manifest


class SessionHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def test_fingerprints_tell_synths_and_architectures_apart(self) -> None:
        folder = self.ws / "fp"
        folder.mkdir()
        create_vital_preset(folder / "a.vital", "A", "bass", **vital_sketch("bass"))
        create_surge_preset(folder / "b.fxp", preset_name="B", role="pad", **surge_sketch("pad"))
        va, sb = preset_fingerprint(folder / "a.vital"), preset_fingerprint(folder / "b.fxp")
        self.assertEqual(va["synth"], "vital")
        self.assertEqual(sb["synth"], "surge")
        self.assertTrue(va["architecture"].startswith("vital: "))
        self.assertIn("fm2", sb["sources"])
        self.assertNotEqual(architecture_key(va), architecture_key(sb))
        self.assertIsNone(preset_fingerprint(folder / "missing.vital"))

    def test_list_catalog_pazo_sessions_reports_history_newest_first(self) -> None:
        _write_session(self.ws, "salt-marsh", "Salt Marsh Lights")
        time.sleep(0.02)
        _write_session(self.ws, "copper-reed", "Copper Reed", surge_pad=True)
        (self.ws / ".tmp" / "x").mkdir(parents=True)
        (self.ws / ".tmp" / "x" / "session.pazo.json").write_text("{}", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PAZO_WORKSPACE_DIR": str(self.ws)}):
            res = tool_list_catalog(category="pazo_sessions")
        self.assertTrue(res["ok"], res)
        sessions = res["items"]["pazo_sessions"]
        self.assertEqual([s["title"] for s in sessions], ["Copper Reed", "Salt Marsh Lights"])
        hist = res["history"]
        self.assertIn("salt", hist["title_words"])
        self.assertEqual(hist["synth_by_role"]["pad"], {"surge": 1, "vital": 1})
        self.assertEqual(hist["kit_engines"].get("909"), 32)
        drums = sessions[0]["tracks"][0]
        self.assertEqual(drums["kit"]["kit"], "Reaper Kit")
        self.assertEqual(drums["groove"]["song"], "Reaper Pulse")
        self.assertIn("architecture", sessions[0]["tracks"][1])
        self.assertNotIn("pazo_sessions", tool_list_catalog(category="all")["items"])

    def test_query_filters_and_empty_workspace_is_explained(self) -> None:
        _write_session(self.ws, "salt-marsh", "Salt Marsh Lights")
        self.assertEqual(summarize_sessions(self.ws, query="nothing-like-this")["sessions"], [])
        with mock.patch.dict(os.environ, {"PAZO_WORKSPACE_DIR": str(self.ws / "empty")}):
            res = tool_list_catalog(category="pazo_sessions")
        self.assertTrue(res["ok"])
        self.assertIn("pazo_sessions", res["empty_categories"])


class VarietyNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def _codes(self, manifest: Path) -> dict[str, list[str]]:
        notes = session_variety(load_manifest(manifest))
        out: dict[str, list[str]] = {}
        for n in notes:
            out.setdefault(n.code, []).extend(n.tracks)
        return out

    def test_repeats_inside_and_across_sessions_are_flagged(self) -> None:
        _write_session(self.ws, "salt-marsh", "Salt Marsh Lights")
        time.sleep(0.02)
        current = _write_session(
            self.ws, "neon-salt", "Neon Salt", casal=_casal_with_styles(flat=True, xs=[50, 55, 52])
        )
        codes = self._codes(current)
        self.assertEqual(codes["same_preset"], ["Keys", "Pad"])
        self.assertEqual(codes["one_synth"], ["Bass", "Keys", "Pad"])
        self.assertIn("stock_title", codes)
        self.assertIn("repeated_title_word", codes)
        self.assertIn("Bass", codes["repeated_architecture"])
        self.assertEqual(codes["repeated_kit"], ["Drums"])
        self.assertEqual(codes["flat_style"], ["Bass"])
        self.assertEqual(codes["static_recipes"], ["Bass"])

    def test_a_varied_session_has_no_notes(self) -> None:
        current = _write_session(self.ws, "copper-reed", "Copper Reed", surge_pad=True, casal=_casal_with_styles(flat=False, xs=[20, 50, 85]))
        self.assertEqual(session_variety(load_manifest(current)), ())

    def test_builders_return_variety(self) -> None:
        current = _write_session(self.ws, "neon-salt", "Neon Salt")
        res = tool_build_reaper_project(manifest_path=str(current), output_path=str(self.ws / "out.rpp"), sync_presets=False)
        self.assertTrue(res["ok"], res)
        codes = {n["code"] for n in res["variety"]}
        self.assertIn("same_preset", codes)
        self.assertIn("stock_title", codes)
        self.assertNotIn("variety", res["report"].lower())


if __name__ == "__main__":
    unittest.main()
