"""Built-in effects of the Arturia synths: the table, what the listing says and the real plug-ins."""

from __future__ import annotations

import random

import numpy as np
import pytest

from pazo import arturia_author as author
from pazo.arturia_author import ADAPTERS, create_arturia_preset, describe_arturia_preset, list_arturia_parameters
from pazo.arturia_effects import effect_rack
from pazo.au_render import run_au_render_batch
from test_arturia_author import _installed_verified_model

RACKS = [name for name in ADAPTERS if effect_rack(name)]


def _slot(instrument: str, effect: str, slot: int = 1, mix: float = 0.5) -> dict[str, float]:
    """The settings that make one effect sound in one slot."""
    rack = effect_rack(instrument)
    types = rack.types[slot - 1]
    params = {f"fx{slot}_type": types.index(effect) / (len(types) - 1)}
    for name, value in (("on", 1), ("bypass", 0), ("send", 0), ("mix", mix), (f"{effect}_mix", mix), ("amount", mix)):
        if f"fx{slot}_{name}" in rack.controls:
            params[f"fx{slot}_{name}"] = value
    if f"fx{slot}_time" in rack.controls:
        params |= {f"fx{slot}_time": 0.9, f"fx{slot}_intensity": 0.8}
    return params


def test_every_synth_gives_access_to_its_effects():
    assert set(ADAPTERS) - set(RACKS) == {"Jun-6 V"}  # fixed delay, reverb and chorus
    assert {"delay_on", "delay_mix", "delay_feedback", "reverb_on", "reverb_mix", "reverb_decay", "chorus_mode"} <= set(
        ADAPTERS["Jun-6 V"].parameters)
    for instrument in RACKS:
        rack = effect_rack(instrument)
        for slot, types in enumerate(rack.types, 1):
            control = rack.controls[f"fx{slot}_type"]
            assert control.steps == len(types) - 1 and control.positions == types
            named = {c.effect for c in rack.controls.values() if c.slot == slot and c.effect}
            assert named <= set(types), instrument
            if instrument != "MiniFreak V":  # three generic knobs, whatever the effect
                assert set(types) - named <= {"none", "unused"}, instrument


@pytest.mark.parametrize("instrument", list(ADAPTERS))
def test_no_two_controls_share_a_field_or_an_id(instrument):
    parameters = ADAPTERS[instrument].parameters.values()
    fields = [p.field for p in parameters]
    ids = [p.address for p in parameters if p.address is not None]
    assert len(fields) == len(set(fields)) and len(ids) == len(set(ids))
    for parameter in parameters:
        if parameter.address is None:
            assert parameter.positions, parameter.field
        if parameter.positions:
            assert len(parameter.positions) == parameter.steps + 1


def test_the_listing_stays_short_and_search_opens_one_effect():
    res = list_arturia_parameters("CS-80 V4")
    assert "fx1_type" in res["parameters"] and "fx1_mix" in res["parameters"]
    assert not [n for n in res["parameters"] if n.startswith(("fx2_", "fx1_reverb"))]
    assert res["effects"]["slots"] == 3 and "decay" in res["effects"]["settings"]["reverb"]
    assert "fx<slot>_on must be 1" in res["effects"]["reading"]
    found = list_arturia_parameters("CS-80 V4", search="fx2_reverb")
    assert set(found["parameters"]) == {f"fx2_reverb_{s}" for s in res["effects"]["settings"]["reverb"]}
    assert "effects" not in found
    general = list_arturia_parameters("CS-80 V4", search="reverb")["parameters"]
    assert "fx1_reverb_decay" in general and "fx2_reverb_decay" not in general
    assert "fx<slot>_bypass must be 0" in list_arturia_parameters("CZ V")["effects"]["reading"]
    assert "effects" not in list_arturia_parameters("Jun-6 V")


def test_warns_about_effects_that_cannot_be_heard():
    def warn(instrument, requested, state=None):
        return author._effect_warnings(effect_rack(instrument), requested, {**(state or {}), **requested})

    good = _slot("CS-80 V4", "reverb") | {"fx1_reverb_decay": 0.7}
    assert warn("CS-80 V4", good) == []
    assert "fx1_type loads reverb" in warn("CS-80 V4", good | {"fx1_delay_feedback": 0.5})[0]
    assert "fx1_on" in warn("CS-80 V4", good | {"fx1_on": 0})[0]
    assert "fx1_mix is 0" in warn("CS-80 V4", good | {"fx1_mix": 0})[0]
    assert warn("CS-80 V4", {"cutoff": 0.5}, {"fx1_mix": 0}) == []
    assert "fx1_bypass to 0" in warn("CZ V", _slot("CZ V", "reverb") | {"fx1_bypass": 1})[0]
    assert "send_level is 0" in warn("Memory V", _slot("Memory V", "reverb") | {"fx1_send": 1, "fx1_send_level": 0})[0]


@pytest.mark.parametrize("instrument", list(ADAPTERS))
def test_real_plugins_keep_every_control(instrument):
    """Every mapped control, written at once, comes back from a fresh plug-in with its value."""
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    adapter = ADAPTERS[instrument]
    bundle, root, _ = author._installed(instrument)
    init = (root / instrument / "Factory/Factory/Default").read_bytes()
    _, component, controller = author._roundtrip(bundle, init, init)
    rng = random.Random(7)
    wanted = author._normalize_parameters(adapter, {name: rng.uniform(0.02, 0.98) for name in adapter.parameters})
    wanted.pop("osc2_type", None) if instrument == "MiniFreak V" else None  # some positions need an audio input
    _, saved, _ = author._roundtrip(bundle, author._apply(component, adapter, wanted),
                                    author._apply(controller, adapter, wanted))
    kept = author._values(saved, adapter, wanted)
    wrong = {n: (v, kept.get(n)) for n, v in wanted.items() if abs(kept.get(n, 0.0) - v) >= 1e-4}
    if adapter.sparse:  # an omitted field is at its own default
        wrong = {n: pair for n, pair in wrong.items() if pair[1] is not None}
    assert not wrong


@pytest.mark.parametrize("instrument", list(ADAPTERS))
def test_real_reverbs_leave_a_tail(tmp_path, instrument):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    rack = effect_rack(instrument)
    if rack is None or instrument == "Solina V2":
        params = {"reverb_mix": 0.5}
    else:
        params = _slot(instrument, "reverb")
    target = tmp_path / "wet.vstpreset"
    res = create_arturia_preset(instrument, target, "Wet", params)
    assert res["audio"]["status"] == "ok" and "warnings" not in res
    described = describe_arturia_preset(instrument, target)["parameters"]
    assert all(described[name] == pytest.approx(value, abs=1e-4) for name, value in params.items() if name in described)
    assert not [n for n in described if n.startswith("fx1_delay_") and rack and "none" in rack.types[0]]

    bundle, root, _ = author._installed(instrument)
    init = (root / instrument / "Factory/Factory/Default").read_bytes()
    _, dry, _ = author._roundtrip(bundle, init, init)
    wet = author._unpack_preset(target.read_bytes())[1]
    job = {"events": [(0.1, 0x90, 60, 100), (0.6, 0x80, 60, 0)], "total_s": 2.0}
    renders = run_au_render_batch("arturia", [{"state_bytes": s, **job} for s in (dry, dry, wet)],
                                  arturia_component=(instrument, ADAPTERS[instrument].au_subtype))

    def tail(render) -> float:
        mono, side, sr = render
        part = slice(int(1.1 * sr), int(1.6 * sr))
        return 10 * np.log10(np.mean(mono[part] ** 2 + side[part] ** 2) + 1e-12)

    assert tail(renders[2]) > max(tail(renders[1]), -70) + 6


@pytest.mark.parametrize("instrument", ["SEM V3", "Jup-8000 V"])
def test_real_trance_gates_do_not_mute_the_synth(tmp_path, instrument):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    res = create_arturia_preset(instrument, tmp_path / "gate.vstpreset", "Gate", _slot(instrument, "trance_gate", mix=1))
    assert res["audio"]["rms"] > 1e-3
