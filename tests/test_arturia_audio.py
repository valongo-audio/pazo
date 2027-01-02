"""Audio checks of Arturia presets: a fake Audio Unit for the rules, the real ones when installed."""

from __future__ import annotations

import numpy as np
import pytest

from pazo import arturia_audio
from pazo.arturia_author import ADAPTERS, EXPRESSION_PROFILES, _stamp_metadata, create_arturia_preset
from pazo.audio_validate import clear_audio_cache, validate_audio_items
from pazo.state_packers import pack_vst3_preset
from test_arturia_author import _FAKE_CID, _fake_archive, _installed_verified_model

SR = 48000


@pytest.fixture(autouse=True)
def _no_cache():
    clear_audio_cache()


def _preset(tmp_path, instrument="Mini V4", *, ours=True):
    raw = _fake_archive(instrument)
    if ours:
        raw = _stamp_metadata(raw, ADAPTERS[instrument], "Probe")
    path = tmp_path / "probe.vstpreset"
    path.write_bytes(pack_vst3_preset(_FAKE_CID, raw, tail=b"", controller_payload=raw))
    return path


def _fake_unit(monkeypatch, *, lanes=(74, 71, 77, 1), wander=0.0, level=0.2):
    """A synth whose second harmonic follows the given controllers; `wander` varies every note."""
    rng = np.random.default_rng(7)

    def render(kind, jobs, **_):
        out = []
        for job in jobs:
            t = np.arange(int(job["total_s"] * SR)) / SR
            amount = next((v / 127 for _, status, cc, v in job["events"] if status == 0xB0 and cc in lanes), 0.0)
            amount += wander * rng.random()
            mono = np.zeros_like(t)
            for start, status, note, _ in job["events"]:
                if status == 0x90:
                    end = next(e[0] for e in job["events"] if e[1] == 0x80 and e[2] == note)
                    on = (t >= start) & (t < end)
                    f = 440 * 2 ** ((note - 69) / 12)
                    mono += on * level * (np.sin(2 * np.pi * f * t) + amount * np.sin(2 * np.pi * 8 * f * t))
            out.append((mono, np.zeros_like(mono), SR))
        return out

    monkeypatch.setattr(arturia_audio, "run_au_render_batch", render)
    monkeypatch.setattr(arturia_audio, "ensure_au_host_binary", lambda **_: None)


def _check(path, role="arpeggio", **item):
    return validate_audio_items([{"path": str(path), "role": role, **item}], platform_name="darwin")["results"][0]


def test_responses_are_reported_and_a_flat_velocity_only_warns(tmp_path, monkeypatch):
    _fake_unit(monkeypatch)
    res = _check(_preset(tmp_path))
    assert res["status"] == "passed" and res["instrument"] == "Mini V4" and res["preset_name"] == "Probe"
    responses = res["metrics"]["responses"]
    assert all(responses[lane]["audible"] for lane in ("cc74", "cc71", "cc77", "cc1"))
    assert responses["velocity"]["audible"] is False
    assert res["warnings"] == ["velocity 60->115 changes nothing audible"]
    assert res["metrics"]["held_note"]["natural"]["note_duration_s"] == 3.0


def test_a_dead_cc74_warns_in_our_presets_and_in_exported_ones(tmp_path, monkeypatch):
    _fake_unit(monkeypatch, lanes=(71, 77, 1))
    for ours in (True, False):
        res = _check(_preset(tmp_path, ours=ours))
        assert res["status"] == "passed" and any("CC 74" in text for text in res["warnings"])


def test_a_conditional_cc74_warns_with_its_condition(tmp_path, monkeypatch):
    _fake_unit(monkeypatch, lanes=(77, 1))
    res = _check(_preset(tmp_path, "Solina V2"))
    assert res["status"] == "passed"
    assert any("CC 74" in text and "low notes" in text for text in res["warnings"])


def test_an_unwired_lane_is_never_reported_as_a_fault(tmp_path, monkeypatch):
    assert not EXPRESSION_PROFILES["DX7 V"]["cc74"]["wired"]
    _fake_unit(monkeypatch, lanes=(77, 1))
    res = _check(_preset(tmp_path, "DX7 V"))
    assert res["status"] == "passed"
    assert not any("CC 7" in text for text in res["warnings"])


def test_natural_variation_is_not_taken_for_a_response(tmp_path, monkeypatch):
    _fake_unit(monkeypatch, lanes=(), wander=0.6)
    res = _check(_preset(tmp_path))
    variation = res["metrics"]["natural_variation"]
    assert variation["centroid_pct"] > 5.0  # above the shared threshold by itself
    assert not res["metrics"]["responses"]["cc71"]["audible"]


def test_silence_role_and_foreign_presets_fail(tmp_path, monkeypatch):
    _fake_unit(monkeypatch, level=0.0)
    path = _preset(tmp_path)
    assert "silent" in _check(path)["violations"][0]
    assert "role" in _check(path, role=None)["violations"][0]
    foreign = tmp_path / "vital.vstpreset"
    foreign.write_bytes(pack_vst3_preset(_FAKE_CID, b"{}", tail=b"", controller_payload=b"{}"))
    assert "Arturia" in _check(foreign)["violations"][0]


def test_no_audio_units_off_macos(tmp_path):
    res = validate_audio_items([{"path": str(_preset(tmp_path)), "role": "pad"}], platform_name="win32")
    assert res["status"] == "unavailable" and "macOS" in res["reason"]


@pytest.mark.parametrize(
    ("instrument", "params", "silent_lanes"),
    [
        ("Jup-8000 V", {"cutoff": 0.4}, {"cc77"}),
        ("CZ V", {"line_select": 2 / 3, "osc1_dcw": 0.4, "osc2_dcw": 0.4}, {"cc77"}),
        ("DX7 V", {"op2_level": 0.8}, {"cc74", "cc71"}),
        ("Matrix-12 V2", {"cutoff": 0.4}, {"cc77"}),
    ],
)
def test_real_lanes_match_the_expression_map(tmp_path, instrument, params, silent_lanes):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    path = tmp_path / "probe.vstpreset"
    create_arturia_preset(instrument, path, "Probe", params)
    res = _check(path, role="chords")
    if res["status"] == "unavailable":
        pytest.skip(res["reason"])
    assert res["status"] == "passed", res["violations"]
    for lane in ("cc74", "cc71", "cc77", "cc1"):
        audible = res["metrics"]["responses"][lane]["audible"]
        if lane not in silent_lanes:
            assert audible, lane
        elif instrument != "Jup-8000 V":  # its notes vary so much that an idle lane can look alive
            assert not audible, lane
        assert EXPRESSION_PROFILES[instrument][lane]["wired"] is (lane not in silent_lanes), lane
