"""Integration and unit tests for the .dawproject compiler and Pazo CLI."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

from synth_sketch import surge_sketch, vital_sketch
from pazo.cli import detect_and_validate_asset, main as cli_main
from pazo.state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_CLAP_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_CLAP_ID,
    VITAL_VST3_ID,
    unpack_juce_xml_binary,
    unpack_surge_clap_preset,
    unpack_surge_vstpreset,
    unpack_vital_vstpreset,
    unpack_vst3_preset,
)
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset
from pazo.dawproject import (
    BITWIG_EQ_PLUS_ID,
    DAW_PROFILES,
    build_dawproject,
    get_daw_profile,
    validate_dawproject,
)
from pazo.manifest import validate_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_MANIFEST = REPO_ROOT / "examples/demo-session.pazo.json"


def _write_synthetic_casal_song(path: Path, track_name: str = "Bass") -> Path:
    path.write_text(
        json.dumps(
            {
                "format": "casal-song",
                "version": 1,
                "name": "Synthetic Test Song",
                "parts": [{"name": "Intro", "bars": 4}, {"name": "Main", "bars": 8}],
                "tracks": [
                    {
                        "name": track_name,
                        "patterns": [
                            {"lanes": {"gate": {"length": 4, "steps": [1, 0, 1, 0]}}},
                            {"lanes": {"gate": {"length": 4, "steps": [1, 1, 1, 0]}}},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


class DawprojectCompilerTest(unittest.TestCase):
    def _standalone_synth_manifest(self, root: Path, daw: str = "bitwig"):
        vital_path = root / "glass_keys.vital"
        surge_path = root / "ladder_bass.fxp"
        create_vital_preset(vital_path, "Glass Keys", "chords", **vital_sketch("chords"))
        create_surge_preset(surge_path, "Ladder Sub Bass", "bass", **surge_sketch("bass"))
        return validate_manifest(
            {
                "title": "Profile Check",
                "tempo": 120,
                "daw": daw,
                "tracks": [
                    {"name": "Keys", "role": "chords", "vital": {"preset": str(vital_path)}},
                    {
                        "name": "Bass",
                        "role": "bass",
                        "surge": {"preset": str(surge_path)},
                        "insert_fx": [{"type": "eq", "bands": [{"type": "highPass", "freq": 30.0}]}],
                    },
                ],
                "master": {"devices": [{"type": "limiter", "threshold_db": -1.0}]},
            },
            validate_paths=True,
        )

    def test_daw_profiles_and_aliases(self) -> None:
        self.assertEqual(set(DAW_PROFILES), {"bitwig", "cubase", "studiopro"})
        self.assertIs(get_daw_profile("fender"), DAW_PROFILES["studiopro"])
        self.assertIs(get_daw_profile(" Studio-Pro "), DAW_PROFILES["studiopro"])
        self.assertEqual(DAW_PROFILES["bitwig"].synth_plugin_format, "clap")
        self.assertTrue(DAW_PROFILES["bitwig"].drivers_before_instrument)
        self.assertTrue(DAW_PROFILES["studiopro"].drivers_before_instrument)
        for key in ("cubase", "studiopro"):
            self.assertEqual(DAW_PROFILES[key].synth_plugin_format, "vst3")
            self.assertFalse(DAW_PROFILES[key].bitwig_stock_device_ids)
        self.assertFalse(DAW_PROFILES["cubase"].drivers_before_instrument)
        with self.assertRaises(ValueError):
            get_daw_profile("protools")

    def test_vst3_profiles_emit_vital_and_surge_as_vst3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for daw, expected_key in (("cubase", "cubase"), ("studiopro", "studiopro"), ("fender", "studiopro")):
                manifest = self._standalone_synth_manifest(root, daw=daw)
                out = root / f"{daw}.dawproject"
                res = build_dawproject(manifest, out)
                self.assertEqual(res.daw, expected_key)
                self.assertEqual(validate_dawproject(out), [])
                self.assertTrue(all(p.endswith(".vstpreset") for p in res.plugin_states))
                self.assertEqual(res.warnings, ())  # no Trado/Casal -> no MIDI Input hint
                with zipfile.ZipFile(out) as z:
                    proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                    self.assertEqual(proot.find("Application").attrib["name"], "Pazo")
                    self.assertEqual(proot.findall(".//ClapPlugin"), [])
                    plugins = proot.findall(".//Vst3Plugin")
                    self.assertEqual([d.attrib["deviceID"] for d in plugins], [VITAL_VST3_ID, SURGE_XT_VST3_ID])
                    vital = unpack_vital_vstpreset(z.read(plugins[0].find("State").attrib["path"]))
                    self.assertEqual(vital["author"], "Valongo Audio")
                    surge_xml = unpack_surge_vstpreset(z.read(plugins[1].find("State").attrib["path"]))
                    self.assertIn('author="Valongo Audio"', surge_xml)
                    # No Bitwig-internal stock device IDs outside the Bitwig profile.
                    self.assertNotIn(BITWIG_EQ_PLUS_ID, z.read("project.xml").decode("utf-8"))
                    eq = proot.find(".//Equalizer")
                    self.assertNotIn("deviceID", eq.attrib)
                    self.assertEqual(eq.attrib["deviceName"], "EQ")
                    struct_el = proot.find("Structure")
                    top_master = [c for c in struct_el.findall("Channel") if c.attrib.get("role") == "master"]
                    if expected_key == "cubase":
                        # Cubase 16 serializes the master as a top-level <Channel>.
                        self.assertEqual(len(top_master), 1)
                        self.assertEqual(top_master[0].find("Devices/Limiter").attrib["deviceName"], "Limiter")
                        # 2 tracks + default FX bus; the top-level master channel has no lane.
                        self.assertEqual(len(proot.findall("Arrangement/Lanes/Lanes")), 3)
                    else:
                        self.assertEqual(top_master, [])
                        self.assertEqual(len(proot.findall("Arrangement/Lanes/Lanes")), 4)

    def test_bitwig_profile_keeps_clap_synths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._standalone_synth_manifest(root)
            out = root / "bitwig.dawproject"
            res = build_dawproject(manifest, out)
            self.assertEqual(res.daw, "bitwig")
            self.assertTrue(all(p.endswith(".clap-preset") for p in res.plugin_states))
            with zipfile.ZipFile(out) as z:
                proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                self.assertEqual(proot.find("Application").attrib, {"name": "Bitwig Studio", "version": "6.1"})
                self.assertEqual(
                    [d.attrib["deviceID"] for d in proot.findall(".//ClapPlugin")], [VITAL_CLAP_ID, SURGE_XT_CLAP_ID]
                )
                self.assertEqual(proot.find(".//Equalizer").attrib["deviceID"], BITWIG_EQ_PLUS_ID)
                self.assertEqual(proot.find("Structure").findall("Channel"), [])

    def test_validator_flags_xsd_channel_order_and_device_roles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "good.dawproject"
            build_dawproject(self._standalone_synth_manifest(root, daw="cubase"), good)
            with zipfile.ZipFile(good) as z:
                entries = {n: z.read(n) for n in z.namelist()}
            xml = entries["project.xml"].decode("utf-8")
            bad_xml = xml.replace('deviceRole="instrument"', 'deviceRole="synth"', 1)
            # Move the first <Mute .../> line before <Devices> to break the XSD sequence.
            lines = xml.split("\n")
            dev_idx = next(i for i, ln in enumerate(lines) if ln.strip() == "<Devices>")
            mute_idx = next(i for i, ln in enumerate(lines) if ln.strip().startswith("<Mute ") and i > dev_idx)
            lines.insert(dev_idx, lines.pop(mute_idx))
            for name, text, needle in (
                ("role", bad_xml, "invalid deviceRole"),
                ("order", "\n".join(lines), "violate XSD order"),
            ):
                bad = root / f"bad_{name}.dawproject"
                with zipfile.ZipFile(bad, "w") as z:
                    for n, data in entries.items():
                        z.writestr(n, text.encode("utf-8") if n == "project.xml" else data)
                errs = validate_dawproject(bad)
                self.assertTrue(any(needle in e for e in errs), errs)

    def test_partial_casal_vital_plus_midi_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            song_path = _write_synthetic_casal_song(root / "synth.casalsong", "Bass")
            bass_preset = root / "bass.vital"
            create_vital_preset(bass_preset, "Synth Mono Bass", "bass", **vital_sketch("bass"))

            manifest = validate_manifest(
                {
                    "title": "Casal Plus MIDI Subset",
                    "tempo": 110,
                    "key": "D minor",
                    "tracks": [
                        {
                            "name": "Kick MIDI",
                            "role": "drums",
                            "chain": "midi",
                            "midi_clips": [
                                {
                                    "name": "Four On Floor",
                                    "time": 0.0,
                                    "duration": 4.0,
                                    "notes": [
                                        {"time": float(b), "duration": 0.25, "key": 36, "velocity": 0.9}
                                        for b in range(4)
                                    ],
                                }
                            ],
                        },
                        {
                            "name": "Bass",
                            "role": "bass",
                            "casal": {"song": str(song_path), "track": "Bass"},
                            "vital": {"preset": str(bass_preset)},
                        },
                    ],
                },
                validate_paths=True,
            )
            out = root / "subset.dawproject"
            res = build_dawproject(manifest, out, daw="bitwig")
            self.assertTrue(out.is_file())
            self.assertEqual(res.track_count, 2)
            self.assertEqual(len(res.plugin_states), 2)
            self.assertEqual(validate_dawproject(out), [])

            with zipfile.ZipFile(out, "r") as z:
                proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                notes = proot.findall(".//Arrangement//Note")
                self.assertEqual(len(notes), 4)
                devices = proot.findall(".//Devices/*")
                self.assertEqual([d.attrib["deviceName"] for d in devices], ["Casal", "Vital"])

    def test_multi_synth_session_with_surge_xt_chains(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            song_path = _write_synthetic_casal_song(root / "chords.casalsong", "Chords")
            pad_fxp = root / "warm_chords.fxp"
            bass_fxp = root / "analog_bass.fxp"
            create_surge_preset(pad_fxp, "Warm Horizon Chords", "chords", **surge_sketch("chords"))
            create_surge_preset(bass_fxp, "Ladder Sub Bass", "bass", **surge_sketch("bass"))

            manifest = validate_manifest(
                {
                    "title": "Hybrid Surge Session",
                    "tempo": 116,
                    "key": "A minor",
                    "synth_preference": "auto",
                    "tracks": [
                        {
                            "name": "Surge Chords",
                            "role": "chords",
                            "casal": {"song": str(song_path), "track": "Chords"},
                            "surge": {"preset": str(pad_fxp)},
                        },
                        {
                            "name": "Standalone Surge Bass",
                            "role": "bass",
                            "surge": {"preset": str(bass_fxp)},
                        },
                    ],
                },
                validate_paths=True,
            )
            self.assertEqual(manifest.synth_preference, "auto")
            self.assertEqual(manifest.tracks[0].chain, "casal_surge")
            self.assertEqual(manifest.tracks[1].chain, "surge")

            out = root / "hybrid.dawproject"
            res = build_dawproject(manifest, out, daw="bitwig")
            self.assertEqual(res.track_count, 2)
            self.assertEqual(len(res.plugin_states), 3)
            self.assertEqual(validate_dawproject(out), [])

            with zipfile.ZipFile(out, "r") as z:
                proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                devices = proot.findall(".//Devices/*")
                self.assertEqual([d.attrib["deviceName"] for d in devices], ["Casal", "Surge XT", "Surge XT"])
                surge_devs = [d for d in devices if d.attrib["deviceName"] == "Surge XT"]
                self.assertEqual(len(surge_devs), 2)
                state_paths = [d.find("State").attrib["path"] for d in surge_devs]
                self.assertNotEqual(state_paths[0], state_paths[1])
                for d, sp in zip(surge_devs, state_paths):
                    self.assertEqual(d.attrib["deviceID"], SURGE_XT_CLAP_ID)
                    xml_back = unpack_surge_clap_preset(z.read(sp))
                    self.assertIn('author="Valongo Audio"', xml_back)

    def test_validate_detects_duplicate_uuids_and_missing_states(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_zip = Path(tmp) / "broken.dawproject"
            with zipfile.ZipFile(bad_zip, "w") as z:
                z.writestr("metadata.xml", "<MetaData><Title>Bad</Title></MetaData>")
                z.writestr(
                    "project.xml",
                    """<Project version="1.0">
                    <Structure>
                      <Track id="t1" name="A"><Channel id="c1">
                        <Devices>
                          <ClapPlugin deviceID="audio.vital.synth"><State path="plugins/same.clap-preset"/></ClapPlugin>
                          <ClapPlugin deviceID="audio.vital.synth"><State path="plugins/same.clap-preset"/></ClapPlugin>
                        </Devices>
                      </Channel></Track>
                    </Structure></Project>""",
                )
            errors = validate_dawproject(bad_zip)
            self.assertTrue(any("Duplicate" in e for e in errors))
            self.assertTrue(any("Missing plugin state" in e for e in errors))

    def test_arrangement_cue_markers_respect_non_4_4_time_signature_and_song_parts_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Explicit arrangement in 3/4 (3 beats/bar)
            m34 = validate_manifest(
                {
                    "title": "Waltz Markers",
                    "tempo": 110,
                    "time_signature": "3/4",
                    "arrangement": [
                        {"name": "Intro", "bars": 4},
                        {"name": "Theme A", "bars": 8},
                        {"name": "Bridge", "bars": 2},
                        {"name": "Outro", "bars": 4},
                    ],
                    "tracks": [
                        {
                            "name": "Click",
                            "role": "drums",
                            "chain": "midi",
                            "midi_clips": [{"name": "Click", "duration": 3.0, "notes": []}],
                        }
                    ],
                },
                validate_paths=False,
            )
            out1 = Path(tmp) / "waltz.dawproject"
            build_dawproject(m34, out1, daw="bitwig")
            self.assertEqual(validate_dawproject(out1), [])
            with zipfile.ZipFile(out1, "r") as z:
                proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                markers = proot.findall("Arrangement/Markers/Marker")
                self.assertEqual([m.attrib["name"] for m in markers], ["Intro", "Theme A", "Bridge", "Outro"])
                self.assertEqual([float(m.attrib["time"]) for m in markers], [0.0, 12.0, 36.0, 42.0])

            # 2) Fallback to Song Mode parts with explicit bars when manifest.arrangement is omitted (6/8 = 3 beats/bar)
            song_path = Path(tmp) / "custom.casalsong"
            song_path.write_text(
                json.dumps(
                    {
                        "format": "casal-song",
                        "version": 1,
                        "name": "Six Eight",
                        "parts": [
                            {"name": "Intro", "bars": 4},
                            {"name": "Build", "bars": 2},
                            {"name": "Drop", "bars": 8},
                        ],
                        "tracks": [{"name": "Bass", "patterns": [{}, {}, {}]}],
                    }
                ),
                encoding="utf-8",
            )
            bass_preset = Path(tmp) / "bass.vital"
            create_vital_preset(bass_preset, "Six Eight Bass", "bass", **vital_sketch("bass"))
            m68 = validate_manifest(
                {
                    "title": "Six Eight Fallback",
                    "tempo": 120,
                    "time_signature": "6/8",
                    "tracks": [
                        {
                            "name": "Bass",
                            "role": "bass",
                            "casal": {"song": str(song_path), "track": "Bass"},
                            "vital": {"preset": str(bass_preset)},
                        }
                    ],
                },
                validate_paths=True,
            )
            out2 = Path(tmp) / "six-eight.dawproject"
            build_dawproject(m68, out2, daw="bitwig")
            self.assertEqual(validate_dawproject(out2), [])
            with zipfile.ZipFile(out2, "r") as z:
                proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                markers = proot.findall("Arrangement/Markers/Marker")
                self.assertEqual([m.attrib["name"] for m in markers], ["Intro", "Build", "Drop"])
                self.assertEqual([float(m.attrib["time"]) for m in markers], [0.0, 12.0, 18.0])


if __name__ == "__main__":
    unittest.main()
