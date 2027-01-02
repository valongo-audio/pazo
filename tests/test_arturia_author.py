"""Unit and live round-trip tests for Arturia preset authoring."""

from __future__ import annotations

import json
import math
import plistlib
import struct
from pathlib import Path

import numpy as np
import pytest

from pazo import arturia_author as author
from pazo.arturia_author import (
    ADAPTERS,
    EXPRESSION_PROFILES,
    ArturiaPresetError,
    _apply,
    _apply_default_expression,
    _metadata,
    _normalize_parameters,
    _stamp_metadata,
    _unpack_preset,
    create_arturia_preset,
    describe_arturia_preset,
    export_arturia_preset,
    list_arturia_parameters,
)
from pazo.arturia_catalog import AUTHORING_VERSIONS, arturia_preset_root, arturia_vst3_bundles
from pazo.au_render import AuRenderError, AuUnavailableError, run_au_render_batch
from pazo.cli import main as cli_main
from pazo.external_plugins import default_vst3_dirs
from pazo.mcp_server import (
    tool_create_arturia_preset,
    tool_describe_arturia_preset,
    tool_export_arturia_preset,
    tool_format_guide,
    tool_list_arturia_parameters,
)
from pazo.paths import normalize_platform
from pazo.state_packers import pack_vst3_preset

_FAKE_CID = "41727475415649534D494E3450726F63"


def _enc(text: str) -> bytes:
    raw = text.encode("utf-8")
    return f"{len(raw)} ".encode("ascii") + raw + b" "


def _fake_archive(
    instrument: str,
    *,
    name: str = "Default",
    pack: str = "Factory",
    author: str = "Arturia",
    values: dict[str, float] | None = None,
    macros: list[tuple[str, int]] | None = None,
) -> bytes:
    adapter = ADAPTERS[instrument]
    parts = [
        b"22 serialization::archive 10 0 7 0 7 ",
        _enc(name),
        _enc(pack),
        f"{adapter.archive_id} ".encode("ascii"),
        _enc(author),
        b"10 0 ",
    ]
    vals = values or {}
    for param_name, spec in adapter.parameters.items():
        val = vals.get(param_name, 0.5)
        field = spec.field.encode("ascii")
        parts.append(f"{len(field)} ".encode("ascii") + field + f" {val:g} ".encode("ascii"))
    for macro_name, target_address in macros or []:
        mkey = macro_name.encode("ascii")
        parts.append(f"{len(mkey)} ".encode("ascii") + mkey + b" 4 " + struct.pack("<I", target_address) + b" ")
    return b"".join(parts)


def _seed_fake_arturia_env(tmp_path: Path, monkeypatch, *, instrument: str = "Mini V4", version: str | None = None):
    arturia_dir = tmp_path / "Arturia"
    root = arturia_dir / "Presets"
    vst3_dir = tmp_path / "VST3"
    bundle = vst3_dir / f"{instrument}.vst3"
    (bundle / "Contents/MacOS").mkdir(parents=True, exist_ok=True)
    (bundle / "Contents/MacOS" / instrument).touch()
    (bundle / "Contents/Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": f"com.Arturia.{instrument}.vst3",
                "CFBundleExecutable": instrument,
                "CFBundleShortVersionString": version or AUTHORING_VERSIONS[instrument],
            }
        )
    )
    init = root / instrument / "Factory/Factory/Default"
    init.parent.mkdir(parents=True, exist_ok=True)
    adapter = ADAPTERS[instrument]
    cutoff_addr = adapter.parameters["cutoff"].address
    resonance_addr = adapter.parameters["resonance"].address
    init.write_bytes(
        _fake_archive(
            instrument,
            macros=[("Macro1_Mapped1", cutoff_addr), ("Macro2_Mapped1", resonance_addr)],
        )
    )
    monkeypatch.setattr("pazo.arturia_author.normalize_platform", lambda *a, **k: "darwin")
    monkeypatch.setattr("pazo.arturia_author.arturia_preset_root", lambda *a, **k: root)
    monkeypatch.setattr("pazo.arturia_author.default_vst3_dirs", lambda *a, **k: [vst3_dir])
    monkeypatch.setattr("pazo.arturia_author._roundtrip", lambda b, comp, cont: (_FAKE_CID, comp, cont))
    monkeypatch.setattr(
        "pazo.arturia_author._validate_audio",
        lambda inst, adp, state, params: {
            "status": "ok",
            "sample_rate": 48000,
            "rms": 0.05,
            "peak": 0.15,
            "parameters_verified": len(params),
        },
    )
    return arturia_dir, root, bundle, init


def test_list_arturia_parameters_and_unsupported_instrument():
    assert set(ADAPTERS) == set(AUTHORING_VERSIONS)
    for model in AUTHORING_VERSIONS:
        res = list_arturia_parameters(model)
        assert res["ok"] is True
        assert res["instrument"] == model
        assert "verified_version" not in res
        if "cutoff" in res["parameters"]:
            assert res["parameters"]["cutoff"]["range"] == [0, 1]
            assert "intervals" not in res["parameters"]["cutoff"]
        else:
            assert next(iter(res["parameters"].values()))["range"] == [0, 1]
    assert list_arturia_parameters("Mini V4")["parameters"]["osc1_waveform"]["intervals"] == 5
    assert list_arturia_parameters("MiniFreak V")["parameters"]["osc1_type"]["intervals"] == 23
    assert list_arturia_parameters("Jup-8 V4")["parameters"]["osc1_waveform"]["intervals"] == 3
    assert list_arturia_parameters("Acid V")["parameters"]["distortion_type"]["intervals"] == 13

    with pytest.raises(ArturiaPresetError, match="Unsupported Arturia"):
        list_arturia_parameters("Pigments")


def test_parameter_facts_come_from_the_installed_plugin(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch)
    author._installed_parameter_facts.cache_clear()
    calls = []

    def host(mode, bundle, init, request, output):
        calls.append(mode)
        facts = {}
        for address, steps in json.loads(Path(request).read_text()).items():
            facts[address] = {"label": f"P{address}", "unit": "", "value": 0.5,
                              "text": [str(n) for n in range(steps + 1)] if steps else ["0.000", "0.250", "0.500", "0.750", "1.00"]}
        facts["17"] |= {"label": "Filter Cutoff", "unit": "Hz", "text": ["15.4", "113", "677", "4042", "15200"]}
        facts["4"]["text"] = ["Triangle", "Saw-Triangle", "Sawtooth", "Square", "Wide", "Narrow"]
        Path(output).write_text(json.dumps(facts))
        Path(output).with_suffix(".state").write_bytes(Path(init).read_bytes())

    monkeypatch.setattr(author, "_run_vst3_host", host)
    res = list_arturia_parameters("Mini V4")
    assert res["details"]["status"] == "ok"
    assert res["parameters"]["cutoff"] == {
        "range": [0, 1], "label": "Filter Cutoff", "default": 0.5, "unit": "Hz",
        "display": ["15.4", "113", "677", "4042", "15200"],
    }
    assert res["parameters"]["osc1_waveform"]["positions"][2] == "Sawtooth"
    assert "display" not in res["parameters"]["resonance"]  # a plain 0..1 scale adds nothing
    assert set(list_arturia_parameters("Mini V4", search="cutoff")["parameters"]) == {"cutoff", "fx1_distortion_filter_cutoff"}
    assert calls == ["--parameters"]  # asked once per process
    author._installed_parameter_facts.cache_clear()


def test_parameter_list_survives_a_missing_or_failing_plugin(tmp_path, monkeypatch):
    _seed_fake_arturia_env(tmp_path, monkeypatch, version="0.0.1")

    def host(*_):
        raise ArturiaPresetError("no answer")

    monkeypatch.setattr(author, "_run_vst3_host", host)
    res = list_arturia_parameters("Mini V4")
    assert res["ok"] is True and res["details"]["status"] == "unavailable"
    assert res["parameters"]["cutoff"] == {"range": [0, 1]}


def test_long_numeric_switches_are_one_phrase():
    assert author._compact_positions([str(n) for n in range(32, 128)]) == "32 to 127 in steps of 1"
    assert author._compact_positions(["16'", "8'", "4'"]) == ["16'", "8'", "4'"]
    assert author._compact_positions([str(n) for n in (1, 2, 4, 8, 16, 32, 64, 128, 256)])[2] == "4"


@pytest.mark.parametrize("instrument", list(ADAPTERS))
def test_real_plugins_name_every_control(instrument):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} not installed on macOS")
    res = list_arturia_parameters(instrument)
    assert res["details"]["status"] == "ok"
    for name, row in res["parameters"].items():
        assert row["label"], name
        if "intervals" in row and isinstance(row["positions"], list):
            assert len(row["positions"]) == row["intervals"] + 1 and all(row["positions"]), name


def test_normalize_parameters_validation_and_quantization():
    adapter = ADAPTERS["Mini V4"]
    norm = _normalize_parameters(adapter, {"cutoff": 0.5, "osc1_waveform": 0.39})
    assert norm["cutoff"] == 0.5
    assert norm["osc1_waveform"] == pytest.approx(0.4)

    for bad in ({}, "not-a-dict", {"unknown_knob": 0.5}, {"cutoff": True}, {"cutoff": -0.1}, {"cutoff": 1.1}, {"cutoff": math.nan}, {"cutoff": math.inf}):
        with pytest.raises(ArturiaPresetError):
            _normalize_parameters(adapter, bad)  # type: ignore[arg-type]


def test_unpack_preset_rejects_malformed_containers():
    valid = pack_vst3_preset(_FAKE_CID, b"comp-data", tail=b"", controller_payload=b"cont-data")
    assert _unpack_preset(valid) == (_FAKE_CID, b"comp-data", b"cont-data")

    # Bad magic / short buffer
    with pytest.raises(ArturiaPresetError, match="header"):
        _unpack_preset(b"VST3short")
    # Bad class ID
    bad_cid = b"VST3\x01\x00\x00\x00" + b"Z" * 32 + struct.pack("<Q", 48) + b"List" + struct.pack("<I", 0)
    with pytest.raises(ArturiaPresetError, match="chunk list"):
        _unpack_preset(bad_cid)
    # Missing controller chunk (zero-length Cont)
    no_cont = pack_vst3_preset(_FAKE_CID, b"comp-data", tail=b"", controller_payload=b"")
    with pytest.raises(ArturiaPresetError, match="component/controller"):
        _unpack_preset(no_cont)
    # Truncated chunk list
    trunc = valid[:-4]
    with pytest.raises(ArturiaPresetError, match="Truncated"):
        _unpack_preset(trunc)


def test_archive_metadata_and_macro_clearing_for_all_adapters():
    for model, adapter in ADAPTERS.items():
        param_names = list(adapter.parameters)
        p1_name = "cutoff" if "cutoff" in adapter.parameters else param_names[0]
        p2_name = "resonance" if "resonance" in adapter.parameters else param_names[1]
        cutoff_addr = adapter.parameters[p1_name].address
        res_addr = adapter.parameters[p2_name].address
        raw = _fake_archive(
            model,
            macros=[("Macro1_Mapped1", cutoff_addr), ("Macro2_Mapped1", res_addr)],
        )
        meta, _ = _metadata(raw, adapter)
        assert meta == {"name": "Default", "pack": "Factory", "author": "Arturia"}

        stamped = _stamp_metadata(raw, adapter, "Warm Lead")
        meta2, _ = _metadata(stamped, adapter)
        assert meta2 == {"name": "Warm Lead", "pack": "Valongo Audio", "author": "Valongo Audio"}

        # Without __Macro1 present, edit falls back to clearing Macro1_Mapped1 while preserving Macro2_Mapped1
        edited = _apply(stamped, adapter, {p1_name: 0.33})
        assert b"14 Macro1_Mapped1 4 \xff\xff\xff\xff " in edited
        assert b"14 Macro2_Mapped1 4 " + struct.pack("<I", res_addr) + b" " in edited

        # With __Macro1 present, Macro1_Mapped1 stays alive & linearly synced while secondary Macro1_Mapped2 clears
        other_addr = next(p.address for k, p in adapter.parameters.items() if k not in (p1_name, p2_name))
        synced_raw = (
            _fake_archive(
                model,
                macros=[
                    ("Macro1_Mapped1", cutoff_addr),
                    ("Macro1_Mapped2", other_addr),
                    ("Macro2_Mapped1", res_addr),
                ],
            )
            + b"8 __Macro1 1 8 __Macro2 0 17 Macro1_BaseValue1 0.25 16 Macro1_MinValue1 0.25 "
            + b"16 Macro1_MaxValue1 0.8 14 Macro1_Amount1 0.875 18 Macro1_TotalValue1 1 "
            + b"19 Macro1_Env1_PointY1 1 19 Macro1_Env1_PointY2 0 "
        )
        synced = _apply(_stamp_metadata(synced_raw, adapter, "Synced"), adapter, {p1_name: 0.42})
        assert b"14 Macro1_Mapped1 4 " + struct.pack("<I", cutoff_addr) + b" " in synced
        assert b"14 Macro1_Mapped2 4 \xff\xff\xff\xff " in synced
        assert b"14 Macro2_Mapped1 4 " + struct.pack("<I", res_addr) + b" " in synced
        assert b"8 __Macro1 0.42 " in synced
        assert b"18 Macro1_TotalValue1 0.42 " in synced
        assert b"17 Macro1_BaseValue1 0 " in synced
        assert b"16 Macro1_MinValue1 0 " in synced
        assert b"16 Macro1_MaxValue1 1 " in synced
        assert b"14 Macro1_Amount1 1 " in synced
        assert b"19 Macro1_Env1_PointY1 0 " in synced
        assert b"19 Macro1_Env1_PointY2 1 " in synced

    # Default expression wiring: SEM V3 Boost map injection + count increment, OP-Xa V and Prophet-5 V ModWheel
    sem_fake = (
        b"22 serialization::archive 10 0 7 0 7 7 Default 7 Factory 103 7 Arturia "
        b"0 0 0 7 0 0 0 0 0 0 10 0 0 0 16 AdvancedPanelTab 0 "
        b"28 Modulations_Dst1_Src1_Amount 0.5 8 Filter_K 0.5 "
    )
    sem_wired = _apply_default_expression(sem_fake, "SEM V3")
    assert b" 0 0 0 7 0 0 0 0 0 0 14 0 0 0 " in sem_wired
    assert b"37 Modulations_VCF Cutoff_Macro 1_Amount 0.9" in sem_wired
    assert b"34 Modulations_VCF Res_Macro 2_Amount 0.9" in sem_wired
    assert b"37 Modulations_VCF Filter_Macro 4_Amount 0.85" in sem_wired
    assert b"46 Modulations_VCF Cutoff_Modulation Wheel_Amount 0.85" in sem_wired
    # Idempotent if applied again
    assert _apply_default_expression(sem_wired, "SEM V3") == sem_wired

    jup = _apply_default_expression(sem_fake, "Jup-8000 V")
    assert b" 0 0 0 7 0 0 0 0 0 0 12 0 0 0 " in jup
    assert b"40 Modulations_Filter_Cutoff_Macro 1_Amount 0.9" in jup
    assert b"43 Modulations_Filter_Resonance_Macro 2_Amount 0.9" in jup

    opxa_fake = b"44 Modulations_Filter Frequency_ModWheel_Amount 0.5 "
    assert b"44 Modulations_Filter Frequency_ModWheel_Amount 0.85 " in _apply_default_expression(opxa_fake, "OP-Xa V")
    p5_fake = b"20 FilterWheelModSwitch 0 "
    assert b"20 FilterWheelModSwitch 1 " in _apply_default_expression(p5_fake, "Prophet-5 V")

    # Every adapter exposes a Casal arturia expression map via list_arturia_parameters
    assert set(EXPRESSION_PROFILES) == set(ADAPTERS)
    for model in ADAPTERS:
        info = list_arturia_parameters(model)
        expr = info["expression"]
        assert expr["casal_profile"] == "arturia"
        assert {"cc74", "cc71", "cc77", "cc1"}.issubset(expr)
        # DX7 V's own Default MIDI map assigns neither.
        assert expr["cc74"]["wired"] is (model != "DX7 V")
        assert expr["cc71"]["wired"] is (model != "DX7 V")

    # Malformed archive header & wrong instrument ID
    with pytest.raises(ArturiaPresetError, match="Unrecognized"):
        _metadata(b"bad header", ADAPTERS["Mini V4"])
    with pytest.raises(ArturiaPresetError, match="different Arturia"):
        _metadata(_fake_archive("Jun-6 V"), ADAPTERS["Mini V4"])
    with pytest.raises(ArturiaPresetError, match="string length"):
        _metadata(b"22 serialization::archive 10 0 7 0 7 abc ", ADAPTERS["Mini V4"])
    with pytest.raises(ArturiaPresetError, match="Truncated"):
        _metadata(b"22 serialization::archive 10 0 7 0 7 99 short", ADAPTERS["Mini V4"])
    # Duplicate or missing parameter field
    raw_mini = _fake_archive("Mini V4")
    with pytest.raises(ArturiaPresetError, match="Expected exactly one"):
        _apply(raw_mini + b"10 VCF_Cutoff 0.2 ", ADAPTERS["Mini V4"], {"cutoff": 0.3})
    with pytest.raises(ArturiaPresetError, match="Expected exactly one"):
        _apply(raw_mini.replace(b"10 VCF_Cutoff", b"10 VCF_OtherX"), ADAPTERS["Mini V4"], {"cutoff": 0.3})


def test_sparse_adapter_insertion_and_omitted_default_fields():
    from pazo.arturia_author import _values, _verify

    adapter = ADAPTERS["Matrix-12 V2"]
    raw = (
        b"22 serialization::archive 10 0 7 0 7 7 Default 7 Factory 13 7 Arturia "
        b"0 0 0 7 0 0 0 0 0 0 10 0 0 0 "
        b"13 master_volume 0.678 18 Voice1_Filter_Freq 0.5 "
        b"43 0 18 MidiControllerName 32 Generic MIDI Controller "
        b"14 __HW_Mapped__0 4 \x01\x00\x00\x00 "
    )
    stamped = _stamp_metadata(raw, adapter, "Sparse Patch")
    # resonance (Voice1_Filter_Res) is omitted from raw; _apply inserts it and increments map count 10 -> 11
    edited = _apply(stamped, adapter, {"cutoff": 0.45, "resonance": 0.35})
    assert b" 0 0 0 7 0 0 0 0 0 0 11 0 0 0 " in edited
    assert b" 18 Voice1_Filter_Freq 0.45 " in edited
    assert b" 17 Voice1_Filter_Res 0.35 43 0 18 MidiControllerName" in edited

    # If the host omits a default-valued parameter from getState, _values and _verify do not crash
    reloaded = edited.replace(b" 17 Voice1_Filter_Res 0.35", b"")
    vals = _values(reloaded, adapter, ["cutoff", "resonance"])
    assert vals == {"cutoff": pytest.approx(0.45)}
    verified = _verify(reloaded, adapter, "Sparse Patch", {"cutoff": 0.45, "resonance": 0.35})
    assert verified == {"cutoff": pytest.approx(0.45)}


def test_create_edit_describe_and_safety_guards(tmp_path, monkeypatch):
    arturia_dir, root, _bundle, init = _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    out = tmp_path / "presets/warm-bass.vstpreset"

    # Create succeeds and stamps metadata
    res = create_arturia_preset("Mini V4", out, "Warm Bass", {"cutoff": 0.48, "osc1_level": 0.8})
    assert res["ok"] is True
    assert res["author"] == "Valongo Audio"
    assert res["state_verified"] is True
    assert res["audio"]["status"] == "ok"
    assert out.is_file()

    # Describe reads back metadata & controls
    desc = describe_arturia_preset("Mini V4", out)
    assert desc["ok"] is True
    assert desc["name"] == "Warm Bass"
    assert desc["author"] == "Valongo Audio"
    assert desc["parameters"]["cutoff"] == pytest.approx(0.48)
    assert desc["parameters"]["osc1_level"] == pytest.approx(0.8)

    # No overwrite by default
    with pytest.raises(ArturiaPresetError, match="already exists"):
        create_arturia_preset("Mini V4", out, "Warm Bass 2", {"cutoff": 0.6})

    # In-place edit with overwrite=True succeeds atomically
    res_edit = create_arturia_preset("Mini V4", out, "Warm Bass 2", {"cutoff": 0.62}, source_path=out, overwrite=True)
    assert res_edit["ok"] is True
    desc2 = describe_arturia_preset("Mini V4", out)
    assert desc2["name"] == "Warm Bass 2"
    assert desc2["parameters"]["cutoff"] == pytest.approx(0.62)
    assert desc2["parameters"]["osc1_level"] == pytest.approx(0.8)

    # Rejects third-party source_path
    third_party = tmp_path / "vendor.vstpreset"
    vendor_raw = _fake_archive("Mini V4", name="Factory Patch", author="Arturia")
    third_party.write_bytes(pack_vst3_preset(_FAKE_CID, vendor_raw, tail=b"", controller_payload=vendor_raw))
    with pytest.raises(ArturiaPresetError, match="prior Pazo Arturia preset"):
        create_arturia_preset("Mini V4", tmp_path / "copy.vstpreset", "Nope", {"cutoff": 0.5}, source_path=third_party)

    # Rejects bad suffix, bad names, and writing inside Arturia library
    with pytest.raises(ArturiaPresetError, match=r"\.vstpreset"):
        create_arturia_preset("Mini V4", tmp_path / "bad.fxp", "Bad", {"cutoff": 0.5})
    for bad_name in ("", "   ", "bad\nname", "a" * 129):
        with pytest.raises(ArturiaPresetError, match="Preset name"):
            create_arturia_preset("Mini V4", tmp_path / "n.vstpreset", bad_name, {"cutoff": 0.5})
    with pytest.raises(ArturiaPresetError, match="outside the installed Arturia library"):
        create_arturia_preset("Mini V4", root / "Mini V4/user.vstpreset", "Unsafe", {"cutoff": 0.5})
    with pytest.raises(ArturiaPresetError, match="outside the installed Arturia library"):
        create_arturia_preset("Mini V4", arturia_dir / "user.vstpreset", "Unsafe", {"cutoff": 0.5})

    # Non-Default init file is rejected
    init.write_bytes(_fake_archive("Mini V4", name="NotDefault"))
    with pytest.raises(ArturiaPresetError, match="expected Default"):
        create_arturia_preset("Mini V4", tmp_path / "fail.vstpreset", "Fail", {"cutoff": 0.5})
    assert not (tmp_path / "fail.vstpreset").exists()


def test_platform_and_audio_failure_handling(tmp_path, monkeypatch):
    # Non-macOS platform
    _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    monkeypatch.setattr("pazo.arturia_author.normalize_platform", lambda *a, **k: "linux")
    with pytest.raises(ArturiaPresetError, match="macOS and Windows only"):
        create_arturia_preset("Mini V4", tmp_path / "lin.vstpreset", "Linux", {"cutoff": 0.5})

    # Host fails to preserve parameter or changes class ID
    _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    monkeypatch.setattr("pazo.arturia_author._roundtrip", lambda b, comp, cont: ("0" * 32, comp, cont))
    # First roundtrip returns "0"*32; simulate mismatch on second roundtrip
    calls = {"n": 0}
    def _flip_cid(b, comp, cont):
        calls["n"] += 1
        return (_FAKE_CID if calls["n"] == 1 else "0" * 32, comp, cont)
    monkeypatch.setattr("pazo.arturia_author._roundtrip", _flip_cid)
    with pytest.raises(ArturiaPresetError, match="class ID changed"):
        create_arturia_preset("Mini V4", tmp_path / "cid.vstpreset", "CID", {"cutoff": 0.5})
    assert not (tmp_path / "cid.vstpreset").exists()


def test_au_unavailable_and_silent_render(tmp_path, monkeypatch):
    import pazo.arturia_author as aa

    _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    # Restore real _validate_audio and mock run_au_render_batch
    monkeypatch.undo()
    arturia_dir = tmp_path / "Arturia"
    root = arturia_dir / "Presets"
    vst3_dir = tmp_path / "VST3"
    monkeypatch.setattr(aa, "normalize_platform", lambda *a, **k: "darwin")
    monkeypatch.setattr(aa, "arturia_preset_root", lambda *a, **k: root)
    monkeypatch.setattr(aa, "default_vst3_dirs", lambda *a, **k: [vst3_dir])
    monkeypatch.setattr(aa, "_roundtrip", lambda b, comp, cont: (_FAKE_CID, comp, cont))

    # Unavailable AU -> succeeds with status="unavailable"
    def _unavail(*a, **k):
        raise AuUnavailableError("Mini V4 AU component not installed.")

    monkeypatch.setattr(aa, "run_au_render_batch", _unavail)
    out = tmp_path / "no_au.vstpreset"
    res = create_arturia_preset("Mini V4", out, "No AU", {"cutoff": 0.5})
    assert res["ok"] is True
    assert res["audio"]["status"] == "unavailable"
    assert out.is_file()

    # Silent render -> fails and does not create output file
    monkeypatch.setattr(aa, "run_au_render_batch", lambda *a, **k: [(np.zeros(1024), np.zeros(1024), 48000)])
    silent_out = tmp_path / "silent.vstpreset"
    with pytest.raises(ArturiaPresetError, match="silent"):
        create_arturia_preset("Mini V4", silent_out, "Silent", {"cutoff": 0.5})
    assert not silent_out.exists()

    # AU render error -> fails and does not create output file
    def _boom(*a, **k):
        raise AuRenderError("AU parameter 17 did not restore")

    monkeypatch.setattr(aa, "run_au_render_batch", _boom)
    err_out = tmp_path / "err.vstpreset"
    with pytest.raises(ArturiaPresetError, match="AU validation failed"):
        create_arturia_preset("Mini V4", err_out, "Err", {"cutoff": 0.5})
    assert not err_out.exists()


def test_mcp_and_cli_arturia_tools(tmp_path, monkeypatch, capsys):
    _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Jun-6 V")
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))

    # MCP parameter list & format guide
    params_res = tool_list_arturia_parameters("Jun-6 V")
    assert params_res["ok"] is True
    assert "pulse_width" in params_res["parameters"]
    assert tool_list_arturia_parameters("Unknown")["ok"] is False

    guide = tool_format_guide("arturia")
    assert guide["ok"] is True
    assert "Mini V4" in guide["content"]
    assert "MiniFreak V" in guide["content"]

    # MCP create & describe with workspace-relative path
    created = tool_create_arturia_preset("Jun-6 V", "presets/juno-pad.vstpreset", "Velvet Juno", {"cutoff": 0.44, "saw": 1.0})
    assert created["ok"] is True
    described = tool_describe_arturia_preset("Jun-6 V", "presets/juno-pad.vstpreset")
    assert described["ok"] is True
    assert described["name"] == "Velvet Juno"
    assert described["parameters"]["cutoff"] == pytest.approx(0.44)

    # CLI params, create, describe, and error path
    assert cli_main(["arturia", "params", "Jun-6 V"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    cli_out = tmp_path / "cli-juno.vstpreset"
    assert cli_main(["arturia", "create", "Jun-6 V", str(cli_out), "--name", "CLI Juno", "--params", '{"cutoff": 0.6}']) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert cli_main(["arturia", "describe", "Jun-6 V", str(cli_out)]) == 0
    cli_desc = json.loads(capsys.readouterr().out)
    assert cli_desc["ok"] is True and cli_desc["name"] == "CLI Juno"

    assert cli_main(["arturia", "create", "Jun-6 V", str(cli_out), "--name", "Dup", "--params", '{"cutoff": 0.6}']) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


def _seed_fake_catalog_db(root: Path, rows: list[tuple[int, str, str, str, int]]) -> None:
    import sqlite3

    db = sqlite3.connect(root / "db.db3")
    db.executescript(
        """
        CREATE TABLE Instruments (key_id INTEGER PRIMARY KEY, category_id INTEGER);
        CREATE TABLE Types_V2 (key_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE Subtypes_V2 (key_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE Packs (key_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE Characteristics (key_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE Preset_Characteristics (preset_key INTEGER, characteristic_key INTEGER);
        CREATE TABLE Preset_Id (
            key_id INTEGER PRIMARY KEY, name TEXT, file_path TEXT, instrument_version TEXT,
            favorite INTEGER, rating INTEGER, hide_in_browser INTEGER,
            instrument_key INTEGER, type_v2 INTEGER, subtype_v2 INTEGER, pack INTEGER
        );
        INSERT INTO Instruments VALUES (1, 1);
        INSERT INTO Types_V2 VALUES (1, 'Bass');
        INSERT INTO Subtypes_V2 VALUES (1, 'Classic');
        INSERT INTO Packs VALUES (1, 'Factory'), (2, 'User');
        """
    )
    for preset_id, name, path, pack_name, hidden in rows:
        pack_id = 1 if pack_name == "Factory" else 2
        db.execute(
            "INSERT INTO Preset_Id VALUES (?, ?, ?, '4.0.4.6366', 0, 0, ?, 1, 1, 1, ?)",
            (preset_id, name, path, hidden, pack_id),
        )
    db.commit()
    db.close()


def test_export_arturia_preset_preserves_metadata_and_guards(tmp_path, monkeypatch, capsys):
    arturia_dir, root, _bundle, _init = _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))

    fac_file = root / "Mini V4/Factory/Factory/Funk Bass"
    fac_file.write_bytes(_fake_archive("Mini V4", name="Funk Bass", pack="Factory", author="Arturia"))
    dup_file = root / "Mini V4/User/User/Funk Bass"
    dup_file.parent.mkdir(parents=True, exist_ok=True)
    dup_file.write_bytes(_fake_archive("Mini V4", name="Funk Bass", pack="User", author="Musician"))
    hidden_file = root / "Mini V4/Factory/Factory/Hidden Patch"
    hidden_file.write_bytes(_fake_archive("Mini V4", name="Hidden Patch", pack="Factory", author="Arturia"))
    _seed_fake_catalog_db(
        root,
        [
            (101, "Funk Bass", str(fac_file), "Factory", 0),
            (102, "Funk Bass", str(dup_file), "User", 0),
            (103, "Hidden Patch", str(hidden_file), "Factory", 1),
        ],
    )

    # Ambiguous preset_name fails with IDs; preset_id succeeds and keeps vendor metadata untouched
    with pytest.raises(ArturiaPresetError, match="Multiple catalog presets"):
        export_arturia_preset("Mini V4", tmp_path / "ambig.vstpreset", preset_name="Funk Bass")

    out = tmp_path / "exported.vstpreset"
    res = export_arturia_preset("Mini V4", out, preset_id=101)
    assert res["ok"] is True
    assert res["source_preset_id"] == 101
    assert res["name"] == "Funk Bass"
    assert res["license_status"] == "unchecked"

    # Vendor author is preserved (never stamped Valongo Audio), so create_arturia_preset rejects it as edit source
    desc = describe_arturia_preset("Mini V4", out)
    assert desc["name"] == "Funk Bass"
    assert desc["author"] == "Arturia"
    with pytest.raises(ArturiaPresetError, match="prior Pazo Arturia preset"):
        create_arturia_preset("Mini V4", tmp_path / "edit.vstpreset", "Nope", {"cutoff": 0.5}, source_path=out)

    # Hidden presets and arbitrary external files are rejected
    with pytest.raises(ArturiaPresetError, match="No visible catalog preset"):
        export_arturia_preset("Mini V4", tmp_path / "hid.vstpreset", preset_id=103)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"secret")
    with pytest.raises(ArturiaPresetError, match="No visible catalog preset"):
        export_arturia_preset("Mini V4", tmp_path / "out.vstpreset", preset_path=outside)
    with pytest.raises(ArturiaPresetError, match="outside the installed Arturia library"):
        export_arturia_preset("Mini V4", arturia_dir / "bad.vstpreset", preset_id=101)
    with pytest.raises(ArturiaPresetError, match="already exists"):
        export_arturia_preset("Mini V4", out, preset_id=101)

    # MCP & CLI wrappers
    mcp_res = tool_export_arturia_preset("Mini V4", "exports/user-funk.vstpreset", preset_id=102)
    assert mcp_res["ok"] is True
    assert mcp_res["origin"] == "user"

    cli_out = tmp_path / "cli-export.vstpreset"
    assert cli_main(["arturia", "export", "Mini V4", str(cli_out), "--id", "101"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_windows_authoring_and_export(tmp_path, monkeypatch):
    import pazo.arturia_author as aa

    real_validate_audio = aa._validate_audio
    arturia_dir, root, bundle, _init = _seed_fake_arturia_env(tmp_path, monkeypatch, instrument="Mini V4")
    monkeypatch.setattr(aa, "normalize_platform", lambda *a, **k: "win32")
    monkeypatch.setattr(aa, "_validate_audio", real_validate_audio)
    monkeypatch.setattr(aa, "run_au_render_batch", lambda *a, **k: pytest.fail("rendered an Audio Unit"))
    monkeypatch.setattr("pazo.arturia_catalog._read_windows_pe_version_info",
                        lambda binary: ("Arturia", AUTHORING_VERSIONS["Mini V4"]))
    dll = bundle / "Contents/x86_64-win" / bundle.name
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"MZ")
    factory = root / "Mini V4/Factory/Factory/Funk Bass"
    factory.write_bytes(_fake_archive("Mini V4", name="Funk Bass", pack="Factory", author="Arturia"))
    _seed_fake_catalog_db(root, [(101, "Funk Bass", factory.as_posix(), "Factory", 0)])

    out = tmp_path / "win.vstpreset"
    created = create_arturia_preset("Mini V4", out, "Windows Bass", {"cutoff": 0.5})
    assert created["ok"] and created["format"] == "vstpreset" and out.is_file()
    assert created["audio"] == {"status": "unavailable", "reason": "Offline AU audio validation is macOS-only"}
    exported = export_arturia_preset("Mini V4", tmp_path / "catalog.vstpreset", preset_id=101)
    assert exported["ok"] and exported["origin"] == "factory"
    with pytest.raises(ArturiaPresetError, match="outside the installed Arturia library"):
        create_arturia_preset("Mini V4", arturia_dir / "bad.vstpreset", "Bad", {"cutoff": 0.5})

    # An Audio Unit preset is refused before any plug-in runs.
    monkeypatch.setattr(aa, "_roundtrip", lambda *a: pytest.fail("started the VST3 host"))
    with pytest.raises(ArturiaPresetError, match="use a .vstpreset"):
        create_arturia_preset("Mini V4", tmp_path / "no.aupreset", "No", {"cutoff": 0.5})
    with pytest.raises(ArturiaPresetError, match="use a .vstpreset"):
        export_arturia_preset("Mini V4", tmp_path / "no.aupreset", preset_id=101)


def test_real_installed_arturia_catalog_export(tmp_path):
    if normalize_platform() != "darwin":
        pytest.skip("macOS only")
    root = arturia_preset_root()
    if root is None or not (root / "db.db3").is_file():
        pytest.skip("Arturia catalog not installed")
    bundles = arturia_vst3_bundles(default_vst3_dirs())
    if "Jup-8 V4" not in bundles:
        pytest.skip("Jup-8 V4 not installed")
    from pazo.arturia_catalog import read_arturia_catalog

    cat = read_arturia_catalog()
    preset = next((p for p in cat.presets if p["instrument"] == "Jup-8 V4" and p["name"] != "Default"), None)
    if preset is None:
        pytest.skip("No visible Jup-8 V4 preset found")
    out = tmp_path / "jup8-export.vstpreset"
    res = export_arturia_preset("Jup-8 V4", out, preset_id=preset["id"])
    assert res["ok"] is True
    assert res["state_verified"] is True
    assert res["name"] == preset["name"]
    assert out.is_file()
    cid, comp, cont = _unpack_preset(out.read_bytes())
    assert cid == res["class_id"]
    assert comp and cont


def _installed_verified_model(instrument: str) -> bool:
    if normalize_platform() != "darwin":
        return False
    root = arturia_preset_root()
    if root is None or not (root / instrument / "Factory/Factory/Default").is_file():
        return False
    bundle = arturia_vst3_bundles(default_vst3_dirs()).get(instrument)
    return bundle is not None and bundle["version"] == AUTHORING_VERSIONS[instrument]


@pytest.mark.parametrize(
    ("instrument", "create_params", "edit_params"),
    [
        (
            "Mini V4",
            {"osc1_waveform": 0.4, "osc1_level": 0.8, "osc2_level": 0.25, "osc2_detune": 0.52, "feedback": 0.2, "glide": 0.15, "vintage": 0.35, "cutoff": 0.52, "resonance": 0.18, "attack": 0.05, "decay": 0.3, "sustain": 0.7},
            {"cutoff": 0.65, "volume": 0.55},
        ),
        (
            "Jun-6 V",
            {"saw": 1.0, "sub": 1.0, "sub_level": 0.5, "hpf_cutoff": 0.2, "chorus_mode": 1/3, "reverb_mix": 0.2, "cutoff": 0.55, "resonance": 0.2, "attack": 0.04, "decay": 0.35, "sustain": 0.65, "release": 0.25},
            {"cutoff": 0.42, "chorus_mode": 2/3},
        ),
        (
            "Prophet-5 V",
            {"osc1_saw": 1.0, "osc1_level": 0.75, "osc2_square": 1.0, "osc2_level": 0.4, "osc2_fine": 0.53, "filter_keytrack": 1.0, "vintage": 0.25, "cutoff": 0.58, "resonance": 0.15, "attack": 0.06, "decay": 0.3, "sustain": 0.7, "release": 0.25},
            {"resonance": 0.3, "glide": 0.2},
        ),
        (
            "MiniFreak V",
            {"osc1_type": 0.0, "osc1_level": 0.8, "osc2_level": 0.3, "glide": 0.15, "unison_spread": 0.25, "volume": 0.75, "cutoff": 0.6, "resonance": 0.15, "attack": 0.05, "decay": 0.3, "sustain": 0.7, "release": 0.25},
            {"cutoff": 0.45, "lfo1_rate": 0.4},
        ),
        (
            "Jup-8 V4",
            {"osc1_waveform": 2/3, "osc2_waveform": 1/3, "osc_mix": 0.5, "hpf_cutoff": 0.15, "cutoff": 0.55, "resonance": 0.2, "filter_slope": 1.0, "attack": 0.05, "decay": 0.35, "sustain": 0.7, "release": 0.3, "pan_spread": 0.4},
            {"cutoff": 0.42, "resonance": 0.32},
        ),
        (
            "OP-Xa V",
            {"osc1_level": 0.85, "osc2_level": 0.65, "osc2_detune": 0.53, "cutoff": 0.52, "resonance": 0.2, "filter_env_amount": 0.35, "spread": 0.4, "attack": 0.06, "decay": 0.35, "sustain": 0.7, "release": 0.3},
            {"cutoff": 0.64, "voice_detune": 0.25},
        ),
        (
            "CS-80 V4",
            {"vco1_saw": 1.0, "vco2_square": 1.0, "layer_mix": 0.5, "cutoff": 0.58, "resonance": 0.2, "brilliance": 0.55, "vca1_level": 0.85, "attack": 0.08, "decay": 0.35, "sustain": 0.75, "release": 0.35, "chorus": 1.0, "glide": 0.15},
            {"cutoff": 0.44, "brilliance": 0.48},
        ),
        (
            "KORG MS-20 V",
            {"osc1_waveform": 1/3, "osc1_level": 0.85, "osc2_level": 0.45, "osc2_pitch": 0.52, "cutoff": 0.54, "resonance": 0.28, "hpf_cutoff": 0.12, "attack": 0.04, "decay": 0.3, "sustain": 0.7, "release": 0.2, "glide": 0.12},
            {"cutoff": 0.4, "resonance": 0.42},
        ),
        (
            "Acid V",
            {"waveform": 0.0, "cutoff": 0.5, "resonance": 0.45, "env_mod": 0.4, "decay": 0.45, "accent": 0.35, "sub_level": 0.25, "drive": 0.3, "distortion_mix": 0.35, "bass_boost": 0.6},
            {"cutoff": 0.38, "resonance": 0.62},
        ),
        (
            "SEM V3",
            {"osc1_waveform": 0.25, "osc1_level": 0.8, "osc2_level": 0.5, "osc2_fine": 0.53, "sub_level": 0.3, "cutoff": 0.56, "resonance": 0.22, "filter_mode": 0.15, "attack": 0.05, "decay": 0.35, "sustain": 0.7, "drive": 0.25, "vintage": 0.3},
            {"cutoff": 0.42, "filter_mode": 0.35},
        ),
    ],
)
def test_real_installed_arturia_roundtrip(tmp_path, instrument, create_params, edit_params):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} {AUTHORING_VERSIONS[instrument]} not installed on macOS")

    created_path = tmp_path / f"{instrument.replace(' ', '_')}.vstpreset"
    res = create_arturia_preset(instrument, created_path, f"Roundtrip {instrument}", create_params)
    assert res["ok"] is True
    assert res["state_verified"] is True
    assert res["author"] == "Valongo Audio"
    assert res["audio"]["status"] == "ok"
    assert res["audio"]["rms"] > 1e-5
    assert res["audio"]["parameters_verified"] == len(create_params)

    desc = describe_arturia_preset(instrument, created_path)
    assert desc["name"] == f"Roundtrip {instrument}"
    assert desc["author"] == "Valongo Audio"
    for k, v in create_params.items():
        assert desc["parameters"][k] == pytest.approx(v, abs=1e-4)

    edited_path = tmp_path / f"{instrument.replace(' ', '_')}_edited.vstpreset"
    res_edit = create_arturia_preset(
        instrument, edited_path, f"Roundtrip {instrument} Edited", edit_params, source_path=created_path
    )
    assert res_edit["ok"] is True
    assert res_edit["audio"]["status"] == "ok"
    desc_edit = describe_arturia_preset(instrument, edited_path)
    for k, v in {**create_params, **edit_params}.items():
        assert desc_edit["parameters"][k] == pytest.approx(v, abs=1e-4)


def _spectral_centroid(mono: np.ndarray, sr: int) -> float:
    if float(np.sqrt(np.mean(mono * mono))) < 1e-6:
        return 0.0
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    freqs = np.fft.rfftfreq(len(mono), 1.0 / sr)
    total = float(np.sum(spec))
    return float(np.sum(freqs * spec) / total) if total > 0 else 0.0


@pytest.mark.parametrize(
    ("instrument", "create_params", "edit_params", "checks"),
    [
        (
            "Mini V4",
            {"cutoff": 0.42, "resonance": 0.25},
            {"cutoff": 0.50, "resonance": 0.22},
            ((74, "rms_or_centroid"), (71, "centroid")),
        ),
        (
            "SEM V3",
            {"cutoff": 0.45, "resonance": 0.25},
            {"cutoff": 0.50, "resonance": 0.22},
            ((74, "centroid"), (71, "centroid"), (77, "centroid"), (1, "centroid")),
        ),
        (
            "OP-Xa V",
            {"cutoff": 0.42, "resonance": 0.25},
            {"cutoff": 0.50, "resonance": 0.22},
            ((74, "centroid"), (71, "centroid"), (1, "centroid")),
        ),
        (
            "Prophet-5 V",
            {"cutoff": 0.42, "resonance": 0.25},
            {"cutoff": 0.50, "resonance": 0.22},
            ((74, "centroid"), (71, "centroid"), (1, "centroid")),
        ),
    ],
)
def test_real_installed_arturia_live_expression(tmp_path, instrument, create_params, edit_params, checks):
    if not _installed_verified_model(instrument):
        pytest.skip(f"Verified {instrument} {AUTHORING_VERSIONS[instrument]} not installed on macOS")

    p1 = tmp_path / f"{instrument.replace(' ', '_')}_expr1.vstpreset"
    p2 = tmp_path / f"{instrument.replace(' ', '_')}_expr2.vstpreset"
    create_arturia_preset(instrument, p1, f"Expr {instrument} 1", create_params)
    create_arturia_preset(instrument, p2, f"Expr {instrument} 2", edit_params, source_path=p1)
    _, comp, _ = _unpack_preset(p2.read_bytes())

    jobs = []
    for cc, _ in checks:
        for val in (0, 127):
            jobs.append(
                {
                    "state_bytes": comp,
                    # The CC waits 100 ms: sent at 10 ms it sometimes lands before the plug-in has loaded the state.
                    "events": [(0.10, 0xB0, cc, val), (0.15, 0x90, 48, 100), (0.55, 0x80, 48, 0)],
                    "total_s": 0.7,
                }
            )
    renders = run_au_render_batch("arturia", jobs, arturia_component=(instrument, ADAPTERS[instrument].au_subtype))
    for idx, (cc, mode) in enumerate(checks):
        m0, _, sr = renders[2 * idx]
        m1, _, _ = renders[2 * idx + 1]
        c0, c1 = _spectral_centroid(m0, sr), _spectral_centroid(m1, sr)
        r0, r1 = float(np.sqrt(np.mean(m0 * m0))), float(np.sqrt(np.mean(m1 * m1)))
        if mode == "rms_or_centroid":
            assert (r1 > r0 * 2.0) or (c1 > c0 + 100.0), f"{instrument} CC {cc} did not audibly sweep: c={c0:.0f}->{c1:.0f}, r={r0:.4f}->{r1:.4f}"
        else:
            assert c1 > c0 + 25.0, f"{instrument} CC {cc} did not audibly sweep: c={c0:.0f}->{c1:.0f}"
