"""`export_vstpreset` / `pazo vst-preset`: existing Vital, Surge XT and Reza presets as `.vstpreset`."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path


from pazo import cli
from pazo.mcp_server import tool_export_vstpreset
from pazo.state_packers import (
    REZA_VST3_ID,
    pack_surge_fxp,
    unpack_surge_vstpreset_full,
    unpack_vital_vstpreset,
    unpack_vst3_preset_raw,
)
from pazo.vst_export import export_preset_to_vstpreset
from test_audio_validation import _minimal_reza_voice_xml


def _reza_xml(path: Path) -> ET.Element:
    class_id, state = unpack_vst3_preset_raw(path.read_bytes())
    assert class_id == REZA_VST3_ID
    return ET.fromstring(state[: state.index(b"</REZA>") + len(b"</REZA>")])


def test_vital_keeps_sound_and_author_without_authoring_rules(tmp_path: Path) -> None:
    preset = {"author": "Someone Else", "settings": {"osc_1_level": 0.3}}
    src = tmp_path / "theirs.vital"
    src.write_text(json.dumps(preset), encoding="utf-8")
    out = tmp_path / "new" / "theirs.vstpreset"
    assert export_preset_to_vstpreset("vital", src, out)["path"] == str(out.resolve())
    assert unpack_vital_vstpreset(out.read_bytes()) == preset
    assert [p.name for p in out.parent.iterdir()] == ["theirs.vstpreset"]


def test_surge_keeps_the_patch(tmp_path: Path) -> None:
    xml = '<patch revision="22"><meta name="A" author="Someone Else"/><parameters/></patch>'
    src = tmp_path / "theirs.fxp"
    src.write_bytes(pack_surge_fxp(xml))
    out = tmp_path / "theirs.vstpreset"
    export_preset_to_vstpreset("surge", src, out)
    assert ET.fromstring(unpack_surge_vstpreset_full(out.read_bytes())[0]).find("meta").get("author") == "Someone Else"


def test_reza_voice_is_wrapped_and_the_kit_converts_too(tmp_path: Path) -> None:
    voice = tmp_path / "kick.rezavoice"
    voice.write_text(_minimal_reza_voice_xml(), encoding="utf-8")
    out = tmp_path / "kick.vstpreset"
    export_preset_to_vstpreset("reza", voice, out)
    kit_xml = _reza_xml(out)
    assert len(kit_xml.findall("VOICE")) == 16

    kit = tmp_path / "kit.rezakit"
    kit.write_text(ET.tostring(kit_xml, encoding="unicode"), encoding="utf-8")
    export_preset_to_vstpreset("reza", kit, tmp_path / "kit.vstpreset")
    voices = [v.attrib for v in _reza_xml(tmp_path / "kit.vstpreset").findall("VOICE")]
    assert [v["midiNote"] for v in voices] == [v.get("midiNote") for v in kit_xml.findall("VOICE")]


def test_refusals_leave_nothing_behind(tmp_path: Path) -> None:
    src = tmp_path / "a.vital"
    src.write_text('{"settings": {}}', encoding="utf-8")
    broken = tmp_path / "b.rezakit"
    broken.write_text("<REZA", encoding="utf-8")
    taken = tmp_path / "taken.vstpreset"
    taken.write_bytes(b"mine")
    out = str(tmp_path / "out.vstpreset")
    for kind, source, output, error in (
        ("arturia", src, out, "export_arturia_preset"),
        ("trado", src, out, "Unsupported kind"),
        ("reza", src, out, "reza exports"),
        ("vital", src, str(tmp_path / "out.vital"), "end with .vstpreset"),
        ("vital", tmp_path / "missing.vital", out, "not found"),
        ("reza", broken, out, ""),
        ("vital", src, str(taken), "Refusing to overwrite"),
    ):
        res = tool_export_vstpreset(kind, str(source), output)
        assert res["ok"] is False and error in res["error"], (kind, res)
    assert taken.read_bytes() == b"mine" and not Path(out).exists()
    assert tool_export_vstpreset("vital", str(src), str(taken), overwrite=True)["ok"]


def test_cli(tmp_path: Path, capsys) -> None:
    src = tmp_path / "a.vital"
    src.write_text('{"settings": {}}', encoding="utf-8")
    args = ["vst-preset", "vital", str(src), str(tmp_path / "a.vstpreset")]
    assert cli.main(args) == 0 and "wrote" in capsys.readouterr().out
    assert cli.main(args) == 1 and "Refusing to overwrite" in capsys.readouterr().out
    assert cli.main([*args, "--overwrite"]) == 0
