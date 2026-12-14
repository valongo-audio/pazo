"""Builder results ready to copy: grouped warnings, who plays each track, `report` (SPEC 10.10)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from synth_sketch import vital_sketch
from test_reaper import _sample_casal_song, _sample_reza_xml, _sample_trado_song
from pazo.build_report import group_warnings, track_sources
from pazo.manifest import load_manifest
from pazo.mcp_server import (
    tool_build_dawproject,
    tool_build_morningdaw_project,
    tool_build_reaper_project,
)
from pazo.vital_author import create_vital_preset


def _session(root: Path, tracks: list[dict[str, Any]]) -> Path:
    (root / "drums.tradosong").write_text(json.dumps(_sample_trado_song()), encoding="utf-8")
    (root / "drums.rezakit").write_text(_sample_reza_xml(), encoding="utf-8")
    (root / "harmony.casalsong").write_text(json.dumps(_sample_casal_song()), encoding="utf-8")
    create_vital_preset(root / "bass.vital", "Report Bass", "bass", **vital_sketch("bass"))
    manifest = {"title": "Report Test", "tempo": 120, "tracks": tracks}
    path = root / "session.pazo.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _casal_vital(root: Path, name: str) -> dict[str, Any]:
    return {
        "name": name,
        "role": "bass",
        "casal": {"song": str(root / "harmony.casalsong"), "track": "Bass"},
        "vital": {"preset": str(root / "bass.vital"), "role": "bass"},
    }


class BuildReportTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_same_warning_on_five_tracks_is_one_line(self) -> None:
        """S09.1: five MIDI Input warnings were paraphrased; the builder now groups them."""
        names = ["Bass", "Chords", "Arp", "Lead", "Pad"]
        manifest = _session(self.root, [_casal_vital(self.root, n) for n in names])
        res = tool_build_dawproject(
            output_path=str(self.root / "out.dawproject"), manifest_path=str(manifest), daw="studiopro"
        )
        self.assertTrue(res["ok"], res)
        groups = [w for w in res["warnings"] if w["code"] == "midi_input_manual"]
        self.assertEqual(len(groups), 1, res["warnings"])
        self.assertEqual(groups[0]["tracks"], names)
        self.assertIn("<track>", groups[0]["message"])
        self.assertNotIn("'Bass'", groups[0]["message"])
        self.assertIn("- midi_input_manual (Bass, Chords, Arp, Lead, Pad): ", res["report"])
        self.assertEqual(res["report"].count("midi_input_manual"), 1)

    def test_every_builder_says_who_plays_each_track(self) -> None:
        """S10.1: the instrument of a `midi` track was never named."""
        root = self.root
        manifest = _session(
            root,
            [
                {
                    "name": "Drums",
                    "role": "drums",
                    "trado": {"song": str(root / "drums.tradosong")},
                    "reza": {"kit": str(root / "drums.rezakit")},
                },
                _casal_vital(root, "Bass"),
                {"name": "Keys", "role": "melody", "vital": {"preset": str(root / "bass.vital"), "role": "bass"}},
                {
                    "name": "Perc",
                    "role": "perc",
                    "chain": "midi",
                    "midi_clips": [{"notes": [{"time": 0, "duration": 1, "key": 70}]}],
                },
            ],
        )
        want = [
            {"name": "Drums", "chain": "trado_reza", "instrument": "Reza", "played_by": "Trado", "mode": "plugin"},
            {"name": "Bass", "chain": "casal_vital", "instrument": "Vital", "played_by": "Casal", "mode": "plugin"},
            {"name": "Keys", "chain": "vital", "instrument": "Vital", "played_by": "nothing", "mode": "none"},
            {"name": "Perc", "chain": "midi", "instrument": "none", "played_by": "MIDI clips", "mode": "clip"},
        ]
        for label, res in (
            ("dawproject", tool_build_dawproject(output_path=str(root / "a.dawproject"), manifest_path=str(manifest))),
            ("reaper", tool_build_reaper_project(manifest_path=str(manifest), output_path=str(root / "a.rpp"), sync_presets=False)),
            ("morningdaw", tool_build_morningdaw_project(manifest_path=str(manifest), output_path=str(root / "a.mdproject"), sync_presets=False)),
        ):
            with self.subTest(label):
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["tracks"], want)
                report = res["report"]
                self.assertIn(res["output_path"], report.splitlines()[0])
                self.assertIn("- Drums: Reza, played live by Trado (plugin-driven)", report)
                self.assertIn("- Perc: no instrument", report)
                self.assertIn("- Keys: Vital; nothing plays it", report)
                self.assertEqual(report.splitlines()[-2:], ["Warnings:", "- short_song: Short Song Mode duration: 12 bars at 120 BPM is ~24s."])

        spec = load_manifest(manifest)
        scenes = {t.name: (t.played_by, t.mode) for t in track_sources(spec, scenes=True)}
        self.assertEqual(scenes["Drums"], ("scene clips", "clip"))
        self.assertEqual(scenes["Perc"], ("scene clips", "clip"))
        self.assertEqual(scenes["Keys"], ("nothing", "none"))

    def test_known_warning_formats_get_their_code_and_tracks(self) -> None:
        names = ["Drums", "Bass", "Pad"]
        samples = [
            ("Short Song Mode arrangement: 8 bars at 120 BPM is ~16s (typical ...).", "short_song", []),
            ("Song Mode song(s) without explicit per-part 'bars': a.tradosong. Without ...", "missing_part_bars", []),
            ("cc_dropped: track 'Bass': CC 1/74/64 and pitch bend are not written to scene clips.", "cc_dropped", ["Bass"]),
            ("cc_dropped: track 'Pad': CC 1/74/64 and pitch bend are not written to scene clips.", "cc_dropped", ["Pad"]),
            ("columns_full: track 'Drums': 2 note(s) over 16 at once were dropped.", "columns_full", ["Drums"]),
            ("silent_section: scene 'Intro 3' has no notes.", "silent_section", []),
            ("Track 'Pad' has no MIDI file: pazo-midi missing", "midi_file_missing", ["Pad"]),
            ("vstpreset_failed: could not write /x (denied); skipped the standard .vstpreset copy for track Bass.", "vstpreset_failed", ["Bass"]),
            ("vstpreset_skipped: Vital.vst3 has no readable moduleinfo.json; skipped standard .vstpreset export for track(s) Bass, Pad (never guessing <Vendor>/<Plugin>).", "vstpreset_skipped", ["Bass", "Pad"]),
            ("Something new happened.", "note", []),
        ]
        groups = group_warnings([s[0] for s in samples], names)
        got = [(g.code, list(g.tracks)) for g in groups]
        self.assertEqual(
            got,
            [
                ("short_song", []),
                ("missing_part_bars", []),
                ("cc_dropped", ["Bass", "Pad"]),
                ("columns_full", ["Drums"]),
                ("silent_section", []),
                ("midi_file_missing", ["Pad"]),
                ("vstpreset_failed", ["Bass"]),
                ("vstpreset_skipped", ["Bass", "Pad"]),
                ("note", []),
            ],
        )
        self.assertEqual(groups[2].message, "track '<track>': CC 1/74/64 and pitch bend are not written to scene clips.")


if __name__ == "__main__":
    unittest.main()
