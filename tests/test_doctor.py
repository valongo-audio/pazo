"""Tests for Pazo doctor prerequisites, format compatibility, and audio validation checks."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from pazo import link
from pazo.doctor import check_format_compatibility, run_doctor, run_trado_doctor
from pazo.paths import valongo_bin_dir


@pytest.fixture(autouse=True)
def isolate_system_installations(tmp_path, monkeypatch):
    system_library = Path("/Library/Audio/Plug-Ins")
    fake_library = tmp_path / "system-plugins"
    exists = Path.exists

    def fake_exists(path):
        if path.is_relative_to(system_library):
            return exists(fake_library / path.relative_to(system_library))
        return exists(path)

    monkeypatch.setattr(Path, "exists", fake_exists)
    monkeypatch.setattr(link, "_MACOS_SYSTEM_BIN_DIR", tmp_path / "system-bin")
    return fake_library


@pytest.mark.parametrize("system_install", [False, True])
def test_doctor_recognizes_trado_midi_au_only(tmp_path, isolate_system_installations, system_install):
    home = tmp_path / "home"
    user_plugins = home / "Library/Audio/Plug-Ins"
    for plugin in ("VST3/Casal.vst3", "VST3/Reza.vst3", "VST3/Vital.vst3", "CLAP/Vital.clap"):
        (user_plugins / plugin).mkdir(parents=True)

    kw = {"home": home, "platform_name": "darwin", "env": {}}
    for doctor in (run_doctor, run_trado_doctor):
        assert doctor(**kw)["missing_plugins"] == 1

    plugins = isolate_system_installations if system_install else user_plugins
    component = Path("Components/Trado MIDI.component")
    (plugins / component).mkdir(parents=True)
    plugin_path = (Path("/Library/Audio/Plug-Ins") if system_install else user_plugins) / component

    for doctor in (run_doctor, run_trado_doctor):
        report = doctor(**kw)
        assert report["missing_plugins"] == 0
        assert any(p["name"] == "Trado AU" and p["installed"] and p["path"] == str(plugin_path)
                   for p in report["plugins"])
        prereq = next(p for p in report["prerequisites"] if p["id"] == "trado_plugin")
        assert prereq["status"] == "ok" and prereq["path"] == str(plugin_path)

    full = run_doctor(**kw)
    assert full["ok"]
    assert not full["delivery_paths"]["path1_bitwig"]["full_suite_ready"]
    vst3 = user_plugins / "VST3/Trado.vst3"
    vst3.mkdir()
    for doctor in (run_doctor, run_trado_doctor):
        trado = next(p for p in doctor(**kw)["plugins"] if p["name"].startswith("Trado "))
        assert trado["name"] == "Trado VST3" and trado["installed"] and trado["path"] == str(vst3)
    assert run_doctor(**kw)["delivery_paths"]["path1_bitwig"]["full_suite_ready"]


def test_trado_contract_docs_match_doctor_baseline(tmp_path):
    root = Path(__file__).resolve().parents[1]
    contract = (root / "docs/TRADO-PRODUCT-CONTRACT.md").read_text(encoding="utf-8")
    spec = (root / "docs/SPEC.md").read_text(encoding="utf-8")
    for doc in (contract, spec):
        assert "Trado MIDI.component" in doc
    assert "trado-casal/tests/data/kits/layer-routing.xml" in contract
    assert "mpc-3-drumsynth-per-channel.xml" not in contract
    assert "MIDI note 60 across separate channels" in contract

    for doctor in (run_doctor, run_trado_doctor):
        formats = doctor(home=tmp_path, platform_name="linux", env={})["format_compatibility"]
        trado = formats["checks"]["trado"]
        assert trado["status"] == "ok"
        assert trado["pazo_writes"]["style_schema"] == 1
        assert formats["warnings"] == []
    assert "pazo_writes.style_schema = 1" in contract
    assert 'accepts only `schema: 1`' in contract
    assert "style baseline use schema 1" in spec


class DoctorDiagnosticsTests(unittest.TestCase):
    def test_prerequisites_report_status_enables_and_fix_in_clean_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            report = run_doctor(home=fake_home, platform_name="linux")
            self.assertIn("prerequisites", report)
            prereqs = {p["id"]: p for p in report["prerequisites"]}
            for required_id in (
                "trado_plugin",
                "casal_plugin",
                "reza_plugin",
                "vital_plugin",
                "surge_plugin",
                "trado_styles",
                "trado_songs",
                "casal_songs",
                "reza_kits",
                "reza_voices",
                "vital_casal_bank",
                "vital_user_presets",
                "surge_user_presets",
                "surge_pazo_skin",
                "surge_additional_content",
                "pazo_link",
            ):
                self.assertIn(required_id, prereqs)
                item = prereqs[required_id]
                self.assertIn(item["status"], ("ok", "missing"))
                self.assertTrue(item["enables"])
                self.assertTrue(item["how_to_fix"])

            # Non-macOS audio validation reports unavailable with clear reason
            by_type = report["audio_validation"]["by_type"]
            for kind in ("vital", "surge", "reza"):
                self.assertEqual(by_type[kind]["status"], "unavailable")
                self.assertFalse(by_type[kind]["available"])
                self.assertIn("macOS-only", by_type[kind]["reason"])

    def test_format_compatibility_reports_builtin_pazo_versions_without_ai_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            ok_res = check_format_compatibility(fake_home, platform_name="darwin")
            self.assertTrue(ok_res["ok"], ok_res)
            self.assertEqual(ok_res["warnings"], [])
            for key in ("reza", "trado", "casal", "vital_contract"):
                self.assertEqual(ok_res["checks"][key]["status"], "ok")
                self.assertIn("pazo_writes", ok_res["checks"][key])

    def test_doctor_detects_surge_additional_content_across_platforms(self) -> None:
        from pazo.paths import surge_user_presets_root, surge_user_wavetables_dir

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for plat in ("darwin", "linux", "win32"):
                home = root / plat
                home.mkdir()
                before = run_doctor(home=home, platform_name=plat, env={})
                prereqs_before = {p["id"]: p for p in before["prerequisites"]}
                self.assertEqual(prereqs_before["surge_additional_content"]["status"], "missing")
                self.assertFalse(before["surge_additional_content"]["installed"])

                wt_pack = surge_user_wavetables_dir(home, platform_name=plat, env={}) / "Additional Content/AKWF-WT-512"
                wt_pack.mkdir(parents=True, exist_ok=True)
                (wt_pack / "Sine.wt").write_bytes(b"vawt")
                p_pack = surge_user_presets_root(home, platform_name=plat, env={}) / "Additional Content/Philippe Favre Patches 2024"
                p_pack.mkdir(parents=True, exist_ok=True)
                (p_pack / "Pad.fxp").write_bytes(b"CcnK")

                after = run_doctor(home=home, platform_name=plat, env={})
                prereqs_after = {p["id"]: p for p in after["prerequisites"]}
                self.assertEqual(prereqs_after["surge_additional_content"]["status"], "ok")
                self.assertEqual(prereqs_after["surge_additional_content"]["item_count"], 2)
                self.assertTrue(after["surge_additional_content"]["installed"])
                self.assertEqual(
                    sorted(after["surge_additional_content"]["installed_packs"]),
                    ["akwf-wt-512", "philippe-favre-2024"],
                )

    def test_doctor_reports_path1_and_path2_delivery_readiness(self) -> None:
        from pazo.paths import (
            valongo_bin_dir,
            reza_kits_dir,
            surge_pazo_bank_dir,
            vital_pazo_bank_dir,
            vst3_search_dirs,
        )

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            before = run_doctor(home=home, platform_name="darwin", env={})
            dp_before = before["delivery_paths"]
            self.assertFalse(dp_before["path1_bitwig"]["ready"])
            self.assertFalse(dp_before["path2_live_template"]["ready"])
            self.assertFalse(dp_before["path2_live_template"]["pazo_link_installed"])
            self.assertEqual(
                dp_before["path2_live_template"]["template_guide"],
                "skills/pazo/references/TEMPLATE-GUIDE.md",
            )
            folders_before = dp_before["path2_live_template"]["prepared_preset_folders"]
            self.assertFalse(folders_before["vital_pazo"]["exists"])
            self.assertFalse(folders_before["surge_pazo"]["exists"])
            self.assertFalse(folders_before["reza_pazo"]["exists"])

            # Populate Casal + Vital + pazo-link + prepared Pazo/ folders
            vst3_root = vst3_search_dirs(home, platform_name="darwin")[0]
            (vst3_root / "Casal.vst3").mkdir(parents=True)
            (home / "Library/Audio/Plug-Ins/CLAP/Vital.clap").mkdir(parents=True)
            link_bin = valongo_bin_dir(home, platform_name="darwin") / "pazo-link"
            link_bin.parent.mkdir(parents=True, exist_ok=True)
            link_bin.write_text("#!/bin/sh\n", encoding="utf-8")

            vital_pazo = vital_pazo_bank_dir(home, platform_name="darwin")
            surge_pazo = surge_pazo_bank_dir(home, platform_name="darwin")
            reza_pazo = reza_kits_dir(home, platform_name="darwin") / "Pazo"
            vital_pazo.mkdir(parents=True)
            surge_pazo.mkdir(parents=True)
            reza_pazo.mkdir(parents=True)
            (vital_pazo / "Demo · Bass.vital").write_text("{}", encoding="utf-8")
            (surge_pazo / "Demo · Pad.fxp").write_bytes(b"CcnK")
            (reza_pazo / "Demo · Drums.rezakit").write_text("<REZA/>", encoding="utf-8")

            after = run_doctor(home=home, platform_name="darwin", env={})
            dp_after = after["delivery_paths"]
            self.assertTrue(dp_after["path1_bitwig"]["ready"])
            self.assertTrue(dp_after["path1_bitwig"]["modular_ready"])
            self.assertFalse(dp_after["path1_bitwig"]["full_suite_ready"])
            self.assertIn("Bitwig .dawproject + REAPER .rpp", dp_after["path1_bitwig"]["name"])
            self.assertIn("MorningDAW .mdproject", dp_after["path1_bitwig"]["name"])
            self.assertEqual(dp_after["path1_bitwig"]["planned"], [])
            self.assertIn("reaper (.rpp)", dp_after["path1_bitwig"]["supported"])
            self.assertIn("morningdaw (.mdproject)", dp_after["path1_bitwig"]["supported"])
            self.assertTrue(dp_after["path2_live_template"]["ready"])
            self.assertTrue(dp_after["path2_live_template"]["pazo_link_installed"])
            folders_after = dp_after["path2_live_template"]["prepared_preset_folders"]
            self.assertEqual(folders_after["vital_pazo"]["item_count"], 1)
            self.assertEqual(folders_after["surge_pazo"]["item_count"], 1)
            self.assertEqual(folders_after["reza_pazo"]["item_count"], 1)

    def test_doctor_treats_missing_pazo_reza_as_fine_when_the_reza_au_renders(self) -> None:
        def reza_render(au_ready: bool, plat: str) -> dict:
            with tempfile.TemporaryDirectory() as tmp, mock.patch(
                "pazo.doctor.check_au_availability",
                return_value=(au_ready, "Ready (/Library/Audio/Plug-Ins/Components/Reza.component)." if au_ready else "Reza component not installed."),
            ):
                report = run_doctor(home=Path(tmp), platform_name=plat, env={})
            return {p["id"]: p for p in report["prerequisites"]}["reza_render"]

        ready = reza_render(True, "darwin")
        self.assertEqual(ready["status"], "ok")
        self.assertIn("Not needed on macOS", ready["reason"])
        self.assertEqual(ready["how_to_fix"], "")

        absent = reza_render(False, "darwin")
        self.assertEqual(absent["status"], "missing")
        self.assertTrue(absent["how_to_fix"])

    @unittest.skipIf(sys.platform == "win32", "fake helpers are shebang scripts")
    def test_doctor_probes_bundle_helpers_by_executable_and_contract(self) -> None:
        from pazo.link import pazo_midi_binary, pazo_reza_binary

        def write_fake(path: Path, contract: object, *, executable: bool = True) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps({"name": path.stem, "contract": contract, "version": "9.9"})
            path.write_text(f"#!{sys.executable}\nprint({payload!r})\n", encoding="utf-8")
            path.chmod(0o755 if executable else 0o644)

        def statuses(home: Path, plat: str, env: dict[str, str]) -> dict[str, dict]:
            report = run_doctor(home=home, platform_name=plat, env=env)
            return {p["id"]: p for p in report["prerequisites"]}

        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "pazo.doctor.check_au_availability", return_value=(False, "Reza component not installed.")
        ):
            for plat in ("darwin", "linux", "win32"):
                with self.subTest(plat):
                    home = Path(tmp) / plat
                    home.mkdir()
                    midi = pazo_midi_binary(home=home, platform_name=plat, env={})
                    reza = pazo_reza_binary(home=home, platform_name=plat, env={})
                    self.assertEqual(midi.name, "pazo-midi.exe" if plat == "win32" else "pazo-midi")
                    self.assertEqual(reza.parent, midi.parent)

                    missing = statuses(home, plat, {})
                    for cap in ("midi_export", "reza_render"):
                        self.assertEqual(missing[cap]["status"], "missing")
                        self.assertIn("Not found", missing[cap]["reason"])
                        self.assertTrue(missing[cap]["how_to_fix"])
                    if plat != "darwin":
                        self.assertEqual(missing["synth_au_render"]["status"], "missing")
                    self.assertTrue(missing["synth_au_render"]["how_to_fix"])

                    write_fake(midi, 1, executable=False)
                    write_fake(reza, 2)
                    bad = statuses(home, plat, {})
                    self.assertIn("Not executable", bad["midi_export"]["reason"])
                    self.assertEqual(bad["reza_render"]["status"], "missing")
                    self.assertIn("contract 2", bad["reza_render"]["reason"])

                    write_fake(midi, 1)
                    write_fake(reza, True)
                    mixed = statuses(home, plat, {})
                    self.assertEqual(mixed["midi_export"]["status"], "ok")
                    self.assertIn("9.9", mixed["midi_export"]["reason"])
                    self.assertEqual(mixed["reza_render"]["status"], "missing")

                    override = Path(tmp) / f"{plat}-override"
                    write_fake(override, 1)
                    env = {"PAZO_REZA_BIN": str(override)}
                    self.assertEqual(statuses(home, plat, env)["reza_render"]["status"], "ok")

                    override.write_text("not a program", encoding="utf-8")
                    broken = statuses(home, plat, env)["reza_render"]
                    self.assertEqual(broken["status"], "missing")
                    self.assertIn("failed", broken["reason"])


if __name__ == "__main__":
    unittest.main()


@pytest.mark.skipif(sys.platform == "win32", reason="the fake helpers use a shebang")
@pytest.mark.parametrize("profile", ["trado", "full"])
def test_doctor_warns_when_the_two_helpers_come_from_different_builds(tmp_path: Path, profile: str) -> None:
    bin_dir = valongo_bin_dir(tmp_path, platform_name="darwin")
    bin_dir.mkdir(parents=True)
    for name, version in (("pazo-link", "build-a"), ("pazo-midi", "build-b")):
        helper = bin_dir / name
        helper.write_text(
            f"#!{sys.executable}\nimport json\nprint(json.dumps({{'name': {name!r}, 'contract': 1, 'version': {version!r}}}))\n",
            encoding="utf-8",
        )
        helper.chmod(0o755)
    run = run_trado_doctor if profile == "trado" else run_doctor
    report = run(home=tmp_path, platform_name="darwin", env={})
    skew = [p for p in report["prerequisites"] if p["id"] == "helpers_version_skew"]
    assert len(skew) == 1 and skew[0]["status"] == "warning"
    assert "build-a" in skew[0]["reason"] and "build-b" in skew[0]["reason"]


def test_doctor_reports_reza_as_optional(tmp_path: Path) -> None:
    report = run_doctor(home=tmp_path, platform_name="linux", env={"HOME": str(tmp_path)})
    reza = [p for p in report["plugins"] if p["name"].startswith("Reza")]
    assert reza and all(p["optional"] for p in reza)
    required = [p for p in report["plugins"] if not p["installed"] and not p["optional"]]
    assert report["missing_plugins"] == len(required)
