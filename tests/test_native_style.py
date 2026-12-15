"""Standalone styles checked by the plugin's own parser: `pazo-midi info --style`."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fake_pazo_midi import read_calls, write_fake_pazo_midi

from pazo.cli import detect_and_validate_asset_with_warnings
from pazo.native_check import check_style_natively, native_style_findings
from pazo.trado_author import validate_trado_asset

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the fake helper is a POSIX script")

TRADO_STYLE = {
    "schema": 1,
    "type": "style",
    "id": "pulse-test",
    "name": "Pulse Test",
    "start": {"x": 0.2, "y": 0.25, "pieces": ["kick", "snare", "hihat"]},
    "anchor": [
        {"id": "low", "x": [0, 0.5], "pattern": {"kick": "|O--- ---- O--- ----|", "snare": "|---- O--- ---- O---|"}},
        {"id": "high", "x": [0.5, 1], "pattern": {"kick": "|O--- ---- O-o- ----|", "snare": "|---- O--- ---- O---|"}},
    ],
    "roles": {"hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"}]},
}

# `PAZO_MIDI_BIN` the tests ran with: the fake of conftest, or the helper the caller chose.
REAL_HELPER = os.environ.get("PAZO_MIDI_BIN") if os.environ.get("PAZO_TEST_REAL_HELPERS") else None


@pytest.fixture
def style_file(tmp_path: Path) -> Path:
    path = tmp_path / "pulse-test.style"
    path.write_text(json.dumps(TRADO_STYLE), encoding="utf-8")
    return path


def _helper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **options: object) -> Path:
    binary = write_fake_pazo_midi(tmp_path / "bin" / "pazo-midi", **options)  # type: ignore[arg-type]
    monkeypatch.setenv("PAZO_MIDI_BIN", str(binary))
    return binary


def test_a_style_goes_through_pazo_midi_info_style(style_file, tmp_path, monkeypatch):
    binary = _helper(monkeypatch, tmp_path)
    kind, errors, warnings = validate_trado_asset(style_file)
    assert (kind, errors, warnings) == ("trado-style", [], [])
    assert read_calls(binary) == [{"args": ["info", "--style", str(style_file), "--plugin", "trado"]}]


def test_the_cli_validator_asks_the_plugin_for_style_and_json_files(style_file, tmp_path, monkeypatch):
    binary = _helper(monkeypatch, tmp_path)
    as_json = tmp_path / "pulse-test.json"
    as_json.write_text(style_file.read_text(encoding="utf-8"), encoding="utf-8")
    for path in (style_file, as_json):
        assert detect_and_validate_asset_with_warnings(path) == ("trado-style", [], [])
    assert [call["args"][2] for call in read_calls(binary)] == [str(style_file), str(as_json)]


def test_a_style_the_plugin_rejects_is_an_error(style_file, tmp_path, monkeypatch):
    message = "style: choke group hat/hat_open sound together at step 31"
    _helper(monkeypatch, tmp_path, reject_style=message)
    for validate in (lambda p: validate_trado_asset(p), lambda p: detect_and_validate_asset_with_warnings(p)):
        result = validate(style_file)
        assert result[0] == "trado-style" and result[1] == [f"Trado rejects this style when loading it: {message}"]


def test_the_python_validator_still_comes_first(tmp_path, monkeypatch):
    binary = _helper(monkeypatch, tmp_path)
    path = tmp_path / "broken.style"
    path.write_text(json.dumps({**TRADO_STYLE, "anchor": []}), encoding="utf-8")
    kind, errors, _ = validate_trado_asset(path)
    assert kind == "trado-style" and errors
    assert read_calls(binary) == []


def test_a_pazo_midi_without_style_support_only_warns(style_file, tmp_path, monkeypatch):
    _helper(monkeypatch, tmp_path, old_style=True)
    check = check_style_natively(style_file)
    assert (check.status, check.message) == ("outdated", "unknown option --style")
    for result in (validate_trado_asset(style_file), detect_and_validate_asset_with_warnings(style_file)):
        kind, errors, warnings = result
        assert (kind, errors) == ("trado-style", [])
        assert len(warnings) == 1 and "predates `info --style`" in warnings[0]


def test_a_missing_pazo_midi_only_warns(style_file, tmp_path, monkeypatch):
    monkeypatch.setenv("PAZO_MIDI_BIN", str(tmp_path / "nowhere" / "pazo-midi"))
    errors, warnings = native_style_findings(style_file)
    assert errors == [] and "pazo-midi unavailable" in warnings[0]


def test_warnings_of_an_accepted_style_are_kept(style_file, tmp_path, monkeypatch):
    _helper(monkeypatch, tmp_path, style_warnings=["feel: 2 roles in one choke group have different shifts"])
    errors, warnings = native_style_findings(style_file)
    assert errors == []
    assert warnings == ["Trado style loader: feel: 2 roles in one choke group have different shifts"]


@pytest.mark.skipif(not REAL_HELPER, reason="set PAZO_TEST_REAL_HELPERS=1 and PAZO_MIDI_BIN to a built pazo-midi")
def test_the_real_pazo_midi_rejects_what_the_python_validator_lets_through(tmp_path):
    """Regression: a gap in the coverage of `anchor` passes `validate_trado_style` and not Trado's parser."""
    if check_style_natively(tmp_path / "missing.style").status == "outdated":
        pytest.skip("this pazo-midi predates `info --style`")
    gap = json.loads(json.dumps(TRADO_STYLE))
    gap["anchor"][0]["x"] = [0.1, 0.5]
    path = tmp_path / "gap.style"
    path.write_text(json.dumps(gap), encoding="utf-8")
    kind, errors, warnings = validate_trado_asset(path)
    assert kind == "trado-style" and warnings == []
    assert len(errors) == 1 and errors[0].startswith("Trado rejects this style when loading it:")
    path.write_text(json.dumps(TRADO_STYLE), encoding="utf-8")
    assert validate_trado_asset(path) == ("trado-style", [], [])
