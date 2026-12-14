"""Unit and integration tests for Pazo's REAPER (.rpp) project writer, validator, CLI, and MCP."""

from __future__ import annotations

import base64
import io
import json
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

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
    build_reaper_project as mcp_build_reaper_project,
    create_mcp_server,
    tool_build_reaper_project,
    tool_validate_asset,
)
from pazo.reaper import (
    DEFAULT_REAPER_PLUGINS,
    REAPER_B64_WRAP,
    REAPER_VST3_MAGIC,
    ReaperValidationError,
    build_reaper_project,
    default_reaper_ini_path,
    pack_reaper_vst3_blobs,
    parse_reaper_vstplugins_ini,
    resolve_reaper_plugin_specs,
    unpack_reaper_vst3_blobs,
    validate_reaper_project,
)
from pazo.state_packers import unpack_vst3_preset_raw
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset


def _sample_trado_song() -> dict[str, Any]:
    return {
        "schema": 1,
        "type": "song",
        "name": "Reaper Pulse",
        "bpm": 120,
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
        "id": "reaper-pulse",
        "name": "Reaper Pulse",
        "bpm": 120,
        "key": {"root": "A", "scale": "Natural minor"},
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
    ET.SubElement(root, "GLOBAL", {"midiChannel": "0", "kitName": "Reaper Kit", "ccvoice": "0"})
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
    trado_path = root / "drums.song"
    reza_path = root / "drums.rezakit"
    casal_path = root / "harmony.casalsong"
    vital_path = root / "bass.vital"
    surge_path = root / "pad.fxp"

    trado_path.write_text(json.dumps(_sample_trado_song(), indent=2), encoding="utf-8")
    reza_path.write_text(_sample_reza_xml(), encoding="utf-8")
    casal_path.write_text(json.dumps(_sample_casal_song(), indent=2), encoding="utf-8")
    create_vital_preset(vital_path, "Reaper Sub Bass", "bass", **vital_sketch("bass"))
    create_surge_preset(surge_path, "Reaper Glass Pad", "pad", **surge_sketch("pad"))

    manifest = {
        "title": "Reaper Pulse",
        "tempo": 120,
        "time_signature": "4/4",
        "key": "A minor",
        "arrangement": [
            {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
            {"name": "Drop", "bars": 8, "trado_part": 1, "casal_part": 1},
        ],
        "master": {
            "volume_db": -1.5,
            "pan": 0.5,
        },
        "tracks": [
            {
                "name": "Drums",
                "role": "drums",
                "volume_db": -2.0,
                "pan": 0.5,
                "trado": {"song": str(trado_path)},
                "reza": {"kit": str(reza_path)},
            },
            {
                "name": "Bass",
                "role": "bass",
                "volume_db": -4.0,
                "pan": 0.25,
                "mute": True,
                "casal": {"song": str(casal_path), "track": "Bass"},
                "vital": {"preset": str(vital_path)},
            },
            {
                "name": "Pad",
                "role": "pad",
                "volume_db": -6.0,
                "pan": 0.75,
                "solo": True,
                "casal": {"song": str(casal_path), "track": "Pad"},
                "surge": {"preset": str(surge_path)},
            },
        ],
    }
    manifest_path = root / "session.pazo.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def _rpp_items_by_track(text: str) -> dict[str, list[dict[str, Any]]]:
    """Decode every `<ITEM>` with a `<SOURCE MIDI` per track name, independent of the writer."""
    tracks: dict[str, list[dict[str, Any]]] = {}
    stack: list[str] = []
    track = item = None
    tick = 0
    pending: dict[tuple[int, int], tuple[int, int]] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("<"):
            tag = line[1:].split()[0]
            stack.append(tag)
            if tag == "ITEM":
                item = {"notes": [], "name": "", "position": None, "length": None}
                tracks[track].append(item)
            elif tag == "SOURCE":
                tick = 0
                pending = {}
            continue
        if line == ">":
            closed = stack.pop()
            if closed == "SOURCE" and item is not None:
                item["notes"].sort()
            continue
        if not stack:
            continue
        if stack[-1] == "TRACK" and line.startswith("NAME "):
            track = line[5:].strip('"')
            tracks[track] = []
        elif stack[-1] == "ITEM" and item is not None:
            key, _, value = line.partition(" ")
            if key == "NAME":
                item["name"] = value.strip('"')
            elif key == "POSITION":
                item["position"] = float(value)
            elif key == "LENGTH":
                item["length"] = float(value)
        elif stack[-1] == "SOURCE" and line.startswith("E ") and item is not None:
            _, delta, status, d1, d2 = line.split()
            tick += int(delta)
            st, k, v = int(status, 16), int(d1, 16), int(d2, 16)
            kind, ch = st & 0xF0, st & 0x0F
            if kind == 0x90 and v > 0:
                pending[(ch, k)] = (tick, v)
            elif kind in (0x80, 0x90):
                start, vel = pending.pop((ch, k))
                item["notes"].append((start, tick - start, ch, k, vel))
            elif kind == 0xB0 and k == 0x7B:
                item["end_tick"] = tick
    return tracks


class ReaperWriterTest(unittest.TestCase):
    def test_vst3_blob_pack_unpack_roundtrip_all_five_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trado_path = root / "drums.song"
            reza_path = root / "drums.rezakit"
            casal_path = root / "harmony.casalsong"
            vital_path = root / "bass.vital"
            surge_path = root / "pad.fxp"

            trado_path.write_text(json.dumps(_sample_trado_song()), encoding="utf-8")
            reza_path.write_text(_sample_reza_xml(), encoding="utf-8")
            casal_path.write_text(json.dumps(_sample_casal_song()), encoding="utf-8")
            create_vital_preset(vital_path, "Blob Bass", "bass", **vital_sketch("bass"))
            create_surge_preset(surge_path, "Blob Pad", "pad", **surge_sketch("pad"))

            presets: dict[str, bytes] = {
                "trado": build_trado_vstpreset(trado_path)[1],
                "reza": build_reza_vstpreset(reza_path)[1],
                "casal": build_casal_vstpreset(casal_path)[1],
                "vital": build_vital_vstpreset(vital_path, role="bass")[1],
                "surge": build_surge_vstpreset(surge_path, role="pad")[1],
            }

            for key, vstpreset_bytes in presets.items():
                spec = DEFAULT_REAPER_PLUGINS[key]
                cid, comp_chunk = unpack_vst3_preset_raw(vstpreset_bytes)
                self.assertEqual(cid, spec.class_id)

                b0_lines, b1_lines, b2_lines = pack_reaper_vst3_blobs(spec, comp_chunk)

                # Wrapping at 128 chars
                for line in (*b0_lines, *b1_lines, *b2_lines):
                    self.assertLessEqual(len(line), REAPER_B64_WRAP)
                self.assertEqual(b2_lines, ["AAAAAAAA"])

                # Exact binary Blob 0 layout checks
                b0_raw = base64.b64decode("".join(b0_lines))
                b1_raw = base64.b64decode("".join(b1_lines))
                hash32, magic, num_in = struct.unpack_from("<III", b0_raw, 0)
                self.assertEqual(hash32, spec.hash32)
                self.assertEqual(magic, REAPER_VST3_MAGIC)
                self.assertEqual(num_in, spec.num_in)
                pos = 12
                for i in range(num_in):
                    (mask,) = struct.unpack_from("<Q", b0_raw, pos)
                    self.assertEqual(mask, 1 << i)
                    pos += 8
                (num_out,) = struct.unpack_from("<I", b0_raw, pos)
                self.assertEqual(num_out, spec.num_out)
                pos += 4
                for i in range(num_out):
                    (mask,) = struct.unpack_from("<Q", b0_raw, pos)
                    self.assertEqual(mask, 1 << i)
                    pos += 8
                blob1_len, ver, flags = struct.unpack_from("<III", b0_raw, pos)
                self.assertEqual(blob1_len, len(b1_raw))
                self.assertEqual(ver, 1)
                expected_flags = 0 if key == "reza" else 0x0000FFFF
                self.assertEqual(flags, expected_flags)

                # Exact binary Blob 1 layout checks
                comp_len, present = struct.unpack_from("<II", b1_raw, 0)
                self.assertEqual(comp_len, len(comp_chunk))
                self.assertEqual(present, 1)
                self.assertEqual(b1_raw[-8:], struct.pack("<II", 0, 0))

                # Unpack round-trip
                u_hash, u_in, u_out, u_comp = unpack_reaper_vst3_blobs((b0_lines, b1_lines, b2_lines))
                self.assertEqual(u_hash, spec.hash32)
                self.assertEqual(u_in, spec.num_in)
                self.assertEqual(u_out, spec.num_out)
                self.assertEqual(u_comp, comp_chunk)

    def test_reaper_vstplugins_ini_parsing_and_fallback(self) -> None:
        fake_home = Path("/tmp/fake-reaper-home")
        self.assertTrue(
            str(default_reaper_ini_path(fake_home, platform_name="darwin")).endswith(
                "Library/Application Support/REAPER/reaper-vstplugins64.ini"
            )
        )
        self.assertTrue(
            str(
                default_reaper_ini_path(
                    fake_home, platform_name="win32", env={"APPDATA": "/tmp/AppData/Roaming"}
                )
            ).endswith("REAPER/reaper-vstplugins64.ini")
        )
        self.assertTrue(
            str(
                default_reaper_ini_path(fake_home, platform_name="linux", env={})
            ).endswith(".config/REAPER/reaper-vstplugins64.ini")
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Missing INI falls back cleanly to verified defaults
            missing = resolve_reaper_plugin_specs(root / "does-not-exist.ini")
            self.assertEqual(missing, DEFAULT_REAPER_PLUGINS)

            # Present INI updates hash32 and filename for matching class_ids
            ini_file = root / "reaper-vstplugins64.ini"
            ini_file.write_text(
                "[vstcache]\n"
                "Trado_Custom.vst3=004886060687DD01,999111222{ABCDEF019182FAEB566C6E675472646F,Trado (Valongo Audio)\n"
                "Surge_XT_Alt.vst3=00C3A9810CECDA01,777888999{ABCDEF019182FAEB566D624153675854,Surge XT!!!VSTi\n",
                encoding="utf-8",
            )
            parsed = parse_reaper_vstplugins_ini(ini_file)
            self.assertEqual(parsed[DEFAULT_REAPER_PLUGINS["trado"].class_id], ("Trado_Custom.vst3", 999111222))

            resolved = resolve_reaper_plugin_specs(ini_file)
            self.assertEqual(resolved["trado"].filename, "Trado_Custom.vst3")
            self.assertEqual(resolved["trado"].hash32, 999111222)
            self.assertEqual(resolved["surge"].filename, "Surge_XT_Alt.vst3")
            self.assertEqual(resolved["surge"].hash32, 777888999)
            # Unmentioned plugins keep verified defaults
            self.assertEqual(resolved["reza"], DEFAULT_REAPER_PLUGINS["reza"])
            self.assertEqual(resolved["vital"], DEFAULT_REAPER_PLUGINS["vital"])

    def test_build_and_validate_multi_track_reaper_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)

            # Default output path: <manifest_dir>/<slug>.rpp
            res = build_reaper_project(
                manifest_path,
                sync_presets=False,
                reaper_ini_path=root / "absent.ini",
            )
            self.assertEqual(res.daw, "reaper")
            self.assertEqual(res.output_path, (root / "reaper-pulse.rpp").resolve())
            self.assertEqual(res.track_count, 3)
            self.assertEqual(len(res.plugin_states), 6)
            self.assertTrue(res.output_path.is_file())
            self.assertEqual(validate_reaper_project(res.output_path), [])

            text = res.output_path.read_text(encoding="utf-8")
            self.assertIn('<REAPER_PROJECT 0.1 "7.86/OSX64-clang"', text)
            self.assertIn("TEMPO 120 4 4 0", text)
            # 4 bars in 4/4 at 120 BPM = 16 beats = 8.0 seconds
            self.assertIn('MARKER 1 0.000000 "Intro"', text)
            self.assertIn('MARKER 2 8.000000 "Drop"', text)
            self.assertIn("MASTER_VOLUME ", text)

            # Verify mixer flags & track routing order
            self.assertIn('NAME "Drums"', text)
            self.assertIn('NAME "Bass"', text)
            self.assertIn('NAME "Pad"', text)
            self.assertIn("MUTESOLO 1 0 0", text)  # Bass muted
            self.assertIn("MUTESOLO 0 1 0", text)  # Pad soloed
            self.assertIn("NCHAN 2", text)
            self.assertIn("FX 1", text)
            self.assertIn("MAINSEND 1 0", text)

            # Verify same-track plugin ordering: Trado before Reza, Casal before Vital, Casal before Surge XT
            pos_trado = text.index("Trado.vst3")
            pos_reza = text.index("Reza.vst3")
            self.assertLess(pos_trado, pos_reza)

            pos_casal_1 = text.index("Casal.vst3")
            pos_vital = text.index("Vital.vst3")
            self.assertLess(pos_casal_1, pos_vital)

            pos_casal_2 = text.index("Casal.vst3", pos_vital)
            pos_surge = text.index("Surge_XT.vst3")
            self.assertLess(pos_casal_2, pos_surge)

            # Validator catches corrupted files
            bad_rpp = root / "corrupt.rpp"
            bad_rpp.write_text(text.replace("TEMPO 120 4 4 0", "").replace("AAAAAAAA", "BAD!"), encoding="utf-8")
            errs = validate_reaper_project(bad_rpp)
            self.assertTrue(any("TEMPO" in e for e in errs), errs)
            self.assertTrue(any("Blob 2" in e or "base64" in e for e in errs), errs)

    def test_midi_clips_become_midi_items(self) -> None:
        """S10.4: a drums track with only `midi_clips` must reach the .rpp as MIDI items."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            drums = raw["tracks"][0]
            drums.pop("trado")
            drums["midi_clips"] = [
                {
                    "name": "Groove A",
                    "time": 0,
                    "duration": 4,
                    "notes": [
                        {"time": 0, "duration": 0.25, "key": 36, "velocity": 1.0},
                        {"time": 1, "duration": 0.25, "key": 38, "velocity": 0.5, "channel": 9},
                        {"time": 3.5, "duration": 1.0, "key": 42, "velocity": 100},  # cut at the clip end
                        {"time": 4, "duration": 0.25, "key": 49},  # at the clip end: dropped
                    ],
                },
                {"name": "Groove B", "time": 16, "duration": 8, "notes": [{"time": 0.5, "duration": 0.5, "key": 36}]},
            ]
            raw["tracks"][2]["midi_clips"] = [{"notes": [{"time": 0, "duration": 2, "key": 60}]}]
            manifest_path.write_text(json.dumps(raw), encoding="utf-8")
            res = build_reaper_project(
                manifest_path, sync_presets=False, reaper_ini_path=root / "absent.ini"
            )
            self.assertEqual(validate_reaper_project(res.output_path), [])
            self.assertFalse([w for w in res.warnings if "midi_clips_not_written" in w], res.warnings)

            tracks = _rpp_items_by_track(res.output_path.read_text(encoding="utf-8"))
            sec_per_beat = 60.0 / raw["tempo"]
            drums_items = tracks["Drums"]
            self.assertEqual([i["name"] for i in drums_items], ["Groove A", "Groove B"])
            self.assertAlmostEqual(drums_items[0]["position"], 0.0)
            self.assertAlmostEqual(drums_items[0]["length"], 4 * sec_per_beat, places=6)
            self.assertAlmostEqual(drums_items[1]["position"], 16 * sec_per_beat, places=6)
            self.assertAlmostEqual(drums_items[1]["length"], 8 * sec_per_beat, places=6)
            # (start tick, length ticks, channel, key, velocity) at 960 PPQ from the item start
            self.assertEqual(
                drums_items[0]["notes"],
                [(0, 240, 0, 36, 127), (960, 240, 9, 38, 64), (3360, 480, 0, 42, 100)],
            )
            self.assertEqual(drums_items[0]["end_tick"], 3840)
            self.assertEqual(drums_items[1]["notes"], [(480, 480, 0, 36, 102)])
            self.assertEqual(drums_items[1]["end_tick"], 7680)
            self.assertEqual([i["name"] for i in tracks["Pad"]], ["Clip 1"])
            self.assertEqual(tracks["Bass"], [])
            # Items sit after the FX chain, so Reza plays them.
            text = res.output_path.read_text(encoding="utf-8")
            self.assertLess(text.index("Reza.vst3"), text.index('NAME "Groove A"'))

            broken = root / "broken.rpp"
            broken.write_text(text.replace("HASDATA 1 960 QN", "HASDATA x"), encoding="utf-8")
            self.assertTrue(any("HASDATA" in e for e in validate_reaper_project(broken)))

    def test_cli_build_and_validate_reaper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)

            out1 = root / "explicit.rpp"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["build", str(manifest_path), "-o", str(out1), "--daw", "reaper"])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("DAW: reaper", buf.getvalue())
            self.assertTrue(out1.is_file())

            # Auto-select REAPER when -o ends with .rpp
            out2 = root / "auto.rpp"
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli_main(["build", str(manifest_path), "-o", str(out2)])
            self.assertEqual(rc2, 0, buf2.getvalue())
            self.assertIn("DAW: reaper", buf2.getvalue())
            self.assertTrue(out2.is_file())

            # Validate via CLI and detect_and_validate_asset
            kind, errs = detect_and_validate_asset(out1)
            self.assertEqual(kind, "reaper")
            self.assertEqual(errs, [])

            buf_val = io.StringIO()
            with redirect_stdout(buf_val):
                rc_val = cli_main(["validate", str(out1)])
            self.assertEqual(rc_val, 0, buf_val.getvalue())
            self.assertIn("[OK] reaper:", buf_val.getvalue())

    def test_mcp_build_reaper_project_and_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = _write_test_session(root)
            out = root / "mcp-out.rpp"

            res = mcp_build_reaper_project(
                manifest_path=str(manifest_path),
                output_path=str(out),
                sync_presets=False,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["daw"], "reaper")
            self.assertEqual(res["track_count"], 3)
            self.assertEqual(len(res["plugin_states"]), 6)
            self.assertTrue(out.is_file())

            val = tool_validate_asset(str(out))
            self.assertTrue(val["valid"], val)
            self.assertEqual(val["kind"], "reaper")

            # Missing both manifest_path and manifest returns clean error
            err = tool_build_reaper_project()
            self.assertFalse(err["ok"])

        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' package not installed")
        if hasattr(server, "_tool_manager") and hasattr(server._tool_manager, "_tools"):
            self.assertIn("build_reaper_project", server._tool_manager._tools)


if __name__ == "__main__":
    unittest.main()
