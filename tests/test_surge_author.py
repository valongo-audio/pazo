"""Unit tests for pure-Python Surge XT preset authoring."""

from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from synth_sketch import surge_sketch
from pazo.builders.surge_state import (
    SurgeValidationError,
    build_surge_clap_preset,
    load_surge_fxp_payload,
    load_surge_xml,
    surge_preset_warnings,
    validate_surge_patch,
)
from pazo.state_packers import (
    SURGE_WT_MAGIC,
    SURGE_XT_CLAP_ID,
    inspect_surge_wt,
    pack_surge_fxp,
    unpack_surge_clap_preset,
    unpack_surge_clap_preset_full,
    unpack_surge_fxp_full,
)
from pazo.surge_author import (
    SURGE_WAVETABLE_NAMES,
    build_surge_patch_with_wavetables,
    build_surge_patch_xml,
    create_surge_preset,
    db_to_surge_amp,
    describe_surge_preset,
    edit_surge_preset,
    hz_to_surge_pitch,
    list_surge_parameters,
    seconds_to_surge_log2,
    surge_amp_to_db,
    surge_log2_to_seconds,
    surge_pitch_to_hz,
    synthesize_surge_wavetable,
    write_surge_wt_file,
)

SURGE_CLAP_BIN = Path("/Library/Audio/Plug-Ins/CLAP/Surge XT.clap/Contents/MacOS/Surge XT")


class SurgeAuthorTest(unittest.TestCase):
    def test_unit_conversions_roundtrip(self) -> None:
        self.assertAlmostEqual(hz_to_surge_pitch(440.0), 0.0, places=5)
        self.assertAlmostEqual(hz_to_surge_pitch(110.0), -24.0, places=5)
        self.assertAlmostEqual(surge_pitch_to_hz(hz_to_surge_pitch(1250.0)), 1250.0, places=2)

        self.assertAlmostEqual(seconds_to_surge_log2(1.0), 0.0, places=5)
        self.assertAlmostEqual(surge_log2_to_seconds(seconds_to_surge_log2(0.0625)), 0.0625, places=5)

        self.assertAlmostEqual(db_to_surge_amp(-3.0), 0.891251, places=4)
        self.assertAlmostEqual(db_to_surge_amp(-6.0), 0.794328, places=4)
        self.assertAlmostEqual(surge_amp_to_db(db_to_surge_amp(-4.5)), -4.5, places=3)

    def test_all_five_roles_create_validate_describe_and_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role in ("bass", "chords", "arpeggio", "melody", "pad"):
                out = root / f"test_{role}.fxp"
                res = create_surge_preset(
                    out,
                    preset_name=f"Pazo {role.title()} Test",
                    role=role,
                    **surge_sketch(role),
                )
                self.assertTrue(res["ok"])
                self.assertTrue(out.is_file())
                self.assertEqual(res["author"], "Valongo Audio")
                self.assertEqual(res["role"], role)
                self.assertEqual(res["contract_errors"], [])

                summary = describe_surge_preset(out, role=role)
                self.assertTrue(summary["contract_valid"], f"{role}: {summary['contract_errors']}")
                for idx, expected_lbl in enumerate(["Index", "Wobble", "Bloom", "Fold"]):
                    self.assertEqual(summary["macros"][f"macro{idx + 1}"], expected_lbl)
                self.assertEqual(summary["fx_rack"]["Send 1"], "reverb2")
                self.assertFalse(any(k.startswith("Global") for k in summary["fx_rack"]))  # no safety chain

                # Pack to .clap-preset and round-trip
                xml_out, clap_blob = build_surge_clap_preset(out, role=role)
                self.assertEqual(unpack_surge_clap_preset(clap_blob), xml_out)
                self.assertIn(SURGE_XT_CLAP_ID.encode("ascii"), clap_blob[:64])

    def test_edit_preset_updates_params_fx_and_preserves_ui_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "warm_chords.fxp"
            create_surge_preset(out, "Warm Chords", "chords", **surge_sketch("chords"))
            edited = edit_surge_preset(
                out,
                role="chords",
                params={
                    "filter1_type": "vintage_ladder",
                    "filter1_cutoff_hz": 1400.0,
                    "amp_release_ms": 500.0,
                    "volume_db": -5.0,
                },
                fx={"a1": {"type": "tape", "params": {"p0": 1.0, "p1": 0.4, "p11": 0.5}}},
                modulations=[{"source": "macro5", "destination": "amp_release", "depth": 1.8}],
                macro_names={"macro5": "Release"},
            )
            self.assertTrue(edited["ok"])
            summary = edited["summary"]
            self.assertEqual(summary["key_parameters"]["filter1_type"], "vintage_ladder")
            self.assertEqual(summary["key_parameters"]["filter1_cutoff"], "1400.0 Hz")
            self.assertEqual(summary["macros"]["macro5"], "Release")
            self.assertEqual(summary["fx_rack"]["A1 (Scene A insert)"], "tape")

    def test_contract_validation_rejects_violations(self) -> None:
        # Third-party brand name blocked
        with self.assertRaises(ValueError):
            build_surge_patch_xml("Classic Juno Pad", "pad", **surge_sketch("pad"))

        # Unmuted oscillators need an explicitly chosen algorithm
        with self.assertRaises(ValueError) as ctx:
            build_surge_patch_xml("Unchosen", "pad", **surge_sketch("pad", params={"osc2_mute": 0}))
        self.assertIn("osc2", str(ctx.exception))

        # Unusual designs pass: noise + ring mod, comb filter, FM routing, mono pad
        xml_ok = build_surge_patch_xml(
            "Ring Comb Lead",
            "melody",
            **surge_sketch(
                params={
                    "osc2_type": "string",
                    "osc2_mute": 0,
                    "ring12_mute": 0,
                    "noise_mute": 0,
                    "fm_routing": 1,
                    "filter1_type": "comb_pos",
                    "playmode": "poly",
                }
            ),
        )
        self.assertEqual(validate_surge_patch(ET.fromstring(xml_ok), role="melody"), [])

        # Factory/3rd-party Surge directory blocked
        with self.assertRaises(PermissionError):
            describe_surge_preset("/Library/Application Support/Surge XT/patches_factory/Templates/Init Saw.fxp")

        # Invalid author and no source caught; a wide bass is a mix choice
        xml = build_surge_patch_xml("Tight Sub", "bass", **surge_sketch("bass"))
        root = ET.fromstring(xml)
        root.find("meta").set("author", "someone-else")
        root.find("parameters").find("a_mute_o1").set("value", "1")
        root.find("parameters").find("a_pan2").set("value", "0.95")
        errors = validate_surge_patch(root, role="bass")
        joined = "\n".join(errors)
        self.assertIn("Valongo Audio", joined)
        self.assertIn("No active sound source in Scene A", joined)
        self.assertNotIn("width", joined)

    def test_design_choices_warn_and_never_block(self) -> None:
        def warnings(role="bass", **kwargs):
            root = ET.fromstring(build_surge_patch_xml("Free Design", role, **kwargs))
            self.assertEqual(validate_surge_patch(root, role=role), [])
            return root, surge_preset_warnings(root, role=role)

        self.assertEqual(warnings(**surge_sketch("bass"))[1], [])
        root, found = warnings(**surge_sketch("bass", modulations=[], macro_names=None))
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("CC 1 (mod_wheel)") and found[1].startswith("CC 74 (macro3)"), found)
        self.assertEqual(root.find("meta").get("comment"), "Original Pazo bass patch.")
        self.assertEqual({e.get("label") for e in root.findall("customcontroller/entry")}, {"-"})

        wheel = [{"source": "mod_wheel", "destination": "osc1_param0", "depth": 0.5}]
        found = warnings(**surge_sketch("bass", modulations=[*wheel, {"source": "macro3", "destination": "send1", "depth": 0.5}],
                                        macro_names={"macro7": "Ghost"}))[1]
        self.assertEqual(found, ["Macro 3 is routed but has no name", "Macro 7 is named 'Ghost' but moves nothing"])
        self.assertIn("one at a time", warnings("chords", **surge_sketch("chords", params={"playmode": "mono"}))[1][0])
        self.assertIn("polylimit 2", warnings("pad", **surge_sketch("pad", params={"polylimit": 2}))[1][0])

    def test_pitch_bend_range_is_free_and_covers_both_scenes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "octave.fxp"
            created = create_surge_preset(path, "Octave Slide", "bass", **surge_sketch("bass", params={"pitch_bend_range": 12}))
            self.assertEqual(len(created["warnings"]), 1)
            self.assertIn("±12 st", created["warnings"][0])
            self.assertNotIn("warnings", created["summary"])
            edited = edit_surge_preset(path, params={"amp_release_ms": 90})
            self.assertIn("±12 st", edited["warnings"][0])  # an edit keeps it
            params = ET.fromstring(load_surge_xml(path)[0]).find("parameters")
            self.assertEqual({params.find(f"{s}_pbrange_{w}").get("value") for s in "ab" for w in ("up", "dn")}, {"12"})
            uneven = edit_surge_preset(path, params={"a_pbrange_dn": 5})
            self.assertIn("equal up and down", uneven["warnings"][0])
            with self.assertRaisesRegex(ValueError, "0 to 24"):
                edit_surge_preset(path, params={"pitch_bend_range": 36})

    def test_scene_b_takes_the_names_of_scene_a(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "layers.fxp"
            sketch = surge_sketch("pad", params={
                "scene_mode": 2, "b_osc1_type": "string", "b_osc1_octave": 1, "b_osc1_level_db": -6.0,
                "b_filter1_type": "lp24", "b_filter1_cutoff_hz": 440.0, "b_amp_attack_ms": 1000.0})
            sketch["modulations"] = [*sketch["modulations"], {"source": "macro1", "destination": "b_filter1_cutoff", "depth": 12}]
            created = create_surge_preset(path, "Two Layers", "pad", **sketch)
            self.assertEqual(created["warnings"], [])
            second = [osc for osc in created["summary"]["active_oscillators"] if osc.get("scene") == "b"]
            self.assertEqual([(osc["type"], osc["octave"], osc["level_db"]) for osc in second], [("string", 1, -6.0)])
            params = ET.fromstring(load_surge_xml(path)[0]).find("parameters")
            self.assertEqual(float(params.find("b_filter1_cutoff").get("value")), 0.0)
            self.assertIsNotNone(params.find("b_filter1_cutoff/modrouting"))
            self.assertEqual(float(params.find("b_env1_attack").get("value")), 0.0)
            self.assertEqual(params.find("b_fb_config").get("value"), params.find("a_fb_config").get("value"))
        with self.assertRaisesRegex(ValueError, "b_osc1"):
            build_surge_patch_xml("Unchosen", "pad", **surge_sketch("pad", params={"scene_mode": 2}))
        # Scene B alone is a source too
        build_surge_patch_xml("B Only", "pad", **surge_sketch("pad", params={"scene_mode": 2, "osc1_mute": 1, "b_osc1_type": "sine"}))

    def test_all_sixteen_fx_slots_have_a_name(self) -> None:
        for version in ("1.3.4", "1.4.2"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "slots.fxp"
                fx = {slot: {"type": "distortion"} for slot in ("a4", "b3", "s3", "g4")}
                created = create_surge_preset(path, "Slots", "pad", target_version=version,
                                              **surge_sketch("pad", params={"send3": 0.5, "b_send4": 0.5}), fx=fx)
                rack = created["summary"]["fx_rack"]
                for label in ("A4 (Scene A insert)", "B3 (Scene B insert)", "Send 3", "Global 4"):
                    self.assertEqual(rack[label], "distortion")
                params = ET.fromstring(load_surge_xml(path)[0]).find("parameters")
                self.assertEqual([params.find(f"fx{n}_type").get("value") for n in (10, 11, 13, 16)], ["5"] * 4)
                self.assertEqual(float(params.find("a_send_fx_3").get("value")), 0.5)
                self.assertEqual(float(params.find("b_send_fx_4").get("value")), 0.5)

    def test_an_edit_keeps_what_the_user_left_open(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user.fxp"
            create_surge_preset(path, "User Patch", "pad", **surge_sketch("pad", params={"b_osc1_type": "sine"}))
            xml, wavetables, trailing = load_surge_fxp_payload(path)
            root = ET.fromstring(xml)
            root.find("parameters/scene_active").set("value", "1")
            root.find("customcontroller/entry").set("v", "0.5")
            path.write_bytes(pack_surge_fxp(ET.tostring(root, encoding="unicode"), patch_name="User Patch",
                                            wavetables=wavetables, trailing=trailing))
            edit_surge_preset(path, params={"amp_release_ms": 90})
            root = ET.fromstring(load_surge_xml(path)[0])
            self.assertEqual(root.find("parameters/scene_active").get("value"), "1")
            self.assertEqual(float(root.find("customcontroller/entry").get("v")), 0.5)

    def test_voice_only_modsource_on_global_param_rejected_and_blocked_from_au(self) -> None:
        """Routing voice-only modsources (velocity, timbre, EGs, voice LFOs) to global/FX params crashes Surge XT AU."""
        from pazo.au_render import AuRenderError, prepare_surge_au_state
        from pazo.state_packers import pack_surge_fxp, unpack_surge_sub3_full

        # 1. Authoring rejects velocity -> global volume (with hint for scene_volume / a_volume)
        sketch = surge_sketch("melody")
        sketch["modulations"] = [*sketch["modulations"], {"source": "velocity", "destination": "volume", "depth": 0.3}]
        with self.assertRaises(SurgeValidationError) as ctx:
            build_surge_patch_xml("Crash Lead", "melody", **sketch)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("global parameter 'volume'", joined)
        self.assertIn("scene_volume", joined)

        # 2. Validator catches voice-only sources on global/FX params even when muted
        xml_ok = build_surge_patch_xml("Safe Lead", "melody", **surge_sketch("melody"))
        root = ET.fromstring(xml_ok)
        vol_el = root.find("parameters/volume")
        assert vol_el is not None
        ET.SubElement(vol_el, "modrouting", {"source": "1", "depth": "0.300000", "muted": "1", "source_index": "0"})
        errors = validate_surge_patch(root, role="melody")
        self.assertTrue(any("global parameter 'volume'" in e for e in errors), errors)

        # 3. prepare_surge_au_state refuses broken external .fxp before launching Surge XT AU
        broken_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + ET.tostring(root, encoding="unicode")
        with tempfile.TemporaryDirectory() as tmp:
            bad_fxp = Path(tmp) / "broken.fxp"
            bad_fxp.write_bytes(pack_surge_fxp(broken_xml, "Broken"))
            with self.assertRaises(AuRenderError):
                prepare_surge_au_state(bad_fxp)

            # 4. Valid preset with embedded wavetable preserves its wavetable in prepare_surge_au_state
            wt_fxp = Path(tmp) / "wt_lead.fxp"
            create_surge_preset(
                wt_fxp,
                preset_name="WT Lead",
                role="melody",
                wavetables={"osc1": "warm_saw"},
                **surge_sketch("melody", params={"osc1_type": "wavetable"}),
            )
            sub3 = prepare_surge_au_state(wt_fxp)
            _, wts = unpack_surge_sub3_full(sub3)
            self.assertIn(0, wts)

    def test_list_surge_parameters_reports_ui_standard(self) -> None:
        info = list_surge_parameters()
        self.assertTrue(info["ok"])
        self.assertIn("macros", info["ui_layout_standard"])
        self.assertNotIn("mix_hygiene", info["ui_layout_standard"])
        self.assertIn("role_defaults", info)
        self.assertIn("vintage_ladder", info["filter_types"])
        self.assertIn("fm2", info["oscillator_types"])
        self.assertIn("reverb2", info["fx_types"])
        self.assertEqual(info["built_in_wavetables"], list(SURGE_WAVETABLE_NAMES))
        self.assertIn("custom_wavetable_spec", info)
        controls = info["oscillator_params"]
        self.assertEqual(set(controls), set(info["oscillator_types"]) - {"audio_in"})
        self.assertIn("M1 Ratio (integer 1..32)", controls["fm2"]["oscN_param1"])
        self.assertIn("oscN_unison", controls["classic"])
        self.assertNotIn("oscN_unison", controls["fm2"])

    def test_synthesized_wt_wavetables_create_edit_describe_and_pack(self) -> None:
        # All 19 built-ins synthesize cleanly as valid vawt .wt blobs
        for name in SURGE_WAVETABLE_NAMES:
            label, blob = synthesize_surge_wavetable(name)
            self.assertTrue(label)
            self.assertEqual(blob[:4], SURGE_WT_MAGIC)
            meta = inspect_surge_wt(blob, require_vawt_magic=True)
            self.assertEqual(meta["wave_size"], 2048)
            self.assertGreaterEqual(meta["wave_count"], 1)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Standalone .wt file synthesis
            wt_file = root / "glass_bell.wt"
            wt_res = write_surge_wt_file(
                wt_file,
                {
                    "name": "Hollow Glass",
                    "frame_size": 512,
                    "sample_format": "int16",
                    "morph_frames": 8,
                    "frames": [
                        {"harmonics": [[1, 1.0], [3, 0.35], [5, 0.12]]},
                        {"formants": [3.0, 9.0], "bandwidth": 2.0},
                        {"pulse": 0.25},
                        {"samples": [0.0, 0.7, 1.0, 0.7, 0.0, -0.7, -1.0, -0.7]},
                        {"shape": "warm_saw"},
                    ],
                },
            )
            self.assertTrue(wt_res["ok"])
            self.assertEqual(wt_res["wave_size"], 512)
            self.assertEqual(wt_res["wave_count"], 8)
            self.assertEqual(wt_res["sample_format"], "int16")

            # Create .fxp with built-in wavetable on Osc 1 (auto-defaults osc1_type='wavetable')
            # and custom wavetable on Osc 2 with explicit osc2_type='window'
            sketch = surge_sketch("pad")
            params = dict(sketch["params"])
            params.pop("osc1_type", None)
            params["osc2_type"] = "window"
            params["osc2_mute"] = 0
            params["osc2_level_db"] = -4.0

            fxp_path = root / "glass_pad.fxp"
            res = create_surge_preset(
                fxp_path,
                preset_name="Glass Morph Pad",
                role="pad",
                params=params,
                wavetables={
                    "1": "formant_sweep",
                    "2": {
                        "name": "Amber Harmonics",
                        "frame_size": 1024,
                        "frames": [
                            {"harmonics": [[1, 1.0], [2, 0.4]]},
                            {"harmonics": [[1, 0.8], [3, 0.6], [7, 0.3]]},
                        ],
                    },
                },
                modulations=[
                    *sketch["modulations"],
                    {"source": "mod_wheel", "destination": "osc1_param0", "depth": 0.75},
                ],
                macro_names=sketch["macro_names"],
            )
            self.assertTrue(res["ok"])
            summary = describe_surge_preset(fxp_path, role="pad")
            self.assertTrue(summary["contract_valid"], summary["contract_errors"])
            self.assertIn("osc1", summary["wavetables"])
            self.assertIn("osc2", summary["wavetables"])
            self.assertEqual(summary["wavetables"]["osc1"]["name"], "Vowel Sweep")
            self.assertEqual(summary["wavetables"]["osc1"]["wave_size"], 2048)
            self.assertEqual(summary["wavetables"]["osc2"]["name"], "Amber Harmonics")
            self.assertEqual(summary["wavetables"]["osc2"]["wave_size"], 1024)
            self.assertEqual(summary["active_oscillators"][0]["type"], "wavetable")
            self.assertEqual(summary["active_oscillators"][0]["wavetable"], "Vowel Sweep")
            self.assertEqual(summary["active_oscillators"][1]["type"], "window")
            self.assertEqual(summary["active_oscillators"][1]["wavetable"], "Amber Harmonics")

            # Verify clean Wavetable defaults (smooth morph extend_range="1", no Classic 0.5 skew/sat)
            raw_xml, raw_wts = unpack_surge_fxp_full(fxp_path.read_bytes())
            self.assertEqual(sorted(raw_wts.keys()), [0, 1])
            xml_root = ET.fromstring(raw_xml)
            p_el = xml_root.find("parameters")
            self.assertEqual(p_el.find("a_osc1_param0").get("extend_range"), "1")
            self.assertAlmostEqual(float(p_el.find("a_osc1_param1").get("value")), 0.0, places=4)
            self.assertAlmostEqual(float(p_el.find("a_osc1_param2").get("value")), 0.0, places=4)

            # Packing to .clap-preset preserves embedded wavetables
            _, clap_blob = build_surge_clap_preset(fxp_path, role="pad")
            _, clap_wts = unpack_surge_clap_preset_full(clap_blob)
            self.assertEqual(clap_wts, raw_wts)

            # Edit parameters without touching wavetables -> preserves both embedded tables
            edited = edit_surge_preset(fxp_path, role="pad", params={"amp_release_ms": 650.0})
            self.assertEqual(sorted(edited["summary"]["wavetables"].keys()), ["osc1", "osc2"])

            # Edit wavetables: replace Osc 1 and clear Osc 2
            edited2 = edit_surge_preset(fxp_path, role="pad", wavetables={"1": "pwm", "2": None})
            self.assertEqual(sorted(edited2["summary"]["wavetables"].keys()), ["osc1"])
            self.assertEqual(edited2["summary"]["wavetables"]["osc1"]["name"], "Pulse Width Sweep")

            # Incompatible osc type with wavetable rejected cleanly
            with self.assertRaises(ValueError):
                build_surge_patch_with_wavetables(
                    "Bad Osc",
                    "bass",
                    params={"osc1_type": "fm2"},
                    wavetables={"1": "pwm"},
                    modulations=sketch["modulations"],
                    macro_names=sketch["macro_names"],
                )

            # Brand name in custom wavetable name rejected cleanly
            with self.assertRaises(ValueError):
                synthesize_surge_wavetable({"name": "Moog Saw", "frames": [{"shape": "saw"}]})

    def test_cc74_source_names_reach_the_macro_that_receives_cc74(self) -> None:
        # With MPE off, Surge XT's Timbre ignores CC 74, so these names must not resolve to it.
        others = [
            {"source": s, "destination": "filter1_cutoff", "depth": 6.0}
            for s in ("mod_wheel", "macro1", "macro2", "macro4")
        ]
        for name in ("cc74", "slide"):
            with self.subTest(name=name):
                xml_str = build_surge_patch_xml(
                    "Character Lane",
                    "bass",
                    params={"osc1_type": "classic", "filter1_type": "lp24"},
                    modulations=[*others, {"source": name, "destination": "osc1_param0", "depth": 0.3}],
                )
                self.assertIn('source="9"', xml_str)
                self.assertNotIn('source="29"', xml_str)
                self.assertEqual(validate_surge_patch(xml_str, role="bass"), [])

    def test_patch_with_latin1_name_is_read(self) -> None:
        from pazo.state_packers import pack_surge_sub3, unpack_surge_sub3_full

        blob = pack_surge_sub3('<patch revision="22"><meta name="XYcomputer"/></patch>')
        text, _ = unpack_surge_sub3_full(blob.replace(b"XY", b"\xb5 "))
        self.assertIn('name="\u00b5 computer"', text)

    def test_modulation_entries_missing_keys_name_the_contract(self) -> None:
        cases = (
            ("modulations", {"source": "macro1", "depth": 0.5}, "destination"),
            ("modulations", {"source": "macro1", "destination": "amp_release"}, "depth"),
            ("remove_modulations", {"source": "macro1"}, "destination"),
        )
        for field, entry, missing in cases:
            with self.subTest(field=field, missing=missing):
                with self.assertRaises(ValueError) as ctx:
                    build_surge_patch_xml("Bad Mod", "bass", **{field: [entry]})
                msg = str(ctx.exception)
                self.assertIn(field, msg)
                self.assertIn(f"missing {missing}", msg)

    def test_non_classic_osc_types_reset_defaults_and_expose_extra_params(self) -> None:
        import xml.etree.ElementTree as ET
        from pazo.surge_author import list_surge_parameters

        aliases = {p["alias"] for p in list_surge_parameters()["parameters"]}
        for expected in ("osc1_param2", "osc1_param3", "osc1_param4", "osc2_param5", "osc3_param5", "lfo1_amp", "lfo2_amp", "lfo3_amp"):
            self.assertIn(expected, aliases)

        mods = [
            {"source": "modwheel", "destination": "filter1_cutoff", "depth": 12.0},
            {"source": "macro1", "destination": "filter1_cutoff", "depth": 8.0},
            {"source": "macro2", "destination": "lfo1_rate", "depth": 1.0},
            {"source": "macro3", "destination": "filter1_resonance", "depth": 0.2},
            {"source": "macro4", "destination": "send1", "depth": 0.2},
        ]
        xml_str = build_surge_patch_xml(
            "String Test",
            "lead",
            params={"osc1_type": "string", "osc2_mute": 1, "osc3_mute": 1, "lfo1_amp": 0.4, "osc1_param4": 0.1},
            modulations=mods,
        )
        params_el = ET.fromstring(xml_str).find("parameters")
        self.assertEqual(params_el.find("a_osc1_param0").get("type"), "0")
        self.assertEqual(float(params_el.find("a_osc1_param2").get("value")), 0.95)
        self.assertEqual(float(params_el.find("a_osc1_param3").get("value")), 0.95)
        self.assertAlmostEqual(float(params_el.find("a_osc1_param4").get("value")), 0.1, places=4)
        self.assertAlmostEqual(float(params_el.find("a_lfo0_magnitude").get("value")), 0.4, places=4)

    def _osc_values(self, params: dict, name: str = "Osc Controls") -> list[str]:
        import xml.etree.ElementTree as ET

        mods = [
            {"source": s, "destination": "filter1_cutoff", "depth": 6.0}
            for s in ("mod_wheel", "macro1", "macro2", "macro3", "macro4")
        ]
        xml_str = build_surge_patch_xml(name, "chords", params={"filter1_type": "lp12", **params}, modulations=mods)
        params_el = ET.fromstring(xml_str).find("parameters")
        return [params_el.find(f"a_osc1_param{i}").get("value") for i in range(7)]

    def test_osc_controls_use_the_range_of_each_type(self) -> None:
        fm2 = self._osc_values({"osc1_param1": 3, "osc1_param3": 9, "osc1_param6": -0.5, "osc1_type": "fm2"})
        self.assertEqual((fm2[1], fm2[3], float(fm2[6])), ("3", "9", -0.5))
        self.assertEqual(self._osc_values({"osc1_type": "fm2", "osc1_param1": 99})[1], "32")
        self.assertEqual(float(self._osc_values({"osc1_type": "fm3", "osc1_param1": 4.5})[1]), 4.5)
        self.assertEqual(self._osc_values({"osc1_type": "twist", "osc1_param0": 12})[0], "12")
        self.assertEqual(self._osc_values({"osc1_type": "window", "osc1_param2": 6})[2], "6")
        self.assertEqual(self._osc_values({"osc1_type": "sine", "osc1_unison": 5})[6], "5")
        self.assertAlmostEqual(float(self._osc_values({"osc1_type": "sine", "osc1_param3_hz": 440})[3]), 0.0)

    def test_osc_unison_is_rejected_where_surge_has_none(self) -> None:
        for osc_type in ("fm2", "fm3", "string", "twist"):
            with self.subTest(osc_type=osc_type), self.assertRaisesRegex(ValueError, "no unison"):
                self._osc_values({"osc1_type": osc_type, "osc1_unison": 4})

    def test_unknown_names_are_rejected_with_the_closest_ones(self) -> None:
        with self.assertRaisesRegex(ValueError, "did you mean filter1_cutoff"):
            self._osc_values({"osc1_type": "classic", "filter1_cuttoff": 0})
        with self.assertRaisesRegex(ValueError, "no parameter"):
            build_surge_patch_xml(
                "Typo", "bass", params={"osc1_type": "classic"},
                modulations=[{"source": "mod_wheel", "destination": "filter1_cuttoff", "depth": 3}],
            )


if __name__ == "__main__":
    unittest.main()
