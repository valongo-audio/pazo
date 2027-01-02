"""Unit tests for pure-Python Vital preset authoring (src/pazo/vital_author.py)."""

from __future__ import annotations

import base64
import json
import struct
import tempfile
import unittest
from pathlib import Path

from synth_sketch import vital_sketch
from pazo.builders.vital_state import VitalValidationError, validate_vital_preset, vital_preset_warnings
from pazo.vital_author import (
    WAVETABLE_NAMES,
    WAVETABLE_SAMPLES,
    build_vital_preset_dict,
    create_vital_preset,
    db_to_vital_volume,
    describe_vital_preset,
    edit_vital_preset,
    env_raw_to_seconds,
    hz_to_log2,
    hz_to_semitones,
    list_vital_parameters,
    log2_to_hz,
    log2_to_seconds,
    make_wavetable_object,
    pct_to_unit,
    seconds_to_env_raw,
    seconds_to_log2,
    semitones_to_hz,
    unit_to_pct,
    vital_volume_to_db,
)


class VitalConversionsTest(unittest.TestCase):
    def test_roundtrip_display_unit_conversions(self) -> None:
        self.assertAlmostEqual(semitones_to_hz(hz_to_semitones(440.0)), 440.0, places=3)
        self.assertAlmostEqual(hz_to_semitones(440.0), 69.0, places=4)
        self.assertAlmostEqual(env_raw_to_seconds(seconds_to_env_raw(0.25)), 0.25, places=4)
        self.assertAlmostEqual(seconds_to_env_raw(1.0), 1.0, places=4)
        self.assertAlmostEqual(log2_to_seconds(seconds_to_log2(0.125)), 0.125, places=4)
        self.assertAlmostEqual(seconds_to_log2(0.125), -3.0, places=4)
        self.assertAlmostEqual(log2_to_hz(hz_to_log2(4.0)), 4.0, places=4)
        self.assertAlmostEqual(db_to_vital_volume(0.0), 6400.0, places=2)
        self.assertAlmostEqual(vital_volume_to_db(6400.0), 0.0, places=3)
        self.assertAlmostEqual(vital_volume_to_db(db_to_vital_volume(-6.0)), -6.0, places=3)
        self.assertAlmostEqual(unit_to_pct(pct_to_unit(35.0)), 35.0, places=3)

    def test_all_synthesized_wavetables_are_valid_2048_float32_frames(self) -> None:
        for name in WAVETABLE_NAMES:
            wt = make_wavetable_object(name)
            self.assertEqual(wt["author"], "Valongo Audio")
            kfs = wt["groups"][0]["components"][0]["keyframes"]
            self.assertGreaterEqual(len(kfs), 1)
            for kf in kfs:
                raw = base64.b64decode(kf["wave_data"])
                self.assertEqual(len(raw), WAVETABLE_SAMPLES * 4)
                floats = struct.unpack(f"<{WAVETABLE_SAMPLES}f", raw)
                self.assertLessEqual(max(abs(x) for x in floats), 1.0001)
                self.assertGreater(max(abs(x) for x in floats), 0.5)


class VitalAuthoringTest(unittest.TestCase):
    def test_all_five_roles_build_contract_valid_presets(self) -> None:
        for role in ("bass", "chords", "arpeggio", "melody", "pad"):
            data = build_vital_preset_dict(f"Original {role.title()}", role, **vital_sketch())
            self.assertEqual(data["author"], "Valongo Audio")
            self.assertEqual(data["macro1"], "Fold")
            self.assertEqual(data["macro4"], "Warp")
            self.assertEqual(data["settings"]["filter_1_on"], 0.0)
            self.assertEqual(data["settings"]["pitch_bend_range"], 2.0)
            self.assertEqual(data["settings"]["mpe_enabled"], 0.0)
            self.assertIn("sample", data["settings"])
            self.assertEqual(validate_vital_preset(data, role=role), [])

    def test_create_edit_describe_with_display_units_and_raw_passthrough(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "warm-acid.vital"
            created = create_vital_preset(
                path,
                preset_name="Warm Acid Pulse",
                role="bass",
                wavetables={"osc_1": "saw_pulse", "osc_2": "sub"},
                macro_names=["Bite", "Wobble", "Room", "Grit"],
                params={
                    "osc_1_on": 1.0,
                    "osc_2_on": 1.0,
                    "filter_1_on": 1.0,
                    "filter_1_cutoff_hz": 220.0,
                    "env_1_attack_ms": 8.0,
                    "portamento_time_ms": 125.0,
                    "reverb_dry_wet_pct": 10.0,
                    "volume_db": -4.0,
                    "osc_1_distortion_type": 2.0,  # raw pass-through
                },
                modulations=[
                    {"source": "lfo_1", "destination": "osc_1_wave_frame", "amount": 0.4},
                    {"source": "mod_wheel", "destination": "filter_1_cutoff", "amount": 0.3},
                    {"source": "slide", "destination": "filter_1_resonance", "amount": 0.3},
                    {"source": "macro_control_1", "destination": "filter_1_cutoff", "amount": 0.3},
                    {"source": "macro_control_2", "destination": "lfo_1_frequency", "amount": 0.3},
                    {"source": "macro_control_3", "destination": "reverb_dry_wet", "amount": 0.3},
                    {"source": "macro_control_4", "destination": "filter_1_drive", "amount": 0.3},
                ],
            )
            self.assertTrue(created["ok"])
            self.assertTrue(path.is_file())

            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertAlmostEqual(semitones_to_hz(raw["settings"]["filter_1_cutoff"]), 220.0, delta=0.5)
            self.assertAlmostEqual(env_raw_to_seconds(raw["settings"]["env_1_attack"]), 0.008, delta=0.0005)
            self.assertAlmostEqual(raw["settings"]["portamento_time"], -3.0, delta=0.01)
            self.assertAlmostEqual(raw["settings"]["reverb_dry_wet"], 0.10, delta=0.001)
            self.assertAlmostEqual(vital_volume_to_db(raw["settings"]["volume"]), -4.0, delta=0.05)
            self.assertEqual(raw["settings"]["osc_1_distortion_type"], 2.0)

            edited = edit_vital_preset(
                path,
                role="bass",
                params={"filter_1_cutoff_hz": 300.0},
                wavetables={"osc_1": "square"},
                remove_modulations=[{"source": "lfo_1", "destination": "osc_1_wave_frame"}],
            )
            self.assertTrue(edited["ok"])
            desc = describe_vital_preset(path, role="bass")
            self.assertTrue(desc["ok"])
            self.assertTrue(desc["contract_valid"])
            self.assertEqual(desc["active_oscillators"][0]["wavetable"], "Analog Square")
            self.assertIn("Hz", desc["key_parameters"]["filter_1_cutoff"])
            self.assertFalse(any(m["source"] == "lfo_1" for m in desc["modulations"]))

    def test_contract_rejects_brand_leaks_and_routing_traps(self) -> None:
        with self.assertRaises(ValueError):
            build_vital_preset_dict("Classic Moog Sub", "bass", **vital_sketch())

        # Filter routes into a disabled filter are silence traps
        with self.assertRaises(VitalValidationError) as ctx:
            build_vital_preset_dict("Silent Routing", "bass", **vital_sketch(params={"osc_1_destination": 0.0}))
        self.assertTrue(any("silent" in e for e in ctx.exception.errors))

    def test_design_choices_warn_and_never_block(self) -> None:
        def warnings(role="bass", **kwargs):
            data = build_vital_preset_dict("Free Design", role, **kwargs)
            self.assertEqual(validate_vital_preset(data, role=role), [])
            return data, vital_preset_warnings(data, role=role)

        self.assertEqual(warnings(**vital_sketch())[1], [])

        # A static sound: no controllers, no macros.
        data, found = warnings(**vital_sketch(modulations=[], macro_names=None))
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("CC 1 (mod_wheel)") and found[1].startswith("CC 74 (slide)"), found)
        self.assertEqual(data["macro1"], "MACRO 1")
        self.assertEqual(data["comments"], "Original Pazo bass patch.")

        # One macro is enough; a knob that lies about itself is pointed out.
        one = [*vital_sketch()["modulations"][:2], {"source": "macro_control_2", "destination": "osc_1_pan", "amount": 0.3}]
        self.assertIn("Macro 2 is routed but has no name", warnings(**vital_sketch(modulations=one, macro_names=None))[1])
        self.assertIn("Macro 1 is named 'Ghost' but moves nothing", warnings(**vital_sketch(modulations=one, macro_names=["Ghost", "Pan"]))[1])

        # Wide unison, full oversampling, a macro that rests open, a mono chord stab.
        data, found = warnings("chords", **vital_sketch(params={
            "osc_1_unison_voices": 16.0, "oversampling": 3.0, "macro_control_1": 0.5, "polyphony": 1.0}))
        self.assertEqual(data["settings"]["macro_control_1"], 0.5)
        self.assertEqual(len(found), 1)
        self.assertIn("polyphony 1", found[0])

    def test_pitch_bend_range_is_free_and_says_what_casal_needs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "octave.vital"
            created = create_vital_preset(path, "Octave Slide", "bass", **vital_sketch(params={"pitch_bend_range": 12}))
            self.assertEqual(len(created["warnings"]), 1)
            self.assertIn("±12 st", created["warnings"][0])
            self.assertNotIn("warnings", created["summary"])
            edited = edit_vital_preset(path, params={"env_1_release_ms": 90})
            self.assertIn("±12 st", edited["warnings"][0])  # an edit keeps it
            odd = edit_vital_preset(path, params={"pitch_bend_range": 48})
            self.assertIn("1 to 24", odd["warnings"][0])

    def test_sound_design_is_open(self) -> None:
        # No source at all: the author must design the sound
        with self.assertRaises(VitalValidationError) as ctx:
            build_vital_preset_dict("Empty", "pad", modulations=vital_sketch()["modulations"])
        self.assertTrue(any("sound source" in e for e in ctx.exception.errors))

        # An enabled oscillator needs an explicitly chosen wavetable
        with self.assertRaises(ValueError) as ctx2:
            build_vital_preset_dict("Unchosen", "pad", **vital_sketch(params={"osc_2_on": 1.0}))
        self.assertIn("osc_2", str(ctx2.exception))

        # Unusual but legitimate designs pass: FM, comb filter, Direct Out, -24 st sub, mono lead poly
        data = build_vital_preset_dict(
            "FM Comb Lead",
            "melody",
            **vital_sketch(
                wavetables={"osc_1": "sine", "osc_2": "formant_sweep", "osc_3": "sub"},
                params={
                    "polyphony": 6.0,
                    "legato": 0.0,
                    "osc_1_distortion_type": 7.0,
                    "osc_1_destination": 0.0,
                    "filter_1_on": 1.0,
                    "filter_1_model": 6.0,
                    "osc_2_on": 1.0,
                    "osc_2_destination": 4.0,
                    "osc_3_on": 1.0,
                    "osc_3_transpose": -24.0,
                    "osc_3_destination": 3.0,
                },
            ),
        )
        self.assertEqual(validate_vital_preset(data, role="melody"), [])

    def test_custom_wavetable_frames(self) -> None:
        spec = {
            "name": "Hollow Glass",
            "frames": [
                {"harmonics": [[1, 1.0], [3, 0.4], [7, 0.2]]},
                {"formants": [4, 11], "bandwidth": 1.4},
                {"samples": [0, 1, 0.2, -0.6, -1, 0.1, 0.5, -0.3]},
                {"pulse": 0.12},
                {"shape": "fold"},
            ],
        }
        wt = make_wavetable_object(spec)
        self.assertEqual(wt["name"], "Hollow Glass")
        kfs = wt["groups"][0]["components"][0]["keyframes"]
        self.assertEqual([kf["position"] for kf in kfs], [0, 64, 128, 192, 256])
        for kf in kfs:
            self.assertEqual(len(base64.b64decode(kf["wave_data"])), WAVETABLE_SAMPLES * 4)
        with self.assertRaises(ValueError):
            make_wavetable_object({"name": "Bad", "frames": [{"harmonics": [[1, 1]], "pulse": 0.5}]})
        data = build_vital_preset_dict("Custom Table", "pad", **vital_sketch(wavetables={"osc_1": spec}))
        self.assertEqual(data["settings"]["wavetables"][0]["name"], "Hollow Glass")

    def test_blocks_third_party_vital_presets_directory(self) -> None:
        forbidden = Path.home() / "Music/Vital/Presets/Factory/Lead.vital"
        with self.assertRaises(ValueError):
            describe_vital_preset(forbidden)
        with self.assertRaises(ValueError):
            create_vital_preset(forbidden, "Nope", "bass", **vital_sketch())

    def test_list_vital_parameters_catalog(self) -> None:
        cat = list_vital_parameters()
        self.assertTrue(cat["ok"])
        self.assertGreaterEqual(len(cat["parameters"]), 50)
        self.assertIn("saw", cat["wavetables"])
        self.assertIn("_hz", cat["display_unit_suffixes"])
        self.assertIn("ui_standard", cat)
        self.assertIn("macros", cat["ui_standard"])
        self.assertIn("oscillators", cat["ui_standard"])
        self.assertIn("lfos", cat["ui_standard"])
        self.assertNotIn("mix_hygiene", cat["ui_standard"])
        self.assertIn("custom_wavetable_spec", cat)
        self.assertIn("fold", cat["wavetables"])

    def test_vital_ui_standard_applied_on_create(self) -> None:
        data = build_vital_preset_dict("UI Check", "melody", comments="Warm lead\nwith glide", **vital_sketch())
        self.assertEqual(data["comments"], "Warm lead with glide")
        self.assertNotIn("\n", data["comments"])
        self.assertEqual(
            [data["macro1"], data["macro2"], data["macro3"], data["macro4"]],
            ["Fold", "Smear", "Drift", "Warp"],
        )
        for m_idx in range(1, 5):
            self.assertEqual(data["settings"][f"macro_control_{m_idx}"], 0.0)
        self.assertEqual(len(data["settings"]["lfos"]), 8)

        default_data = build_vital_preset_dict("Default Comment", "pad", **vital_sketch(macro_names=None))
        self.assertEqual(default_data["comments"], "Original Pazo pad patch.")
        self.assertNotIn("\n", default_data["comments"])

    def test_non_numeric_value_error_names_range_and_tempo_index(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            build_vital_preset_dict("Bad Tempo", "bass", **vital_sketch(params={"delay_tempo": "1/8"}))
        msg = str(ctx.exception)
        self.assertIn("delay_tempo", msg)
        self.assertIn("9=1/8", msg)
        with self.assertRaises(ValueError) as ctx:
            build_vital_preset_dict("Bad Cutoff", "bass", **vital_sketch(params={"filter_1_cutoff": "high"}))
        self.assertIn("raw range", str(ctx.exception))

    def test_new_presets_have_audible_noise_and_full_range_sine_lfos(self) -> None:
        from pazo.vital_author import _default_lfos, _default_sample

        pcm = base64.b64decode(_default_sample()["samples"])
        self.assertGreater(max(struct.unpack(f"<{len(pcm) // 2}h", pcm)), 20000)
        for lfo in _default_lfos():
            self.assertEqual(sorted(set(lfo["points"][1::2])), [0.0, 1.0])

    def test_unknown_names_are_rejected_with_the_closest_ones(self) -> None:
        from pazo.vital_author import _apply_modulations, _base_vital_settings, _resolve_param_input
        from pazo.builders.vital_params import VITAL_PARAM_NAMES

        self.assertLessEqual(set(_base_vital_settings()), VITAL_PARAM_NAMES)
        with self.assertRaisesRegex(ValueError, "did you mean filter_1_cutoff"):
            _resolve_param_input("filter_1_cuttoff", 60)
        with self.assertRaisesRegex(ValueError, "has no _ms form"):
            _resolve_param_input("lfo_2_phase_ms", 5)
        self.assertEqual(_resolve_param_input("random_1_frequency_hz", 0.25), ("random_1_frequency", -2.0))
        for entry in (
            {"source": "lfo_9", "destination": "filter_1_cutoff", "amount": 0.1},
            {"source": "lfo_1", "destination": "filter_1_cuttoff", "amount": 0.1},
        ):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                _apply_modulations({}, modulations=[entry])

    def test_lfo_shapes(self) -> None:
        from pazo.vital_author import _apply_lfo_shapes, _default_lfos, make_lfo_object

        settings = {"lfos": _default_lfos()}
        _apply_lfo_shapes(settings, {"lfo_2": {"steps": [1, 0.25]}, "3": "saw_up"})
        self.assertEqual(settings["lfos"][1]["points"], [0.0, 0.0, 0.5, 0.0, 0.5, 0.75, 1.0, 0.75])
        self.assertEqual(settings["lfos"][2]["points"], [0.0, 1.0, 1.0, 0.0])
        self.assertEqual(settings["lfos"][0], make_lfo_object("sine"))
        curved = make_lfo_object({"points": [[0, 0], [1, 1]], "curves": [-3]})
        self.assertEqual(curved["powers"], [-3.0, 0.0])
        for bad in ("wobble", {"steps": []}, {"steps": [2]}, {"points": [[0.1, 0], [1, 1]]}, {"steps": [1], "points": []}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                make_lfo_object(bad)


if __name__ == "__main__":
    unittest.main()


def test_parameter_discovery_includes_later_lfos_and_effect_controls():
    rows = list_vital_parameters(prefix="lfo_8_")["parameters"]
    frequency = next(row for row in rows if row["key"] == "lfo_8_frequency")
    assert frequency["min_raw"] == -7
    assert frequency["max_raw"] == 9
    assert all(row["key"].startswith("lfo_8_") for row in rows)
    chorus = list_vital_parameters(prefix="chorus_", search="feedback")["parameters"]
    assert len(chorus) == 1 and chorus[0]["key"] == "chorus_feedback"
    assert chorus[0]["min_raw"] == -0.95
