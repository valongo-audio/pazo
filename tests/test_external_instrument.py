"""The musician's own VST3 instrument on a Trado/MIDI track: resolved from the machine, never hardcoded."""

from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from pazo.dawproject import build_dawproject
from pazo.external_plugins import (
    ExternalPluginError,
    installed_instruments,
    resolve_external_instrument,
)
from pazo.manifest import ManifestValidationError, validate_manifest
from pazo.morningdaw import build_morningdaw_project
from pazo.reaper import build_reaper_project, validate_reaper_project

from live_recipes import casal_song

BATTERY_CID = "11112222333344445555666677778888"
KIT_CID = "AAAABBBBCCCCDDDDEEEEFFFF00001111"
FX_CID = "99990000999900009999000099990000"

INI = "\n".join(
    [
        "[vstcache]",
        f"Battery_4.vst3=00B432011161DB01,684727876{{{BATTERY_CID},Battery 4 (Native Instruments) (64 out)!!!VSTi",
        f"Kontakt_7.vst3=00B432011161DB02,111{{{'1' * 32},Kontakt 7 (Native Instruments)!!!VSTi",
        f"Kontakt_8.vst3=00B432011161DB03,222{{{'2' * 32},Kontakt 8 (Native Instruments)!!!VSTi",
        f"Reverb.vst3=00B432011161DB04,333{{{FX_CID},Big Reverb (Acme)",
        "Old.vst=00B432011161DB05,444,Old Drum (Acme)!!!VSTi",
        "",
    ]
)

SONG = {
    "schema": 1,
    "type": "song",
    "name": "Ext",
    "bpm": 120,
    "parts": [{"name": "A", "length": 16, "bars": 2, "rows": [{"instrument": "kick", "steps": "1000100010001000"}]}],
}


class ResolverTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ini = self.root / "reaper-vstplugins64.ini"
        self.ini.write_text(INI, encoding="utf-8")
        self.vst3 = self.root / "VST3"
        bundle = self.vst3 / "Drum Kit.vst3/Contents/Resources"
        bundle.mkdir(parents=True)
        (bundle / "moduleinfo.json").write_text(
            "// comment the SDK allows\n"
            + json.dumps(
                {
                    "Name": "Drum Kit",
                    "Factory Info": {"Vendor": "Acme Audio"},
                    "Classes": [
                        {
                            "CID": KIT_CID,
                            "Category": "Audio Module Class",
                            "Name": "Drum Kit",
                            "Sub Categories": ["Instrument", "Drum"],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    def resolve(self, query: str):
        return resolve_external_instrument(query, reaper_ini_path=self.ini, vst3_dirs=[self.vst3])

    def test_reads_class_id_hash_and_file_from_reaper_scan(self) -> None:
        inst = self.resolve("battery 4")
        self.assertEqual(inst.class_id, BATTERY_CID)
        self.assertEqual(inst.filename, "Battery_4.vst3")
        self.assertEqual(inst.hash32, 684727876)
        self.assertEqual(inst.name, "Battery 4")
        self.assertEqual(inst.vendor, "Native Instruments")
        self.assertEqual(inst.reaper_label, "Battery 4 (Native Instruments) (64 out)")
        self.assertTrue(inst.reaper_ready)

    def test_file_stem_and_partial_names_match(self) -> None:
        self.assertEqual(self.resolve("Battery_4").class_id, BATTERY_CID)
        self.assertEqual(self.resolve("batt").class_id, BATTERY_CID)

    def test_plugin_the_daw_has_not_scanned_comes_from_its_bundle(self) -> None:
        inst = self.resolve("Drum Kit")
        self.assertEqual(inst.class_id, KIT_CID)
        self.assertEqual(inst.vendor, "Acme Audio")
        self.assertFalse(inst.reaper_ready)

    def test_effects_and_vst2_are_never_offered(self) -> None:
        names = {i.name for i in installed_instruments(reaper_ini_path=self.ini, vst3_dirs=[self.vst3])}
        self.assertNotIn("Big Reverb", names)
        self.assertNotIn("Old Drum", names)

    def test_ambiguous_and_missing_names_fail_with_a_clear_message(self) -> None:
        with self.assertRaises(ExternalPluginError) as ctx:
            self.resolve("Kontakt")
        self.assertIn("Kontakt 7", str(ctx.exception))
        self.assertIn("full name", str(ctx.exception))
        self.assertEqual(self.resolve("Kontakt 8").class_id, "2" * 32)
        with self.assertRaises(ExternalPluginError):
            self.resolve("Nope")


class ManifestFieldTest(unittest.TestCase):
    def _track(self, **extra):
        return {"name": "Drums", "role": "drums", "trado": {"song": "d.tradosong"}, **extra}

    def _validate(self, track):
        return validate_manifest({"title": "T", "tempo": 120, "tracks": [track]}, validate_paths=False)

    def test_string_and_object_forms(self) -> None:
        self.assertEqual(self._validate(self._track(instrument="Battery 4")).tracks[0].instrument, "Battery 4")
        self.assertEqual(
            self._validate(self._track(instrument={"plugin": "Battery 4"})).tracks[0].instrument, "Battery 4"
        )
        self.assertIsNone(self._validate(self._track()).tracks[0].instrument)

    def test_only_tracks_without_their_own_synth_take_one(self) -> None:
        bass = {
            "name": "Bass",
            "role": "bass",
            "casal": {"song": "c.casalsong"},
            "vital": {"preset": "b.vital"},
            "instrument": "Battery 4",
        }
        with self.assertRaises(ManifestValidationError) as ctx:
            self._validate(bass)
        self.assertIn("only allowed on 'trado', 'casal' or 'midi' tracks", str(ctx.exception))
        own = self._validate({"name": "Bass", "role": "bass", "casal": {"song": "c.casalsong"}, "instrument": "Battery 4"})
        self.assertEqual((own.tracks[0].chain, own.tracks[0].instrument), ("casal", "Battery 4"))
        midi = {"name": "Keys", "role": "chords", "chain": "midi", "instrument": "Battery 4"}
        self.assertEqual(self._validate(midi).tracks[0].instrument, "Battery 4")

    def test_bad_shapes_are_rejected(self) -> None:
        for bad in ("", 3, {"plugin": ""}, {"name": "x"}):
            with self.assertRaises(ManifestValidationError):
                self._validate(self._track(instrument=bad))


class BuildersTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        # The builders look up bundle names in the system VST3 folders: use a fake one, not this machine's.
        vst3 = self.root / "VST3"
        (vst3 / "Battery 4.vst3").mkdir(parents=True)
        dirs = mock.patch("pazo.external_plugins.default_vst3_dirs", return_value=[vst3])
        dirs.start()
        self.addCleanup(dirs.stop)
        (self.root / "d.tradosong").write_text(json.dumps(SONG), encoding="utf-8")
        self.ini = self.root / "reaper-vstplugins64.ini"
        self.ini.write_text(INI, encoding="utf-8")

    def manifest(self, instrument: str):
        track = {
            "name": "Drums",
            "role": "drums",
            "trado": {"song": str(self.root / "d.tradosong")},
            "instrument": instrument,
        }
        return validate_manifest({"title": "Ext", "tempo": 120, "tracks": [track]}, validate_paths=False)

    def test_reaper_writes_the_scanned_entry_without_a_state_and_it_validates(self) -> None:
        r = build_reaper_project(self.manifest("Battery 4"), self.root / "o.rpp", reaper_ini_path=self.ini)
        text = (self.root / "o.rpp").read_text(encoding="utf-8")
        self.assertIn(f'<VST "VST3i: Battery 4 (Native Instruments) (64 out)" "Battery 4.vst3" 0 "" 684727876{{{BATTERY_CID}}}', text)
        self.assertEqual(validate_reaper_project(self.root / "o.rpp"), [])
        self.assertEqual([w for w in r.warnings if "instrument" in w and "experimental" not in w], [])
        self.assertTrue(any("experimental" in w and "MCP" in w for w in r.warnings))
        self.assertIn("Drums: Battery 4, played live by Trado", r.report)
        # Trado first, then the instrument.
        self.assertLess(text.index("Trado"), text.index("Battery 4"))

    def test_reaper_unscanned_or_unknown_plugin_is_a_warning_and_a_midi_track(self) -> None:
        r = build_reaper_project(self.manifest("Nope"), self.root / "o.rpp", reaper_ini_path=self.ini)
        self.assertTrue(any("instrument not added" in w for w in r.warnings))
        self.assertNotIn("Nope", (self.root / "o.rpp").read_text(encoding="utf-8"))
        self.assertIn("no instrument", r.report)

    def test_casal_alone_builds_for_any_instrument(self) -> None:
        self._isolate_host()
        (self.root / "c.casalsong").write_text(json.dumps(casal_song()), encoding="utf-8")
        bass = {"name": "Bass", "role": "bass", "casal": {"song": str(self.root / "c.casalsong")}}
        for instrument, sound in ((None, "no instrument"), ("Battery 4", "Battery 4")):
            spec = validate_manifest(
                {"title": "Own", "tempo": 120, "tracks": [{**bass, **({"instrument": instrument} if instrument else {})}]},
                validate_paths=True,
            )
            r = build_reaper_project(spec, self.root / "c.rpp", reaper_ini_path=self.ini)
            self.assertEqual(validate_reaper_project(self.root / "c.rpp"), [])
            self.assertIn(f"Bass: {sound}", r.report)
            self.assertIn("Casal", (self.root / "c.rpp").read_text(encoding="utf-8"))
            for daw in ("bitwig", "studiopro", "cubase"):
                build_dawproject(spec, self.root / f"{daw}.dawproject", daw=daw)
                with zipfile.ZipFile(self.root / f"{daw}.dawproject") as z:
                    xml = z.read("project.xml").decode("utf-8")
                self.assertIn('deviceName="Casal"', xml)
                self.assertNotIn("Vital", xml)

    def _isolate_host(self) -> None:
        import pazo.external_plugins as ep
        import pazo.reaper as reaper

        original = ep.default_vst3_dirs
        ep.default_vst3_dirs = lambda *a, **k: []  # keep the host's real plugins out of the test
        self.addCleanup(setattr, ep, "default_vst3_dirs", original)
        reaper_default = reaper.default_reaper_ini_path
        reaper.default_reaper_ini_path = lambda *a, **k: self.ini
        self.addCleanup(setattr, reaper, "default_reaper_ini_path", reaper_default)

    def test_bitwig_without_a_saved_state_leaves_the_track_empty_and_says_why(self) -> None:
        self._isolate_host()
        r = build_dawproject(self.manifest("Battery 4"), self.root / "o.dawproject", daw="bitwig")
        with zipfile.ZipFile(self.root / "o.dawproject") as z:
            xml = z.read("project.xml").decode("utf-8")
        self.assertNotIn("Battery 4", xml)
        self.assertTrue(any("instrument.state" in w for w in r.warnings))

    def test_bitwig_with_a_saved_state_has_the_device_after_trado(self) -> None:
        from pazo.state_packers import pack_vst3_preset

        self._isolate_host()
        preset = self.root / "battery.vstpreset"
        preset.write_bytes(pack_vst3_preset(BATTERY_CID, b"saved-by-the-plugin", tail=b""))
        track = {
            "name": "Drums",
            "role": "drums",
            "trado": {"song": str(self.root / "d.tradosong")},
            "instrument": {"plugin": "Battery 4", "state": str(preset)},
        }
        spec = validate_manifest({"title": "Ext", "tempo": 120, "tracks": [track]}, validate_paths=False)
        r = build_dawproject(spec, self.root / "o.dawproject", daw="bitwig")
        with zipfile.ZipFile(self.root / "o.dawproject") as z:
            xml = z.read("project.xml").decode("utf-8")
            blobs = [z.read(n) for n in z.namelist() if n.endswith(".vstpreset")]
        self.assertIn(f'<Vst3Plugin deviceID="{BATTERY_CID}" deviceName="Battery 4" deviceRole="instrument"', xml)
        self.assertLess(xml.index('deviceName="Trado"'), xml.index('deviceName="Battery 4"'))
        self.assertTrue(any(b[8:40].decode() == BATTERY_CID and b"saved-by-the-plugin" in b for b in blobs))
        self.assertEqual([w for w in r.warnings if "instrument" in w and "experimental" not in w], [])
        self.assertTrue(any("experimental" in w and "MCP" in w for w in r.warnings))
        self.assertIn("Battery 4", r.report)

    def test_morningdaw_references_the_plugin_without_a_state(self) -> None:
        import pazo.external_plugins as ep
        import pazo.reaper as reaper

        original = ep.default_vst3_dirs
        ep.default_vst3_dirs = lambda *a, **k: []
        self.addCleanup(setattr, ep, "default_vst3_dirs", original)
        reaper_default = reaper.default_reaper_ini_path
        reaper.default_reaper_ini_path = lambda *a, **k: self.ini
        self.addCleanup(setattr, reaper, "default_reaper_ini_path", reaper_default)

        build_morningdaw_project(self.manifest("Battery 4"), self.root / "o.mdproject")
        doc = json.loads((self.root / "o.mdproject").read_text(encoding="utf-8"))
        song = doc["songs"][0]
        inst = song["instruments"][0]
        self.assertEqual(inst["clap_id"], f"vst3:{BATTERY_CID}")
        self.assertEqual(inst["plugin_name"], "Battery 4")
        self.assertNotIn("clap_state", inst)
        self.assertEqual(song["track_inst"], [1])


if __name__ == "__main__":
    unittest.main()


class RealWorldNamesTest(unittest.TestCase):
    def test_reaper_project_names_the_real_bundle_and_moduleinfo_tolerates_trailing_commas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "vst3" / "MY DRUM CORE.vst3" / "Contents" / "Resources"
            bundle.mkdir(parents=True)
            cid = "ABCDEF019182FAEB4646727146466463"
            (bundle / "moduleinfo.json").write_text(
                '{"Name":"MY DRUM CORE","Factory Info":{"Vendor":"F&F",},"Classes":['
                f'{{"CID":"{cid}","Category":"Audio Module Class","Name":"MY DRUM CORE","Sub Categories":["Instrument",],}}],}}'
            )
            ini = root / "reaper-vstplugins64.ini"
            ini.write_text(f"MY_DRUM_CORE.vst3=0044B7C96686DD01,1201404565{{{cid},MY DRUM CORE (F&F)!!!VSTi\n")
            inst = resolve_external_instrument("my drum core", reaper_ini_path=ini, vst3_dirs=[root / "vst3"])
        self.assertEqual(inst.filename, "MY DRUM CORE.vst3")
        self.assertEqual(inst.hash32, 1201404565)


class ArturiaFactoryFallbackTest(unittest.TestCase):
    def _seed_arturia_bundle(self, vst3_dir: Path, name: str, version: str = "5.1.2.6282", payload: bytes = b"bin") -> Path:
        import plistlib

        bundle = vst3_dir / f"{name}.vst3"
        (bundle / "Contents/MacOS").mkdir(parents=True, exist_ok=True)
        (bundle / "Contents/MacOS" / name).write_bytes(payload)
        plist = {
            "CFBundleIdentifier": f"com.arturia.{name.lower().replace(' ', '')}",
            "CFBundleExecutable": name,
            "CFBundleShortVersionString": version,
        }
        (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(plist))
        return bundle

    def test_arturia_factory_fallback_caches_invalidates_and_filters_fx(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vst3_dir = root / "VST3"
            cache_path = root / "cache.json"
            self._seed_arturia_bundle(vst3_dir, "MiniFreak V")
            self._seed_arturia_bundle(vst3_dir, "Bus FORCE", version="1.3.0")
            cid = "41727475415649534D6E465650726F63"
            fx_cid = "41727475415649534275467350726F63"

            def fake_inspect(bundle: Path):
                if bundle.stem == "MiniFreak V":
                    return [{"class_id": cid, "name": "MiniFreak V", "vendor": "Arturia", "sub_categories": ["Instrument", "Synth"], "is_instrument": True}]
                return [{"class_id": fx_cid, "name": "Bus FORCE", "vendor": "Arturia", "sub_categories": ["Fx", "Mastering"], "is_instrument": False}]

            with mock.patch.dict(os.environ, {"PAZO_ARTURIA_CACHE_PATH": str(cache_path)}), \
                 mock.patch("pazo.external_plugins.normalize_platform", return_value="darwin"), \
                 mock.patch("pazo.external_plugins._inspect_arturia_bundle", side_effect=fake_inspect) as spy:
                inst = resolve_external_instrument("MiniFreak V", reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])
                self.assertEqual(inst.class_id, cid)
                self.assertEqual(inst.vendor, "Arturia")
                self.assertEqual(spy.call_count, 1)

                # Second call uses cache with zero subprocess probes.
                inst2 = resolve_external_instrument("MiniFreak V", reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])
                self.assertEqual(inst2.class_id, cid)
                self.assertEqual(spy.call_count, 1)
                self.assertIn(cid, {i.class_id for i in installed_instruments(reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])})

                # FX bundles are inspected once, cached as non-instruments, and rejected.
                with self.assertRaises(ExternalPluginError):
                    resolve_external_instrument("Bus FORCE", reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])
                self.assertEqual(spy.call_count, 2)
                with self.assertRaises(ExternalPluginError):
                    resolve_external_instrument("Bus FORCE", reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])
                self.assertEqual(spy.call_count, 2)

                # Updating the bundle invalidates the cache and triggers a fresh probe.
                self._seed_arturia_bundle(vst3_dir, "MiniFreak V", version="5.1.3.0000", payload=b"bin-v2")
                inst3 = resolve_external_instrument("MiniFreak V", reaper_ini_path=root / "none.ini", vst3_dirs=[vst3_dir])
                self.assertEqual(inst3.class_id, cid)
                self.assertEqual(spy.call_count, 3)

    def test_real_installed_arturia_minifreak_resolves_without_reaper_ini(self) -> None:
        import os
        import sys

        if sys.platform != "darwin" or not Path("/Library/Audio/Plug-Ins/VST3/MiniFreak V.vst3").exists():
            self.skipTest("Installed macOS MiniFreak V VST3 not present")
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            with mock.patch.dict(os.environ, {"PAZO_ARTURIA_CACHE_PATH": str(cache_path)}):
                inst = resolve_external_instrument("MiniFreak V", reaper_ini_path=Path(tmp) / "missing.ini")
                self.assertEqual(inst.name, "MiniFreak V")
                self.assertEqual(inst.vendor, "Arturia")
                self.assertEqual(len(inst.class_id), 32)
                self.assertTrue(cache_path.is_file())
                # FX bundle must still be rejected even without REAPER ini.
                if Path("/Library/Audio/Plug-Ins/VST3/Bus FORCE.vst3").exists():
                    with self.assertRaises(ExternalPluginError):
                        resolve_external_instrument("Bus FORCE", reaper_ini_path=Path(tmp) / "missing.ini")
