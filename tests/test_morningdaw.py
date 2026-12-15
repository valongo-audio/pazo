"""Unit and integration tests for Pazo's MorningDAW (.mdproject v4) writer, validator, CLI, and MCP."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

from fake_pazo_midi import read_calls, write_fake_pazo_midi
from synth_sketch import surge_sketch, vital_sketch
from pazo.builders import (
    build_casal_vstpreset,
    build_reza_vstpreset,
    build_surge_vstpreset,
    build_trado_vstpreset,
    build_vital_vstpreset,
)
from pazo.builders.reza_state import MASTER_PARAM_SPECS, REZA_NUM_VOICES, VOICE_PARAM_SPECS
from pazo.cli import detect_and_validate_asset, main as cli_main
from pazo.mcp_server import (
    build_morningdaw_project as mcp_build_morningdaw_project,
    create_mcp_server,
    tool_build_morningdaw_project,
    tool_validate_asset,
)
from pazo.morningdaw import (
    DEFAULT_MORNINGDAW_PLUGINS,
    MORNINGDAW_FORMAT,
    MORNINGDAW_RDV3_MAGIC,
    MORNINGDAW_VERSION,
    MorningDawBuildError,
    _hex_to_abgr,
    build_morningdaw_project,
    pack_morningdaw_rdv3_state,
    unpack_morningdaw_rdv3_state,
    validate_morningdaw_project,
)
from pazo.morningdaw_cells import Note, cells_to_notes, notes_to_cells, slice_notes
from pazo.smf import notes_from_events, read_smf
from pazo.state_packers import unpack_vst3_preset_raw
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset


_SCENE_CELLS_REF = Path(__file__).parent / "fixtures" / "morningdaw" / "scene_cells_ref.json"


def _sample_trado_song() -> dict[str, Any]:
    return {
        "schema": 1,
        "type": "song",
        "name": "Morning Pulse",
        "bpm": 128,
        "parts": [
            {
                "name": "Intro",
                "length": 16,
                "bars": 4,
                "rows": [{"instrument": "kick", "steps": "1000100010001000"}],
            },
            {
                "name": "Drop",
                "length": 16,
                "bars": 8,
                "rows": [{"instrument": "kick", "steps": "1000100010001000"}],
            },
        ],
    }


def _sample_casal_song() -> dict[str, Any]:
    return {
        "format": "casal-song",
        "version": 1,
        "id": "morning-pulse",
        "name": "Morning Pulse",
        "bpm": 128,
        "key": {"root": "A#", "scale": "Natural minor"},
        "parts": [
            {"name": "Intro", "bars": 4},
            {"name": "Drop", "bars": 8},
        ],
        "tracks": [
            {
                "name": "Bass",
                "patterns": [
                    {"name": "Intro", "rate": "1/16", "length": 16},
                    {"name": "Drop", "rate": "1/16", "length": 16},
                ],
            },
            {
                "name": "Pad",
                "patterns": [
                    {"name": "Intro", "rate": "1/16", "length": 16},
                    {"name": "Drop", "rate": "1/16", "length": 16},
                ],
            },
        ],
    }


def _sample_reza_xml() -> str:
    root = ET.Element("REZA", {"version": "16"})
    ET.SubElement(root, "GLOBAL", {"midiChannel": "0", "kitName": "Morning Kit", "ccvoice": "0"})
    master_attrs: dict[str, str] = {}
    for pname, lo, hi in MASTER_PARAM_SPECS:
        val = 0.0 if lo <= 0.0 <= hi else lo
        master_attrs[pname] = f"{val:.2f}"
    ET.SubElement(root, "MASTER", master_attrs)
    for idx in range(REZA_NUM_VOICES):
        v_attrs: dict[str, str] = {
            "index": str(idx),
            "midiNote": str(36 + idx),
            "chokeGroup": "0",
            "outputBus": "0",
        }
        for pname, lo, hi in VOICE_PARAM_SPECS:
            val = 0.0 if lo <= 0.0 <= hi else lo
            v_attrs[pname] = f"{val:.2f}"
        ET.SubElement(root, "VOICE", v_attrs)
    return ET.tostring(root, encoding="unicode")


def _write_test_session(root: Path) -> Path:
    trado_path = root / "drums.tradosong"
    reza_path = root / "drums.rezakit"
    casal_path = root / "harmony.casalsong"
    vital_path = root / "bass.vital"
    surge_path = root / "pad.fxp"

    trado_path.write_text(json.dumps(_sample_trado_song(), indent=2), encoding="utf-8")
    reza_path.write_text(_sample_reza_xml(), encoding="utf-8")
    casal_path.write_text(json.dumps(_sample_casal_song(), indent=2), encoding="utf-8")
    create_vital_preset(vital_path, "Morning Sub Bass", "bass", **vital_sketch("bass"))
    create_surge_preset(surge_path, "Morning Glass Pad", "pad", **surge_sketch("pad"))

    manifest = {
        "title": "Morning Pulse",
        "tempo": 128,
        "time_signature": "4/4",
        "key": "Bb minor",
        "arrangement": [
            {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
            {"name": "Drop", "bars": 8, "trado_part": 1, "casal_part": 1},
        ],
        "master": {
            "volume_db": -1.0,
            "pan": 0.5,
        },
        "tracks": [
            {
                "name": "Drums",
                "role": "drums",
                "color": "#D94E4E",
                "volume_db": -2.0,
                "pan": 0.5,
                "trado": {"song": str(trado_path)},
            },
            {
                "name": "Bass",
                "role": "bass",
                "color": "#4A6FA5",
                "volume_db": -3.5,
                "pan": 0.5,
                "casal": {"song": str(casal_path), "track": "Bass"},
                "vital": {"preset": str(vital_path), "role": "bass"},
            },
            {
                "name": "Pad",
                "role": "pad",
                "color": "#8E6BBF",
                "volume_db": -5.0,
                "pan": 0.65,
                "casal": {"song": str(casal_path), "track": "Pad"},
                "surge": {"preset": str(surge_path), "role": "pad"},
            },
        ],
    }
    manifest_path = root / "session.pazo.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


class MorningDawTests(unittest.TestCase):
    def test_rdv3_pack_unpack_roundtrip_all_five_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vital_path = root / "bass.vital"
            surge_path = root / "pad.fxp"
            create_vital_preset(vital_path, "RDV3 Bass", "bass", **vital_sketch("bass"))
            create_surge_preset(surge_path, "RDV3 Pad", "pad", **surge_sketch("pad"))

            samples = {
                "trado": unpack_vst3_preset_raw(build_trado_vstpreset(_sample_trado_song())[1])[1],
                "reza": unpack_vst3_preset_raw(build_reza_vstpreset(_sample_reza_xml())[1])[1],
                "casal": unpack_vst3_preset_raw(build_casal_vstpreset(_sample_casal_song())[1])[1],
                "vital": unpack_vst3_preset_raw(build_vital_vstpreset(vital_path, role="bass")[1])[1],
                "surge": unpack_vst3_preset_raw(build_surge_vstpreset(surge_path, role="pad")[1])[1],
            }
            for key, comp_chunk in samples.items():
                encoded = pack_morningdaw_rdv3_state(comp_chunk)
                raw = base64.b64decode(encoded)
                self.assertEqual(raw[:4], MORNINGDAW_RDV3_MAGIC, key)
                self.assertEqual(struct.unpack_from("<I", raw, 4)[0], len(comp_chunk), key)
                self.assertEqual(raw[-4:], b"\x00\x00\x00\x00", key)
                u_comp, u_ctrl = unpack_morningdaw_rdv3_state(encoded)
                self.assertEqual(u_comp, comp_chunk, key)
                self.assertEqual(u_ctrl, b"", key)

        with self.assertRaises(ValueError):
            unpack_morningdaw_rdv3_state(base64.b64encode(b"XXXX\x00\x00\x00\x00\x00\x00\x00\x00").decode())
        with self.assertRaises(ValueError):
            unpack_morningdaw_rdv3_state(base64.b64encode(b"RDV3\xff\x00\x00\x00abc\x00").decode())

    def test_hex_to_abgr_matches_morningdaw_imgui_layout(self) -> None:
        self.assertEqual(_hex_to_abgr("#D94E4E"), 0xFF4E4ED9)
        self.assertEqual(_hex_to_abgr("#4A6FA5"), 0xFFA56F4A)
        self.assertEqual(_hex_to_abgr("#8E6BBF"), 0xFFBF6B8E)

    def test_build_and_validate_multi_track_morningdaw_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)
            res = build_morningdaw_project(manifest_path, sync_presets=False)

            self.assertEqual(res.daw, "morningdaw")
            self.assertEqual(res.track_count, 3)
            self.assertEqual(res.output_path, (root / "morning-pulse.mdproject").resolve())
            self.assertEqual(
                set(res.plugin_states),
                {"Drums:trado", "Bass:casal", "Bass:vital", "Pad:casal", "Pad:surge"},
            )
            self.assertEqual(validate_morningdaw_project(res.output_path), [])

            doc = json.loads(res.output_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["format"], MORNINGDAW_FORMAT)
            self.assertEqual(doc["version"], MORNINGDAW_VERSION)
            song = doc["songs"][0]
            self.assertEqual(song["title"], "Morning Pulse")
            self.assertEqual(song["bpm"], 128)
            self.assertEqual(song["key"], 10)  # Bb
            self.assertEqual(song["scale"], "Minor")
            self.assertEqual(song["tracks"], 3)
            self.assertEqual(song["track_ids"], [1, 2, 3])
            self.assertEqual(song["track_kinds"], [7, 7, 7])
            self.assertEqual(song["track_inst"], [0, 1, 2])  # Drums: Trado alone, no instrument
            self.assertEqual(song["arr_clips"], [])
            # 12 bars * 16 rows/bar = 192 rows -> 3 patterns of 64 rows
            self.assertEqual(len(song["patterns"]), 3)
            self.assertEqual(song["order"], [0, 1, 2])
            self.assertEqual(len(song["markers"]), 2)
            self.assertEqual(song["markers"][0]["name"], "Intro")
            self.assertEqual(song["markers"][0]["start"], 0.0)
            self.assertEqual(song["markers"][1]["name"], "Drop")
            self.assertEqual(song["markers"][1]["start"], 64.0)

            self.assertEqual(song["track_mix"][0]["color"], 0xFF4E4ED9)
            self.assertAlmostEqual(song["track_mix"][2]["pan"], 0.3, places=5)

            # Sequencers sit in track_dsp with inst_side=1 and on=1
            self.assertEqual(song["track_dsp"][0][0]["clap_id"], DEFAULT_MORNINGDAW_PLUGINS["trado"].clap_id)
            self.assertEqual(song["track_dsp"][0][0]["inst_side"], 1)
            self.assertEqual(song["track_dsp"][0][0]["on"], 1)
            self.assertEqual(song["track_dsp"][1][0]["clap_id"], DEFAULT_MORNINGDAW_PLUGINS["casal"].clap_id)
            self.assertEqual(song["track_dsp"][2][0]["clap_id"], DEFAULT_MORNINGDAW_PLUGINS["casal"].clap_id)

            # Instruments sit in instruments[] with verified VST3 clap_ids
            # Drums is Trado alone: it has no instrument of its own (the musician loads one).
            self.assertEqual(len(song["instruments"]), 2)
            self.assertEqual(song["instruments"][0]["clap_id"], DEFAULT_MORNINGDAW_PLUGINS["vital"].clap_id)
            self.assertEqual(song["instruments"][1]["clap_id"], DEFAULT_MORNINGDAW_PLUGINS["surge"].clap_id)

            # Tampering checks caught by validator
            bad_doc = json.loads(res.output_path.read_text(encoding="utf-8"))
            bad_doc["songs"][0]["track_dsp"][0][0]["on"] = 0
            bad_doc["songs"][0]["track_dsp"][1][0]["inst_side"] = 0
            bad_doc["songs"][0]["instruments"][1]["clap_state"] = pack_morningdaw_rdv3_state(b"NOT_VITAL")
            bad_path = root / "corrupt.mdproject"
            bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
            errs = validate_morningdaw_project(bad_path)
            self.assertGreaterEqual(len(errs), 3)

    def test_cli_build_and_validate_morningdaw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)
            out1 = root / "out_explicit.mdproject"
            out2 = root / "out_autodetect.mdproject"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["build", str(manifest_path), "-o", str(out1), "--daw", "morningdaw"])
            self.assertEqual(rc, 0)
            self.assertTrue(out1.is_file())
            self.assertIn("DAW: morningdaw", buf.getvalue())

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli_main(["build", str(manifest_path), "-o", str(out2)])
            self.assertEqual(rc2, 0)
            self.assertTrue(out2.is_file())
            self.assertIn("DAW: morningdaw", buf2.getvalue())

            kind, errs = detect_and_validate_asset(out1)
            self.assertEqual(kind, "morningdaw")
            self.assertEqual(errs, [])

            buf_val = io.StringIO()
            with redirect_stdout(buf_val):
                rc_val = cli_main(["validate", str(out1)])
            self.assertEqual(rc_val, 0)
            self.assertIn("[OK] morningdaw:", buf_val.getvalue())

    def test_mcp_build_morningdaw_project_and_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)
            out = root / "mcp_out.mdproject"

            res = mcp_build_morningdaw_project(
                manifest_path=str(manifest_path),
                output_path=str(out),
                sync_presets=False,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["daw"], "morningdaw")
            self.assertEqual(res["track_count"], 3)
            self.assertEqual(Path(res["output_path"]), out.resolve())

            val = tool_validate_asset(path=str(out))
            self.assertTrue(val["valid"], val)
            self.assertEqual(val["kind"], "morningdaw")

            err = tool_build_morningdaw_project()
            self.assertFalse(err["ok"])

        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' SDK not installed")
        if hasattr(server, "_tool_manager") and hasattr(server._tool_manager, "_tools"):
            self.assertIn("build_morningdaw_project", server._tool_manager._tools)


class MorningDawCellCodecTests(unittest.TestCase):
    def test_chord_shares_one_cell_with_note_offset_and_first_column_vol(self) -> None:
        notes = [Note(240, 60, 64, 90), Note(240, 60, 60, 100), Note(240, 60, 67, 80)]
        cells, dropped = notes_to_cells(notes, track_col=2, inst=3, ticks_per_row=120)
        self.assertEqual(dropped, 0)
        self.assertEqual(
            cells,
            [
                {
                    "t": 2,
                    "r": 2,
                    "inst": 3,
                    "vol": 100,
                    "note": 62,
                    "note2": 66,
                    "note3": 69,
                    "tm": [[0, 0, 128, 100], [1, 0, 128, 90], [2, 0, 128, 80]],
                }
            ],
        )

    def test_overlap_takes_next_column_and_free_column_is_reused(self) -> None:
        notes = [Note(0, 360, 36, 100), Note(120, 60, 38, 90), Note(360, 60, 40, 80)]
        cells, _ = notes_to_cells(notes, 0, 1, 120)
        self.assertEqual([c["r"] for c in cells], [0, 1, 3])
        # The held note keeps column 0, so row 1 has `note2` without `note`.
        self.assertNotIn("note", cells[1])
        self.assertEqual(cells[1]["note2"], 40)
        self.assertEqual(cells[1]["vol"], 90)
        self.assertEqual(cells[2]["note"], 42)

    def test_two_short_notes_in_one_row_use_two_columns(self) -> None:
        cells, _ = notes_to_cells([Note(0, 30, 42, 100), Note(60, 30, 42, 60)], 0, 1, 120)
        self.assertEqual(len(cells), 1)
        self.assertEqual(cells[0]["tm"], [[0, 0, 64, 100], [1, 32768, 64, 60]])

    def test_nudge_long_gate_and_clamps(self) -> None:
        cells, _ = notes_to_cells([Note(373, 1200, 41, 200)], 0, 1, 120)
        self.assertEqual(cells[0]["r"], 3)
        self.assertEqual(cells[0]["tm"], [[0, round(13 * 65536 / 120), 2560, 127]])
        cells, _ = notes_to_cells([Note(0, 0, 41, 0)], 0, 1, 120)
        self.assertEqual(cells[0]["tm"], [[0, 0, 1, 1]])

    def test_seventeenth_simultaneous_note_is_dropped(self) -> None:
        notes = [Note(0, 480, 40 + i, 100) for i in range(17)]
        cells, dropped = notes_to_cells(notes, 0, 1, 120)
        self.assertEqual(dropped, 1)
        self.assertEqual(cells[0]["note16"], 40 + 15 + 2)
        self.assertEqual(len(cells[0]["tm"]), 16)

    def test_encode_decode_roundtrip_at_960_ppq(self) -> None:
        notes = [
            Note(0, 239, 36, 100),
            Note(1, 1920, 48, 70),
            Note(239, 1, 36, 1),
            Note(240, 241, 36, 127),
            Note(100_003, 4001, 127, 64),
            Note(100_003, 4001, 0, 64),
        ]
        cells, dropped = notes_to_cells(notes, 0, 1, 240)
        self.assertEqual(dropped, 0)
        decoded = cells_to_notes(cells, 240)
        expected = sorted(notes, key=lambda n: (n.start, n.note))
        self.assertEqual([(n.note, n.vel) for n in decoded], [(n.note, n.vel) for n in expected])
        for got, want in zip(decoded, expected):
            self.assertAlmostEqual(got.start, want.start, delta=0.01)
            self.assertLessEqual(got.length, max(want.length, 240 / 256))
            self.assertAlmostEqual(got.length, want.length, delta=1)

    def test_decode_skips_empty_cells_and_rejects_untimed_notes(self) -> None:
        self.assertEqual(cells_to_notes([{"t": 0, "r": 4, "inst": 1, "vol": 90}], 120), [])
        with self.assertRaises(ValueError):
            cells_to_notes([{"t": 0, "r": 0, "inst": 1, "note": 38}], 120)

    def test_slice_cuts_at_end_and_does_not_retrigger(self) -> None:
        notes = [
            Note(0, 960, 30, 100),  # still sounding at 480: not re-triggered
            Note(480, 120, 31, 100),
            Note(840, 480, 32, 90),  # cut at 960
            Note(960, 120, 33, 100),  # belongs to the next window
        ]
        self.assertEqual(
            slice_notes(notes, 480, 960),
            [Note(0, 120, 31, 100), Note(360, 120, 32, 90)],
        )

    def test_reference_cells_match_morningdaw_export_and_reencode(self) -> None:
        ref = json.loads(_SCENE_CELLS_REF.read_text(encoding="utf-8"))
        tpr = ref["ticks_per_row"]
        for case in ref["cases"]:
            with self.subTest(track=case["track"]):
                decoded = cells_to_notes(case["cells"], tpr)
                got = sorted(decoded, key=lambda n: (n.note, n.start))
                want = sorted(case["export_notes_480ppq"], key=lambda n: (n["note"], n["start"]))
                self.assertEqual(
                    [(n.note, n.vel) for n in got], [(n["note"], n["vel"]) for n in want]
                )
                for g, w in zip(got, want):
                    self.assertAlmostEqual(g.start, w["start"], delta=1)
                    self.assertAlmostEqual(g.length, w["length"], delta=1)

                cells, dropped = notes_to_cells(decoded, case["t"], case["inst"], tpr)
                self.assertEqual(dropped, 0)
                self.assertEqual(cells, case["cells"])


def _scene_doc(linear_doc: dict[str, Any]) -> dict[str, Any]:
    """Hand-add two scenes (the second one silent) to a built `linear` project."""
    doc = json.loads(json.dumps(linear_doc))
    song = doc["songs"][0]
    first = len(song["patterns"])
    drums = {"t": 0, "r": 0, "inst": 0, "vol": 100, "note": 38, "tm": [[0, 0, 128, 100]]}
    bass = {"t": 1, "r": 63, "inst": 1, "vol": 90, "note2": 36, "tm": [[1, 65535, 4096, 90]]}
    song["patterns"] += [{"rows": 64, "cells": [drums, bass]}, {"rows": 128, "cells": []}]
    song["stage"] = [
        {
            "name": "Intro",
            "pattern": first,
            "clips": [
                {"track_id": 1, "rows": 64, "name": "Drums · Intro"},
                {"track_id": 2, "rows": 64, "name": "Bass · Intro"},
            ],
        },
        {"name": "Drop", "pattern": first + 1, "clips": []},
    ]
    for dsp_list in song["track_dsp"]:
        for dev in dsp_list:
            dev["on"] = 0
    return doc


class MorningDawSceneValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        res = build_morningdaw_project(_write_test_session(cls.root), sync_presets=False)
        cls.linear = json.loads(res.output_path.read_text(encoding="utf-8"))

    def _errors(self, doc: dict[str, Any]) -> list[str]:
        path = self.root / "scene.mdproject"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return validate_morningdaw_project(path)

    def test_valid_scene_project(self) -> None:
        self.assertEqual(self._errors(_scene_doc(self.linear)), [])

    def test_each_rule_has_a_failing_case(self) -> None:
        def scene(s: dict[str, Any]) -> dict[str, Any]:
            return s["stage"][0]

        def clip(s: dict[str, Any]) -> dict[str, Any]:
            return scene(s)["clips"][0]

        def cell(s: dict[str, Any]) -> dict[str, Any]:
            return s["patterns"][scene(s)["pattern"]]["cells"][0]

        cases: list[tuple[str, Any]] = [
            ("stage must be a list", lambda s: s.update(stage={"name": "Intro"})),
            ("stage[0] must be a JSON object", lambda s: s["stage"].__setitem__(0, 3)),
            ("out of range for", lambda s: scene(s).update(pattern=99)),
            ("already used", lambda s: s["stage"][1].update(pattern=scene(s)["pattern"])),
            ("must not appear in 'order'", lambda s: s["order"].append(scene(s)["pattern"])),
            ("integer 'rows'", lambda s: s["patterns"][scene(s)["pattern"]].pop("rows")),
            ("clips must be a list", lambda s: scene(s).pop("clips")),
            ("clips[0] must be a JSON object", lambda s: scene(s)["clips"].__setitem__(0, 3)),
            ("is not in 'track_ids'", lambda s: clip(s).update(track_id=9)),
            ("two clips", lambda s: scene(s)["clips"].append(dict(clip(s)))),
            ("rows=0 outside", lambda s: clip(s).update(rows=0)),
            ("rows=65 outside", lambda s: clip(s).update(rows=65)),
            ("cells must be a list", lambda s: s["patterns"][scene(s)["pattern"]].pop("cells")),
            ("cells[0] must be a JSON object", lambda s: s["patterns"][scene(s)["pattern"]]["cells"].__setitem__(0, 3)),
            ("'t'=7 out of range", lambda s: cell(s).update(t=7)),
            ("has no clip", lambda s: cell(s).update(t=2, inst=3)),
            ("does not match track_inst", lambda s: cell(s).update(inst=2)),
            ("'r'=64 outside", lambda s: cell(s).update(r=64)),
            ("'note'=1 outside", lambda s: cell(s).update(note=1)),
            ("'note'=130 outside", lambda s: cell(s).update(note=130)),
            ("'tm' must be a list", lambda s: cell(s).update(tm=0)),
            ("must be [col, nudge, gate, vel]", lambda s: cell(s).update(tm=[[0, 0, 128]])),
            ("names no note", lambda s: cell(s).update(tm=[[1, 0, 128, 100]])),
            ("nudge 65536", lambda s: cell(s).update(tm=[[0, 65536, 128, 100]])),
            ("gate 0", lambda s: cell(s).update(tm=[[0, 0, 0, 100]])),
            ("vel 128", lambda s: cell(s).update(tm=[[0, 0, 128, 128]])),
            ("expected on=0", lambda s: s["track_dsp"][0][0].update(on=1)),
        ]
        for expected, mutate in cases:
            with self.subTest(expected):
                doc = _scene_doc(self.linear)
                mutate(doc["songs"][0])
                errors = self._errors(doc)
                self.assertTrue(any(expected in e for e in errors), errors)


_MORNINGDAW_BIN = Path(
    os.environ.get("MORNINGDAW_BIN") or "/Applications/MorningDaw.app/Contents/MacOS/MorningDaw"
)

# (beat, beats, channel, key, velocity). Sections: bars 1-4 and 5-12, 4/4.
_TRADO_NOTES = [
    (0.0, 0.25, 9, 36, 100),
    (0.5, 0.25, 9, 42, 70),
    (1.0 + 7 / 960, 0.25, 9, 38, 127),  # off the grid
    (16.0, 0.5, 9, 36, 101),
    (47.75, 0.25, 9, 46, 1),
]
_CASAL_NOTES = [
    (0.0, 3.0, 0, 48, 90),
    (0.0, 3.0, 0, 55, 80),
    (1.0, 0.5, 0, 60, 60),
    (15.0, 4.0, 0, 50, 85),  # crosses into the second section: cut at beat 16
    (20.0, 28.0, 0, 52, 75),
]


def _decode_scenes(song: dict[str, Any]) -> list[list[list[tuple[int, int, int, int]]]]:
    """Per scene, per track column: `(start, length, note, vel)` at 960 PPQ."""
    result = []
    for scene in song["stage"]:
        cells = song["patterns"][scene["pattern"]]["cells"]
        result.append(
            [
                [
                    (round(n.start), round(n.length), n.note, n.vel)
                    for n in cells_to_notes([c for c in cells if c["t"] == col], 240)
                ]
                for col in range(song["tracks"])
            ]
        )
    return result


def _decode_timeline(song: dict[str, Any]) -> list[list[tuple[int, int, int, int]]]:
    """Per track column: `(start, length, note, vel)` at 960 PPQ over the linear timeline."""
    rows = song["rows"]
    out = []
    for col in range(song["tracks"]):
        cells = [
            dict(c, r=c["r"] + pos * rows)
            for pos, index in enumerate(song["order"])
            for c in song["patterns"][index]["cells"]
            if c["t"] == col
        ]
        out.append([(round(n.start), round(n.length), n.note, n.vel) for n in cells_to_notes(cells, 240)])
    return out


@unittest.skipIf(sys.platform == "win32", "the fake pazo-midi is a shebang script")
class MorningDawScenesWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.helper = self.root / "bin" / "pazo-midi"
        # Never reach a real pazo-midi installed on this machine.
        patcher = mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(self.helper)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.manifest_path = _write_test_session(self.root)

    def _fake(self, **kwargs: Any) -> None:
        kwargs.setdefault("trado_notes", _TRADO_NOTES)
        kwargs.setdefault("casal_notes", _CASAL_NOTES)
        write_fake_pazo_midi(self.helper, **kwargs)

    def _edit_manifest(self, **changes: Any) -> None:
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        raw.update(changes)
        raw = {k: v for k, v in raw.items() if v is not None}
        self.manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    def _build(self, name: str = "scenes.mdproject", **kwargs: Any) -> tuple[Any, dict[str, Any]]:
        res = build_morningdaw_project(
            self.manifest_path, self.root / name, sync_presets=False, **kwargs
        )
        return res, json.loads(res.output_path.read_text(encoding="utf-8"))["songs"][0]

    def test_linear_is_the_default_and_unchanged_by_scenes(self) -> None:
        self._fake()
        default, _ = self._build("a.mdproject")
        linear, _ = self._build("b.mdproject", layout="linear")
        self.assertEqual(default.output_path.read_bytes(), linear.output_path.read_bytes())
        self.assertFalse((self.root / "midi").exists())
        self.assertEqual(read_calls(self.helper), [])

        _, linear_song = self._build("c.mdproject")
        _, scenes = self._build(layout="scenes")
        timeline = len(linear_song["patterns"])
        # Undoing the three scene changes gives the linear song back.
        del scenes["stage"]
        del scenes["patterns"][timeline:]
        for dsp_list in scenes["track_dsp"]:
            for device in dsp_list:
                device["on"] = 1
        self.assertEqual(scenes, linear_song)

    def test_scenes_follow_sections_and_clips_decode_to_sliced_notes(self) -> None:
        self._fake()
        res, song = self._build(layout="scenes")
        self.assertEqual(validate_morningdaw_project(res.output_path), [])
        self.assertTrue((self.root / "midi" / "01-drums.mid").is_file())
        self.assertFalse((self.root / "bundle.json").exists())

        self.assertEqual([s["name"] for s in song["stage"]], ["Intro", "Drop"])
        self.assertEqual([s["pattern"] for s in song["stage"]], [3, 4])
        self.assertEqual(song["order"], [0, 1, 2])
        self.assertEqual([m["name"] for m in song["markers"]], ["Intro", "Drop"])
        self.assertEqual([song["patterns"][i]["rows"] for i in (3, 4)], [64, 128])
        self.assertEqual(
            song["stage"][0]["clips"],
            [
                {"track_id": 1, "rows": 64, "name": "Drums · Intro"},
                {"track_id": 2, "rows": 64, "name": "Bass · Intro"},
                {"track_id": 3, "rows": 64, "name": "Pad · Intro"},
            ],
        )
        self.assertEqual([d["on"] for dsp in song["track_dsp"] for d in dsp], [0, 0, 0])

        intro, drop = _decode_scenes(song)
        self.assertEqual(
            intro[0], [(0, 240, 36, 100), (480, 240, 42, 70), (967, 240, 38, 127)]
        )
        self.assertEqual(drop[0], [(0, 480, 36, 101), (30480, 240, 46, 1)])
        casal_intro = [
            (0, 2880, 48, 90),
            (0, 2880, 55, 80),
            (960, 480, 60, 60),
            (14400, 960, 50, 85),  # cut at the section end
        ]
        self.assertEqual(intro[1], casal_intro)
        self.assertEqual(intro[2], casal_intro)
        self.assertEqual(drop[1], [(3840, 26880, 52, 75)])  # the held note is not re-triggered

        # pazo-midi plays the very state the project embeds.
        states = [c["state"] for c in read_calls(self.helper)]
        self.assertEqual(len(states), 3)
        for dsp_list, state in zip(song["track_dsp"], states):
            comp, _ = unpack_morningdaw_rdv3_state(dsp_list[0]["clap_state"])
            if state.startswith("<?xml"):
                state = state.split("?>", 1)[1].lstrip()
            self.assertIn(state.strip().encode("utf-8")[-200:], comp)

    def test_repeated_names_silent_sections_and_dropped_data_warn(self) -> None:
        self._edit_manifest(
            arrangement=[
                {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
                {"name": "Drop", "bars": 8, "trado_part": 1, "casal_part": 1},
                {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
                {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
            ]
        )
        self._fake(
            trado_notes=[(0.0, 0.25, 9, 36, 100)],
            casal_notes=[(0.0, 1.0, 0, 40 + i, 90) for i in range(17)],
            casal_messages=[(0.0, 0xE0, 0, 80)],
        )
        res, song = self._build(layout="scenes")
        self.assertEqual(
            [s["name"] for s in song["stage"]], ["Intro", "Drop", "Intro 2", "Intro 3"]
        )
        self.assertEqual([len(s["clips"]) for s in song["stage"]], [3, 0, 0, 0])
        warnings = "\n".join(res.warnings)
        for fragment in (
            "cc_dropped: track 'Bass'",
            "cc_dropped: track 'Pad'",
            "columns_full: track 'Bass': 1 note(s)",
            "silent_section: scene 'Intro 3'",
        ):
            self.assertIn(fragment, warnings)
        self.assertNotIn("cc_dropped: track 'Drums'", warnings)

    def test_sections_come_from_song_mode_parts_without_arrangement(self) -> None:
        self._fake()
        self._edit_manifest(arrangement=None)
        _, song = self._build(layout="scenes")
        self.assertEqual([s["name"] for s in song["stage"]], ["Intro", "Drop"])

    def test_errors_write_no_project(self) -> None:
        def error(**kwargs: Any) -> MorningDawBuildError:
            with self.assertRaises(MorningDawBuildError) as ctx:
                self._build(**kwargs)
            self.assertEqual(list(self.root.glob("*.mdproject*")), [])
            return ctx.exception

        missing = error(layout="scenes")
        self.assertEqual((missing.code, missing.exit_code), ("midi_export_unavailable", 3))
        self.assertIn("'Drums'", str(missing))

        self._fake(fail="CASAL")
        failed = error(layout="scenes")
        self.assertEqual((failed.code, failed.exit_code), ("midi_export_failed", 4))

        self.assertEqual(error(layout="timeline").code, "usage")

    def test_session_without_sections_fails(self) -> None:
        raw = {
            "title": "Loose",
            "tempo": 100,
            "tracks": [
                {
                    "name": "Hook",
                    "role": "melody",
                    "chain": "midi",
                    "midi_clips": [{"notes": [{"time": 0, "duration": 1, "key": 60}]}],
                }
            ],
        }
        self.manifest_path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(MorningDawBuildError) as ctx:
            self._build(layout="scenes")
        self.assertEqual(ctx.exception.code, "no_sections")

    def _write_clips_only_session(self) -> None:
        """A session of `midi` and `vital` tracks fed by `midi_clips` only."""
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        drums, bass = raw["tracks"][0], raw["tracks"][1]
        for track, chain, notes in (
            (drums, "midi", [(0, 0.25, 36, 100), (1.5, 0.25, 38, 90), (130, 0.5, 42, 80)]),
            (bass, "vital", [(0, 4, 48, 100), (0, 2, 55, 64), (2.01, 1.3, 55, 127), (200, 20, 50, 33)]),
        ):
            track.pop("trado", None)
            track.pop("casal", None)
            track["chain"] = chain
            track["midi_clips"] = [
                {
                    "duration": 224,
                    "notes": [
                        {"time": t, "duration": d, "key": k, "velocity": v} for t, d, k, v in notes
                    ],
                }
            ]
        raw["tracks"] = [drums, bass]
        # 8 bars and 48 bars (768 rows, well past one 64-row timeline pattern).
        raw["arrangement"] = [{"name": "A", "bars": 8}, {"name": "B", "bars": 48}]
        self.manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    def test_linear_writes_midi_clips_as_gated_timeline_cells(self) -> None:
        """S10.4 on MorningDAW: linear `midi_clips` become timeline cells under `arr_clips`."""
        self._write_clips_only_session()
        res, song = self._build("a.mdproject", layout="linear")
        self.assertEqual(validate_morningdaw_project(res.output_path), [])
        self.assertFalse([w for w in res.warnings if "midi_clips_not_written" in w], res.warnings)
        # 56 bars = 896 rows: 14 timeline patterns, every one in `order`.
        self.assertEqual(song["order"], list(range(14)))
        self.assertEqual(
            song["arr_clips"],
            [
                {"t": 0, "start": 0, "len": 896, "name": "Clip 1"},
                {"t": 1, "start": 0, "len": 896, "name": "Clip 1"},
            ],
        )
        drums, bass = _decode_timeline(song)
        self.assertEqual(drums, [(0, 240, 36, 100), (1440, 240, 38, 90), (124800, 480, 42, 80)])
        # The held bass note crosses many patterns and keeps one column and its length.
        self.assertEqual(bass[0], (0, 3840, 48, 100))
        self.assertEqual(bass[1], (0, 1920, 55, 64))
        self.assertEqual(bass[-1], (192000, 19200, 50, 33))

    def test_linear_timeline_grows_to_the_last_clip(self) -> None:
        self._write_clips_only_session()
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        raw["tracks"][0]["midi_clips"].append(
            {"name": "Tail", "time": 220, "duration": 16, "notes": [{"time": 15, "duration": 1, "key": 49}]}
        )
        self.manifest_path.write_text(json.dumps(raw), encoding="utf-8")
        res, song = self._build("a.mdproject")
        self.assertEqual(validate_morningdaw_project(res.output_path), [])
        self.assertEqual(len(song["patterns"]), 15)
        self.assertEqual(song["order"], list(range(15)))
        self.assertIn({"t": 0, "start": 880, "len": 64, "name": "Tail"}, song["arr_clips"])
        self.assertEqual(_decode_timeline(song)[0][-1], (225600, 960, 49, 102))

    def test_linear_without_midi_clips_is_unchanged(self) -> None:
        self._fake()
        _, song = self._build("a.mdproject")
        self.assertEqual(song["arr_clips"], [])
        self.assertTrue(all(p["cells"] == [] for p in song["patterns"]))

    def test_validator_checks_timeline_cells_and_arr_clips(self) -> None:
        self._write_clips_only_session()
        res, _ = self._build("a.mdproject")
        doc = json.loads(res.output_path.read_text(encoding="utf-8"))
        for mutate, expected in (
            (lambda s: s["arr_clips"][0].update(len=0), "arr_clips"),
            (lambda s: s["arr_clips"][0].update(t=9), "arr_clips"),
            (lambda s: s["arr_clips"].pop(0), "no arr_clips"),
            (lambda s: s["patterns"][0]["cells"][0].update(inst=7), "inst"),
        ):
            with self.subTest(expected):
                bad = json.loads(json.dumps(doc))
                mutate(bad["songs"][0])
                path = self.root / "bad.mdproject"
                path.write_text(json.dumps(bad), encoding="utf-8")
                errors = validate_morningdaw_project(path)
                self.assertTrue(any(expected in e for e in errors), errors)

    @unittest.skipUnless(_MORNINGDAW_BIN.is_file(), "MorningDAW is not installed")
    def test_morningdaw_exports_the_linear_midi_clips(self) -> None:
        self._write_clips_only_session()
        res, _ = self._build("linear.mdproject")
        oracle_out = self.root / "linear.mid"
        subprocess.run(
            [str(_MORNINGDAW_BIN), "--export-midi", str(res.output_path), str(oracle_out)],
            check=True,
            capture_output=True,
            timeout=180,
        )
        exported = read_smf(oracle_out)
        scale = 480 / exported.ppq
        got = sorted(
            (n.note, round(n.start * scale), round(n.length * scale), n.vel)
            for n in notes_from_events(exported.events())
        )
        want = sorted(
            (k, t * 480, d * 480, v)
            for k, t, d, v in [
                (36, 0, 0.25, 100), (38, 1.5, 0.25, 90), (42, 130, 0.5, 80),
                (48, 0, 4, 100), (55, 0, 2, 64), (55, 2.01, 1.3, 127), (50, 200, 20, 33),
            ]
        )
        self.assertEqual([(g[0], g[3]) for g in got], [(w[0], w[3]) for w in want])
        for g, w in zip(got, want):
            self.assertAlmostEqual(g[1], w[1], delta=1, msg=f"start of {w}")
            self.assertAlmostEqual(g[2], w[2], delta=1, msg=f"length of {w}")

    def test_midi_clips_only_session_builds_without_helper(self) -> None:
        self._write_clips_only_session()
        res, song = self._build(layout="scenes")
        self.assertEqual(validate_morningdaw_project(res.output_path), [])
        self.assertEqual([len(s["clips"]) for s in song["stage"]], [2, 2])

    def test_cli_layout_flag(self) -> None:
        def run(*argv: str) -> tuple[int, str]:
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                try:
                    return cli_main(["build", str(self.manifest_path), *argv]), buf.getvalue()
                except SystemExit as exc:
                    return int(exc.code), buf.getvalue()

        out = str(self.root / "cli.mdproject")
        code, text = run("-o", out, "--layout", "scenes")
        self.assertEqual(code, 3, text)
        self.assertIn("midi_export_unavailable", text)

        self._fake(fail="TRADO")
        self.assertEqual(run("-o", out, "--layout", "scenes")[0], 4)

        self._fake()
        code, text = run("-o", out, "--daw", "morningdaw", "--layout", "scenes")
        self.assertEqual(code, 0, text)
        song = json.loads(Path(out).read_text(encoding="utf-8"))["songs"][0]
        self.assertEqual(len(song["stage"]), 2)

        for argv in (
            ("-o", str(self.root / "x.dawproject"), "--layout", "scenes"),
            ("-o", str(self.root / "x.rpp"), "--layout", "linear"),
            ("-o", out, "--daw", "reaper", "--layout", "scenes"),
            ("-o", out, "--layout", "timeline"),
        ):
            with self.subTest(argv):
                self.assertEqual(run(*argv)[0], 2)
        self.assertFalse((self.root / "x.dawproject").exists())

    def test_mcp_layout_argument_and_schema(self) -> None:
        self._fake()
        out = str(self.root / "mcp.mdproject")
        res = tool_build_morningdaw_project(
            manifest_path=str(self.manifest_path),
            output_path=out,
            sync_presets=False,
            layout="scenes",
        )
        self.assertTrue(res["ok"], res)

        self.helper.unlink()
        res = tool_build_morningdaw_project(
            manifest_path=str(self.manifest_path),
            output_path=out,
            sync_presets=False,
            layout="scenes",
        )
        self.assertEqual((res["ok"], res["code"]), (False, "midi_export_unavailable"))

        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' SDK not installed")
        tools = {t.name: t for t in asyncio.run(server.list_tools())}
        tool = tools["build_morningdaw_project"]
        schema = getattr(tool, "input_schema", None) or tool.inputSchema
        self.assertEqual(schema["properties"]["layout"]["default"], "linear")

    @unittest.skipUnless(_MORNINGDAW_BIN.is_file(), "MorningDAW is not installed")
    def test_morningdaw_export_gives_the_source_notes_back(self) -> None:
        self._write_clips_only_session()
        res, _ = self._build(layout="scenes")
        doc = json.loads(res.output_path.read_text(encoding="utf-8"))
        song = doc["songs"][0]

        # The export only renders the timeline: put the scene patterns there.
        song["order"] = [s["pattern"] for s in song["stage"]]
        offset = 0
        for scene in song["stage"]:
            rows = song["patterns"][scene["pattern"]]["rows"]
            for clip in scene["clips"]:
                col = song["track_ids"].index(clip["track_id"])
                song["arr_clips"].append(
                    {"t": col, "start": offset, "len": clip["rows"], "name": clip["name"]}
                )
            offset += rows
        oracle_in = self.root / "oracle.mdproject"
        oracle_in.write_text(json.dumps(doc), encoding="utf-8")
        oracle_out = self.root / "oracle.mid"
        subprocess.run(
            [str(_MORNINGDAW_BIN), "--export-midi", str(oracle_in), str(oracle_out)],
            check=True,
            capture_output=True,
            timeout=180,
        )
        exported = read_smf(oracle_out)
        self.assertEqual(exported.ppq, 480)

        def notes(smf: Any) -> list[tuple[int, int, float, float]]:
            scale = 480 / smf.ppq
            return sorted(
                (n.note, n.vel, n.start * scale, n.length * scale)
                for n in notes_from_events(smf.events())
            )

        want = []
        for name in ("01-drums.mid", "02-bass.mid"):
            want += notes(read_smf(self.root / "midi" / name))
        want.sort(key=lambda n: (n[0], n[2]))
        got = sorted(notes(exported), key=lambda n: (n[0], n[2]))
        self.assertEqual([n[:2] for n in got], [n[:2] for n in want])
        for g, w in zip(got, want):
            self.assertAlmostEqual(g[2], w[2], delta=1, msg=f"start of {w}")
            self.assertAlmostEqual(g[3], w[3], delta=1, msg=f"length of {w}")


if __name__ == "__main__":
    unittest.main()
