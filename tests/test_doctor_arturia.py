"""What `pazo doctor` says about Arturia: readiness for authoring, in any version, and audio checks."""

from __future__ import annotations

import pytest

from pazo import cli, doctor
from pazo.arturia_catalog import AUTHORING_VERSIONS, ArturiaCatalog


def _instrument(name: str, version: str) -> dict:
    return {
        "name": name, "path": f"/x/{name}.vst3", "version": version, "preset_count": 1,
        "authoring_supported": name in AUTHORING_VERSIONS, "license_status": "unchecked",
    }


VERIFIED = [_instrument(name, AUTHORING_VERSIONS[name]) for name in ("Mini V4", "Jun-6 V")]
UPDATED = _instrument("DX7 V", "9.9.9")
CATALOG_ONLY = _instrument("Pigments", "1.0")


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    def _run(instruments, *, au=(), swiftc="/usr/bin/swiftc", platform="darwin"):
        monkeypatch.setattr(doctor, "read_arturia_catalog", lambda **_: ArturiaCatalog(instruments, [], None))
        monkeypatch.setattr(doctor, "arturia_au_installed", lambda name, **_: name in au)
        monkeypatch.setattr(doctor.shutil, "which", lambda _: swiftc)
        report = doctor.run_doctor(home=tmp_path, platform_name=platform)
        monkeypatch.setattr(cli, "run_doctor", lambda: report)
        cli.cmd_doctor()
        return report, capsys.readouterr().out

    return _run


def test_counts_every_version_without_a_warning(run) -> None:
    report, out = run([*VERIFIED, UPDATED, CATALOG_ONLY], au=("Mini V4", "Jun-6 V", "DX7 V"))
    assert "Arturia: 4 instruments (3 ready for authoring, 1 catalog-only), 0 presets" in out
    assert "9.9.9" not in out and "version_mismatches" not in report["arturia"]
    audio = report["audio_validation"]["by_type"]["arturia"]
    assert audio["available"] and "No Audio Unit" not in audio["reason"]
    assert "arturia  (.vstpreset / .aupreset)" in out


def test_a_missing_audio_unit_is_named(run) -> None:
    report, _ = run(VERIFIED, au=("Mini V4",))
    audio = report["audio_validation"]["by_type"]["arturia"]
    assert audio["available"] and audio["reason"].endswith("No Audio Unit for: Jun-6 V.")


@pytest.mark.parametrize(("instruments", "au", "swiftc", "reason"), [
    ([CATALOG_ONLY], (), "/usr/bin/swiftc", "can create presets for"),
    (VERIFIED, (), "/usr/bin/swiftc", "No Audio Unit installed"),
    (VERIFIED, ("Mini V4", "Jun-6 V"), None, "swiftc"),
])
def test_audio_unavailable_says_why(run, instruments, au, swiftc, reason) -> None:
    report, _ = run(instruments, au=au, swiftc=swiftc)
    audio = report["audio_validation"]["by_type"]["arturia"]
    assert audio["status"] == "unavailable" and reason in audio["reason"]


def test_windows_reports_no_audio_check_without_xcode_advice(run) -> None:
    report, out = run(VERIFIED, au=("Mini V4",), swiftc=None, platform="win32")
    audio = report["audio_validation"]["by_type"]["arturia"]
    assert not audio["available"] and audio["status"] == "unavailable" and audio["extensions"] == ".vstpreset"
    assert "macOS-only" in audio["reason"]
    assert "swiftc" not in audio["reason"] and "xcode-select" not in audio["reason"]
    assert "Arturia: 2 instruments (2 ready for authoring, 0 catalog-only)" in out


def test_without_arturia_there_is_no_audio_line(run) -> None:
    report, out = run([])
    assert "arturia" not in report["audio_validation"]["by_type"]
    assert "Arturia: 0 instruments, 0 presets" in out
