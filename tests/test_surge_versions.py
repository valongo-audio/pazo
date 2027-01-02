"""Regression coverage for both Surge XT authoring profiles and native FX data."""

from __future__ import annotations

import base64
import json
import plistlib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from synth_sketch import surge_sketch

from pazo import surge_version
from pazo.au_render import (
    AuUnavailableError,
    check_surge_au_revision,
    prepare_surge_au_state,
)
from pazo.builders.surge_state import build_surge_clap_preset, validate_surge_patch
from pazo.mcp_server import tool_create_surge_preset, tool_list_surge_parameters
from pazo.state_packers import (
    pack_surge_fxp,
    unpack_surge_fxp_parts,
    unpack_surge_sub3_parts,
    unpack_vst3_preset_raw,
)
from pazo.surge_author import create_surge_preset, edit_surge_preset
from pazo.vst_export import export_preset_to_vstpreset


def _bundle(path: Path, version: str | None) -> Path:
    (path / "Contents").mkdir(parents=True)
    if version:
        (path / "Contents/Info.plist").write_bytes(
            plistlib.dumps({"CFBundleShortVersionString": version})
        )
    return path


@pytest.mark.parametrize(
    "versions,expected",
    [
        (("1.3.4", "1.3.4"), 22),
        (("1.4.2", "1.4.2"), 32),
        (("1.4.2", "1.3.4"), 22),
        (("1.4.2", None), 22),
        (("1.4.1", "1.4.1"), 22),
    ],
)
def test_detection_and_mcp_creation_use_common_profile(
    tmp_path, monkeypatch, versions, expected
):
    vst = _bundle(tmp_path / "Surge XT.vst3", versions[0])
    au = _bundle(tmp_path / "Surge XT.component", versions[1])
    monkeypatch.setattr(
        surge_version, "get_plugin_checks", lambda *a, **k: [("Surge XT VST3", [vst])]
    )
    monkeypatch.setattr(
        surge_version,
        "get_au_component_checks",
        lambda *a, **k: [("Surge XT AU", [au])],
    )
    assert surge_version.surge_installation()["patch_revision"] == expected
    catalog = tool_list_surge_parameters()
    assert catalog["surge"]["patch_revision"] == expected
    assert ("xpander" in catalog["filter_types"]) == (expected == 32)
    assert ("convolution" in catalog["fx_types"]) == (expected == 32)
    assert catalog["formula_modulators"]["outputs"] == (16 if expected == 32 else 8)
    # The lower-level writer and the MCP use the same detection, even in a mixed installation.
    path = tmp_path / "Test.fxp"
    response = tool_create_surge_preset(
        str(path), "Test", "bass", **surge_sketch("bass")
    )
    assert response["ok"], response
    xml, _, _ = unpack_surge_fxp_parts(path.read_bytes())
    assert ET.fromstring(xml).attrib["revision"] == str(expected)


def test_moduleinfo_and_missing_installations(tmp_path, monkeypatch):
    bundle = tmp_path / "Surge XT.vst3"
    resource = bundle / "Contents/Resources"
    resource.mkdir(parents=True)
    (resource / "moduleinfo.json").write_text(json.dumps({"Version": "1.4.2.0"}))
    assert surge_version.read_surge_version(bundle, platform_name="linux") == "1.4.2"
    assert surge_version.read_surge_version(bundle, platform_name="win32") == "1.4.2"
    monkeypatch.setattr(surge_version, "get_plugin_checks", lambda *a, **k: [])
    monkeypatch.setattr(surge_version, "get_au_component_checks", lambda *a, **k: [])
    result = surge_version.surge_installation()
    assert result["version"] is None and result["patch_revision"] == 22


def test_new_features_are_version_gated_and_edit_keeps_revision(tmp_path):
    legacy = tmp_path / "Portable.fxp"
    sketch = surge_sketch("pad")
    create_surge_preset(legacy, "Portable", "pad", target_version="1.3.4", **sketch)
    before = legacy.read_bytes()
    with pytest.raises(ValueError, match="filter type"):
        edit_surge_preset(legacy, params={"filter1_type": "xpander"})
    with pytest.raises(ValueError, match="FX type"):
        edit_surge_preset(legacy, fx={"a1": {"type": "floaty_delay"}})
    with pytest.raises(ValueError, match="1.4.2"):
        edit_surge_preset(
            legacy,
            params={
                "osc1_type": "modern",
                "osc1_param0": {"value": 0.6, "enabled": False},
            },
        )
    assert legacy.read_bytes() == before
    edited = edit_surge_preset(legacy, params={"filter1_cutoff_hz": 2000})
    assert edited["patch_revision"] == 22
    # Surge XT 1.3.4 itself resaves the portable input at revision 24.
    xml, tables, trailing = unpack_surge_fxp_parts(legacy.read_bytes())
    native = ET.fromstring(xml)
    native.set("revision", "24")
    legacy.write_bytes(
        pack_surge_fxp(
            ET.tostring(native, encoding="unicode"),
            "Portable",
            tables,
            trailing=trailing,
        )
    )
    assert (
        edit_surge_preset(legacy, params={"filter1_cutoff_hz": 2500})["patch_revision"]
        == 24
    )

    modern = tmp_path / "Modern.fxp"
    sketch["params"].update(
        osc1_type="modern",
        osc1_param0={"value": 0.5, "enabled": False},
        osc1_param2={"value": 0.25, "sub_octaves": 2, "third_wave": "sine"},
        filter1_type="xpander",
        filter1_subtype=14,
    )
    create_surge_preset(modern, "Modern", "pad", target_version="1.4.2", **sketch)
    root = ET.fromstring(unpack_surge_fxp_parts(modern.read_bytes())[0])
    assert root.get("revision") == "32"
    assert root.find("parameters/a_filter1_subtype").get("value") == "14"
    assert root.find("parameters/a_osc1_param0").get("deactivated") == "1"
    assert (
        int(root.find("parameters/a_osc1_param2").get("deform_type")) == 1024 | 4096 | 2
    )
    assert (
        edit_surge_preset(modern, params={"filter1_cutoff_hz": 2000})["patch_revision"]
        == 32
    )


def test_wavetable_and_formula_version_specific_state(tmp_path):
    script = "function generate(wt) local out = {} for i=1,wt.sample_count do out[i] = math.sin((i-1)*6.28318530718/wt.sample_count) end return out end"
    formula = "function process(state) state.output = math.sin(state.phase * 6.28) return state end"
    for version, revision, index in (("1.3.4", 22, 7), ("1.4.2", 32, 15)):
        sketch = surge_sketch("pad")
        sketch["params"].pop("osc1_type", None)
        table = {
            "name": "Original Table",
            "frame_size": 64,
            "frames": [{"shape": "sine"}, {"shape": "saw"}],
        }
        if revision == 32:
            table["lua_script"] = script
        path = tmp_path / f"Table-{version}.fxp"
        sketch["modulations"].append(
            {
                "source": "lfo3",
                "source_index": index,
                "destination": "filter1_cutoff",
                "depth": 0.1,
            }
        )
        create_surge_preset(
            path,
            "Table",
            "pad",
            target_version=version,
            wavetables={"1": table},
            formulae={"lfo3": formula},
            **sketch,
        )
        xml, wts, _ = unpack_surge_fxp_parts(path.read_bytes())
        root = ET.fromstring(xml)
        assert validate_surge_patch(root, role="pad", wavetables=wts) == []
        assert root.find("parameters/a_lfo2_shape").get("value") == "9"
        assert (
            base64.b64decode(root.find("formulae/formula").get("formula")).decode()
            == formula
        )
        assert (
            root.find(
                f"parameters/a_filter1_cutoff/modrouting[@source_index='{index}']"
            )
            is not None
        )
        if revision == 32:
            assert root.find("parameters/a_osc1_param0").get("deform_type") == "1"
            extra = root.find("extraoscdata/osc_extra_sc0_osc0")
            assert base64.b64decode(extra.get("wavetable_script")).decode() == script
            assert (
                edit_surge_preset(path, wavetables={"1": "sine"})["patch_revision"]
                == 32
            )
            after = ET.fromstring(unpack_surge_fxp_parts(path.read_bytes())[0])
            assert (
                "wavetable_script"
                not in after.find("extraoscdata/osc_extra_sc0_osc0").attrib
            )
        else:
            with pytest.raises(ValueError, match="output index"):
                edit_surge_preset(
                    path,
                    modulations=[
                        {
                            "source": "lfo3",
                            "source_index": 8,
                            "destination": "filter1_cutoff",
                            "depth": 0.1,
                        }
                    ],
                )


def test_convolution_payload_preserved_across_edits_and_exports(tmp_path, monkeypatch):
    path = tmp_path / "Convolution.fxp"
    create_surge_preset(
        path,
        "Room",
        "pad",
        target_version="1.4.2",
        **surge_sketch("pad"),
        fx={
            "g1": {
                "type": "convolution",
                "ir": {"name": "Room", "duration_s": 0.05, "seed": 2},
            }
        },
    )
    xml, _, payload = unpack_surge_fxp_parts(path.read_bytes())
    assert payload.startswith(b"\x28\xb5\x2f\xfd")
    assert int(ET.fromstring(xml).find("serialization").get("absSize")) == len(payload)
    edit_surge_preset(path, fx={"g1": {"type": "convolution", "params": {"p8": 0.1}}})
    assert unpack_surge_fxp_parts(path.read_bytes())[2] == payload
    # Opaque native data must survive all conversions, including AU render preparation.
    monkeypatch.setattr("pazo.au_render.surge_au_version", lambda **kw: "1.4.2")
    assert unpack_surge_sub3_parts(prepare_surge_au_state(path))[2] == payload
    _, clap = build_surge_clap_preset(path)
    assert (
        unpack_surge_sub3_parts(clap[8 + int.from_bytes(clap[4:8], "big") :])[2]
        == payload
    )
    vst = tmp_path / "Room.vstpreset"
    export_preset_to_vstpreset("surge", path, vst)
    _, state = unpack_vst3_preset_raw(vst.read_bytes())
    assert unpack_surge_sub3_parts(state)[2].startswith(payload)
    edit_surge_preset(
        path, fx={"g1": {"type": "convolution", "ir": {"duration_s": 0.05, "seed": 3}}}
    )
    assert unpack_surge_fxp_parts(path.read_bytes())[2] != payload

    # The version check runs before handing an unsupported revision to the AU.
    monkeypatch.setattr("pazo.au_render.surge_au_version", lambda **kw: "1.3.4")
    check_surge_au_revision(22, platform_name="darwin")
    check_surge_au_revision(24, platform_name="darwin")
    with pytest.raises(AuUnavailableError, match="1.3.4"):
        check_surge_au_revision(32, platform_name="darwin")


@pytest.mark.parametrize("version", ["1.3.4", "1.4.2"])
def test_effect_catalog_and_unity_lfo_defaults(tmp_path, version):
    info = tool_list_surge_parameters(version)
    for effect in info["fx_types"]:
        result = tool_list_surge_parameters(version, effect=effect)
        assert result["ok"]
        rows = result["parameters"]
        if effect != "off":
            assert rows and all(row["min_raw"] <= row["max_raw"] and row["unit"] for row in rows.values())
    delay = tool_list_surge_parameters(version, effect="delay")["parameters"]
    assert "p9" not in delay
    assert delay["p7"]["max_raw"] == 2
    assert delay["p10"]["name"] == "Mix"
    assert tool_list_surge_parameters(version, effect="convolution")["ok"] == (version == "1.4.2")
    for role in ("bass", "melody", "arpeggio", "chords", "pad"):
        path = tmp_path / f"{role}.fxp"
        create_surge_preset(path, role, role, target_version=version, **surge_sketch(role))
        xml, _, _ = unpack_surge_fxp_parts(path.read_bytes())
        root = ET.fromstring(xml)
        assert float(root.find("parameters/a_lfo0_magnitude").get("value")) == 1
        assert int(root.find("parameters/a_fb_config").get("value")) == (0 if role in ("bass", "melody") else 7)
        edit_surge_preset(path, params={"lfo1_amp": 0, "filter_config": 0})
        xml, _, _ = unpack_surge_fxp_parts(path.read_bytes())
        root = ET.fromstring(xml)
        assert float(root.find("parameters/a_lfo0_magnitude").get("value")) == 0
        assert root.find("parameters/a_fb_config").get("value") == "0"
