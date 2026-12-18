"""Tests for the MIDI stage of the offline session bundle, with a fake pazo-midi."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

from fake_pazo_midi import read_calls, write_fake_pazo_midi
from test_morningdaw import _write_test_session

from pazo.builders import CASAL_STATE_VERSION
from pazo.bundle import BundleError, build_session_bundle, render_session_midi
from pazo.cli import main as cli_main
from pazo.mcp_server import create_mcp_server, tool_build_session_bundle
from pazo.manifest import load_manifest
from pazo.smf import SmfNote, notes_from_events, read_smf


def _clips_track(name: str = "Hook") -> dict[str, Any]:
    return {
        "name": name,
        "role": "melody",
        "chain": "midi",
        "midi_clips": [
            {
                "name": "A",
                "time": 4.0,
                "duration": 2.0,
                "notes": [
                    {"time": 0.0, "duration": 0.5, "key": 60, "velocity": 1.0},
                    {"time": 1.5, "duration": 4.0, "key": 62, "velocity": 64, "channel": 2},
                    {"time": 2.0, "duration": 1.0, "key": 64},  # past the clip end
                ],
            }
        ],
    }


def _write_clips_session(root: Path, **extra: Any) -> Path:
    manifest = {"title": "Clips Only", "tempo": 92.5, "tracks": [_clips_track()], **extra}
    path = root / "clips.pazo.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


@unittest.skipIf(sys.platform == "win32", "the fake pazo-midi is a shebang script")
class BundleMidiStageTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.helper = self.root / "bin" / "pazo-midi"
        # Never reach a real pazo-midi installed on this machine.
        patcher = mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(self.helper)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_layout_song_mid_and_report(self) -> None:
        write_fake_pazo_midi(self.helper)
        manifest_path = _write_test_session(self.root)
        out = self.root / "bundle"
        stage = build_session_bundle(manifest_path, out_dir=out)

        self.assertEqual(
            sorted(p.relative_to(out).as_posix() for p in out.rglob("*")),
            [
                "bundle.json",
                "midi",
                "midi/01-drums.mid",
                "midi/02-bass.mid",
                "midi/03-pad.mid",
                "midi/parts",
                "midi/parts/Morning Pulse - Bass - 01 Intro (4b).mid",
                "midi/parts/Morning Pulse - Drums - 01 Intro (4b).mid",
                "midi/parts/Morning Pulse - Pad - 01 Intro (4b).mid",
                "midi/song.mid",
            ],
        )
        song = read_smf(stage.song_path)
        self.assertEqual((song.format, song.ppq), (1, 960))
        self.assertEqual([t.name for t in song.tracks], ["Morning Pulse", "Drums", "Bass", "Pad"])
        self.assertEqual(song.markers, [(0, "Intro"), (4 * 3840, "Drop")])
        self.assertEqual(song.time_signatures, [(0, 4, 4)])
        self.assertEqual(
            notes_from_events(song.tracks[1].events), [SmfNote(0, 240, 9, 36, 100)]
        )

        report = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
        self.assertEqual(report["mode"], "midi")
        self.assertEqual(report["window"]["bars"], 12)
        self.assertAlmostEqual(report["window"]["end_s"], 22.5)
        self.assertEqual([t["renderer"] for t in report["tracks"]], ["pazo-midi"] * 3)
        self.assertEqual(report["tracks"][0]["midi"], "midi/01-drums.mid")
        self.assertIsNone(report["preview"])

        calls = read_calls(self.helper)
        self.assertEqual([c["args"][0] for c in calls], ["render"] * 3)  # arrangement: no info
        self.assertEqual([c["plugin"] for c in calls], ["TRADO", "CASAL", "CASAL"])
        self.assertIn(f'<CASAL version="{CASAL_STATE_VERSION}"', calls[1]["state"])
        args = calls[0]["args"]
        self.assertEqual(args[args.index("--bpm") + 1], "128")
        self.assertEqual(args[args.index("--time-sig") + 1], "4/4")

    def test_window_end_counts_half_beats_in_odd_eighth_meters(self) -> None:
        write_fake_pazo_midi(self.helper)
        manifest_path = _write_test_session(self.root)
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        raw["time_signature"] = "7/8"
        manifest_path.write_text(json.dumps(raw), encoding="utf-8")

        stage = build_session_bundle(manifest_path, out_dir=self.root / "bundle")
        self.assertEqual(stage.report["window"]["bars"], 12)
        # 12 bars x 3.5 beats at 128 BPM.
        self.assertAlmostEqual(stage.report["window"]["end_s"], 12 * 3.5 * 60 / 128)

    def test_one_file_per_track_and_part_and_a_rerun_drops_the_old_ones(self) -> None:
        # Beat 16 is the first of the second section: bar 5.
        write_fake_pazo_midi(self.helper, trado_notes=[(0, 0.25, 9, 36, 100), (16, 0.25, 9, 38, 90)])
        manifest_path = _write_test_session(self.root)
        out = self.root / "bundle"
        build_session_bundle(manifest_path, out_dir=out)
        drop = out / "midi" / "parts" / "Morning Pulse - Drums - 02 Drop (8b).mid"
        piece = read_smf(drop)
        self.assertEqual((piece.format, piece.tracks[0].end_tick), (0, 8 * 3840))
        self.assertEqual(notes_from_events(piece.tracks[0].events), [SmfNote(0, 240, 9, 38, 90)])
        report = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
        self.assertIn(
            {"track": 1, "part": 2, "name": "Drop", "bars": 8, "midi": f"midi/parts/{drop.name}"},
            report["parts"],
        )

        own = drop.with_name("my notes.mid")
        own.write_bytes(drop.read_bytes())
        write_fake_pazo_midi(self.helper)  # no second note: the Drop file has nothing to hold
        build_session_bundle(manifest_path, out_dir=out)
        self.assertFalse(drop.exists())
        self.assertTrue(own.exists())

    def test_without_arrangement_markers_come_from_helper_info(self) -> None:
        write_fake_pazo_midi(self.helper, parts=[("A", 2), ("B", 1)])
        manifest_path = _write_test_session(self.root)
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        del raw["arrangement"]
        manifest_path.write_text(json.dumps(raw), encoding="utf-8")

        stage = build_session_bundle(manifest_path)
        self.assertEqual(stage.out_dir, self.root)
        self.assertEqual(read_smf(stage.song_path).markers, [(0, "A"), (2 * 3840, "B")])
        self.assertEqual(stage.report["window"]["bars"], 3)
        self.assertEqual(
            [c["args"][0] for c in read_calls(self.helper)], ["render", "info", "render", "render"]
        )

    def test_midi_clips_session_needs_no_helper(self) -> None:
        stage = build_session_bundle(_write_clips_session(self.root))
        self.assertEqual(stage.warnings, ())
        track = read_smf(stage.tracks[0].path)
        self.assertEqual((track.format, track.ppq), (0, 960))
        self.assertEqual(
            notes_from_events(track.tracks[0].events),
            [SmfNote(3840, 480, 0, 60, 127), SmfNote(5280, 480, 2, 62, 64)],
        )
        self.assertEqual(track.tracks[0].end_tick, 5760)

    def test_missing_helper_skips_sequencer_tracks(self) -> None:
        manifest_path = _write_test_session(self.root)
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        raw["tracks"].append(_clips_track())
        manifest_path.write_text(json.dumps(raw), encoding="utf-8")
        manifest = load_manifest(manifest_path)

        stage = render_session_midi(manifest, self.root / "partial")
        self.assertEqual([t.renderer for t in stage.tracks], ["none"] * 3 + ["clips"])
        self.assertIn("pazo-midi unavailable", stage.tracks[0].skipped_reason)
        self.assertEqual(len(stage.warnings), 3)
        self.assertEqual(len(read_smf(stage.song_path).tracks), 5)

        with self.assertRaises(BundleError) as ctx:
            render_session_midi(manifest, self.root / "strict", require_all=True)
        self.assertEqual((ctx.exception.code, ctx.exception.exit_code), ("midi_export_unavailable", 3))
        for fragment in ("'Drums'", "'Bass'", "'Pad'", "pazo doctor"):
            self.assertIn(fragment, str(ctx.exception))
        self.assertFalse((self.root / "strict").exists())

    def test_nothing_renderable_is_an_error(self) -> None:
        with self.assertRaises(BundleError) as ctx:
            build_session_bundle(_write_test_session(self.root), out_dir=self.root / "out")
        self.assertEqual(ctx.exception.code, "midi_export_unavailable")
        self.assertFalse((self.root / "out").exists())

    def test_helper_failure_writes_nothing(self) -> None:
        write_fake_pazo_midi(self.helper, fail="CASAL")
        with self.assertRaises(BundleError) as ctx:
            build_session_bundle(_write_test_session(self.root), out_dir=self.root / "out")
        self.assertEqual((ctx.exception.code, ctx.exception.exit_code), ("midi_export_failed", 4))
        self.assertIn("forced failure", str(ctx.exception))
        self.assertEqual(list((self.root / "out").rglob("*.mid")), [])
        self.assertFalse((self.root / "out" / "bundle.json").exists())

    def test_rejected_song_names_the_plugin_reason(self) -> None:
        # When validate_asset passed the song, the bundle said only
        # "not a valid Trado state" three times.
        reason = "styles[0].anchor[0].pattern.kick: tiene 4 compases y el máximo es 2"
        write_fake_pazo_midi(self.helper, reject_song=reason)
        with self.assertRaises(BundleError) as ctx:
            build_session_bundle(_write_test_session(self.root), out_dir=self.root / "out")
        self.assertEqual((ctx.exception.code, ctx.exception.exit_code), ("invalid_song", 4))
        self.assertIn("Trado rejects the song of track 'Drums'", str(ctx.exception))
        self.assertIn(reason, str(ctx.exception))
        self.assertIn("validate_asset", str(ctx.exception))
        song_calls = [c["args"] for c in read_calls(self.helper) if "--song" in c["args"]]
        self.assertEqual([a[a.index("--plugin") + 1] for a in song_calls], ["trado"])

    def test_cli_exit_codes(self) -> None:
        manifest_path = str(_write_test_session(self.root))
        out = str(self.root / "cli")

        def run(*argv: str) -> tuple[int, str]:
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                try:
                    return cli_main(list(argv)), buf.getvalue()
                except SystemExit as exc:
                    return int(exc.code), buf.getvalue()

        self.assertEqual(run("bundle", manifest_path, "--midi", "--out", out)[0], 3)
        write_fake_pazo_midi(self.helper, fail="TRADO")
        self.assertEqual(run("bundle", manifest_path, "--midi", "--out", out)[0], 4)
        write_fake_pazo_midi(self.helper)
        code, text = run("bundle", manifest_path, "--midi", "--out", out)
        self.assertEqual(code, 0, text)
        self.assertIn("midi/01-drums.mid", text)
        self.assertEqual(run("bundle", manifest_path)[0], 2)
        self.assertEqual(run("bundle", str(self.root / "no.pazo.json"), "--midi")[0], 1)

    def test_cli_argument_parsing(self) -> None:
        with mock.patch("pazo.cli.cmd_bundle", return_value=0) as cmd:
            self.assertEqual(cli_main(["bundle", "s.pazo.json", "--midi", "--out", "o"]), 0)
            cmd.assert_called_once_with("s.pazo.json", mode="midi", out_dir="o")
            cmd.reset_mock()
            cli_main(["bundle", "s.pazo.json", "--midi"])
            cmd.assert_called_once_with("s.pazo.json", mode="midi", out_dir=None)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            cli_main(["bundle", "s.pazo.json"])
        self.assertEqual(ctx.exception.code, 2)

    def test_mcp_tool_behaviour_and_registration(self) -> None:
        manifest_path = str(_write_test_session(self.root))
        out = str(self.root / "mcp")
        self.assertEqual(tool_build_session_bundle()["code"], "usage")
        res = tool_build_session_bundle(manifest_path, out_dir=out)
        self.assertFalse(res["ok"])
        self.assertEqual((res["code"], res["exit_code"]), ("midi_export_unavailable", 3))
        write_fake_pazo_midi(
            self.helper,
            casal_notes=[(0, 0.5, 0, 60, 90), (1, 0.5, 0, 61, 90),
                         (2, 0.5, 0, 73, 90), (3, 0.5, 0, 62, 0)],
        )
        res = tool_build_session_bundle(manifest_path, out_dir=out)
        self.assertTrue(res["ok"], res)
        self.assertEqual(Path(res["song_path"]), Path(out) / "midi" / "song.mid")
        self.assertTrue((Path(out) / "bundle.json").is_file())
        self.assertEqual(res["tracks"][0]["name"], "Drums")
        self.assertEqual(res["tracks"][1]["pitch_classes"], [0, 1])
        report = json.loads((Path(out) / "bundle.json").read_text())
        self.assertEqual(report["tracks"][1]["pitch_classes"], [0, 1])
        bad = tool_build_session_bundle(manifest_path, mode="preview", out_dir=out)
        self.assertEqual((bad["ok"], bad["code"]), (False, "usage"))
        missing = tool_build_session_bundle(str(self.root / "no.pazo.json"))
        self.assertFalse(missing["ok"])
        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' SDK not installed")
        tools = server._tool_manager._tools
        self.assertIn("build_session_bundle", tools)
        props = tools["build_session_bundle"].parameters["properties"]
        self.assertEqual(set(props), {"manifest_path", "mode", "out_dir"})
        self.assertEqual(props["mode"]["default"], "midi")


if __name__ == "__main__":
    unittest.main()
