"""Unit tests for Pazo binary state packers."""

from __future__ import annotations

import math
import os
import struct
import unittest
import zipfile
from pathlib import Path

from pazo.state_packers import (
    CASAL_VST3_ID,
    JUCE_EMPTY_PRIVATE_TAIL,
    JUCE_PRIVATE_TAIL,
    SURGE_XT_VST3_ID,
    VITAL_VST3_ID,
    pack_juce_xml_binary,
    pack_surge_vstpreset,
    pack_vital_vst3_state,
    pack_vital_vstpreset,
    pack_vst3_preset,
    unpack_surge_vstpreset,
    unpack_surge_vstpreset_full,
    unpack_vital_vst3_state,
    unpack_vital_vstpreset,
    unpack_vst3_preset_raw,
    REZA_VST3_ID,
    SURGE_WT_FLAG_INT16,
    SURGE_WT_FLAG_INT16_FULL,
    SURGE_WT_MAGIC,
    SURGE_XT_CLAP_ID,
    TRADO_VST3_ID,
    fresh_preset_path,
    inspect_surge_wt,
    pack_casal_vstpreset,
    pack_reza_vstpreset,
    pack_surge_clap_preset,
    pack_surge_fxp,
    pack_surge_sub3,
    pack_surge_wt,
    pack_trado_vstpreset,
    pack_vital_clap_preset,
    unpack_juce_xml_binary,
    unpack_surge_clap_preset,
    unpack_surge_clap_preset_full,
    unpack_surge_fxp,
    unpack_surge_fxp_full,
    unpack_surge_sub3,
    unpack_surge_sub3_full,
    unpack_surge_wt,
    unpack_vital_clap_preset,
    unpack_vst3_preset,
)


class StatePackersTest(unittest.TestCase):
    def test_fresh_preset_path_is_unique(self) -> None:
        a = fresh_preset_path("clap-preset")
        b = fresh_preset_path(".clap-preset")
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("plugins/") and a.endswith(".clap-preset"))
        self.assertTrue(b.startswith("plugins/") and b.endswith(".clap-preset"))

    def test_vital_clap_roundtrip(self) -> None:
        sample = {"author": "Valongo Audio", "preset_name": "Test Acid", "settings": {"volume": 5000}}
        blob = pack_vital_clap_preset(sample)
        self.assertTrue(blob.startswith(b"clap\x00\x00\x00\x11audio.vital.synth"))
        self.assertTrue(blob.endswith(b"\x00"))
        self.assertEqual(unpack_vital_clap_preset(blob), sample)

    def test_surge_sub3_fxp_and_clap_roundtrip(self) -> None:
        xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><patch revision="22"><meta name="Test" author="Valongo Audio"/></patch>'
        sub3 = pack_surge_sub3(xml)
        self.assertTrue(sub3.startswith(b"sub3"))
        self.assertEqual(unpack_surge_sub3(sub3), xml)

        fxp = pack_surge_fxp(xml, patch_name="Test Warm Pad")
        self.assertTrue(fxp.startswith(b"CcnK"))
        self.assertEqual(fxp[8:12], b"FPCh")
        self.assertEqual(fxp[16:20], b"cjs3")
        self.assertEqual(unpack_surge_fxp(fxp), xml)

        clap_from_xml = pack_surge_clap_preset(xml)
        clap_from_fxp = pack_surge_clap_preset(fxp)
        self.assertEqual(clap_from_xml, clap_from_fxp)
        expected_prefix = b"clap" + len(SURGE_XT_CLAP_ID).to_bytes(4, "big") + SURGE_XT_CLAP_ID.encode("ascii") + b"sub3"
        self.assertTrue(clap_from_xml.startswith(expected_prefix))
        self.assertEqual(unpack_surge_clap_preset(clap_from_xml), xml)

    def test_surge_wt_and_embedded_sub3_fxp_clap_roundtrip(self) -> None:
        sine = [math.sin(2.0 * math.pi * i / 64) for i in range(64)]
        tri = [1.0 - 4.0 * abs((i / 64.0) - 0.5) for i in range(64)]

        # float32 (default, flags=0x0000)
        wt_f32 = pack_surge_wt([sine, tri], sample_format="float32")
        self.assertEqual(wt_f32[:4], SURGE_WT_MAGIC)
        self.assertEqual(len(wt_f32), 12 + 4 * 64 * 2)
        info_f32 = unpack_surge_wt(wt_f32, require_vawt_magic=True)
        self.assertEqual(info_f32["wave_size"], 64)
        self.assertEqual(info_f32["wave_count"], 2)
        self.assertEqual(info_f32["flags"], 0)
        self.assertEqual(info_f32["sample_format"], "float32")
        for a, b in zip(info_f32["frames"][0], sine):
            self.assertAlmostEqual(a, b, places=5)

        # int16 full-scale (flags=0x000C) and int15 (flags=0x0004)
        wt_i16 = pack_surge_wt([sine], sample_format="int16")
        info_i16 = unpack_surge_wt(wt_i16, require_vawt_magic=True)
        self.assertEqual(info_i16["flags"], SURGE_WT_FLAG_INT16 | SURGE_WT_FLAG_INT16_FULL)
        self.assertEqual(info_i16["sample_format"], "int16")
        self.assertEqual(len(wt_i16), 12 + 2 * 64)

        wt_i15 = pack_surge_wt([tri], sample_format="int15")
        info_i15 = inspect_surge_wt(wt_i15, require_vawt_magic=True)
        self.assertEqual(info_i15["flags"], SURGE_WT_FLAG_INT16)
        self.assertEqual(info_i15["sample_format"], "int15")

        # Validation errors on malformed .wt inputs
        with self.assertRaises(ValueError):
            pack_surge_wt([[0.0] * 100])  # not power of 2
        with self.assertRaises(ValueError):
            inspect_surge_wt(wt_f32[:-4])  # truncated

        # Embed into sub3 slots 0 (Scene A Osc 1) and 2 (Scene A Osc 3) -> .fxp -> .clap-preset
        xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><patch revision="22"><meta name="WT Test" author="Valongo Audio"/></patch>'
        wts = {0: wt_f32, 2: wt_i16}
        sub3 = pack_surge_sub3(xml, wavetables=wts)
        header_sizes = struct.unpack_from("<6I", sub3, 8)
        self.assertEqual(header_sizes, (len(wt_f32), 0, len(wt_i16), 0, 0, 0))
        xml_out, wts_out = unpack_surge_sub3_full(sub3)
        self.assertEqual(xml_out, xml)
        self.assertEqual(wts_out, wts)

        fxp = pack_surge_fxp(xml, patch_name="WT Test", wavetables=wts)
        fxp_xml, fxp_wts = unpack_surge_fxp_full(fxp)
        self.assertEqual(fxp_xml, xml)
        self.assertEqual(fxp_wts, wts)

        clap = pack_surge_clap_preset(fxp)
        clap_xml, clap_wts = unpack_surge_clap_preset_full(clap)
        self.assertEqual(clap_xml, xml)
        self.assertEqual(clap_wts, wts)

    def test_trado_vstpreset_roundtrip(self) -> None:
        xml = '<TRADO version="3" linkSend="1"></TRADO>'
        blob = pack_trado_vstpreset(xml)
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, TRADO_VST3_ID)
        self.assertEqual(payload.decode("utf-8"), xml)

    def test_reza_vstpreset_roundtrip(self) -> None:
        xml = '<REZA version="16">\n  <GLOBAL kitName="Test"/>\n</REZA>\n'
        blob = pack_reza_vstpreset(xml)
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, REZA_VST3_ID)
        self.assertEqual(payload.decode("utf-8"), xml)

    def test_casal_vstpreset_roundtrip(self) -> None:
        xml = '<?xml version="1.0" encoding="UTF-8"?> <CASAL version="5" active="0"></CASAL>'
        blob = pack_casal_vstpreset(xml)
        cid, payload = unpack_vst3_preset(blob)
        self.assertEqual(cid, CASAL_VST3_ID)
        self.assertTrue(payload.startswith(b"VC2!"))
        self.assertEqual(unpack_juce_xml_binary(payload), xml)

    def test_exact_byte_roundtrip_against_bitwig_sample_if_present(self) -> None:
        """If PAZO_BITWIG_REF points to a local Bitwig export, verify byte-exact round-trip."""
        ref_env = os.environ.get("PAZO_BITWIG_REF", "").strip()
        sample = Path(ref_env) if ref_env else None
        if sample is None or not sample.exists():
            self.skipTest("Local Bitwig reference export not present")

        with zipfile.ZipFile(sample, "r") as z:
            # Trado
            trado_raw = z.read("plugins/f1ca62c7-ce04-4b16-89b6-1f896081ae19.vstpreset")
            cid, payload = unpack_vst3_preset(trado_raw)
            self.assertEqual(cid, TRADO_VST3_ID)
            self.assertEqual(pack_trado_vstpreset(payload.decode("utf-8")), trado_raw)

            # Reza
            reza_raw = z.read("plugins/dfe778d5-ddfd-45da-9f5c-26004818c51f.vstpreset")
            cid, payload = unpack_vst3_preset(reza_raw)
            self.assertEqual(cid, REZA_VST3_ID)
            self.assertEqual(pack_reza_vstpreset(payload.decode("utf-8")), reza_raw)

            # Casal
            casal_raw = z.read("plugins/8962b1d8-aa76-41b1-8ac7-fcdb3ba4fe49.vstpreset")
            cid, payload = unpack_vst3_preset(casal_raw)
            self.assertEqual(cid, CASAL_VST3_ID)
            self.assertEqual(pack_casal_vstpreset(unpack_juce_xml_binary(payload)), casal_raw)

            # Vital CLAP
            vital_raw = z.read("plugins/c057c390-c026-4d22-90be-2ae98f22d68b.clap-preset")
            parsed = unpack_vital_clap_preset(vital_raw)
            repacked = pack_vital_clap_preset(parsed)
            self.assertEqual(unpack_vital_clap_preset(repacked), parsed)


def _chunk_list(blob: bytes) -> tuple[int, list[tuple[bytes, int, int]]]:
    (list_offset,) = struct.unpack("<q", blob[40:48])
    assert blob[list_offset : list_offset + 4] == b"List"
    (count,) = struct.unpack("<i", blob[list_offset + 4 : list_offset + 8])
    entries = []
    pos = list_offset + 8
    for _ in range(count):
        off, size = struct.unpack("<qq", blob[pos + 4 : pos + 20])
        entries.append((blob[pos : pos + 4], off, size))
        pos += 20
    assert pos == len(blob)
    return list_offset, entries


class Vst3SynthPackersTest(unittest.TestCase):
    """Vital / Surge XT VST3 .vstpreset layouts (verified vs Cubase 16 export + real plugin getState)."""

    def test_class_ids_are_the_verified_audio_module_classes(self) -> None:
        self.assertEqual(VITAL_VST3_ID, "56535456697461766974616C00000000")
        self.assertEqual(SURGE_XT_VST3_ID, "ABCDEF019182FAEB566D624153675854")
        self.assertEqual(JUCE_EMPTY_PRIVATE_TAIL, b"\x00" * 16 + b"JUCEPrivateData")

    def test_steinberg_container_matches_cubase_and_studio_pro_layout(self) -> None:
        blob = pack_vst3_preset(TRADO_VST3_ID, b"<TRADO/>")
        self.assertEqual(blob[:4], b"VST3")
        self.assertEqual(struct.unpack("<i", blob[4:8])[0], 1)
        self.assertEqual(blob[8:40], TRADO_VST3_ID.encode("ascii"))
        list_offset, entries = _chunk_list(blob)
        comp_len = len(b"<TRADO/>") + len(JUCE_PRIVATE_TAIL)
        self.assertEqual(list_offset, 48 + comp_len)
        # Cubase 16.0.5 and Studio Pro 8 both write Comp@48 then an empty Cont at the end of Comp.
        self.assertEqual(entries, [(b"Comp", 48, comp_len), (b"Cont", list_offset, 0)])
        raw = pack_vst3_preset(TRADO_VST3_ID, b"abc", tail=b"")
        self.assertEqual(unpack_vst3_preset_raw(raw), (TRADO_VST3_ID, b"abc"))

    def test_juce_vc2_length_excludes_trailing_nul(self) -> None:
        xml = '<?xml version="1.0" encoding="UTF-8"?> <CASAL version="5"/>'
        packed = pack_juce_xml_binary(xml)
        self.assertEqual(struct.unpack("<I", packed[4:8])[0], len(xml.encode("utf-8")))
        self.assertEqual(len(packed), 8 + len(xml.encode("utf-8")) + 1)
        self.assertTrue(packed.endswith(b"/>\x00"))
        self.assertEqual(unpack_juce_xml_binary(packed), xml)

    def test_vital_vst3_state_layout(self) -> None:
        sample = {"author": "Valongo Audio", "preset_name": "Glass Keys", "settings": {"volume": 5000.0}}
        state = pack_vital_vst3_state(sample)
        self.assertEqual(state[:16], b"VstW" + struct.pack(">III", 8, 1, 0))
        bank = state[16:]
        self.assertEqual(bank[:4], b"CcnK")
        self.assertEqual(struct.unpack(">I", bank[4:8])[0], len(bank) - 8)
        self.assertEqual(bank[8:12], b"FBCh")
        self.assertEqual(struct.unpack(">I", bank[12:16])[0], 2)
        self.assertEqual(bank[16:20], b"Vita")
        self.assertEqual(struct.unpack(">I", bank[20:24])[0], 0x00010604)
        self.assertEqual(struct.unpack(">I", bank[24:28])[0], 0)
        self.assertEqual(bank[28:156], b"\x00" * 128)
        chunk_len = struct.unpack(">I", bank[156:160])[0]
        chunk = bank[160:]
        self.assertEqual(chunk_len, len(chunk))
        self.assertTrue(chunk.endswith(b"}\x00" + JUCE_EMPTY_PRIVATE_TAIL))
        self.assertEqual(unpack_vital_vst3_state(state), sample)

    def test_vital_vstpreset_roundtrip_and_container(self) -> None:
        sample = {"author": "Valongo Audio", "preset_name": "Glass Keys", "settings": {"volume": 5000.0}}
        blob = pack_vital_vstpreset(sample)
        self.assertEqual(blob[8:40], VITAL_VST3_ID.encode("ascii"))
        list_offset, entries = _chunk_list(blob)
        self.assertEqual(entries[0], (b"Comp", 48, list_offset - 48))
        self.assertEqual(entries[1], (b"Cont", list_offset, 0))
        _, comp = unpack_vst3_preset_raw(blob)
        self.assertEqual(comp, pack_vital_vst3_state(sample))
        self.assertEqual(unpack_vital_vstpreset(blob), sample)
        with self.assertRaises(ValueError):
            unpack_vital_vstpreset(pack_vst3_preset(TRADO_VST3_ID, b"<TRADO/>"))
        with self.assertRaises(ValueError):
            unpack_vital_vst3_state(b"CcnK" + b"\x00" * 200)

    def test_surge_vstpreset_roundtrip_preserves_wavetables(self) -> None:
        xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><patch revision="24"><meta name="T" author="Valongo Audio"/></patch>'
        wt = pack_surge_wt([[0.0, 0.5, 0.0, -0.5]])
        blob = pack_surge_vstpreset(xml, wavetables={1: wt})
        self.assertEqual(blob[8:40], SURGE_XT_VST3_ID.encode("ascii"))
        _, comp = unpack_vst3_preset_raw(blob)
        self.assertTrue(comp.startswith(b"sub3"))
        self.assertTrue(comp.endswith(JUCE_EMPTY_PRIVATE_TAIL))
        self.assertEqual(comp[: -len(JUCE_EMPTY_PRIVATE_TAIL)], pack_surge_sub3(xml, wavetables={1: wt}))
        xml_back, wts = unpack_surge_vstpreset_full(blob)
        self.assertEqual(xml_back, xml)
        self.assertEqual(wts, {1: wt})
        # .fxp input keeps its embedded wavetables
        fxp = pack_surge_fxp(xml, "T", wavetables={0: wt})
        self.assertEqual(unpack_surge_vstpreset_full(pack_surge_vstpreset(fxp))[1], {0: wt})
        self.assertEqual(unpack_surge_vstpreset(pack_surge_vstpreset(xml)), xml)
        with self.assertRaises(ValueError):
            unpack_surge_vstpreset(pack_vital_vstpreset({"settings": {}}))

    def test_clap_presets_unchanged_for_bitwig(self) -> None:
        xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><patch revision="24"><meta name="T"/></patch>'
        clap = pack_surge_clap_preset(xml)
        self.assertEqual(clap, b"clap" + struct.pack(">I", len(SURGE_XT_CLAP_ID)) + SURGE_XT_CLAP_ID.encode() + pack_surge_sub3(xml))


if __name__ == "__main__":
    unittest.main()
