"""Unit tests for Pazo local MCP server tools (pazo-mcp)."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from fake_pazo_midi import read_calls, write_fake_pazo_midi
from pazo.paths import casal_songs_dir, reza_kits_dir, trado_kits_dir
from synth_sketch import surge_sketch, vital_sketch
from pazo.mcp_server import (
    tool_compare_preset_audio,
    create_mcp_server,
    reset_live_session_manager,
    tool_apply_live_edit,
    tool_create_surge_preset,
    tool_create_trado_note_map,
    tool_create_vital_preset,
    tool_describe_surge_preset,
    tool_describe_vital_preset,
    tool_doctor,
    tool_edit_surge_preset,
    tool_edit_vital_preset,
    tool_format_guide,
    tool_list_catalog,
    tool_list_surge_parameters,
    tool_list_vital_parameters,
    tool_read_live_session,
    tool_read_workspace_file,
    tool_revert_live_edit,
    tool_validate_asset,
    tool_validate_audio,
    tool_validate_trado_note_map,
    tool_write_workspace_file,
)
from pazo.builders.trado_state import TradoValidationError
from pazo.native_check import check_song_natively

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_wheel_packaged_guides_and_setup(tmp_path):
    pytest.importorskip("hatchling")
    build = subprocess.run(
        [sys.executable, "-m", "hatchling", "build", "-t", "wheel", "-d", str(tmp_path)],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=60,
    )
    assert build.returncode == 0, build.stderr
    wheel, = tmp_path.glob("pazo-*.whl")
    installed = tmp_path / "site-packages"
    with zipfile.ZipFile(wheel) as archive:
        for directory in ("skills", "rules"):
            expected = {
                f"pazo/{file.relative_to(REPO_ROOT).as_posix()}"
                for file in (REPO_ROOT / directory).rglob("*") if file.is_file()
            }
            assert {name for name in archive.namelist() if name.startswith(f"pazo/{directory}/")} == expected
        archive.extractall(installed)

    outside = tmp_path / "outside-checkout"
    outside.mkdir()
    env = os.environ.copy()
    env.pop("PAZO_ROOT", None)
    test = textwrap.dedent("""
        import json
        import os
        import sys
        from pathlib import Path

        installed = Path(sys.argv[1]).resolve()
        sys.path.insert(0, str(installed))
        from pazo.mcp_server import tool_format_guide
        from pazo.setup_env import resolve_repo_root, run_setup

        package_root = installed / "pazo"
        assert resolve_repo_root() == package_root
        assert "Valongo Audio" in (package_root / "rules/AGENTS.md").read_text(encoding="utf-8")
        listing = tool_format_guide("list")["guides"]
        assert set(listing) == {"pazo", "live", "trado", "casal", "reza", "vital", "surge", "arturia"}
        for kind, details in listing.items():
            assert details["bytes"] > 0
            assert tool_format_guide(kind)["ok"], kind

        home = Path.cwd() / "home"
        assert run_setup(home=home, clients="antigravity,opencode", platform_name="linux", env={}) == 0
        linked = home / ".gemini/config/skills"
        assert {path.name for path in linked.iterdir()} == {path.name for path in (package_root / "skills").iterdir()}
        assert (linked / "trado").resolve() == package_root / "skills/trado"
        antigravity = json.loads((home / ".gemini/config/mcp_config.json").read_text())
        entry = antigravity["mcpServers"]["pazo-mcp"]
        assert entry["command"] == sys.executable
        assert entry["args"] == ["-m", "pazo.mcp_server"]
        assert entry["env"] == {"PAZO_ROOT": str(package_root)}
        opencode = json.loads((home / ".config/opencode/opencode.json").read_text())
        assert opencode["mcp"]["pazo-mcp"]["command"] == [sys.executable, "-m", "pazo.mcp_server"]

        override = Path.cwd() / "override"
        guide = override / "skills/pazo/references/LIVE-EDITING.md"
        guide.parent.mkdir(parents=True)
        guide.write_text("Custom live guide")
        os.environ["PAZO_ROOT"] = str(override)
        assert resolve_repo_root() == override
        assert tool_format_guide("live")["content"] == "Custom live guide"
    """)
    verified = subprocess.run(
        [sys.executable, "-c", test, str(installed)],
        cwd=outside, env=env, capture_output=True, text=True, timeout=60,
    )
    assert verified.returncode == 0, verified.stdout + verified.stderr


@pytest.fixture
def trado_map_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def trado_map_mapping():
    target = {
        "instrument": "Synthetic rack", "version": "2", "kit": "Fixture A",
        "midi_mode": "Multitimbral", "routing": "Rack input, channels 3 and 10",
    }
    return {
        "name": "Fixture A & pads",
        "target": target,
        "evidence": {
            "target": target.copy(), "kind": "user", "source": "Synthetic pad export",
            "reference": "Assignment table", "revision": "2",
        },
        "channel": 10,
        "rows": [
            {"out": 64, "role": "kick", "reference": "Pad 1, MIDI 64 on rack input"},
            {"out": 64, "ch": 3, "name": "Tom Étude", "icon": "tomFloorHigh", "role": "tom5 tom6",
             "reference": "Pad 2, MIDI 64 on channel 3", "choice": "Both low tom roles use Pad 2"},
            {"out": 127, "name": "Noise", "reference": "Pad 3, MIDI 127 on rack input"},
        ],
        "omissions": ["Hat articulation has no confirmed note"],
        "accept_partial": True,
    }


def test_trado_note_map_registered_roundtrip(trado_map_workspace, trado_map_mapping):
    pytest.importorskip("mcp")
    server = create_mcp_server()
    tools = server._tool_manager._tools
    expected = {
        "create_trado_note_map": {"relative_path", "mapping"},
        "validate_trado_note_map": {"relative_path"},
    }
    for name, required in expected.items():
        schema = tools[name].parameters
        assert set(schema["required"]) == required
        assert set(schema["properties"]) == required | {"instance_channel"}

    def call(name, arguments):
        reply = asyncio.run(server.call_tool(name, arguments))
        content = getattr(reply, "content", reply)
        return json.loads(content[0].text)

    path = "maps/fixture.xml"
    written = call("create_trado_note_map", {"relative_path": path, "mapping": trado_map_mapping})
    assert written["ok"], written
    assert written["coverage"]["target"] == trado_map_mapping["target"]
    assert written["coverage"]["rows"][1]["reference"] == trado_map_mapping["rows"][1]["reference"]
    assert written["coverage"]["omissions"] == trado_map_mapping["omissions"]
    assert "hat" in written["coverage"]["unmapped_roles"]
    assert Path(written["path"]) == trado_map_workspace / path
    assert "Fixture A &amp; pads" in Path(written["path"]).read_text(encoding="utf-8")

    checked = call("validate_trado_note_map", {"relative_path": path, "instance_channel": 5})
    assert checked["valid"], checked
    rows = checked["coverage"]["rows"]
    assert [(row["out"], row["effective_channel"]) for row in rows] == [(64, 10), (64, 3), (127, 10)]
    assert [row["roles"] for row in rows] == [["kick"], ["tom5", "tom6"], []]
    assert [row["name"] for row in rows] == ["BD", "Tom Étude", "Noise"]
    assert not call("create_trado_note_map", {"relative_path": path, "mapping": trado_map_mapping})["ok"]

    for channel in (True, "5", 5.0):
        with pytest.raises(Exception, match="instance_channel"):
            call("validate_trado_note_map", {"relative_path": path, "instance_channel": channel})

    trado_map_mapping["rows"][0]["out"] = True
    invalid = call("create_trado_note_map", {"relative_path": "invalid.xml", "mapping": trado_map_mapping})
    assert not invalid["ok"]
    assert not (trado_map_workspace / "invalid.xml").exists()


@pytest.mark.parametrize(("field", "value", "error"), [
    ("out", -1, "MIDI note"), ("out", 128, "MIDI note"), ("out", "C1", "MIDI note"),
    ("out", 36.0, "MIDI note"), ("ch", 0, ".ch"), ("ch", "3", ".ch"),
    ("role", "unsupported", "unknown role"), ("role", "tom5", "repeated role"),
    ("role", "kick ", "unknown role"),
    ("icon", "perc", "invalid ROW icon"), ("name", "é" * 9, "16 UTF-8 bytes"),
    ("reference", "", "reference"),
])
def test_trado_note_map_rejects_bad_rows(trado_map_workspace, trado_map_mapping, field, value, error):
    trado_map_mapping["rows"][0][field] = value
    result = tool_create_trado_note_map("bad.xml", trado_map_mapping)
    assert not result["ok"]
    assert error in result["errors"][0]
    assert not (trado_map_workspace / "bad.xml").exists()


def test_trado_note_map_requires_evidence_for_exact_kit(trado_map_workspace, trado_map_mapping):
    for change, error in [
        ({"evidence": None}, "evidence"),
        ({"evidence": dict(trado_map_mapping["evidence"], target=dict(trado_map_mapping["target"], kit="Fixture B"))},
         "exact target"),
        ({"evidence": dict(trado_map_mapping["evidence"], kind="unofficial")}, "user_confirmed"),
        ({"rows": []}, "confirmed rows"),
        ({"accept_partial": False}, "explicit omissions"),
        ({"channel": 17}, "channel"),
    ]:
        mapping = dict(trado_map_mapping, **change)
        result = tool_create_trado_note_map("bad.xml", mapping)
        assert not result["ok"]
        assert error in result["errors"][0]
    assert not (trado_map_workspace / "bad.xml").exists()

    mapping = copy.deepcopy(trado_map_mapping)
    del mapping["rows"][1]["choice"]
    assert "choice" in tool_create_trado_note_map("bad.xml", mapping)["errors"][0]
    for path in ("../escape.xml", "map.json", str(trado_map_workspace / "absolute.xml")):
        assert not tool_create_trado_note_map(path, trado_map_mapping)["ok"]


def test_trado_note_map_inherited_channel(trado_map_workspace, trado_map_mapping):
    del trado_map_mapping["channel"]
    assert "provide instance_channel" in tool_create_trado_note_map("map.xml", trado_map_mapping)["errors"][0]
    assert "share MIDI note" in tool_create_trado_note_map("map.xml", trado_map_mapping, 3)["errors"][0]
    assert not (trado_map_workspace / "map.xml").exists()
    assert tool_create_trado_note_map("map.xml", trado_map_mapping, 16)["ok"]
    assert not tool_validate_trado_note_map("map.xml")["valid"]
    assert not tool_validate_trado_note_map("map.xml", 3)["valid"]
    assert tool_validate_trado_note_map("map.xml", 16)["valid"]
    assert ' channel=' not in (trado_map_workspace / "map.xml").read_text(encoding="utf-8")


def test_trado_note_map_from_fixed_layout(trado_map_workspace):
    target = {"instrument": "Synthetic pads", "kit": "Fixed A", "midi_mode": "Fixed", "routing": "MIDI input"}
    written = tool_create_trado_note_map("fixed.xml", {
        "name": "Fixed A", "target": target,
        "evidence": {"target": target.copy(), "kind": "official", "source": "Fixture manual", "reference": "p. 2"},
        "rows": [{"out": 55, "role": "snare", "reference": "p. 2, pad 1"}],
    })
    assert written["ok"], written
    result = tool_validate_trado_note_map("fixed.xml")
    assert result["valid"]
    row, = result["coverage"]["rows"]
    assert (row["out"], row["effective_channel"]) == (55, None)


@pytest.mark.parametrize("xml", [
    b"\xff", b"<TRADOKIT", b'<TRADOKIT version="6"><ROW out="0"/></TRADOKIT>',
    b'<TRADOKIT version="1" name=" "><ROW out="0"/></TRADOKIT>',
    b'<TRADOKIT version="1"><ROW out="0" ch="bad"/></TRADOKIT>',
    b'<TRADOKIT version="1"><ROW out="0" role="kick "/></TRADOKIT>',
    b'<TRADOKIT version="1"><ROW out="0" role="kick kick"/></TRADOKIT>',
    b'<TRADOKIT version="1"><ROW out="0"/><ROW out="0"/></TRADOKIT>',
    b'<TRADOKIT version="1"><ROW out="0"/><INVALID/></TRADOKIT>',
    b'<TRADOKIT version="1"/>',
    b'<TRADOKIT version="1">' + b'<ROW out="0"/>' * 33 + b'</TRADOKIT>',
    '<TRADOKIT version="1"><ROW out="²"/></TRADOKIT>'.encode("utf-8"),
])
def test_trado_note_map_rejects_malformed_files(trado_map_workspace, xml):
    assert not tool_validate_trado_note_map("bad.xml")["valid"]
    (trado_map_workspace / "bad.xml").write_bytes(xml)
    result = tool_validate_trado_note_map("bad.xml")
    assert not result["valid"]
    assert result["errors"]


def test_trado_note_map_accepts_unnamed_native_user_map(trado_map_workspace):
    (trado_map_workspace / "saved.xml").write_text(
        '<?xml version="1.0"?><TRADOKIT version="1"><ROW out="0"/></TRADOKIT>', encoding="utf-8"
    )
    result = tool_validate_trado_note_map("saved.xml")
    assert result["valid"]
    row, = result["coverage"]["rows"]
    assert row["name"] == "Row 1"
    assert row["effective_channel"] is None


def test_trado_note_map_accepted_by_native_reader(trado_map_workspace, trado_map_mapping):
    binary = os.environ.get("PAZO_TRADO_TEST_MIDI_BIN")
    if not binary:
        pytest.skip("Set PAZO_TRADO_TEST_MIDI_BIN to a local pazo-midi build for native parity")
    written = tool_create_trado_note_map("fixture.xml", trado_map_mapping)
    assert written["ok"], written
    assert tool_validate_trado_note_map("fixture.xml")["valid"]
    song = trado_map_workspace / "probe.tradosong"
    song.write_text(json.dumps({
        "type": "song", "schema": 1, "name": "Map probe",
        "parts": [{"name": "Probe", "length": 16, "bars": 1,
                   "rows": [{"instrument": "kick", "steps": "1000000000000000"}]}],
    }), encoding="utf-8")
    env = {"PAZO_MIDI_BIN": binary}
    check = check_song_natively(song, "trado", kit=written["path"], env=env)
    assert check.status == "passed", check
    bad = trado_map_workspace / "malformed.xml"
    bad.write_text('<TRADOKIT version="1"><ROW out="300"/></TRADOKIT>', encoding="utf-8")
    check = check_song_natively(song, "trado", kit=bad, env=env)
    assert check.status == "rejected" and "not a valid kit" in check.message, check


@pytest.fixture
def trado_workspace(trado_map_workspace, monkeypatch):
    from pazo import doctor, mcp_server, style_library, trado_author

    root = trado_map_workspace
    songs = root / "installed-songs"
    styles = root / "installed-styles"
    for module in (doctor, mcp_server):
        monkeypatch.setattr(module, "trado_songs_dir", lambda home=None, **kw: songs)
    for module in (doctor, style_library):
        monkeypatch.setattr(module, "trado_styles_dir", lambda home=None, **kw: styles)
    monkeypatch.setattr(doctor, "get_au_component_checks", lambda home=None, **kw: [])
    checks = lambda home=None, **kw: [("Trado VST3", [root / "plug-ins/Trado.vst3"])]
    monkeypatch.setattr(doctor, "get_plugin_checks", checks)
    monkeypatch.setattr(trado_author, "get_plugin_checks", checks)
    monkeypatch.setattr(trado_author, "valongo_app_support_dir", lambda _: root / "app-support")
    monkeypatch.setenv("PAZO_MIDI_BIN", str(root / "absent-midi"))
    monkeypatch.setenv("PAZO_LINK_BIN", str(root / "absent-link"))
    monkeypatch.setenv("PAZO_LIVE_DIR", str(root / "live"))
    return root


@pytest.fixture
def rack_song():
    style = {
        "schema": 1, "type": "style", "id": "only-kick", "name": "Only Kick",
        "start": {"x": 0.5, "y": 0.5, "pieces": ["kick"]},
        "anchor": [{"id": "pulse", "x": [0, 1], "pattern": {"kick": "|O--- O--- O--- O---|"}}],
        "roles": {},
    }
    return {
        "schema": 1, "type": "song", "name": "Synthetic rack song", "styles": [style],
        "parts": [
            {"name": "Seven", "length": 14, "bars": 2, "groove": {"rate": "1/8"},
             "rows": [{"instrument": "tom6", "steps": "10000001000000"},
                      {"instrument": "name:Noise", "steps": "00001000000000"}]},
            {"name": "Four", "length": 16, "bars": 4, "groove": {"rate": "1/16"},
             "recipe": {"style": "only-kick", "x": 0.5, "y": 0.5, "pieces": ["kick"]}},
        ],
    }


def _call_registered(server, name, **arguments):
    reply = asyncio.run(server.call_tool(name, arguments))
    content = getattr(reply, "content", reply)
    return json.loads(content[0].text)


def _generate_song(root, relative_path, song, map_path):
    """`pazo trado song generate` without the CLI: write a song checked against a workspace map."""
    from pazo.trado_author import write_trado_song

    path = root / relative_path
    try:
        coverage = write_trado_song(path, song, root / map_path, None)
    except TradoValidationError as exc:
        return {"ok": False, "errors": exc.errors}
    except (OSError, ValueError, RuntimeError) as exc:
        return {"ok": False, "errors": [str(exc)]}
    return {"ok": True, "path": str(path), "coverage": coverage}


def test_registry(trado_workspace):
    pytest.importorskip("mcp")
    server = create_mcp_server()
    tools = {tool.name: tool.model_dump(by_alias=True)["inputSchema"] for tool in asyncio.run(server.list_tools())}
    assert set(tools) == {
        "doctor", "list_catalog", "format_guide", "read_workspace_file", "write_workspace_file",
        "create_trado_note_map", "validate_trado_note_map", "validate_asset", "save_to_library", "diagnostics",
        "read_live_session", "read_live_part", "apply_live_edit", "revert_live_edit",
        "validate_audio", "compare_preset_audio", "create_vital_preset", "edit_vital_preset",
        "describe_vital_preset", "list_vital_parameters", "create_surge_preset", "edit_surge_preset",
        "describe_surge_preset", "list_surge_parameters", "create_arturia_preset", "describe_arturia_preset",
        "export_arturia_preset", "list_arturia_parameters", "export_aupreset", "export_vstpreset", "export_midi",
    }
    assert [prompt.name for prompt in asyncio.run(server.list_prompts())] == ["pazo"]
    load_schema = tools["save_to_library"]
    assert load_schema["required"] == ["path"]
    assert set(load_schema["properties"]) == {"path", "folder", "overwrite", "instance_channel"}
    assert load_schema["properties"]["overwrite"]["default"] is False
    assert "trado" in _call_registered(server, "format_guide", kind="list")["guides"]
    assert "TRADOKIT" in _call_registered(server, "format_guide", kind="trado")["content"]
    assert "queued" in _call_registered(server, "format_guide", kind="live")["content"]


@pytest.fixture
def trado_map_load_paths(tmp_path, monkeypatch):
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    home.mkdir()
    workspace.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData/Roaming"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(workspace))
    folder = trado_kits_dir()
    assert folder.is_relative_to(home)
    assert folder.parts[-3:] == ("Valongo Audio", "Trado", "Kits")
    return workspace, folder


def test_trado_map_load_mcp(trado_map_load_paths):
    pytest.importorskip("mcp")
    workspace, folder = trado_map_load_paths
    server = create_mcp_server()
    source = workspace / "Session pads.XML"
    destination = folder / "Session pads.xml"
    xml = b'<?xml version="1.0"?>\r\n<TRADOKIT version="1" name="Pads A"><ROW out="36"/></TRADOKIT>\r\n'

    def load(**kwargs):
        return _call_registered(server, "save_to_library", path=source.name, **kwargs)

    assert not load()["ok"]
    source.write_bytes(b'<TRADOKIT version="1"><ROW out="128"/></TRADOKIT>')
    assert not load()["ok"]
    assert not folder.exists()

    source.write_bytes(xml)
    staged = load()
    assert staged == {
        "ok": True, "kind": "trado-note-map", "status": "saved", "path": str(destination), "warnings": [],
        "next": "The user selects it in Trado: Note map → Your note maps → Session pads.",
    }
    info = destination.stat()
    assert destination.read_bytes() == xml
    assert load() == {**staged, "status": "already_saved"}
    assert destination.stat().st_ino == info.st_ino
    assert destination.stat().st_mtime_ns == info.st_mtime_ns

    changed = xml.replace(b'out="36"', b'out="37"')
    source.write_bytes(changed)
    refused = load(overwrite=False)
    assert not refused["ok"] and str(destination) in refused["errors"][0]
    assert "overwrite=true" in refused["errors"][0]
    with pytest.raises(Exception, match="overwrite"):
        load(overwrite="true")
    assert list(folder.iterdir()) == [destination]
    assert destination.read_bytes() == xml
    assert destination.stat().st_mtime_ns == info.st_mtime_ns
    assert load(overwrite=True) == staged
    assert destination.read_bytes() == changed
    source.write_bytes(b"not XML")
    assert not load(overwrite=True)["ok"]
    assert destination.read_bytes() == changed


def test_trado_map_load_workspace_boundary(trado_map_load_paths):
    pytest.importorskip("mcp")
    workspace, folder = trado_map_load_paths
    outside = workspace.parent / "outside.xml"
    outside.write_bytes(b'<TRADOKIT version="1"><ROW out="36"/></TRADOKIT>')
    (workspace / "escape.xml").symlink_to(outside)
    server = create_mcp_server()
    for path, error in ((str(outside), "workspace"), ("../outside.xml", "'..'"), ("escape.xml", "escapes")):
        refused = _call_registered(server, "save_to_library", path=path, overwrite=True)
        assert not refused["ok"] and error in refused["errors"][0]
    assert not folder.exists()


@pytest.mark.parametrize("boundary", ["kits", "trado", "app-support", "link", "dangling", "directory"])
def test_trado_map_load_destination_boundary(trado_map_load_paths, boundary, capsys):
    from pazo.cli import main

    workspace, folder = trado_map_load_paths
    source = workspace / "pads.xml"
    source.write_bytes(b'<TRADOKIT version="1"><ROW out="36"/></TRADOKIT>')
    outside = workspace.parent / "outside"
    outside.mkdir()
    sentinel = outside / "pads.xml"
    sentinel.write_bytes(b"keep")
    destination = folder / source.name
    if boundary in {"kits", "trado", "app-support"}:
        linked_dir = {"kits": folder, "trado": folder.parent, "app-support": folder.parent.parent.parent}[boundary]
        linked_dir.parent.mkdir(parents=True, exist_ok=True)
        linked_dir.symlink_to(outside, target_is_directory=True)
    else:
        folder.mkdir(parents=True)
        if boundary == "directory":
            destination.mkdir()
        else:
            destination.symlink_to(sentinel if boundary == "link" else outside / "missing.xml")

    assert main(["trado", "map", "load", str(source), "--overwrite"]) == 1
    report = json.loads(capsys.readouterr().out)
    error = "regular file" if boundary == "directory" else "symlink"
    assert not report["ok"] and error in report["errors"][0]
    assert list(outside.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == b"keep"
    if boundary in {"link", "dangling"}:
        assert destination.is_symlink()


def test_trado_map_load_cli(trado_map_load_paths, capsys):
    from pazo.cli import main

    workspace, folder = trado_map_load_paths
    source = workspace / "kit.xml"
    destination = folder / source.name
    xml = b'<TRADOKIT version="1"><ROW out="64"/><ROW out="64" ch="3"/></TRADOKIT>'
    source.write_bytes(xml)
    command = ["trado", "map", "load", str(source)]

    assert main(command) == 1
    refused = json.loads(capsys.readouterr().out)
    assert not refused["ok"] and "instance_channel" in refused["errors"][0]
    assert not folder.exists()

    command += ["--instance-channel", "5"]
    assert main(command) == 0
    assert json.loads(capsys.readouterr().out) == {
        "ok": True, "status": "staged", "destination": str(destination),
        "menu_action": "Note map → Your note maps → kit",
    }
    assert destination.read_bytes() == xml
    assert main(["trado", "map", "load", str(destination), "--instance-channel", "5"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "already_staged"

    changed = xml.replace(b'out="64"', b'out="65"')
    source.write_bytes(changed)
    assert main(command) == 1
    assert "--overwrite" in json.loads(capsys.readouterr().out)["errors"][0]
    assert destination.read_bytes() == xml
    assert main(command + ["--overwrite"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "staged"
    assert destination.read_bytes() == changed

    unsafe_name = workspace / ".hidden.xml"
    unsafe_name.write_bytes(xml)
    assert main(["trado", "map", "load", str(unsafe_name), "--instance-channel", "5"]) == 1
    assert "filename" in json.loads(capsys.readouterr().out)["errors"][0]
    assert list(folder.iterdir()) == [destination]


def test_trado_offline_map_song_and_style(trado_workspace, trado_map_mapping, rack_song):
    pytest.importorskip("mcp")
    root = trado_workspace
    server = create_mcp_server()
    mapping = _call_registered(server, "create_trado_note_map", relative_path="fixture.xml",
                               mapping=trado_map_mapping)
    assert mapping["ok"], mapping
    generated = _generate_song(root, "fixture.tradosong", rack_song, "fixture.xml")
    assert generated["ok"], generated
    used = generated["coverage"]["used_instruments"]
    assert {name: (row["out"], row["effective_channel"]) for name, row in used.items()} == {
        "kick": (64, 10), "tom6": (64, 3), "name:Noise": (127, 10),
    }
    assert json.loads((root / "fixture.tradosong").read_text()) == rack_song

    style = rack_song["styles"][0]
    assert _call_registered(server, "write_workspace_file", relative_path="drummer.style",
                            content=json.dumps(style))["ok"]
    batch = _call_registered(server, "validate_asset",
                             paths=[str(root / "fixture.xml"), generated["path"], str(root / "drummer.style")])
    assert batch["valid"], batch
    assert [r["kind"] for r in batch["results"]] == ["trado-note-map", "trado-song", "trado-style"]
    assert "Not checked by Trado's own loader" in batch["results"][1]["warnings"][0]

    rack_song["parts"][0]["rows"][0]["instrument"] = "hat"
    failed = _generate_song(root, "missing.tradosong", rack_song, "fixture.xml")
    assert "hat" in failed["errors"][0]
    assert not (root / "missing.tradosong").exists()
    rack_song["parts"][0]["rows"][0]["instrument"] = "tom6"
    style["start"]["pieces"] = ["snare"]
    style["anchor"][0]["pattern"] = {"snare": "|O--- O--- O--- O---|"}
    rack_song["parts"][1]["recipe"]["pieces"] = ["snare"]
    failed = _generate_song(root, "missing.tradosong", rack_song, "fixture.xml")
    assert "snare" in failed["errors"][0]
    assert not (root / "missing.tradosong").exists()


def test_trado_style_bar_limits_and_native_prepublish(
    trado_workspace, trado_map_mapping, rack_song, monkeypatch,
):
    from fake_pazo_midi import write_fake_pazo_midi

    pytest.importorskip("mcp")
    root = trado_workspace
    server = create_mcp_server()
    assert _call_registered(server, "create_trado_note_map", relative_path="fixture.xml",
                            mapping=trado_map_mapping)["ok"]

    four_bar = "|" + "x--- ---- ---- ----|" * 4
    three_bar = "|" + "O--- O--- O--- O---|" * 3
    two_bar = "|O--- O--- O--- O---|O--- O--- O--- O---|"
    one_bar = "|O--- O--- O--- O---|"

    bad_role = copy.deepcopy(rack_song)
    bad_role["styles"][0]["roles"] = {"tom6": [{"x": [0, 1], "pattern": four_bar}]}
    failed = _generate_song(root, "bad-role.tradosong", bad_role, "fixture.xml")
    assert not failed["ok"] and any("maximum is 2" in e for e in failed["errors"]), failed
    assert not (root / "bad-role.tradosong").exists()

    bad_anchor = copy.deepcopy(rack_song)
    bad_anchor["styles"][0]["anchor"][0]["pattern"]["kick"] = three_bar
    failed = _generate_song(root, "bad-anchor.tradosong", bad_anchor, "fixture.xml")
    assert not failed["ok"] and any("maximum is 2" in e for e in failed["errors"]), failed
    assert not (root / "bad-anchor.tradosong").exists()

    mismatch = copy.deepcopy(rack_song)
    mismatch["styles"][0]["anchor"][0]["pattern"] = {"kick": one_bar, "snare": two_bar}
    failed = _generate_song(root, "mismatch.tradosong", mismatch, "fixture.xml")
    assert not failed["ok"] and any("same number of bars" in e for e in failed["errors"]), failed
    assert not (root / "mismatch.tradosong").exists()

    bad_fill = copy.deepcopy(rack_song)
    bad_fill["styles"][0]["fills"] = {"beat": [{"id": "pick", "x": [0, 1], "pattern": {"kick": "|O---|O---|"}}]}
    failed = _generate_song(root, "bad-fill.tradosong", bad_fill, "fixture.xml")
    assert not failed["ok"] and any("fills allow at most 1" in e for e in failed["errors"]), failed
    assert not (root / "bad-fill.tradosong").exists()

    # When pazo-midi is available and rejects the song, `pazo trado song generate` leaves no file behind.
    if sys.platform != "win32":
        fake_bin = write_fake_pazo_midi(root / "fake-pazo-midi", reject_song="styles[0]: choke collision")
        monkeypatch.setenv("PAZO_MIDI_BIN", str(fake_bin))
        rejected = _generate_song(root, "retry.tradosong", rack_song, "fixture.xml")
        assert not rejected["ok"] and any("choke collision" in e for e in rejected["errors"]), rejected
        assert not (root / "retry.tradosong").exists()

        ok_bin = write_fake_pazo_midi(root / "fake-pazo-midi-ok")
        monkeypatch.setenv("PAZO_MIDI_BIN", str(ok_bin))
        retried = _generate_song(root, "retry.tradosong", rack_song, "fixture.xml")
        assert retried["ok"], retried
        assert (root / "retry.tradosong").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="the fake pazo-link uses a shebang")
def test_trado_offline_workflow(trado_workspace, monkeypatch):
    from test_link import FakeLinkEnv

    pytest.importorskip("mcp")
    root = trado_workspace
    home = root / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    native_bin = os.environ.get("PAZO_TRADO_TEST_MIDI_BIN")
    fixtures = REPO_ROOT / "tests/fixtures/trado_workflow/v1"
    mapping = json.loads((fixtures / "mapping.json").read_text(encoding="utf-8"))
    song = json.loads((fixtures / "song.json").read_text(encoding="utf-8"))
    server = create_mcp_server()

    map_path = "two-pads.xml"
    created = _call_registered(server, "create_trado_note_map", relative_path=map_path, mapping=mapping)
    assert created["ok"], created
    assert created["coverage"]["evidence"]["source"] == "pad-export.txt"
    assert [row["reference"] for row in created["coverage"]["rows"]] == ["Pad A", "Pad B"]
    checked = _call_registered(server, "validate_trado_note_map", relative_path=map_path)
    assert checked["valid"], checked
    assert [(row["out"], row["effective_channel"]) for row in checked["coverage"]["rows"]] == [
        (61, 10), (73, 3),
    ]

    song_path = "two-pads.tradosong"
    generated = _generate_song(root, song_path, song, map_path)
    assert generated["ok"], generated
    assert {
        role: (row["out"], row["effective_channel"])
        for role, row in generated["coverage"]["used_instruments"].items()
    } == {"kick": (61, 10), "snare": (73, 3)}
    checked = _call_registered(server, "validate_asset", path=generated["path"])
    assert checked["valid"] and checked["kind"] == "trado-song", checked
    assert any("Not checked by Trado's own loader" in warning for warning in checked["warnings"]), checked
    if native_bin:
        # Trado's headless reader applies the map before loading the song.
        native = check_song_natively(
            root / song_path, "trado", kit=root / map_path, env={"PAZO_MIDI_BIN": native_bin},
        )
        assert native.status == "passed", native

    saved_song = json.loads((root / song_path).read_text(encoding="utf-8"))
    assert saved_song == song
    invalid_song = copy.deepcopy(saved_song)
    invalid_song["parts"][0]["rows"][1]["instrument"] = "hat"
    rejected = _generate_song(root, "unmapped.tradosong", invalid_song, map_path)
    assert not rejected["ok"] and "Part 1: 'hat' has no verified route" in rejected["errors"][0], rejected
    assert not (root / "unmapped.tradosong").exists()

    instance_id = "fixture-trado"
    fake = FakeLinkEnv(root, {"push_count": 0, "instances": {
        instance_id: {
            "kind": "trado", "playing": False, "edit_rev": 1,
            "song_name": saved_song["name"], "payload": saved_song,
        },
    }})
    monkeypatch.setenv("PAZO_LINK_BIN", str(fake.bin_path))
    monkeypatch.setenv("FAKE_LINK_STATE", str(fake.state_path))
    session = _call_registered(server, "read_live_session")
    assert session["ok"], session
    instance, = session["instances"]
    assert instance["id"] == instance_id
    before = _call_registered(server, "read_live_part", id=instance_id, part=1)
    assert before["ok"], before
    kick = before["detail"]["rows"]["kick"]
    assert kick["steps"] == "1000100010001000"

    edited = _call_registered(server, "apply_live_edit", edits=[{
        "id": instance_id,
        "ops": [{"op": "set", "path": f"{kick['path']}/2", "value": 1}],
    }])
    assert edited["ok"] and edited["status"] == "applied", edited
    refreshed = _call_registered(server, "read_live_session")
    assert refreshed["ok"], refreshed
    after = _call_registered(server, "read_live_part", id=instance_id, part=1)
    assert after["ok"] and after["edit_rev"] == before["edit_rev"] + 1, after
    # Link stores the edited row at its full capacity, including the silent tail.
    new_steps = "1100100010001000".ljust(64, "0")
    assert after["detail"]["rows"]["kick"]["steps"] == new_steps

    song["parts"][0]["rows"][0]["steps"] = new_steps
    state = fake.read_state()
    assert state["push_count"] == 1
    assert state["instances"][instance_id]["payload"] == song
    assert json.loads((root / song_path).read_text(encoding="utf-8")) == saved_song


def _sample_trado_song() -> dict[str, Any]:
    return {
        "schema": 1,
        "type": "song",
        "name": "Pulse",
        "bpm": 120,
        "parts": [
            {"name": "Intro", "length": 16, "bars": 4, "rows": [{"instrument": "kick", "steps": "1000100010001000"}]},
            {"name": "Drop", "length": 16, "bars": 8, "rows": [{"instrument": "kick", "steps": "1000100010001000"}]},
        ],
    }


class McpServerToolsTest(unittest.TestCase):
    def test_mcp_config_registers_only_single_pazo_mcp(self) -> None:
        cfg = json.loads((REPO_ROOT / "mcp_config.json").read_text(encoding="utf-8"))
        servers = cfg.get("mcpServers", {})
        self.assertIn("pazo-mcp", servers)
        self.assertNotIn("vital-mcp", servers)

    def test_builtin_vital_mcp_tools_create_edit_describe_and_guardrails(self) -> None:
        params_cat = tool_list_vital_parameters()
        self.assertTrue(params_cat["ok"])
        self.assertIn("saw", params_cat["wavetables"])

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "pazo-lead.vital"
            target_vst = Path(tmp) / "pazo-lead.vstpreset"
            created = tool_create_vital_preset(
                output_path=str(target),
                preset_name="Copper Reed Lead",
                role="melody",
                vstpreset_path=str(target_vst),
                **vital_sketch(params={"filter_1_cutoff_hz": 400.0, "env_1_attack_ms": 12.0}),
            )
            self.assertTrue(created["ok"], created)
            self.assertEqual(created["author"], "Valongo Audio")
            self.assertTrue(created["vstpreset"]["ok"], created.get("vstpreset"))
            self.assertTrue(target_vst.is_file())

            edited = tool_edit_vital_preset(
                preset_path=str(target),
                role="melody",
                params={"reverb_dry_wet_pct": 18.0},
            )
            self.assertTrue(edited["ok"], edited)

            desc = tool_describe_vital_preset(str(target), role="melody")
            self.assertTrue(desc["ok"], desc)
            self.assertTrue(desc["contract_valid"])
            self.assertEqual(desc["key_parameters"]["reverb_dry_wet"], "18%")

            # Brand leak rejected cleanly
            bad_brand = tool_create_vital_preset(
                output_path=str(Path(tmp) / "bad.vital"),
                preset_name="Vintage Juno Lead",
                role="melody",
                **vital_sketch(),
            )
            self.assertFalse(bad_brand["ok"])

            # Third-party Vital Presets folder blocked cleanly
            forbidden = tool_describe_vital_preset(str(Path.home() / "Music/Vital/Presets/Other.vital"))
            self.assertFalse(forbidden["ok"])

    def test_tool_doctor_returns_structured_report(self) -> None:
        report = tool_doctor()
        self.assertIn("version", report)
        self.assertIn("plugins", report)
        self.assertEqual(len(report["plugins"]), 7)
        self.assertIn("available_synths", report)
        self.assertIn("prerequisites", report)
        self.assertIn("format_compatibility", report)
        self.assertIn("surge_banks", report)
        self.assertNotIn("sibling_repos", report)
        self.assertIn("audio_validation", report)
        self.assertIn("live_bridge", report)
        self.assertIn("pazo_link_path", report["live_bridge"])
        self.assertIn("prepared_preset_folders", report["live_bridge"])

    def test_surge_authoring_tools_roundtrip_and_guards(self) -> None:
        params_info = tool_list_surge_parameters()
        self.assertTrue(params_info["ok"])
        self.assertIn("vintage_ladder", params_info["filter_types"])

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "warm_pad.fxp"
            out_vst = Path(tmp) / "warm_pad.vstpreset"
            created = tool_create_surge_preset(
                output_path=str(out),
                preset_name="Velvet Horizon Pad",
                role="pad",
                vstpreset_path=str(out_vst),
                **surge_sketch("pad", params={"filter1_type": "lp12", "filter1_cutoff_hz": 740.0, "amp_attack_s": 0.8}),
            )
            self.assertTrue(created["ok"], created)
            self.assertTrue(out.is_file())
            self.assertTrue(created["vstpreset"]["ok"], created.get("vstpreset"))
            self.assertTrue(out_vst.is_file())
            self.assertEqual(created["summary"]["macros"]["macro1"], "Index")

            edited = tool_edit_surge_preset(
                preset_path=str(out),
                role="pad",
                params={"filter1_cutoff_hz": 920.0},
            )
            self.assertTrue(edited["ok"], edited)

            desc = tool_describe_surge_preset(str(out), role="pad")
            self.assertTrue(desc["ok"], desc)
            self.assertTrue(desc["contract_valid"])
            self.assertEqual(desc["key_parameters"]["filter1_cutoff"], "920.0 Hz")

            val = tool_validate_asset(str(out))
            self.assertTrue(val["valid"], val)
            self.assertEqual(val["kind"], "surge")

            # Factory/3rd-party Surge XT directory blocked cleanly
            forbidden = tool_describe_surge_preset(
                "/Library/Application Support/Surge XT/patches_factory/Templates/Init Saw.fxp"
            )
            self.assertFalse(forbidden["ok"])

    def test_tool_list_catalog_discovers_installed_assets(self) -> None:
        # Default unfiltered call returns compact summary (< 16 KB) from installed product folders only
        cat = tool_list_catalog()
        self.assertTrue(cat["ok"])
        self.assertTrue(cat["summary"])
        self.assertLess(len(json.dumps(cat)), 16_000)
        for key in (
            "trado_songs",
            "trado_styles",
            "casal_songs",
            "casal_styles",
            "reza_kits",
            "reza_voices",
            "vital_presets",
            "surge_presets",
        ):
            self.assertIn(key, cat["counts"])
            self.assertLessEqual(cat["returned_counts"][key], 5)
        self.assertIn("empty_categories", cat)

        # Invalid category returns clean error dict
        bad = tool_list_catalog(category="invalid_cat")
        self.assertFalse(bad["ok"])

    def test_tool_format_guide_serves_all_packaged_guides(self) -> None:
        """One call per format returns every packaged reference under client size caps."""
        listing = tool_format_guide("list")
        self.assertTrue(listing["ok"])
        kinds = ("pazo", "live", "trado", "casal", "reza", "vital", "surge", "arturia")
        self.assertEqual(sorted(listing["guides"]), sorted(kinds))
        for kind in kinds:
            res = tool_format_guide(kind)
            self.assertTrue(res["ok"], f"Guide {kind} failed: {res}")
            self.assertGreater(res["bytes"], 500)
            # 34 KB (~9k tokens) leaves room for the palette references under client result caps.
            self.assertLess(res["bytes"], 34_000, f"Guide {kind} too large ({res['bytes']} bytes)")

        # Each format guide holds every reference an authoring run asked for separately.
        for kind, refs in (
            ("trado", ("skills/trado/references/SONG-SCHEMA.md", "skills/trado/references/STYLE-AUTHORING.md")),
            ("casal", ("skills/casal/references/SONG-SCHEMA.md", "skills/casal/references/BLOCKS-AND-STYLES.md")),
            ("vital", ("skills/vital-preset/references/CONTRACT.md", "skills/vital-preset/references/AUTHORING.md")),
            ("surge", ("skills/surge-preset/references/CONTRACT.md", "skills/surge-preset/references/AUTHORING.md")),
        ):
            files = tool_format_guide(kind)["files"]
            for ref in refs:
                self.assertIn(ref, files, kind)
            self.assertFalse(any("QUICK-MODE" in f or "REFERENCE-MATCHING" in f for f in files), files)
        for partial in ("trado_song", "trado_style", "casal_song", "casal_blocks", "vital_authoring", "surge_authoring"):
            self.assertFalse(tool_format_guide(partial)["ok"], partial)

        self.assertNotIn("master", listing["guides"])
        self.assertFalse(tool_format_guide("master")["ok"])
        reza_guide = tool_format_guide("reza")
        self.assertIn("skills/reza/SKILL.md", reza_guide["files"])

        live_guide = tool_format_guide("live")
        self.assertEqual(live_guide["files"], ["skills/pazo/references/LIVE-EDITING.md"])
        for tool_name in ("read_live_session", "apply_live_edit", "revert_live_edit"):
            self.assertIn(tool_name, live_guide["content"])

        bad = tool_format_guide("nonexistent")
        self.assertFalse(bad["ok"])

    def test_format_guide_schema_requires_kind_and_rejects_unknown_arguments(self) -> None:
        import asyncio
        import typing

        from pazo.mcp_server import _FORMAT_GUIDE_MAP, FormatGuideKind

        self.assertEqual(set(typing.get_args(FormatGuideKind)), {"list", *_FORMAT_GUIDE_MAP})
        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' SDK not installed")
        schema = server._tool_manager._tools["format_guide"].parameters
        self.assertEqual(schema["required"], ["kind"])
        self.assertEqual(set(schema["properties"]["kind"]["enum"]), set(typing.get_args(FormatGuideKind)))

        def call(arguments: dict) -> object:
            return asyncio.run(server.call_tool("format_guide", arguments))

        for bad in ({"topic": "pazo"}, {}, {"kind": "nonexistent"}, {"kind": "casal_blocks"}):
            with self.assertRaises(Exception, msg=f"{bad} should be refused"):
                call(bad)
        result = call({"kind": "live"})
        content = getattr(result, "content", result)
        self.assertIn("read_live_session", content[0].text)

    def test_tools_on_the_wrong_file_name_the_right_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "ref.wav"
            wav.write_bytes(b"RIFF0000WAVE")
            self.assertIn("compare_preset_audio", tool_validate_asset(str(wav))["errors"][0])

            song = root / "a.casalsong"
            song.write_text("{}", encoding="utf-8")
            audio = tool_validate_audio(items=[{"path": str(song)}])
            self.assertIn("validate_asset", audio["results"][0]["violations"][0])

    def test_workspace_file_tools_enforce_sandbox_and_roundtrip(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            old_ws = os.environ.get("PAZO_WORKSPACE_DIR")
            os.environ["PAZO_WORKSPACE_DIR"] = tmp
            try:
                written = tool_write_workspace_file(
                    "demo-track/notes.json",
                    json.dumps({"name": "Demo", "tempo": 120}, indent=2) + "\n",
                )
                self.assertTrue(written["ok"], written)
                self.assertTrue(Path(written["path"]).is_file())

                # overwrite=False refuses clobbering
                no_clobber = tool_write_workspace_file(
                    "demo-track/notes.json",
                    "{}",
                    overwrite=False,
                )
                self.assertFalse(no_clobber["ok"])

                # Roundtrip read
                read_back = tool_read_workspace_file("demo-track/notes.json")
                self.assertTrue(read_back["ok"], read_back)
                self.assertIn('"tempo": 120', read_back["content"])

                # Path traversal, absolute paths, and disallowed extensions are rejected
                for bad_path in (
                    "../escape.json",
                    "/tmp/absolute.json",
                    "demo-track/script.py",
                    "",
                ):
                    res_w = tool_write_workspace_file(bad_path, "{}")
                    self.assertFalse(res_w["ok"], f"Expected rejection for {bad_path!r}")
                    res_r = tool_read_workspace_file(bad_path)
                    self.assertFalse(res_r["ok"], f"Expected read rejection for {bad_path!r}")
            finally:
                if old_ws is None:
                    os.environ.pop("PAZO_WORKSPACE_DIR", None)
                else:
                    os.environ["PAZO_WORKSPACE_DIR"] = old_ws

    def test_tool_validate_audio_static_and_batch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            vp = td_p / "bass.vital"
            sp = td_p / "chords.fxp"
            self.assertTrue(tool_create_vital_preset(str(vp), "Static Bass", "bass", **vital_sketch())["ok"])
            self.assertTrue(tool_create_surge_preset(str(sp), "Static Chords", "chords", **surge_sketch("chords"))["ok"])

            res = tool_validate_audio(
                items=[
                    {"path": str(vp), "role": "bass"},
                    {"path": str(sp), "role": "chords"},
                ],
                render=False,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["status"], "passed")
            self.assertEqual(res["total"], 2)
            self.assertEqual(res["failed"], 0)

            batch_assets = tool_validate_asset(paths=[str(vp), str(sp)])
            self.assertTrue(batch_assets["valid"], batch_assets)
            self.assertEqual(batch_assets["total"], 2)
            self.assertEqual(batch_assets["failed"], 0)

    def test_live_session_mcp_tools_end_to_end_conflicts_and_revert(self) -> None:
        import os

        try:
            from tests.test_link import FakeLinkEnv, _base_state, _valid_casal_song, _valid_trado_song
        except ImportError:
            from test_link import FakeLinkEnv, _base_state, _valid_casal_song, _valid_trado_song

        old_env = {
            k: os.environ.get(k)
            for k in ("PAZO_LINK_BIN", "PAZO_LIVE_DIR", "FAKE_LINK_STATE")
        }
        reset_live_session_manager()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                fake = FakeLinkEnv(Path(tmp), _base_state())
                os.environ["PAZO_LINK_BIN"] = str(fake.bin_path)
                os.environ["PAZO_LIVE_DIR"] = str(fake.live_dir)
                os.environ["FAKE_LINK_STATE"] = str(fake.state_path)

                # 1. Pull live session
                session = tool_read_live_session()
                self.assertTrue(session["ok"], session)
                self.assertEqual(session["instance_count"], 3)

                # 2. Normal multi-instance batch apply + revert
                applied = tool_apply_live_edit(
                    [
                        {"id": "casal-1", "payload": _valid_casal_song(root="C")},
                        {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1010100010101000")},
                    ]
                )
                self.assertTrue(applied["ok"], applied)
                self.assertIn("edit_id", applied)
                self.assertEqual(fake.read_state()["instances"]["casal-1"]["payload"]["key"]["root"], "C")

                # 3. Revert blocked if user edits an instance afterward
                st = fake.read_state()
                st["instances"]["casal-1"]["edit_rev"] += 1
                st["instances"]["casal-1"]["payload"]["key"]["root"] = "B"
                fake.write_state(st)
                partial_rev = tool_revert_live_edit(applied["edit_id"])
                self.assertFalse(partial_rev["ok"])
                self.assertEqual(partial_rev["status"], "partial_revert")
                self.assertEqual(partial_rev["rejected_ids"], ["casal-1"])
                self.assertEqual(fake.read_state()["instances"]["casal-1"]["payload"]["key"]["root"], "B")

                # 4. Re-pull, then pre-check conflict aborts with zero pushes
                session2 = tool_read_live_session()
                self.assertTrue(session2["ok"])
                pushes_before = fake.read_state()["push_count"]
                st2 = fake.read_state()
                st2["instances"]["trado-1"]["edit_rev"] += 1
                fake.write_state(st2)
                precheck = tool_apply_live_edit(
                    [
                        {"id": "casal-1", "payload": _valid_casal_song(root="D")},
                        {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1111000011110000")},
                    ]
                )
                self.assertFalse(precheck["ok"])
                self.assertEqual(precheck["stage"], "precheck")
                self.assertEqual(fake.read_state()["push_count"], pushes_before)

                # 5. Re-pull, then late-race conflict automatically reverts applied instance
                self.assertTrue(tool_read_live_session()["ok"])
                st3 = fake.read_state()
                st3["simulate_race_bump"] = {"trado-1": 1}
                fake.write_state(st3)
                race = tool_apply_live_edit(
                    [
                        {"id": "casal-1", "payload": _valid_casal_song(root="F")},
                        {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1000000010000000")},
                    ]
                )
                self.assertFalse(race["ok"])
                self.assertEqual(race["status"], "conflict_reverted")
                self.assertEqual(fake.read_state()["instances"]["casal-1"]["payload"]["key"]["root"], "B")
        finally:
            reset_live_session_manager()
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_create_mcp_server_registers_live_tools(self) -> None:
        try:
            server = create_mcp_server()
        except ImportError:
            self.skipTest("optional 'mcp' package not installed in this interpreter")
        self.assertIsNotNone(server)
        # Verify server boots cleanly with all tools including P5 live bridge tools
        if hasattr(server, "_tool_manager") and hasattr(server._tool_manager, "_tools"):
            tool_names = set(server._tool_manager._tools.keys())
            for expected in ("read_live_session", "apply_live_edit", "revert_live_edit"):
                self.assertIn(expected, tool_names)

    def test_mcp_surge_wavetable_tools_and_catalog_discovery(self) -> None:
        from unittest import mock
        from pazo.paths import surge_user_presets_root, surge_user_wavetables_dir

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            # Create & edit a Surge XT preset with embedded synthesized .wt wavetable via MCP tools
            fxp_path = fake_home / "wt_lead.fxp"
            sketch = surge_sketch("melody")
            params = dict(sketch["params"])
            params.pop("osc1_type", None)

            created = tool_create_surge_preset(
                str(fxp_path),
                "MCP Vowel Lead",
                "melody",
                params=params,
                wavetables={"1": "formant_sweep"},
                modulations=sketch["modulations"],
                macro_names=sketch["macro_names"],
            )
            self.assertTrue(created["ok"], created)
            self.assertEqual(created["summary"]["wavetables"]["osc1"]["name"], "Vowel Sweep")

            edited = tool_edit_surge_preset(
                str(fxp_path),
                role="melody",
                wavetables={"1": {"name": "Triad Glass", "frames": [{"harmonics": [[1, 1.0], [3, 0.4]]}]}},
            )
            self.assertTrue(edited["ok"], edited)
            desc = tool_describe_surge_preset(str(fxp_path), role="melody")
            self.assertTrue(desc["ok"], desc)
            self.assertEqual(desc["wavetables"]["osc1"]["name"], "Triad Glass")

            params_info = tool_list_surge_parameters()
            self.assertTrue(params_info["ok"])
            self.assertIn("formant_sweep", params_info["built_in_wavetables"])

            # Verify list_catalog discovers Surge XT user & Additional Content wavetables and patches
            wt_root = surge_user_wavetables_dir(fake_home)
            ac_wt = wt_root / "Additional Content/BassTables Vol. 1"
            ac_wt.mkdir(parents=True, exist_ok=True)
            (ac_wt / "SubGrowl.wt").write_bytes(b"vawt")
            (wt_root / "MyCustom.wt").write_bytes(b"vawt")

            p_root = surge_user_presets_root(fake_home)
            ac_p = p_root / "Additional Content/Philippe Favre Patches 2024"
            ac_p.mkdir(parents=True, exist_ok=True)
            (ac_p / "WarmKeys.fxp").write_bytes(b"CcnK")

            with mock.patch("pazo.mcp_server.Path.home", return_value=fake_home):
                cat_wt = tool_list_catalog(category="surge_wavetables", summary=False)
                self.assertTrue(cat_wt["ok"], cat_wt)
                by_name = {i["name"]: i for i in cat_wt["items"]["surge_wavetables"]}
                self.assertEqual(by_name["SubGrowl"]["origin"], "additional_content")
                self.assertEqual(by_name["MyCustom"]["origin"], "user")

                cat_p = tool_list_catalog(category="surge_presets", summary=False)
                self.assertTrue(cat_p["ok"], cat_p)
                p_by_name = {i["name"]: i for i in cat_p["items"]["surge_presets"]}
                self.assertEqual(p_by_name["WarmKeys"]["origin"], "additional_content")

    def test_list_catalog_reports_pazo_origin_for_pazo_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            kits = reza_kits_dir(fake_home)
            (kits / "Pazo").mkdir(parents=True)
            (kits / "Pazo" / "Synced.rezakit").write_text("<REZA/>", encoding="utf-8")
            (kits / "Mine.rezakit").write_text("<REZA/>", encoding="utf-8")
            with mock.patch("pazo.mcp_server.Path.home", return_value=fake_home):
                cat = tool_list_catalog(category="reza_kits", summary=False)
            by_name = {i["name"]: i for i in cat["items"]["reza_kits"]}
            self.assertEqual(by_name["Synced"]["origin"], "pazo")
            self.assertEqual(by_name["Mine"]["origin"], "user")


def _casal_song(**over: object) -> dict:
    song: dict = {
        "format": "casal-song",
        "version": 1,
        "name": "T",
        "bpm": 100,
        "key": {"root": "E", "scale": "Phrygian"},
        "parts": [
            {
                "name": "A",
                "bars": 4,
                "chord": {"cells": [{"degree": 0, "quality": "auto"}, {"degree": 3, "quality": "auto"}]},
            }
        ],
        "tracks": [
            {
                "name": "Lead",
                "patterns": [
                    {"lanes": {"pitchA": {"length": 4, "steps": [0, 2, 4, 6]}, "gate": {"length": 4, "steps": [1, 1, 1, 1]}}}
                ],
            }
        ],
    }
    song.update(over)
    return song


class CasalCatalogAndScaleTests(unittest.TestCase):
    def test_list_catalog_skips_casal_songs_its_validator_rejects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            songs = casal_songs_dir(fake_home)
            songs.mkdir(parents=True)
            (songs / "Good.casalsong").write_text(json.dumps(_casal_song(name="Good")), encoding="utf-8")
            (songs / "OldV2.casalsong").write_text(json.dumps(_casal_song(name="OldV2", version=2)), encoding="utf-8")
            (songs / "Broken.casalsong").write_text("{not json", encoding="utf-8")
            with mock.patch("pazo.mcp_server.Path.home", return_value=fake_home):
                cat = tool_list_catalog(category="casal_songs", summary=False)
            names = [i["name"] for i in cat["items"]["casal_songs"]]
            self.assertEqual(names, ["Good"])
            self.assertEqual(cat["counts"]["casal_songs"], 1)
            skipped = {Path(e["path"]).name: e["error"] for e in cat["skipped_invalid"]["casal_songs"]}
            self.assertEqual(set(skipped), {"OldV2.casalsong", "Broken.casalsong"})
            self.assertIn("version must be 1", skipped["OldV2.casalsong"])

    def test_list_catalog_has_no_skipped_key_when_all_valid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            songs = casal_songs_dir(fake_home)
            songs.mkdir(parents=True)
            (songs / "Good.casalsong").write_text(json.dumps(_casal_song(name="Good")), encoding="utf-8")
            with mock.patch("pazo.mcp_server.Path.home", return_value=fake_home):
                cat = tool_list_catalog(category="casal_songs", summary=False)
            self.assertNotIn("skipped_invalid", cat)

    def _validate(self, song: dict) -> dict:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "s.casalsong"
            f.write_text(json.dumps(song), encoding="utf-8")
            return tool_validate_asset(str(f))

    def test_validate_casal_song_in_mode_has_no_scale_warning(self) -> None:
        res = self._validate(_casal_song())
        self.assertTrue(res["valid"], res)
        self.assertEqual(res["warnings"], [])

    def test_validate_casal_song_warns_on_transpose_leaving_mode(self) -> None:
        song = _casal_song()
        song["tracks"][0]["patterns"][0]["lanes"]["transpose"] = {"on": True, "length": 4, "steps": [24, 24, 27, 24]}
        res = self._validate(song)
        self.assertTrue(res["valid"], res)
        self.assertTrue(any("E Phrygian" in w and "transpose" in w for w in res["warnings"]), res["warnings"])

    def test_validate_casal_song_octave_transpose_is_fine(self) -> None:
        song = _casal_song()
        song["tracks"][0]["patterns"][0]["lanes"]["transpose"] = {"on": True, "length": 2, "steps": [36, 12]}
        self.assertEqual(self._validate(song)["warnings"], [])

    def test_validate_casal_song_warns_on_chord_quality_outside_mode(self) -> None:
        song = _casal_song()
        # E Phrygian degree 0 = E; a major triad needs G# (not in the mode).
        song["parts"][0]["chord"]["cells"][0]["quality"] = "maj"
        res = self._validate(song)
        self.assertTrue(res["valid"], res)
        self.assertTrue(any("E Phrygian" in w and "maj" in w for w in res["warnings"]), res["warnings"])

    def test_validate_casal_song_part_key_overrides_song_key(self) -> None:
        song = _casal_song()
        song["parts"][0]["chord"]["cells"][0]["quality"] = "maj"
        song["parts"][0]["key"] = {"root": "E", "scale": "Major"}
        self.assertEqual(self._validate(song)["warnings"], [])



@unittest.skipIf(sys.platform == "win32", "the fake pazo-midi is a shebang script")
class NativeSongCheckTests(unittest.TestCase):
    """validate_asset asks the plugin's own loader (SPEC 12.1)."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.helper = self.root / "bin" / "pazo-midi"
        patcher = mock.patch.dict(os.environ, {"PAZO_MIDI_BIN": str(self.helper)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.trado = self.root / "breaks.tradosong"
        self.trado.write_text(json.dumps(_sample_trado_song()), encoding="utf-8")
        self.casal = self.root / "a.casalsong"
        self.casal.write_text(json.dumps(_casal_song()), encoding="utf-8")

    def test_song_the_plugin_rejects_is_invalid(self) -> None:
        reason = "styles[0].anchor[0].pattern.kick: tiene 4 compases y el máximo es 2"
        write_fake_pazo_midi(self.helper, reject_song=reason)
        for path, name in ((self.trado, "Trado"), (self.casal, "Casal")):
            res = tool_validate_asset(str(path))
            self.assertFalse(res["valid"], res)
            self.assertEqual(res["errors"], [f"{name} rejects this song when loading it: {reason}"])
        plugins = [c["args"][c["args"].index("--plugin") + 1] for c in read_calls(self.helper)]
        self.assertEqual(plugins, ["trado", "casal"])

    def test_song_the_plugin_loads_is_valid(self) -> None:
        write_fake_pazo_midi(self.helper)
        for path in (self.trado, self.casal):
            res = tool_validate_asset(str(path))
            self.assertTrue(res["valid"], res)
            self.assertEqual(res["warnings"], [])

    def test_python_errors_skip_the_helper(self) -> None:
        write_fake_pazo_midi(self.helper, reject_song="never asked")
        self.trado.write_text(json.dumps({"schema": 1, "type": "song", "parts": []}), encoding="utf-8")
        res = tool_validate_asset(str(self.trado))
        self.assertFalse(res["valid"])
        self.assertNotIn("never asked", " ".join(res["errors"]))
        self.assertEqual(read_calls(self.helper), [])

    def test_without_helper_the_song_passes_with_a_warning(self) -> None:
        res = tool_validate_asset(str(self.trado))
        self.assertTrue(res["valid"], res)
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("Not checked by Trado's own loader", res["warnings"][0])


def test_validate_asset_reads_relative_paths_from_the_workspace(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))
    (tmp_path / "qa").mkdir()
    (tmp_path / "qa" / "broken.casalsong").write_text("{}", encoding="utf-8")
    result = tool_validate_asset("qa/broken.casalsong")
    assert result["path"] == str((tmp_path / "qa" / "broken.casalsong").resolve())
    assert result["kind"] == "casalsong" or "File not found" not in " ".join(result["errors"])
    batch = tool_validate_asset(paths=["qa/broken.casalsong", "../outside.casalsong"])
    assert "File not found" not in " ".join(batch["results"][0]["errors"])
    assert "'..'" in batch["results"][1]["errors"][0]


if __name__ == "__main__":
    unittest.main()


def test_the_server_offers_every_product():
    pytest.importorskip("mcp")

    def listed(server):
        return {tool.name: tool.model_dump(by_alias=True) for tool in asyncio.run(server.list_tools())}

    full = create_mcp_server()
    # Reza is offered like any product; a machine without it learns that from doctor, not from a block.
    assert "reza" in json.dumps(listed(full)).lower()
    assert "say so and continue" in full.instructions


def test_list_catalog_matches_multi_word_queries(tmp_path, monkeypatch):
    import pazo.mcp_server as mcp_server

    songs_dir = tmp_path / "Trado" / "Songs"
    songs_dir.mkdir(parents=True)
    (songs_dir / "Midnight Acid Groove.tradosong").write_text(
        json.dumps({"schema": 1, "type": "song", "name": "Midnight Acid Groove", "tempo": 128, "parts": [{"name": "A", "bars": 4}]}),
        encoding="utf-8",
    )
    (songs_dir / "Morning Breeze.tradosong").write_text(
        json.dumps({"schema": 1, "type": "song", "name": "Morning Breeze", "tempo": 90, "parts": [{"name": "A", "bars": 4}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(mcp_server, "trado_songs_dir", lambda home=None, **kw: songs_dir)
    res = tool_list_catalog(category="trado_songs", query="groove midnight")
    assert res["ok"] is True
    names = [item["name"] for item in res["items"]["trado_songs"]]
    assert names == ["Midnight Acid Groove"]


@pytest.mark.parametrize("synth", ["vital", "surge"])
def test_preset_tools_replace_a_file_only_when_told_to(synth, tmp_path):
    create, edit, sketch, ext = {
        "vital": (tool_create_vital_preset, tool_edit_vital_preset, lambda: vital_sketch(), ".vital"),
        "surge": (tool_create_surge_preset, tool_edit_surge_preset, lambda: surge_sketch("melody"), ".fxp"),
    }[synth]
    mine, other, export = tmp_path / f"mine{ext}", tmp_path / f"other{ext}", tmp_path / "mine.vstpreset"
    other.write_text("keep me", encoding="utf-8")
    export.write_text("keep me", encoding="utf-8")

    refused = create(output_path=str(other), preset_name="Copper Reed", role="melody", **sketch())
    assert not refused["ok"] and "overwrite=true" in refused["error"]
    # A taken export path stops the call before the preset itself is written.
    refused = create(output_path=str(mine), preset_name="Copper Reed", role="melody", vstpreset_path=str(export), **sketch())
    assert not refused["ok"] and "vstpreset_path" in refused["error"] and not mine.exists()

    assert create(output_path=str(mine), preset_name="Copper Reed", role="melody", **sketch())["ok"]
    before = mine.read_bytes()
    assert edit(preset_path=str(mine), role="melody", preset_name="Copper Reed Two")["ok"]
    assert edit(preset_path=str(mine), output_path=str(mine), role="melody", preset_name="Copper Reed Three")["ok"]
    assert mine.read_bytes() != before
    refused = edit(preset_path=str(mine), output_path=str(other), role="melody")
    assert not refused["ok"] and "overwrite=true" in refused["error"]
    assert other.read_text(encoding="utf-8") == export.read_text(encoding="utf-8") == "keep me"
    assert edit(preset_path=str(mine), output_path=str(other), role="melody", overwrite=True)["ok"]
    assert create(output_path=str(mine), preset_name="Copper Reed", role="melody", overwrite=True, **sketch())["ok"]


def test_workspace_and_render_files_are_not_replaced_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path))
    assert tool_write_workspace_file("a/b.style", "one")["ok"]
    refused = tool_write_workspace_file("a/b.style", "two")
    assert not refused["ok"] and "overwrite=true" in refused["error"]
    assert (tmp_path / "a/b.style").read_text(encoding="utf-8") == "one"
    assert tool_write_workspace_file("a/b.style", "two", overwrite=True)["ok"]

    reference, preset = tmp_path / "ref.wav", tmp_path / "x.vital"
    reference.write_bytes(b"ref")
    preset.write_text("{}", encoding="utf-8")
    refused = tool_compare_preset_audio(str(reference), preset_path=str(preset), save_render_path=str(reference))
    assert not refused["ok"] and "save_render_path" in refused["error"] and reference.read_bytes() == b"ref"
