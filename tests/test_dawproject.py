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
CASAL_TRADO_ROOT = REPO_ROOT.parent / "casal-trado"
DRUM_SYNTH_ROOT = REPO_ROOT.parent / "drum-synth"
DEMO_MANIFEST = REPO_ROOT / "examples/demo-session.pazo.json"
SUITE_MANIFEST = os.environ.get("PAZO_SUITE_MANIFEST")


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

    def test_full_suite_device_order_and_midi_input_warnings_per_daw(self) -> None:
        if not SUITE_MANIFEST:
            self.skipTest("Set PAZO_SUITE_MANIFEST to a five-track full-suite fixture")
        with tempfile.TemporaryDirectory() as tmp:
            orders: dict[str, list[list[str]]] = {}
            for daw in ("bitwig", "cubase", "studiopro"):
                out = Path(tmp) / f"{daw}.dawproject"
                res = build_dawproject(SUITE_MANIFEST, out, daw=daw)
                self.assertEqual(validate_dawproject(out), [])
                with zipfile.ZipFile(out) as z:
                    proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
                orders[daw] = [
                    [d.attrib["deviceName"] for d in tr.findall("Channel/Devices/*") if d.tag in ("Vst3Plugin", "ClapPlugin")]
                    for tr in proot.find("Structure").findall("Track")
                    if tr.find("Channel/Devices") is not None
                ]
                hints = [w for w in res.warnings if "no MIDI routing element" in w]
                if daw == "bitwig":
                    self.assertEqual(hints, [])
                else:
                    self.assertTrue(hints)
                    self.assertTrue(all(DAW_PROFILES[daw].label in w for w in hints))
                    drum = next(proot.find("Structure").iter("Vst3Plugin"))
                    self.assertEqual(drum.attrib["deviceID"], REZA_VST3_ID)
            self.assertIn(["Trado", "Reza"], orders["bitwig"])
            self.assertIn(["Casal", "Vital"], orders["bitwig"])
            self.assertIn(["Trado", "Reza"], orders["studiopro"])
            self.assertIn(["Casal", "Vital"], orders["studiopro"])
            self.assertIn(["Reza", "Trado"], orders["cubase"])
            self.assertIn(["Vital", "Casal"], orders["cubase"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["build", str(SUITE_MANIFEST), "-o", str(Path(tmp) / "cli.dawproject"), "--daw", "fender"])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("DAW: studiopro", buf.getvalue())
            self.assertIn("[WARN] Studio Pro: DAWproject v1.0 has no MIDI routing element", buf.getvalue())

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
        song_path = CASAL_TRADO_ROOT / "casal/data/songs/electronic/neon-coast.json"
        bass_preset = CASAL_TRADO_ROOT / "casal/presets/vital/Bass/Casal Analog Mono Bass.vital"
        if not song_path.is_file() or not bass_preset.is_file():
            self.skipTest("Sibling casal-trado factory assets not present")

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
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "subset.dawproject"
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
        song_path = CASAL_TRADO_ROOT / "casal/data/songs/electronic/neon-coast.json"
        if not song_path.is_file():
            self.skipTest("Sibling casal-trado factory song not present")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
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

    def test_full_five_track_demo_build_and_cli_roundtrip(self) -> None:
        if not SUITE_MANIFEST:
            self.skipTest("Set PAZO_SUITE_MANIFEST to a five-track full-suite fixture")

        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / "demo1.dawproject"
            out2 = Path(tmp) / "demo2.dawproject"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["build", str(SUITE_MANIFEST), "-o", str(out1), "--daw", "bitwig"])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertTrue(out1.is_file())

            # Validate compiled archive via CLI
            buf_val = io.StringIO()
            with redirect_stdout(buf_val):
                rc_val = cli_main(["validate", str(out1), "--json"])
            self.assertEqual(rc_val, 0, buf_val.getvalue())
            report = json.loads(buf_val.getvalue())
            self.assertTrue(report["valid"])
            self.assertEqual(report["kind"], "dawproject")

            # Build a second time and verify EVERY single plugin preset UUID is fresh
            res2 = build_dawproject(SUITE_MANIFEST, out2, daw="bitwig")
            with zipfile.ZipFile(out1, "r") as z1, zipfile.ZipFile(out2, "r") as z2:
                states1 = {n for n in z1.namelist() if n.startswith("plugins/")}
                states2 = {n for n in z2.namelist() if n.startswith("plugins/")}
                # 1 Trado + 1 Reza + 4 Casal + 4 Vital = 10 plugin states
                self.assertEqual(len(states1), 10)
                self.assertEqual(len(states2), 10)
                self.assertEqual(states1.intersection(states2), set())
                self.assertEqual(len(res2.plugin_states), 10)

                proot = ET.fromstring(z1.read("project.xml").decode("utf-8"))
                self.assertEqual(proot.find(".//Tempo").attrib["value"], "110.000000")
                tracks = proot.findall("Structure/Track")
                # 5 regular + 1 FX + 1 Master = 7 tracks
                self.assertEqual(len(tracks), 7)
                self.assertEqual(
                    [t.attrib["name"] for t in tracks],
                    ["Drums", "Bass", "Chords", "Arp", "Melody", "FX 1", "Master"],
                )

                # Verify shared 7-section 88-bar arrangement was applied identically to Trado and all Casal tracks
                expected_bars = [8, 16, 16, 8, 16, 16, 8]
                expected_names = ["Intro", "Verse 1", "Chorus 1", "Break", "Verse 2", "Chorus 2", "Outro"]
                trado_checked = 0
                casal_checked = 0
                for spath in states1:
                    if not spath.endswith(".vstpreset"):
                        continue
                    cid, payload = unpack_vst3_preset(z1.read(spath))
                    if cid == TRADO_VST3_ID:
                        troot = ET.fromstring(payload.decode("utf-8"))
                        self.assertEqual(troot.attrib["parts"], "7")
                        self.assertEqual(troot.attrib["bars"], ",".join(str(b) for b in expected_bars))
                        self.assertEqual(troot.attrib["name"], expected_names[0])
                        pat_names = [troot.attrib["name"]] + [p.attrib["name"] for p in troot.findall("PATTERN")]
                        self.assertEqual(pat_names, expected_names)
                        trado_checked += 1
                    elif cid == CASAL_VST3_ID:
                        croot = ET.fromstring(unpack_juce_xml_binary(payload))
                        pats = croot.findall("PATTERN")
                        self.assertEqual([int(pats[i].attrib["bars"]) for i in range(7)], expected_bars)
                        self.assertEqual([pats[i].attrib["name"] for i in range(7)], expected_names)
                        # Remaining slots 7..31 must be empty (bars=0)
                        self.assertTrue(all(int(pats[i].attrib["bars"]) == 0 for i in range(7, 32)))
                        casal_checked += 1
                self.assertEqual(trado_checked, 1)
                self.assertEqual(casal_checked, 4)

                # Verify timeline Cue Markers match arrangement bars in 4/4 beats
                markers_el = proot.find("Arrangement/Markers")
                self.assertIsNotNone(markers_el)
                self.assertEqual(markers_el.attrib.get("timeUnit"), "beats")
                markers = markers_el.findall("Marker")
                self.assertEqual([m.attrib["name"] for m in markers], expected_names)
                expected_times: list[float] = []
                acc = 0.0
                for b in expected_bars:
                    expected_times.append(acc)
                    acc += b * 4.0
                self.assertEqual([float(m.attrib["time"]) for m in markers], expected_times)

                # Verify stock Mix & Master DSP devices emitted with exact Bitwig 6.1 IDs and units
                eqs = proot.findall(".//Equalizer")
                comps = proot.findall(".//Compressor")
                lims = proot.findall(".//Limiter")
                self.assertEqual(len(eqs), 5)  # Drums, Chords, Arp, Melody, Master
                self.assertEqual(len(comps), 2)  # Drums Glue + Master Glue
                self.assertEqual(len(lims), 1)  # Master Limiter
                self.assertEqual(eqs[0].attrib["deviceID"], "e4815188-ba6f-4d14-bcfc-2dcb8f778ccb")
                first_band = eqs[0].find("Band")
                self.assertIsNotNone(first_band)
                self.assertEqual(first_band.attrib["type"], "highPass")
                self.assertEqual(first_band.find("Freq").attrib["unit"], "hertz")
                # Master Glue ratio 2:1 -> 50% in Bitwig Compressor
                master_track = next(t for t in tracks if t.attrib["name"] == "Master")
                m_comp = master_track.find(".//Compressor")
                self.assertIsNotNone(m_comp)
                self.assertEqual(m_comp.find("Ratio").attrib["unit"], "percent")
                self.assertEqual(m_comp.find("Ratio").attrib["value"], "50.000000")
                m_lim = master_track.find(".//Limiter")
                self.assertIsNotNone(m_lim)
                self.assertEqual(m_lim.find("Threshold").attrib["name"], "Ceiling")
                self.assertEqual(m_lim.find("Threshold").attrib["value"], "-1.000000")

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

    def test_cli_validate_autodetects_assets(self) -> None:
        if not CASAL_TRADO_ROOT.is_dir() or not DRUM_SYNTH_ROOT.is_dir():
            self.skipTest("Sibling repos not present")
        checks = [
            (DEMO_MANIFEST, "pazo-manifest"),
            (CASAL_TRADO_ROOT / "songs/factory/electro/electro-neon-drive.json", "trado-song"),
            (CASAL_TRADO_ROOT / "casal/data/songs/electronic/neon-coast.json", "casal-song"),
            (DRUM_SYNTH_ROOT / "library/kits/synthwave-pop/neon-707.rezakit", "reza"),
            (CASAL_TRADO_ROOT / "casal/presets/vital/Bass/Casal Analog Mono Bass.vital", "vital"),
        ]
        for path, expected_kind in checks:
            kind, errors = detect_and_validate_asset(path)
            self.assertEqual(kind, expected_kind, f"Wrong kind for {path}")
            self.assertEqual(errors, [], f"Unexpected errors for {path}: {errors}")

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
            bass_preset = CASAL_TRADO_ROOT / "casal/presets/vital/Bass/Casal Analog Mono Bass.vital"
            if bass_preset.is_file():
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

    def test_cli_setup_dry_run_exits_zero(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["setup", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("dry-run", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
