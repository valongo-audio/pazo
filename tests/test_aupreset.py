"""Tests for uniform macOS Audio Unit .aupreset export across Vital, Surge XT, Reza, and Arturia."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

import pytest

from pazo import au_render, cli
from pazo.arturia_author import create_arturia_preset, describe_arturia_preset
from pazo.mcp_server import tool_export_aupreset
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset


def test_export_aupreset_rejects_non_macos_and_wrong_suffix(tmp_path: Path) -> None:
    with pytest.raises(au_render.AuUnavailableError):
        au_render.export_aupreset(
            "vital",
            b"{}",
            tmp_path / "test.aupreset",
            preset_name="Test",
            platform_name="linux",
        )
    if sys.platform == "darwin":
        with pytest.raises(ValueError, match="\\.aupreset"):
            au_render.export_aupreset(
                "vital",
                b"{}",
                tmp_path / "test.vital",
                preset_name="Test",
                platform_name="darwin",
            )


def test_tool_export_aupreset_reports_error_without_notice(tmp_path: Path) -> None:
    res = tool_export_aupreset("vital", str(tmp_path / "missing.vital"), str(tmp_path / "out.aupreset"))
    assert res["ok"] is False
    assert "experimental" not in res


def test_mcp_accepts_relative_aupreset_paths(monkeypatch, tmp_path: Path) -> None:
    """MCP tools resolve workspace-relative .aupreset paths instead of rejecting the suffix."""
    from pazo import mcp_server

    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))
    captured: dict[str, object] = {}

    def fake_export(kind, src, out, **kwargs):
        captured.update({"kind": kind, "src": Path(src), "out": Path(out), **kwargs})
        return {"ok": True, "format": "aupreset", "path": str(out)}

    monkeypatch.setattr(au_render, "export_preset_to_aupreset", fake_export)
    res = tool_export_aupreset("vital", "song/presets/lead.vital", "song/presets/lead.aupreset", preset_name="Lead")
    assert res["ok"] is True, res
    assert captured["src"] == (tmp_path / "song/presets/lead.vital").resolve()
    assert captured["out"] == (tmp_path / "song/presets/lead.aupreset").resolve()

    # Inline aupreset_path on create_vital_preset and describe_arturia_preset also accept relative .aupreset
    resolved = mcp_server._resolve_vital_tool_path("song/presets/mini.aupreset")
    assert resolved == (tmp_path / "song/presets/mini.aupreset").resolve()


def test_cli_au_preset_dispatches(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake_export(kind, src, out, **kwargs):
        captured.update({"kind": kind, "src": src, "out": out, **kwargs})
        return {
            "ok": True,
            "path": str(out),
            "manufacturer": "Artu",
            "subtype": "Jun1",
            "preset_folder_hint": "/tmp/Presets",
        }

    monkeypatch.setattr(au_render, "export_preset_to_aupreset", fake_export)
    rc = cli.main(
        [
            "au-preset",
            "arturia",
            str(tmp_path / "in.vstpreset"),
            str(tmp_path / "out.aupreset"),
            "--instrument",
            "Jun-6 V",
            "--name",
            "Warm Juno",
            "--overwrite",
        ]
    )
    assert rc == 0
    assert captured["kind"] == "arturia"
    assert captured["instrument"] == "Jun-6 V"
    assert captured["preset_name"] == "Warm Juno"
    assert captured["overwrite"] is True


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS AU only")
def test_real_au_export_vital_surge_reza_and_arturia(tmp_path: Path) -> None:
    """Exercise real AU export + fresh-subprocess reload for every installed AU family."""
    checked = 0

    if au_render.check_au_availability("vital")[0]:
        vital_src = tmp_path / "warm-bass.vital"
        create_vital_preset(
            vital_src,
            preset_name="Warm Bass",
            role="bass",
            wavetables={"osc_1": "warm_saw"},
            params={"osc_1_on": 1.0, "osc_1_level": 0.75, "filter_1_on": 1.0, "filter_1_cutoff": 62.0},
            modulations=[
                {"source": "mod_wheel", "destination": "filter_1_cutoff", "amount": 0.25},
                {"source": "slide", "destination": "filter_1_resonance", "amount": 0.2},
                {"source": "macro_control_1", "destination": "filter_1_cutoff", "amount": 0.3},
                {"source": "macro_control_2", "destination": "filter_1_resonance", "amount": 0.25},
                {"source": "macro_control_3", "destination": "env_1_decay", "amount": 0.2},
                {"source": "macro_control_4", "destination": "reverb_dry_wet", "amount": 0.2},
            ],
            overwrite=True,
        )
        vital_au = tmp_path / "Warm Bass.aupreset"
        res = au_render.export_preset_to_aupreset("vital", vital_src, vital_au, preset_name="Warm Bass")
        assert res["ok"] is True
        assert res["reload_verified"] is True
        parsed = plistlib.loads(vital_au.read_bytes())
        assert parsed["name"] == "Warm Bass"
        assert "jucePluginState" in parsed
        checked += 1

    if au_render.check_au_availability("surge")[0]:
        surge_src = tmp_path / "glass-pad.fxp"
        create_surge_preset(
            surge_src,
            preset_name="Glass Pad",
            role="pad",
            params={"a_osc1_type": "classic", "filter1_cutoff_hz": 1400.0},
            modulations=[
                {"source": "modwheel", "destination": "a_filter1_cutoff", "depth": 18.0},
                {"source": "timbre", "destination": "a_filter1_resonance", "depth": 0.25},
                {"source": "macro1", "destination": "a_filter1_cutoff", "depth": 20.0},
                {"source": "macro2", "destination": "a_filter1_resonance", "depth": 0.3},
                {"source": "macro3", "destination": "a_env1_release", "depth": 1.0},
                {"source": "macro4", "destination": "a_filter1_cutoff", "depth": 12.0},
            ],
            overwrite=True,
        )
        surge_au = tmp_path / "Glass Pad.aupreset"
        res = au_render.export_preset_to_aupreset("surge", surge_src, surge_au, preset_name="Glass Pad")
        assert res["ok"] is True
        assert res["reload_verified"] is True
        parsed = plistlib.loads(surge_au.read_bytes())
        assert parsed["name"] == "Glass Pad"
        assert "jucePluginState" in parsed
        checked += 1

    reza_kit = Path.home() / "Library/Application Support/Valongo Audio/Reza/Kits/Factory/signature-classics/reza-signature.rezakit"
    if au_render.check_au_availability("reza")[0] and reza_kit.is_file():
        reza_au = tmp_path / "Reza Sig.aupreset"
        res = au_render.export_preset_to_aupreset("reza", reza_kit, reza_au, preset_name="Reza Sig")
        assert res["ok"] is True
        assert res["reload_verified"] is True
        parsed = plistlib.loads(reza_au.read_bytes())
        assert parsed["name"] == "Reza Sig"
        assert "jucePluginState" in parsed
        checked += 1

    if au_render.inspect_au_component("Jun-6 V") is not None:
        juno_au = tmp_path / "Juno Warm.aupreset"
        res = create_arturia_preset(
            "Jun-6 V",
            juno_au,
            "Juno Warm",
            {"cutoff": 0.48, "resonance": 0.22, "chorus_mode": 0.33},
            overwrite=True,
        )
        assert res["ok"] is True
        assert res["format"] == "aupreset"
        assert res["reload_verified"] is True
        parsed = plistlib.loads(juno_au.read_bytes())
        assert parsed["name"] == "Juno Warm"
        assert "Controller State" in parsed
        desc = describe_arturia_preset("Jun-6 V", juno_au)
        assert desc["ok"] is True
        assert desc["format"] == "aupreset"
        assert abs(desc["parameters"]["cutoff"] - 0.48) < 0.01
        checked += 1

    if checked == 0:
        pytest.skip("No supported AU components installed on this Mac")
