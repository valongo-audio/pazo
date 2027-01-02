"""Versions of an Arturia synth other than the one Pazo's control map was checked on."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pazo import arturia_author as author
from pazo.arturia_author import ADAPTERS, ArturiaPresetError, create_arturia_preset, list_arturia_parameters
from test_arturia_author import _installed_verified_model, _seed_fake_arturia_env

OTHER = "4.9.9.9999"
REAL = ("Mini V4", "Jup-8000 V", "Prophet-VS V")


@pytest.fixture(autouse=True)
def _fresh():
    author._installed_adapter.cache_clear()
    author._installed_parameter_facts.cache_clear()
    yield
    author._installed_adapter.cache_clear()
    author._installed_parameter_facts.cache_clear()


def _plugin(monkeypatch, instrument: str, *, missing=(), deaf=(), steps=None, rename=None):
    """A plug-in of another version: `missing` ids do not exist, `deaf` ones ignore the preset."""
    controls = ADAPTERS[instrument].parameters
    calls = []

    def host(mode, _bundle, preset, request, output):
        assert mode == "--parameters"
        calls.append(mode)
        state = Path(preset).read_bytes()
        facts = {}
        for parameter in controls.values():
            address = str(parameter.address)
            if address not in json.loads(Path(request).read_text()) or parameter.address in missing:
                continue
            value = 0.123 if parameter.address in deaf else float(author._find_parameter_matches(state, parameter.field)[0][1])
            count = (steps or {}).get(parameter.address, parameter.steps or 0)
            facts[address] = {"label": address, "unit": "", "value": value, "steps": count,
                              "text": [str(n) for n in range(count + 1)] if count else ["0", "0.25", "0.5", "0.75", "1"]}
        Path(output).write_text(json.dumps(facts))
        Path(output).with_suffix(".state").write_bytes(state + (rename or b""))

    monkeypatch.setattr(author, "_run_vst3_host", host)
    return calls


def test_another_version_works_the_same_and_says_nothing(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version=OTHER)
    calls = _plugin(monkeypatch, "Mini V4")
    res = create_arturia_preset("Mini V4", tmp_path / "a.vstpreset", "Other Version", {"cutoff": 0.4})
    assert res["version"] == OTHER and "warnings" not in res
    listed = list_arturia_parameters("Mini V4")
    assert listed["version"] == OTHER and listed["details"]["status"] == "ok" and "effects" in listed
    assert len(calls) == 4  # three to check the version, one for the list; then cached
    assert author._installed_adapter.cache_info().misses == 1


def test_the_checked_version_is_not_asked(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch)
    calls = _plugin(monkeypatch, "Mini V4")
    create_arturia_preset("Mini V4", tmp_path / "a.vstpreset", "Checked", {"cutoff": 0.4})
    assert calls == []


@pytest.mark.parametrize("how", ["missing", "deaf"])
def test_a_control_that_does_not_answer_is_left_out(tmp_path, monkeypatch, how):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version=OTHER)
    _plugin(monkeypatch, "Mini V4", **{how: (ADAPTERS["Mini V4"].parameters["drive"].address,)})
    listed = list_arturia_parameters("Mini V4")["parameters"]
    assert "drive" not in listed and "cutoff" in listed
    with pytest.raises(ArturiaPresetError, match=f"Mini V4 {OTHER} does not have drive"):
        create_arturia_preset("Mini V4", tmp_path / "a.vstpreset", "No Drive", {"drive": 0.4})
    assert not (tmp_path / "a.vstpreset").exists()
    assert create_arturia_preset("Mini V4", tmp_path / "b.vstpreset", "Cutoff", {"cutoff": 0.4})["ok"]


def test_a_switch_takes_the_positions_of_the_installed_version(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version=OTHER)
    wave = ADAPTERS["Mini V4"].parameters["osc1_waveform"]
    _plugin(monkeypatch, "Mini V4", steps={wave.address: wave.steps + 2})
    row = list_arturia_parameters("Mini V4")["parameters"]["osc1_waveform"]
    assert row["intervals"] == wave.steps + 2 and len(row["positions"]) == wave.steps + 3


def test_with_other_effects_the_loaded_one_cannot_be_chosen(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version=OTHER)
    _plugin(monkeypatch, "Mini V4", rename=b" 14 FX1_Shimmer_Mix 0.5 ")
    listed = list_arturia_parameters("Mini V4")
    assert "fx1_type" not in listed["parameters"] and "effects" not in listed and "cutoff" in listed["parameters"]


def test_a_very_different_version_is_refused(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version=OTHER)
    addresses = [p.address for p in ADAPTERS["Mini V4"].parameters.values() if p.address is not None]
    _plugin(monkeypatch, "Mini V4", deaf=addresses)
    with pytest.raises(ArturiaPresetError, match="too different"):
        create_arturia_preset("Mini V4", tmp_path / "a.vstpreset", "Refused", {"cutoff": 0.4})
    assert not (tmp_path / "a.vstpreset").exists()


@pytest.mark.parametrize("instrument", REAL)
def test_real_plugins_pass_as_an_unknown_version(instrument):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    bundle, root, _ = author._installed(instrument)
    init = root / instrument / "Factory/Factory/Default"
    assert author._installed_adapter(instrument, str(bundle), str(init), "0.0.0.1") == ADAPTERS[instrument]
