"""`save_to_library`: workspace files copied into each plug-in's own library."""

import json
from pathlib import Path

import pytest
from synth_sketch import surge_sketch
from test_audio_validation import _minimal_reza_voice_xml
from test_link import _valid_casal_song, _valid_reza_xml, _valid_trado_song
from test_style_library import _casal_style, _trado_style

from pazo.mcp_server import tool_list_catalog, tool_save_to_library, tool_validate_asset
from pazo.surge_author import create_surge_preset


@pytest.fixture
def place(tmp_path, monkeypatch):
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(workspace))
    monkeypatch.setenv("PAZO_FACTORY_DIR", str(tmp_path / "factory"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr("pazo.paths.normalize_platform", lambda platform_name=None: "darwin")
    return workspace, home / "Library/Application Support/Valongo Audio"


CASES = [
    ("beat.tradosong", _valid_trado_song(), "", "trado-song", "Trado/Songs/beat.tradosong"),
    ("beat.json", _valid_trado_song(), "", "trado-song", "Trado/Songs/beat.tradosong"),
    ("bass.casalsong", _valid_casal_song(), "", "casal-song", "Casal/Songs/bass.casalsong"),
    ("kit.rezakit", _valid_reza_xml(), "", "reza", "Reza/Kits/kit.rezakit"),
    ("kick.rezavoice", _minimal_reza_voice_xml(), "", "reza-voice", "Reza/Voices/kick.rezavoice"),
    ("a.style", _trado_style("my-groove"), "techno", "trado-style", "Trado/Styles/techno/my-groove.style"),
    ("b.style", _casal_style("my-bass"), "funk", "casal-style", "Casal/Styles/funk/my-bass.style"),
    ("c.json", _casal_style("my-lead"), "funk", "casal-style", "Casal/Styles/funk/my-lead.style"),
]


@pytest.mark.parametrize(("name", "content", "folder", "kind", "expected"), CASES, ids=[c[0] for c in CASES])
def test_each_kind_goes_where_its_browser_looks(place, name, content, folder, kind, expected):
    workspace, library = place
    source = workspace / "tune" / name
    source.parent.mkdir()
    source.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    assert tool_validate_asset(str(source))["kind"] == kind

    result = tool_save_to_library(f"tune/{name}", folder)

    assert result["ok"], result
    assert (result["kind"], result["status"], result["path"]) == (kind, "saved", str(library / expected))
    assert result["next"]
    saved = (library / expected).read_text(encoding="utf-8")
    assert (saved == content) if isinstance(content, str) else (json.loads(saved) == content)
    # The absolute path a tool returned works too, and saving again changes nothing.
    assert tool_save_to_library(str(source), folder)["status"] == "already_saved"
    assert [p for p in library.rglob("*") if p.is_file()] == [library / expected]


def test_a_synth_preset_goes_to_the_pazo_bank(place):
    workspace, _ = place
    source = workspace / "pad.fxp"
    assert create_surge_preset(source, "Warm Chords", "chords", **surge_sketch("chords"))["ok"]

    result = tool_save_to_library("pad.fxp", "Chords")

    target = Path.home() / "Documents/Surge XT/Patches/Pazo/Chords/pad.fxp"
    assert result["ok"] and result["path"] == str(target), result
    assert target.read_bytes() == source.read_bytes()
    assert not tool_save_to_library("pad.fxp", "../up")["ok"]


def test_a_different_file_is_replaced_only_with_overwrite(place):
    workspace, library = place
    source = workspace / "kit.rezakit"
    source.write_text(_valid_reza_xml("One"), encoding="utf-8")
    target = Path(tool_save_to_library("kit.rezakit")["path"])
    before = target.read_text(encoding="utf-8")

    source.write_text(_valid_reza_xml("Two"), encoding="utf-8")
    refused = tool_save_to_library("kit.rezakit")
    assert not refused["ok"] and "overwrite=true" in refused["errors"][0]
    assert target.read_text(encoding="utf-8") == before

    assert tool_save_to_library("kit.rezakit", overwrite=True)["status"] == "replaced"
    assert 'kitName="Two"' in target.read_text(encoding="utf-8")
    assert list(target.parent.iterdir()) == [target]
    assert [i["name"] for i in tool_list_catalog("reza_kits")["items"]["reza_kits"]]

    target.unlink()
    target.symlink_to(source)
    assert "regular file" in tool_save_to_library("kit.rezakit", overwrite=True)["errors"][0]


def test_nothing_is_written_for_what_does_not_belong(place, tmp_path):
    workspace, library = place
    (workspace / "bad.rezakit").write_text("<REZA version='1'/>", encoding="utf-8")
    (workspace / "notes.md").write_text("notes", encoding="utf-8")
    (workspace / "beat.tradosong").write_text(json.dumps(_valid_trado_song()), encoding="utf-8")
    (workspace / "groove.style").write_text(json.dumps(_trado_style("groove")), encoding="utf-8")
    outside = tmp_path / "outside.tradosong"
    outside.write_text(json.dumps(_valid_trado_song()), encoding="utf-8")

    assert tool_save_to_library("bad.rezakit")["errors"]
    assert tool_save_to_library("notes.md")["errors"]
    assert "not found" in tool_save_to_library("missing.rezakit")["errors"][0]
    assert "workspace" in tool_save_to_library(str(outside))["errors"][0]
    assert "'..'" in tool_save_to_library("../outside.tradosong")["errors"][0]
    assert "folder does not apply" in tool_save_to_library("beat.tradosong", "techno")["errors"][0]
    assert "instance_channel" in tool_save_to_library("beat.tradosong", instance_channel=3)["errors"][0]
    assert "genre" in tool_save_to_library("groove.style")["errors"][0]
    assert not library.exists()
