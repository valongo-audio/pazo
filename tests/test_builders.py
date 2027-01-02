"""Comprehensive unit tests for pure-Python Trado, Casal, Reza, and Vital state builders."""

from __future__ import annotations

import copy
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from synth_sketch import vital_sketch
from pazo.builders import (
    REZA_STATE_VERSION,
    REZA_VOICE_VERSION,
    TRADO_STATE_VERSION,
    CasalBuildOptions,
    CasalValidationError,
    RezaValidationError,
    TradoBuildOptions,
    TradoValidationError,
    VitalValidationError,
    build_casal_state_xml,
    build_reza_state_xml,
    build_trado_state_xml,
    build_trado_vstpreset,
    build_vital_clap_preset,
    compute_macro_tune_for_key,
    validate_casal_song,
    validate_reza_voice_xml,
    validate_reza_xml,
    validate_trado_song,
    validate_vital_preset,
)
from pazo.state_packers import (
    TRADO_VST3_ID,
    unpack_vst3_preset,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CASAL_SCHEMA_DOC = REPO_ROOT / "skills/casal/references/SONG-SCHEMA.md"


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

    def test_trado_validation_rejects_invalid_song(self) -> None:
        errors = validate_trado_song({"schema": 99, "type": "other", "parts": []})
        self.assertGreaterEqual(len(errors), 3)
        with self.assertRaises(TradoValidationError):
            build_trado_state_xml({"schema": 1, "type": "song", "parts": []})

    def test_trado_state_keeps_1_32t_track_and_groove_rates(self) -> None:
        song = {
            "schema": 1,
            "type": "song",
            "name": "Triplet 32nds",
            "instruments": [{"instrument": "hat", "rate": "1/32T"}],
            "parts": [
                {
                    "name": "A",
                    "length": 16,
                    "bars": 1,
                    "rows": [{"instrument": "kick", "steps": "1000100010001000"}],
                    "groove": {"rate": "1/32T"},
                }
            ],
        }
        root = ET.fromstring(build_trado_state_xml(song))
        rates = {r.attrib.get("role"): r.attrib.get("rate") for r in root.findall("ROW")}
        self.assertEqual(rates["hat"], "1/32T")
        self.assertEqual([g.attrib["rate"] for g in root.iter("GROOVE")], ["1/32T"])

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
    def test_every_scale_has_intervals_and_is_in_the_skill(self) -> None:
        from pazo.builders import casal_state

        self.assertEqual(set(casal_state._SCALE_INTERVALS), set(casal_state.SCALES))
        listed = CASAL_SCHEMA_DOC.read_text(encoding="utf-8")
        self.assertEqual([name for name in casal_state.SCALES if f'`"{name}"`' not in listed], [])
        for scale in casal_state.SCALES:
            song = {"key": {"root": "D", "scale": scale}, "parts": [{"chord": {"cells": [{"degree": 0, "quality": "maj"}]}}]}
            casal_state.casal_scale_warnings(song)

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


class RezaBuilderTest(unittest.TestCase):
    def test_reza_validation_rejects_bad_version_or_missing_voices(self) -> None:
        bad = '<REZA version="15"><GLOBAL midiChannel="0" kitName="Bad" ccvoice="0"/></REZA>'
        errors = validate_reza_xml(bad)
        self.assertTrue(any("version" in e for e in errors))
        self.assertTrue(any("MASTER" in e for e in errors))
        self.assertTrue(any("VOICE" in e for e in errors))
        with self.assertRaises(RezaValidationError):
            build_reza_state_xml(bad)


def _reza_kit_xml(models: dict[int, int] | None = None) -> str:
    from pazo.builders.reza_state import MASTER_PARAM_SPECS, VOICE_PARAM_SPECS

    def _val(lo: float, hi: float) -> float:
        return 0 if lo <= 0 <= hi else lo

    master = " ".join(f'{k}="{_val(lo, hi):g}"' for k, lo, hi in MASTER_PARAM_SPECS)
    notes = (36, 38, 39, 42, 46, 45, 37, 49, 35, 40, 48, 63, 56, 51, 70, 47)
    lines = [f'<REZA version="{REZA_STATE_VERSION}">', '  <GLOBAL midiChannel="0" kitName="Models" ccvoice="0"/>', f"  <MASTER {master}/>"]
    for idx, note in enumerate(notes):
        attrs = {k: f"{_val(lo, hi):g}" for k, lo, hi in VOICE_PARAM_SPECS}
        attrs["model"] = str((models or {}).get(idx, 0))
        voice = " ".join(f'{k}="{v}"' for k, v in attrs.items())
        lines.append(f'  <VOICE index="{idx}" midiNote="{note}" chokeGroup="0" outputBus="0" samplePath="" {voice}/>')
    lines.append("</REZA>\n")
    return "\n".join(lines)


class RezaFormatTest(unittest.TestCase):
    def test_versions_and_engine_order_match_reza(self) -> None:
        from pazo.builders.reza_state import KICK_A_BASE_FREQ_HZ

        self.assertEqual((REZA_STATE_VERSION, REZA_VOICE_VERSION), (1, 1))
        # Kick A fundamentals of library/engines/{club,warm,pcm,snap,reza}.xml
        self.assertEqual(KICK_A_BASE_FREQ_HZ, {0: 52.75, 1: 47.7, 2: 64.3, 3: 55.0, 4: 50.0})

    def test_kit_with_pcm_and_snap_voices_round_trips_at_version_1(self) -> None:
        xml = _reza_kit_xml({0: 2, 1: 3, 2: 3, 3: 2})
        self.assertEqual(validate_reza_xml(xml), [])
        out = build_reza_state_xml(xml)
        self.assertTrue(out.startswith('<REZA version="1">'))
        models = [int(v.attrib["model"]) for v in ET.fromstring(out).iter("VOICE")]
        self.assertEqual(models[:4], [2, 3, 3, 2])

    def test_previous_format_versions_are_rejected(self) -> None:
        for old in (17, 16, 2, 0):  # 17 is the format before Reza started again at version 1
            old_kit = _reza_kit_xml().replace(f'version="{REZA_STATE_VERSION}"', f'version="{old}"')
            self.assertTrue(any("version" in e for e in validate_reza_xml(old_kit)), old)
        voice = (
            '<REZA_VOICE version="%d" name="V" sourceVoice="0">'
            '<SYNTH model="0" tune="0" decay="50" tone="50" punch="50" drive="0" filter="0" syn_wave="0" syn_mod="0" '
            'syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0"/>'
            '<GEAR humanize="0" gear_pitch_depth="100" gear_pitch_time="100" gear_body_noise="0" gear_vel_curve="0"/>'
            '<SCULPT sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" '
            'sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="0" sculpt_snap_freq="400" sculpt_excite_amt="0" '
            'sculpt_excite_focus="1400"/>'
            '<SAMPLE samplePath="" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" sample_filter="0" '
            'sample_reverse="0" sample_phase_invert="0" sample_chromatic="0" sample_chromatic_range="12"/>'
            "</REZA_VOICE>"
        )
        self.assertEqual(validate_reza_voice_xml(voice % REZA_VOICE_VERSION), [])
        for old in (6, 5, 2, 0):  # 6 is the format before Reza started again at version 1
            self.assertTrue(any("version" in e for e in validate_reza_voice_xml(voice % old)), old)

    def test_kit_key_follows_the_swapped_engine_numbers(self) -> None:
        # PCM (2) kick A is 64.3 Hz (C2 area), SNAP (3) is 55.0 Hz (exactly A1): A needs no shift on SNAP.
        self.assertEqual(compute_macro_tune_for_key(3, 0.0, 9), 0.0)
        self.assertNotEqual(compute_macro_tune_for_key(2, 0.0, 9), 0.0)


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

        # Reject MPE on and no source
        broken = copy.deepcopy(good)
        broken["settings"]["mpe_enabled"] = 1.0
        broken["settings"]["osc_1_on"] = broken["settings"]["osc_2_on"] = broken["settings"]["osc_3_on"] = 0.0
        errs = validate_vital_preset(broken, role="bass")
        self.assertEqual(len(errs), 2, errs)
        with self.assertRaises(VitalValidationError):
            build_vital_clap_preset(broken, role="bass")


if __name__ == "__main__":
    unittest.main()


class OwnContractVersionTests(unittest.TestCase):
    """Every contract Pazo writes starts at v1 and the older ones are not read (D156)."""

    def test_state_versions_are_one_and_the_reader_of_styles_refuses_schema_two(self) -> None:
        from pazo.builders import TRADO_STYLE_SCHEMA_VERSION, validate_trado_style
        from pazo.builders.casal_state import CASAL_STATE_VERSION as casal_version

        self.assertEqual((TRADO_STATE_VERSION, casal_version, TRADO_STYLE_SCHEMA_VERSION), (1, 1, 1))
        style = {"schema": 2, "type": "style", "id": "x", "name": "X"}
        errors = validate_trado_style(style)
        self.assertIn("schema must be 1, got 2", errors)
        self.assertNotIn("schema must be 1, got 1", validate_trado_style({**style, "schema": 1}))
        self.assertIn("schema must be 1, got True", validate_trado_style({**style, "schema": True}))
