"""Unit and real-CLAP integration tests for pure-Python Surge XT preset authoring."""

from __future__ import annotations

import ctypes
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from synth_sketch import surge_sketch
from pazo.builders.surge_state import (
    SURGE_MACRO_SLOTS,
    SurgeValidationError,
    build_surge_clap_preset,
    validate_surge_patch,
)
from pazo.state_packers import (
    SURGE_WT_MAGIC,
    SURGE_XT_CLAP_ID,
    inspect_surge_wt,
    pack_surge_sub3,
    unpack_surge_clap_preset,
    unpack_surge_clap_preset_full,
    unpack_surge_fxp_full,
    unpack_surge_sub3,
    unpack_surge_sub3_full,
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
                self.assertIn("Send 1 (Reverb)", summary["fx_rack"])
                self.assertIn("Global 2 (Conditioner)", summary["fx_rack"])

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
            self.assertEqual(summary["fx_rack"]["A1 (Drive/Tone)"], "tape")

    def test_contract_validation_rejects_violations(self) -> None:
        # Third-party brand name blocked
        with self.assertRaises(ValueError):
            build_surge_patch_xml("Classic Juno Pad", "pad", **surge_sketch("pad"))

        # Unmuted oscillators need an explicitly chosen algorithm
        with self.assertRaises(ValueError) as ctx:
            build_surge_patch_xml("Unchosen", "pad", **surge_sketch("pad", params={"osc2_mute": 0}))
        self.assertIn("osc2", str(ctx.exception))

        # Chords must stay polyphonic
        with self.assertRaises(SurgeValidationError) as ctx2:
            build_surge_patch_xml("Mono Chords", "chords", **surge_sketch("chords", params={"playmode": "mono"}))
        self.assertTrue(any("Poly" in e for e in ctx2.exception.errors))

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

        # Invalid role macro / pitch bend / bass width / unwired named macro caught by validator
        xml = build_surge_patch_xml("Tight Sub", "bass", **surge_sketch("bass"))
        root = ET.fromstring(xml)
        root.find("meta").set("author", "someone-else")
        root.find("parameters").find("a_pbrange_up").set("value", "12")
        root.find("parameters").find("a_pan2").set("value", "0.95")
        cc = root.find("customcontroller")
        cc.findall("entry")[0].set("label", "")
        cc.findall("entry")[6].set("label", "GhostMacro")  # named macro 7 without routing
        errors = validate_surge_patch(root, role="bass")
        joined = "\n".join(errors)
        self.assertIn("Valongo Audio", joined)
        self.assertIn("Pitch bend", joined)
        self.assertIn("stereo width", joined)
        self.assertIn("Macro 1 needs a name", joined)
        self.assertIn("GhostMacro", joined)

    def test_list_surge_parameters_reports_ui_standard(self) -> None:
        info = list_surge_parameters()
        self.assertTrue(info["ok"])
        self.assertIn("macros", info["ui_layout_standard"])
        self.assertIn("mix_hygiene", info["ui_layout_standard"])
        self.assertIn("role_hygiene", info)
        self.assertIn("vintage_ladder", info["filter_types"])
        self.assertIn("fm2", info["oscillator_types"])
        self.assertIn("reverb2", info["fx_types"])
        self.assertEqual(info["built_in_wavetables"], list(SURGE_WAVETABLE_NAMES))
        self.assertIn("custom_wavetable_spec", info)
        self.assertIn("wavetable", info["wavetable_osc_params"])
        self.assertIn("window", info["wavetable_osc_params"])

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

    def test_real_surge_xt_clap_loads_all_five_roles_cleanly(self) -> None:
        if not SURGE_CLAP_BIN.is_file():
            self.skipTest("Surge XT.clap not installed on this machine")

        lib = ctypes.CDLL(str(SURGE_CLAP_BIN))

        class clap_version(ctypes.Structure):
            _fields_ = [("major", ctypes.c_uint32), ("minor", ctypes.c_uint32), ("revision", ctypes.c_uint32)]

        class clap_plugin_entry(ctypes.Structure):
            _fields_ = [
                ("clap_version", clap_version),
                ("init", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_char_p)),
                ("deinit", ctypes.CFUNCTYPE(None)),
                ("get_factory", ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)),
            ]

        class clap_plugin_descriptor(ctypes.Structure):
            _fields_ = [
                ("clap_version", clap_version),
                ("id", ctypes.c_char_p),
                ("name", ctypes.c_char_p),
                ("vendor", ctypes.c_char_p),
                ("url", ctypes.c_char_p),
                ("manual_url", ctypes.c_char_p),
                ("support_url", ctypes.c_char_p),
                ("version", ctypes.c_char_p),
                ("description", ctypes.c_char_p),
                ("features", ctypes.POINTER(ctypes.c_char_p)),
            ]

        GET_EXT_HOST_FN = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)
        VOID_HOST_FN = ctypes.CFUNCTYPE(None, ctypes.c_void_p)

        class clap_host(ctypes.Structure):
            _fields_ = [
                ("clap_version", clap_version),
                ("host_data", ctypes.c_void_p),
                ("name", ctypes.c_char_p),
                ("vendor", ctypes.c_char_p),
                ("url", ctypes.c_char_p),
                ("version", ctypes.c_char_p),
                ("get_extension", GET_EXT_HOST_FN),
                ("request_restart", VOID_HOST_FN),
                ("request_process", VOID_HOST_FN),
                ("request_callback", VOID_HOST_FN),
            ]

        class clap_plugin(ctypes.Structure):
            _fields_ = [
                ("desc", ctypes.POINTER(clap_plugin_descriptor)),
                ("plugin_data", ctypes.c_void_p),
                ("init", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p)),
                ("destroy", ctypes.CFUNCTYPE(None, ctypes.c_void_p)),
                ("activate", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_double, ctypes.c_uint32, ctypes.c_uint32)),
                ("deactivate", ctypes.CFUNCTYPE(None, ctypes.c_void_p)),
                ("start_processing", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p)),
                ("stop_processing", ctypes.CFUNCTYPE(None, ctypes.c_void_p)),
                ("reset", ctypes.CFUNCTYPE(None, ctypes.c_void_p)),
                ("process", ctypes.c_void_p),
                ("get_extension", ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)),
                ("on_main_thread", ctypes.CFUNCTYPE(None, ctypes.c_void_p)),
            ]

        class clap_plugin_factory(ctypes.Structure):
            _fields_ = [
                ("get_plugin_count", ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)),
                ("get_plugin_descriptor", ctypes.CFUNCTYPE(ctypes.POINTER(clap_plugin_descriptor), ctypes.c_void_p, ctypes.c_uint32)),
                ("create_plugin", ctypes.CFUNCTYPE(ctypes.POINTER(clap_plugin), ctypes.c_void_p, ctypes.POINTER(clap_host), ctypes.c_char_p)),
            ]

        WRITE_FN = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64)
        READ_FN = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64)

        class clap_ostream(ctypes.Structure):
            _fields_ = [("ctx", ctypes.c_void_p), ("write", WRITE_FN)]

        class clap_istream(ctypes.Structure):
            _fields_ = [("ctx", ctypes.c_void_p), ("read", READ_FN)]

        class clap_plugin_state(ctypes.Structure):
            _fields_ = [
                ("save", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.POINTER(clap_ostream))),
                ("load", ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.POINTER(clap_istream))),
            ]

        entry = clap_plugin_entry.in_dll(lib, "clap_entry")
        self.assertTrue(entry.init(str(SURGE_CLAP_BIN).encode("utf-8")))
        try:
            factory_ptr = entry.get_factory(b"clap.plugin-factory")
            factory = ctypes.cast(factory_ptr, ctypes.POINTER(clap_plugin_factory)).contents
            desc = factory.get_plugin_descriptor(factory_ptr, 0).contents
            self.assertEqual(desc.id.decode("ascii"), SURGE_XT_CLAP_ID)

            host = clap_host(
                clap_version(1, 1, 8),
                None,
                b"pazo-test",
                b"Valongo Audio",
                b"",
                b"0.1",
                GET_EXT_HOST_FN(lambda h, e: None),
                VOID_HOST_FN(lambda h: None),
                VOID_HOST_FN(lambda h: None),
                VOID_HOST_FN(lambda h: None),
            )
            plug_ptr = factory.create_plugin(factory_ptr, ctypes.byref(host), desc.id)
            plug = plug_ptr.contents
            self.assertTrue(plug.init(plug_ptr))
            try:
                state = ctypes.cast(
                    plug.get_extension(plug_ptr, b"clap.state"),
                    ctypes.POINTER(clap_plugin_state),
                ).contents

                for role in ("bass", "chords", "arpeggio", "melody", "pad"):
                    xml_in = build_surge_patch_xml(f"Roundtrip {role.title()}", role, **surge_sketch(role))
                    sub3_in = pack_surge_sub3(xml_in)
                    pos = [0]

                    @READ_FN
                    def _read(_s: int, dst: int, sz: int) -> int:
                        n = min(int(sz), len(sub3_in) - pos[0])
                        if n > 0:
                            ctypes.memmove(dst, sub3_in[pos[0] : pos[0] + n], n)
                            pos[0] += n
                        return n

                    self.assertTrue(state.load(plug_ptr, ctypes.byref(clap_istream(None, _read))), f"load failed for {role}")

                    out_buf = bytearray()

                    @WRITE_FN
                    def _write(_s: int, src: int, sz: int) -> int:
                        out_buf.extend(ctypes.string_at(src, int(sz)))
                        return int(sz)

                    self.assertTrue(state.save(plug_ptr, ctypes.byref(clap_ostream(None, _write))), f"save failed for {role}")
                    xml_out = unpack_surge_sub3(bytes(out_buf))
                    errs = validate_surge_patch(xml_out, role=role)
                    self.assertEqual(errs, [], f"Real Surge XT CLAP round-trip broke contract for {role}: {errs}")

                # Also verify Surge XT CLAP round-trips an embedded synthesized .wt wavetable
                wt_sketch = surge_sketch("pad")
                wt_params = dict(wt_sketch["params"])
                wt_params.pop("osc1_type", None)
                xml_wt, wts_in = build_surge_patch_with_wavetables(
                    "Roundtrip Embedded WT",
                    "pad",
                    params=wt_params,
                    wavetables={"1": "formant_sweep"},
                    modulations=[
                        *wt_sketch["modulations"],
                        {"source": "mod_wheel", "destination": "osc1_param0", "depth": 0.8},
                    ],
                    macro_names=wt_sketch["macro_names"],
                )
                sub3_wt = pack_surge_sub3(xml_wt, wavetables=wts_in)
                pos_wt = [0]

                @READ_FN
                def _read_wt(_s: int, dst: int, sz: int) -> int:
                    n = min(int(sz), len(sub3_wt) - pos_wt[0])
                    if n > 0:
                        ctypes.memmove(dst, sub3_wt[pos_wt[0] : pos_wt[0] + n], n)
                        pos_wt[0] += n
                    return n

                self.assertTrue(state.load(plug_ptr, ctypes.byref(clap_istream(None, _read_wt))))
                out_wt = bytearray()

                @WRITE_FN
                def _write_wt(_s: int, src: int, sz: int) -> int:
                    out_wt.extend(ctypes.string_at(src, int(sz)))
                    return int(sz)

                self.assertTrue(state.save(plug_ptr, ctypes.byref(clap_ostream(None, _write_wt))))
                xml_wt_out, wts_out = unpack_surge_sub3_full(bytes(out_wt))
                self.assertIn(0, wts_out, "Surge XT CLAP did not preserve embedded wavetable slot 0")
                wt_meta = inspect_surge_wt(wts_out[0])
                self.assertEqual(wt_meta["wave_size"], 2048)
                self.assertEqual(wt_meta["wave_count"], 5)
                self.assertIn('wavetable_display_name="Vowel Sweep"', xml_wt_out)
                self.assertEqual(validate_surge_patch(xml_wt_out, role="pad", wavetables=wts_out), [])
            finally:
                plug.destroy(plug_ptr)
        finally:
            entry.deinit()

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


if __name__ == "__main__":
    unittest.main()
