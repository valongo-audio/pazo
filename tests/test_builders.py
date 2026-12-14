"""Comprehensive unit tests for pure-Python Trado, Casal, Reza, and Vital state builders."""

from __future__ import annotations

import copy
import json
import os
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from synth_sketch import vital_sketch
from pazo.builders import (
    CASAL_STATE_VERSION,
    REZA_STATE_VERSION,
    TRADO_STATE_VERSION,
    CasalBuildOptions,
    CasalValidationError,
    RezaBuildOptions,
    RezaValidationError,
    TradoBuildOptions,
    TradoValidationError,
    VitalValidationError,
    build_casal_state_xml,
    build_casal_vstpreset,
    build_reza_state_xml,
    build_reza_vstpreset,
    build_trado_state_xml,
    build_trado_vstpreset,
    build_vital_clap_preset,
    compute_macro_tune_for_key,
    validate_casal_song,
    validate_reza_xml,
    validate_trado_song,
    validate_vital_preset,
)
from pazo.state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    TRADO_VST3_ID,
    unpack_juce_xml_binary,
    unpack_vital_clap_preset,
    unpack_vst3_preset,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CASAL_TRADO_ROOT = REPO_ROOT.parent / "casal-trado"
DRUM_SYNTH_ROOT = REPO_ROOT.parent / "drum-synth"
_BITWIG_REF_ENV = os.environ.get("PAZO_BITWIG_REF", "").strip()
BITWIG_REF = Path(_BITWIG_REF_ENV) if _BITWIG_REF_ENV else Path("/nonexistent/bitwig-ref.dawproject")


def _minimal_vital_preset(*, author: str = "Valongo Audio", style: str = "Bass") -> dict:
    from pazo.vital_author import build_vital_preset_dict

    role = "bass" if style == "Bass" else "melody" if style == "Lead" else "chords"
    data = build_vital_preset_dict(
        "Original Warm Sub", role, comments="Synthesized from scratch for Pazo tests.", **vital_sketch()
    )
    data["author"] = author
    data["preset_style"] = style
    return data


class TradoBuilderTest(unittest.TestCase):
    def test_synthetic_song_and_role_folding(self) -> None:
        song = {
            "schema": 1,
            "type": "song",
            "name": "Test Fold",
            "parts": [
                {
                    "name": "Intro",
                    "length": 16,
                    "bars": 4,
                    "rows": [
                        {"instrument": "kick", "steps": "1000100010001000", "vel": "110 100 100 100 105"},
                        {"instrument": "clap", "steps": "0000100000000000", "vel": "100 100 100 100 80"},
                        {"instrument": "clap_room", "steps": "0000100000001000", "vel": "100 100 100 100 95 100 100 100 100 100 100 100 72"},
                    ],
                    "groove": {"swing": 56, "note_length": 60},
                },
                {
                    "name": "Drop",
                    "length": 32,
                    "bars": 8,
                    "rows": [
                        {"instrument": "kick", "steps": "10001000100010001000100010001000"},
                    ],
                },
            ],
        }
        xml, blob = build_trado_vstpreset(
            song,
            options=TradoBuildOptions(link_send=True, song_mode=True),
        )
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "TRADO")
        self.assertEqual(root.attrib["version"], str(TRADO_STATE_VERSION))
        self.assertEqual(root.attrib["linkSend"], "1")
        self.assertEqual(root.attrib["songMode"], "1")
        self.assertEqual(root.attrib["parts"], "2")
        self.assertEqual(root.attrib["bars"], "4,8")

        # Verify clap_room folded onto Clap row (note 39): step 4 kept louder vel 95, step 12 added with vel 72
        clap_row = next(r for r in root.findall("ROW") if r.attrib["note"] == "39")
        self.assertEqual(clap_row.attrib["steps"][4], "1")
        self.assertEqual(clap_row.attrib["steps"][12], "1")
        vels = [int(x) for x in clap_row.attrib["vel"].split()]
        self.assertEqual(vels[4], 95)
        self.assertEqual(vels[12], 72)

        # Verify PATTERN slot=1 and GROOVE slot=0 exist
        self.assertEqual(len(root.findall("PATTERN")), 1)
        self.assertEqual(root.find("PATTERN").attrib["slot"], "1")
        self.assertEqual(root.find("GROOVE").attrib["swing"], "56")

        # Verify binary .vstpreset framing
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, TRADO_VST3_ID)
        self.assertEqual(payload.decode("utf-8"), xml)

    def test_real_factory_trado_song_with_reza_kit(self) -> None:
        song_path = CASAL_TRADO_ROOT / "songs/factory/house/house-terrace-lift.json"
        kit_path = CASAL_TRADO_ROOT / "kits/reza.xml"
        if not song_path.is_file() or not kit_path.is_file():
            self.skipTest("Sibling casal-trado factory song/kit not present")
        xml, blob = build_trado_vstpreset(
            song_path,
            kit_source=kit_path,
            options=TradoBuildOptions(link_send=True, song_mode=True, song_factory=True),
        )
        root = ET.fromstring(xml)
        self.assertEqual(root.attrib["version"], "3")
        self.assertEqual(len(root.findall("ROW")), 16)
        self.assertIsNotNone(root.find("DRUMMER"))
        self.assertGreater(len(root.findall("DRUMMER/STYLE")), 0)
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, TRADO_VST3_ID)
        self.assertEqual(payload.decode("utf-8"), xml)

    def test_trado_validation_rejects_invalid_song(self) -> None:
        errors = validate_trado_song({"schema": 99, "type": "other", "parts": []})
        self.assertGreaterEqual(len(errors), 3)
        with self.assertRaises(TradoValidationError):
            build_trado_state_xml({"schema": 1, "type": "song", "parts": []})

    def test_validate_trado_song_rejects_bad_embedded_style(self) -> None:
        song = {
            "schema": 1,
            "type": "song",
            "name": "Bad Piece",
            "styles": [
                {
                    "schema": 1,
                    "type": "style",
                    "id": "bad-piece",
                    "name": "Bad Piece Style",
                    "start": {"x": 0.5, "y": 0.5, "pieces": ["kick", "snare", "hat"]},
                    "anchor": [{"id": "a", "x": [0, 1], "pattern": {"kick": "|O--- ---- O--- ----|"}}],
                    "roles": {},
                }
            ],
            "parts": [{"name": "A", "length": 16, "bars": 4, "recipe": {"style": "bad-piece", "x": 0.5, "y": 0.5, "seed": 1}}],
        }
        errors = validate_trado_song(song)
        self.assertTrue(any("unknown piece 'hat'" in e for e in errors), errors)

    def test_recipe_only_parts_prerender_cells(self) -> None:
        song = {
            "schema": 1,
            "type": "song",
            "name": "Recipe Prerender",
            "styles": [
                {
                    "schema": 1,
                    "type": "style",
                    "id": "pulse-test",
                    "name": "Pulse Test",
                    "start": {"x": 0.2, "y": 0.25, "pieces": ["kick", "snare", "hihat", "ride"]},
                    "anchor": [
                        {
                            "id": "low",
                            "x": [0, 0.5],
                            "pattern": {
                                "kick": "|O--- ---- O--- ----|",
                                "snare": "|---- O--- ---- O---|",
                            },
                        },
                        {
                            "id": "high",
                            "x": [0.5, 1],
                            "pattern": {
                                "kick": "|O--- ---- O-o- ----|",
                                "snare": "|---- O--- ---- O---|",
                            },
                        },
                    ],
                    "roles": {
                        "hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"}],
                        "ride": [{"x": [0, 1], "y": [0.66, 1], "pattern": "|X--- x--- X--- x---|"}],
                        "shaker": [
                            {
                                "x": [0.45, 1],
                                "y": [0.3, 1],
                                "euclid": {"hits": 7, "steps": 16, "rotation": 3},
                                "hit": "normal",
                            }
                        ],
                    },
                    "fills": {
                        "beat": [
                            {
                                "id": "snare-roll",
                                "x": [0, 1],
                                "pattern": {"snare": "|xxxx|"},
                            }
                        ]
                    },
                }
            ],
            "parts": [
                {
                    "name": "Low",
                    "length": 16,
                    "bars": 4,
                    "recipe": {"style": "pulse-test", "x": 0.2, "y": 0.25, "seed": 7301, "fill": "none"},
                },
                {
                    "name": "High Fill",
                    "length": 32,
                    "bars": 8,
                    "recipe": {"style": "pulse-test", "x": 0.85, "y": 0.85, "seed": 7487, "fill": "beat"},
                },
            ],
        }
        xml = build_trado_state_xml(song)
        root = ET.fromstring(xml)

        # Part 0 (directly under <TRADO>): kick at 0,8; snare at 4,12; hat on 8th notes; ride silent at y=0.25
        rows0 = {int(r.attrib["note"]): r.attrib["steps"] for r in root.findall("ROW")}
        self.assertEqual(rows0[36][:16], "1000000010000000")
        self.assertEqual(rows0[38][:16], "0000100000001000")
        self.assertEqual(rows0[42][:16], "1010101010101010")
        self.assertEqual(rows0[51][:16], "0000000000000000")

        # Part 1 (<PATTERN slot="1">): 32 steps, kick has step 10, ride active, shaker active, snare fill on 28..31
        pat1 = root.find("PATTERN[@slot='1']")
        self.assertIsNotNone(pat1)
        rows1 = {int(r.attrib["id"]): r.attrib["steps"] for r in pat1.findall("ROW")}
        self.assertEqual(rows1[36][10], "1")
        self.assertEqual(rows1[51][:16], "1000100010001000")
        self.assertGreater(rows1[204][:32].count("1"), 0)  # shaker row_id=204
        self.assertEqual(rows1[38][28:32], "1111")  # beat fill on snare

        # <RECIPE> pieces mask reflects style.start.pieces (kick=0, snare=1, hihat=4, ride=5 -> 1+2+16+32 = 51)
        rec0 = root.find("DRUMMER/RECIPE[@slot='0']")
        self.assertIsNotNone(rec0)
        self.assertEqual(rec0.attrib["pieces"], "51")


class CasalBuilderTest(unittest.TestCase):
    def test_real_factory_casal_song_recipe_expansion_and_v5_state(self) -> None:
        song_path = CASAL_TRADO_ROOT / "casal/data/songs/house/chicago-4am.json"
        if not song_path.is_file():
            self.skipTest("Sibling casal-trado factory song not present")
        xml, blob = build_casal_vstpreset(
            song_path,
            CasalBuildOptions(track="Bass", synth_profile="vital", link=True, song_mode=True),
        )
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "CASAL")
        self.assertEqual(root.attrib["version"], str(CASAL_STATE_VERSION))
        self.assertEqual(root.attrib["synthProfile"], "vital")
        self.assertEqual(root.attrib["bendRange"], "2")
        self.assertEqual(root.attrib["slideMode"], "0")
        self.assertEqual(root.attrib["link"], "1")
        self.assertEqual(root.attrib["songMode"], "1")
        self.assertEqual(root.attrib["songTrack"], "Bass")

        patterns = root.findall("PATTERN")
        self.assertEqual(len(patterns), 32)
        # Part 0 (Intro) must have active Gate steps expanded from recipe
        p0_gate = patterns[0].findall("LANE")[0].attrib["steps"].split(",")
        self.assertTrue(any(v == "1" for v in p0_gate))
        self.assertEqual(len(patterns[0].findall("LANE")), 17)
        self.assertIsNotNone(patterns[0].find("CHORD"))

        # Verify VC2! JUCE framing inside .vstpreset
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, CASAL_VST3_ID)
        self.assertTrue(payload.startswith(b"VC2!"))
        self.assertEqual(unpack_juce_xml_binary(payload), xml)

        # Native Surge XT synth profile emits synthProfile="surge-xt" with bendRange=2, slideMode=0
        surge_xml, _ = build_casal_vstpreset(
            song_path,
            CasalBuildOptions(track="Bass", synth_profile="surge-xt", link=True, song_mode=True),
        )
        surge_root = ET.fromstring(surge_xml)
        self.assertEqual(surge_root.attrib["synthProfile"], "surge-xt")
        self.assertEqual(surge_root.attrib["bendRange"], "2")
        self.assertEqual(surge_root.attrib["slideMode"], "0")

    def test_exact_parity_against_bitwig_reference_casal_tracks(self) -> None:
        song_path = CASAL_TRADO_ROOT / "casal/data/songs/electronic/disco-house-b-dorian-116.json"
        if not song_path.is_file() or not BITWIG_REF.is_file():
            self.skipTest("Reference Bitwig export or factory song not present")

        track_to_blob = {
            "Chords": "plugins/8962b1d8-aa76-41b1-8ac7-fcdb3ba4fe49.vstpreset",
            "Lead": "plugins/1e0a7c73-bc4f-43b3-b741-dea1b503699e.vstpreset",
            "Bass": "plugins/b0ccc8c4-216b-4bdd-a4d7-caadbc3ccc31.vstpreset",
        }
        with zipfile.ZipFile(BITWIG_REF, "r") as z:
            for track_name, zip_path in track_to_blob.items():
                _, payload = unpack_vst3_preset(z.read(zip_path))
                ref_root = ET.fromstring(unpack_juce_xml_binary(payload))
                built_xml = build_casal_state_xml(song_path, CasalBuildOptions(track=track_name, song_mode=False))
                built_root = ET.fromstring(built_xml)

                for i in range(4):
                    bp = built_root.findall("PATTERN")[i]
                    rp = ref_root.findall("PATTERN")[i]
                    for attr in ("root", "mode", "rate", "swing", "voice", "voicing", "registerLow", "registerHigh", "strum", "passing"):
                        self.assertEqual(bp.attrib[attr], rp.attrib[attr], f"{track_name} part {i} {attr}")
                    for l_idx in range(17):
                        self.assertEqual(
                            bp.findall("LANE")[l_idx].attrib,
                            rp.findall("LANE")[l_idx].attrib,
                            f"{track_name} part {i} lane {l_idx}",
                        )
                    self.assertEqual(bp.find("CHORD").attrib, rp.find("CHORD").attrib, f"{track_name} part {i} CHORD")

    def test_casal_validation_rejects_bad_song_or_missing_track(self) -> None:
        errors = validate_casal_song({"format": "wrong", "version": 99})
        self.assertGreaterEqual(len(errors), 2)
        with self.assertRaises(CasalValidationError):
            build_casal_state_xml(
                {"format": "casal-song", "version": 1, "tracks": [{"name": "Bass", "patterns": [{}]}]},
                CasalBuildOptions(track="NonExistent"),
            )

    def test_embedded_styles_recipe_with_cc_wiring_and_overrides(self) -> None:
        song = {
            "format": "casal-song",
            "version": 1,
            "name": "Recipe Test",
            "key": {"root": "C", "scale": "Major"},
            "parts": [
                {
                    "name": "Verse",
                    "bars": 8,
                    "chord": {
                        "harmonize": "diatonic",
                        "stepsPerChord": 8,
                        "cells": [{"degree": 0, "quality": "maj"}, {"degree": 4, "quality": "maj"}],
                    },
                },
                {
                    "name": "Chorus",
                    "bars": 8,
                    "chord": {
                        "harmonize": "diatonic",
                        "stepsPerChord": 8,
                        "cells": [{"degree": 5, "quality": "min"}, {"degree": 3, "quality": "maj"}],
                    },
                },
            ],
            "tracks": [
                {
                    "name": "Bass",
                    "styles": [
                        {
                            "id": "pulse-bass",
                            "name": "Pulse Bass",
                            "rate": "1/8",
                            "kind": "bass",
                            "energy": 3,
                            "tags": ["bass", "pulse"],
                            "variants": [
                                {
                                    "name": "Anchor",
                                    "voice": "mono",
                                    "pitchA": "chord",
                                    "lanes": {
                                        "gate": {
                                            "length": 8,
                                            "steps": [1, 1, 1, 1, 1, 1, 1, 1],
                                            "weights": [100, 30, 80, 20, 100, 30, 80, 50],
                                        },
                                        "pitchA": {"length": 8, "steps": [0, 0, 0, 0, 0, 0, 0, 2]},
                                        "octave": {"length": 1, "steps": [1]},
                                        "velocity": {"length": 4, "steps": [96, 80, 88, 76]},
                                        "cc1": {"length": 4, "rate": "/2", "steps": [42, 48, 52, 46]},
                                        "cc2": {"length": 4, "rate": "/4", "steps": [26, 28, 30, 28]},
                                    },
                                },
                                {
                                    "name": "Walk",
                                    "voice": "mono",
                                    "pitchA": "chord",
                                    "lanes": {
                                        "gate": {
                                            "length": 8,
                                            "steps": [1, 1, 1, 1, 1, 1, 1, 1],
                                            "weights": [100, 50, 80, 40, 100, 60, 75, 85],
                                        },
                                        "pitchA": {"length": 8, "steps": [0, 0, 2, 0, 2, 0, 2, 3]},
                                        "octave": {"length": 1, "steps": [1]},
                                        "cc1": {"length": 4, "rate": "/2", "steps": [50, 56, 62, 54]},
                                        "cc2": {"length": 4, "rate": "/4", "steps": [28, 32, 34, 30]},
                                    },
                                },
                            ],
                        }
                    ],
                    "patterns": [
                        {
                            "recipe": {"style": "pulse-bass", "seed": 1, "x": 40, "y": 50},
                            "lanes": {"cc1": {"controller": 1}, "cc2": {"controller": 74}},
                        },
                        {
                            "recipe": {"style": "pulse-bass", "seed": 2, "x": 85, "y": 70},
                            "lanes": {
                                "cc1": {"controller": 1, "length": 4, "on": True, "rate": "/2", "steps": [70, 82, 94, 80]},
                                "cc2": {"controller": 74},
                            },
                        },
                    ],
                },
                {
                    "name": "Chords",
                    "styles": [
                        {
                            "id": "warm-chords",
                            "name": "Warm Chords",
                            "rate": "1/8",
                            "kind": "chords",
                            "voice": "chord",
                            "pitchA": "chord",
                            "voicing": {"name": "Triad", "indices": [0, 1, 2]},
                            "strum": {
                                "name": "Piano roll",
                                "order": "up",
                                "offsetsMs": [0, 12, 24, 36, 48, 60, 72, 84],
                                "velocity": [-4, -2, 0, 2, 3, 4, 5, 6],
                            },
                            "passing": {
                                "name": "Diatonic below",
                                "steps": 1,
                                "degrees": -1,
                                "quality": "auto",
                                "chance": 100,
                            },
                            "passingFrom": 60,
                            "voiceLeading": True,
                            "lanes": {
                                "gate": {"length": 8, "steps": [1, 0, 0, 0, 1, 0, 0, 0], "weights": [100, 0, 0, 0, 80, 0, 0, 0]},
                                "cc1": {"length": 2, "on": True, "steps": [44, 54]},
                                "cc2": {"length": 2, "steps": [50, 56]},
                            },
                        }
                    ],
                    "patterns": [
                        {
                            "recipe": {"style": "warm-chords", "seed": 1, "x": 45, "y": 40},
                            "voice": {"registerLow": 52, "registerHigh": 64},
                            "lanes": {"cc1": {"controller": 1}, "cc2": {"controller": 74}},
                        },
                        {
                            "recipe": {"style": "warm-chords", "seed": 1, "x": 85, "y": 75},
                            "voice": {"registerLow": 52, "registerHigh": 64},
                            "lanes": {"cc1": {"controller": 1}, "cc2": {"controller": 74}},
                        },
                    ],
                },
            ],
        }
        self.assertEqual(validate_casal_song(song), [])

        bass_xml = build_casal_state_xml(song, CasalBuildOptions(track="Bass", synth_profile="vital"))
        bass_root = ET.fromstring(bass_xml)
        lib_el = bass_root.find("LIBRARY")
        self.assertIsNotNone(lib_el)
        lib_data = json.loads(lib_el.text or "{}")
        self.assertEqual([st["id"] for st in lib_data["styles"]], ["pulse-bass"])

        p0, p1 = bass_root.findall("PATTERN")[0], bass_root.findall("PATTERN")[1]
        self.assertEqual(p0.attrib["recipeStyle"], "pulse-bass")
        self.assertEqual(p0.attrib["recipeX"], "40")
        self.assertEqual(p0.attrib["recipeY"], "50")
        self.assertEqual(p0.attrib["ccNumbers"], "1,74,128")
        # Part 0 inherits the selected variant's cc1 lane while wiring CC 1
        p0_cc1 = p0.findall("LANE")[14]
        self.assertEqual(p0_cc1.attrib["on"], "1")
        self.assertEqual(p0_cc1.attrib["length"], "4")
        self.assertTrue(
            p0_cc1.attrib["steps"].startswith("42,48,52,46,")
            or p0_cc1.attrib["steps"].startswith("50,56,62,54,"),
            f"Unexpected inherited cc1 steps: {p0_cc1.attrib['steps'][:30]}",
        )
        # Part 1 overrides cc1 steps while keeping recipeStyle/X/Y intact
        self.assertEqual(p1.attrib["recipeStyle"], "pulse-bass")
        self.assertEqual(p1.attrib["recipeX"], "85")
        self.assertEqual(p1.attrib["recipeY"], "70")
        p1_cc1 = p1.findall("LANE")[14]
        self.assertEqual(p1_cc1.attrib["on"], "1")
        self.assertTrue(p1_cc1.attrib["steps"].startswith("70,82,94,80,"))

        chords_xml = build_casal_state_xml(song, CasalBuildOptions(track="Chords", synth_profile="vital"))
        chords_root = ET.fromstring(chords_xml)
        chords_lib = json.loads(chords_root.find("LIBRARY").text or "{}")
        # Pattern-only 'on' key stripped from style lanes in <LIBRARY>
        self.assertNotIn("on", chords_lib["styles"][0]["lanes"]["cc1"])
        cp0, cp1 = chords_root.findall("PATTERN")[0], chords_root.findall("PATTERN")[1]
        self.assertEqual(cp0.attrib["passing"], "none")  # y=40 < passingFrom=60
        self.assertEqual(cp1.attrib["passing"], "diatonic-below")  # y=75 >= passingFrom=60

    def test_casal_style_and_recipe_validation_catches_invalid_entries(self) -> None:
        bad_song = {
            "format": "casal-song",
            "version": 1,
            "data": {},
            "tracks": [
                {
                    "name": "Bass",
                    "styles": [
                        {
                            "id": "broken-style",
                            "scale": "Major",
                            "tags": ["Bad Tag!"],
                            "lanes": {
                                "pitchA": {"length": 4, "steps": [0, 0, 0, 0], "weights": [100, 50, 50, 50]},
                            },
                            "variants": [],
                            "voicing": "triad",
                        }
                    ],
                    "patterns": [
                        {"recipe": {"style": "missing-style", "x": 150, "y": -5}},
                    ],
                }
            ],
        }
        errors = validate_casal_song(bad_song)
        joined = "\n".join(errors)
        self.assertIn("data", joined)
        self.assertIn("scale", joined)
        self.assertIn("tags", joined)
        self.assertIn("either 'lanes' or 'variants'", joined)
        self.assertIn("voicing", joined)
        self.assertIn("missing-style", joined)
        self.assertIn(".x", joined)
        self.assertIn(".y", joined)

    def test_all_factory_casal_songs_pass_strict_style_validation(self) -> None:
        songs_root = CASAL_TRADO_ROOT / "casal/data/songs"
        if not songs_root.is_dir():
            self.skipTest("Sibling casal-trado factory songs not present")
        files = sorted(songs_root.rglob("*.json"))
        self.assertGreater(len(files), 0)
        for song_file in files:
            data = json.loads(song_file.read_text(encoding="utf-8"))
            self.assertEqual(validate_casal_song(data), [], f"Factory song failed validation: {song_file}")


class RezaBuilderTest(unittest.TestCase):
    def test_real_factory_reza_kit_and_kit_key_override(self) -> None:
        kit_path = DRUM_SYNTH_ROOT / "library/kits/house/session-house.rezakit"
        if not kit_path.is_file():
            self.skipTest("Sibling drum-synth factory kit not present")

        xml, blob = build_reza_vstpreset(
            kit_path,
            RezaBuildOptions(kit_key="A", tune_scope="tonal", kit_name="Session House (A)"),
        )
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "REZA")
        self.assertEqual(root.attrib["version"], str(REZA_STATE_VERSION))
        self.assertEqual(root.find("GLOBAL").attrib["kitName"], "Session House (A)")
        self.assertEqual(len(root.findall("VOICE")), 16)

        # Kick A in session-house.rezakit has model=0 (909, 52.75 Hz) and tune=1.0 st -> check exact macro_tune
        expected_st = compute_macro_tune_for_key(0, 1.0, 9)  # A = pitch class 9
        actual_st = float(root.find("MASTER").attrib["master_macro_tune"])
        self.assertAlmostEqual(actual_st, expected_st, places=2)
        self.assertEqual(root.find("MASTER").attrib["master_macro_tune_scope"], "1")
        self.assertEqual(validate_reza_xml(xml), [])

        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, REZA_VST3_ID)
        self.assertEqual(payload.decode("utf-8"), xml)

    def test_reza_validation_rejects_bad_version_or_missing_voices(self) -> None:
        bad = '<REZA version="15"><GLOBAL midiChannel="0" kitName="Bad" ccvoice="0"/></REZA>'
        errors = validate_reza_xml(bad)
        self.assertTrue(any("version" in e for e in errors))
        self.assertTrue(any("MASTER" in e for e in errors))
        self.assertTrue(any("VOICE" in e for e in errors))
        with self.assertRaises(RezaValidationError):
            build_reza_state_xml(bad)


class VitalBuilderTest(unittest.TestCase):
    def test_strict_validation_enforces_author_brand_and_contract(self) -> None:
        good = _minimal_vital_preset(author="Valongo Audio", style="Bass")
        self.assertEqual(validate_vital_preset(good, role="bass"), [])

        # Reject wrong author in strict mode
        bad_author = _minimal_vital_preset(author="ThirdParty")
        errs = validate_vital_preset(bad_author, role="bass")
        self.assertTrue(any("author" in e for e in errs))

        # Reject brand leaks
        brand_leak = _minimal_vital_preset()
        brand_leak["preset_name"] = "Classic Moog Bass"
        errs = validate_vital_preset(brand_leak, role="bass")
        self.assertTrue(any("brand" in e.lower() for e in errs))

        # Reject MPE on, wrong pitch_bend_range, wrong macro
        broken = copy.deepcopy(good)
        broken["macro1"] = ""
        broken["settings"]["mpe"] = 1.0
        broken["settings"]["pitch_bend_range"] = 12.0
        errs = validate_vital_preset(broken, role="bass")
        self.assertGreaterEqual(len(errs), 3)
        with self.assertRaises(VitalValidationError):
            build_vital_clap_preset(broken, role="bass")

    def test_real_casal_vital_presets_pack_with_valongo_author(self) -> None:
        presets_dir = CASAL_TRADO_ROOT / "casal/presets/vital"
        if not presets_dir.is_dir():
            self.skipTest("Sibling casal-trado Vital presets not present")

        targets = [
            (presets_dir / "Bass/Casal Analog Mono Bass.vital", "bass"),
            (presets_dir / "Chords/Casal Warm Poly Keys.vital", "chords"),
            (presets_dir / "Arp/Casal Pluck Arp.vital", "arpeggio"),
            (presets_dir / "Melody/Casal Expressive Lead.vital", "melody"),
        ]
        for path, role in targets:
            self.assertTrue(path.is_file(), f"Missing expected preset {path}")
            data, blob = build_vital_clap_preset(path, role=role)
            self.assertEqual(data["author"], "Valongo Audio")
            unpacked = unpack_vital_clap_preset(blob)
            self.assertEqual(unpacked["author"], "Valongo Audio")
            self.assertEqual(unpacked["macro1"], "Brightness")


if __name__ == "__main__":
    unittest.main()
