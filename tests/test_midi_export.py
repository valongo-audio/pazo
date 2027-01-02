"""`export_midi` / `pazo export-midi`: a song becomes a .mid through `pazo-midi render`."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from fake_pazo_midi import read_calls, write_fake_pazo_midi
from pazo import runlog
from pazo.cli import main as cli_main
from pazo.mcp_server import create_mcp_server, tool_export_midi
from pazo.midi_export import export_song_midi

_REAL_MIDI = Path(__file__).resolve().parents[2] / "casal-trado/build/pazo-midi"
_TRADO_SONG = Path(__file__).parent / "fixtures/trado_workflow/v1/song.json"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    path = write_fake_pazo_midi(tmp_path / "bin/pazo-midi")
    monkeypatch.setenv("PAZO_MIDI_BIN", str(path))
    return path


def _song(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.write_text("{}", encoding="utf-8")
    return path


def _render_args(helper: Path) -> dict[str, str]:
    args = read_calls(helper)[-1]["args"]
    assert args[0] == "render"
    return dict(zip(args[1::2], args[2::2]))


def test_casal_export_passes_every_option(tmp_path, helper):
    song = _song(tmp_path, "tune.casalsong")
    out, events = tmp_path / "out/tune.MID", tmp_path / "out/tune.json"
    res = export_song_midi(song, out, track=2, bpm=92.5, time_sig="7/8", bars=3, events_json_path=events)
    assert res["ok"] and res["plugin"] == "casal" and res["bars"] == 3 and res["events"] == 2
    assert res["path"] == str(out.resolve()) and res["events_json"] == str(events.resolve())
    assert res["duration_s"] == 6.0 and [p["name"] for p in res["parts"]] == ["Intro", "Drop"]
    assert out.read_bytes().startswith(b"MThd") and json.loads(events.read_text(encoding="utf-8"))
    args = _render_args(helper)
    assert (args["--plugin"], args["--track"], args["--bpm"], args["--time-sig"], args["--bars"]) == (
        "casal", "2", "92.5", "7/8", "3")


@pytest.mark.parametrize("name", ["beat.tradosong", "beat.SONG"])
def test_trado_export_applies_a_note_map(tmp_path, helper, name):
    song, kit = _song(tmp_path, name), _song(tmp_path, "gm.trado-map.json")
    res = export_song_midi(song, tmp_path / "beat.mid", kit_path=kit, bpm=120)
    assert res["ok"] and res["plugin"] == "trado" and "events_json" not in res
    args = _render_args(helper)
    assert args["--kit"] == str(kit.resolve()) and args["--bpm"] == "120" and "--track" not in args


@pytest.mark.parametrize("name", ["tune.casalsong", "beat.tradosong"])
@pytest.mark.parametrize(("content", "options", "passed"), [
    ('{"bpm": 72}', {}, "72"),
    ('\ufeff{"bpm": 72.5}', {}, "72.5"),
    ('{"bpm": 72}', {"bpm": 90}, "90"),
    ("{}", {}, None),
    ('{"bpm": 0}', {}, None),
    ('{"bpm": "72"}', {}, None),
    ('{"bpm": true}', {}, None),
    ("[]", {}, None),
    ("not json", {}, None),
])
def test_the_tempo_is_the_songs_unless_asked(tmp_path, helper, name, content, options, passed):
    song = tmp_path / name
    song.write_text(content, encoding="utf-8")
    assert export_song_midi(song, tmp_path / "a.mid", **options)["ok"]
    assert _render_args(helper).get("--bpm") == passed


def test_an_existing_output_needs_overwrite(tmp_path, helper):
    song, out = _song(tmp_path, "a.casalsong"), tmp_path / "a.mid"
    out.write_bytes(b"keep")
    refused = export_song_midi(song, out)
    assert not refused["ok"] and refused["code"] == "output_exists" and out.read_bytes() == b"keep"
    events = _song(tmp_path, "a.json")
    assert export_song_midi(song, tmp_path / "b.mid", events_json_path=events)["code"] == "output_exists"
    assert export_song_midi(song, out, overwrite=True)["ok"] and out.read_bytes().startswith(b"MThd")


@pytest.mark.parametrize(("source", "output", "options", "message"), [
    ("a.tradosong", "a.mid", {"track": "Bass"}, "track is for Casal"),
    ("a.casalsong", "a.mid", {"kit_path": "kit.json"}, "kit_path is for Trado"),
    ("a.casalsong", "a.midi", {}, "must end in .mid"),
    ("a.casalsong", "a.mid", {"events_json_path": "events.txt"}, "must end in .json"),
    ("a.txt", "a.mid", {}, "plugin='trado' or plugin='casal'"),
    ("a.casalsong", "a.mid", {"plugin": "reza"}, "plugin='trado' or plugin='casal'"),
    ("a.casalsong", "a.mid", {"bpm": 0}, "bpm is a number"),
    ("a.casalsong", "a.mid", {"bars": 0}, "bars is a whole number"),
    ("a.casalsong", "a.mid", {"time_sig": "4-4"}, "time_sig is N/D"),
    ("a.casalsong", "a.mid", {"time_sig": "4/5"}, "time_sig is N/D"),
])
def test_bad_input_never_starts_the_helper(tmp_path, helper, source, output, options, message):
    _song(tmp_path, source)
    res = export_song_midi(tmp_path / source, tmp_path / output, **options)
    assert not res["ok"] and message in res["error"]
    assert read_calls(helper) == [] and not (tmp_path / output).exists()


def test_missing_files_and_outputs_over_inputs(tmp_path, helper):
    song = _song(tmp_path, "song.json")
    assert "No such song file" in export_song_midi(tmp_path / "no.casalsong", tmp_path / "a.mid")["error"]
    over = export_song_midi(song, tmp_path / "a.mid", plugin="trado", events_json_path=song, overwrite=True)
    assert "overwrite an input" in over["error"] and song.read_text(encoding="utf-8") == "{}"


def test_an_unavailable_helper_says_so(tmp_path):
    res = export_song_midi(_song(tmp_path, "a.casalsong"), tmp_path / "a.mid",
                           env={"PAZO_MIDI_BIN": str(tmp_path / "nothing/pazo-midi")})
    assert not res["ok"] and res["code"] == "midi_export_unavailable" and "pazo doctor" in res["error"]


def test_a_song_the_plugin_refuses(tmp_path):
    helper = write_fake_pazo_midi(tmp_path / "pazo-midi", reject_song="not a Casal song")
    res = export_song_midi(_song(tmp_path, "a.casalsong"), tmp_path / "a.mid",
                           env={"PAZO_MIDI_BIN": str(helper)})
    assert res == {"ok": False, "code": "invalid_input", "error": "not a Casal song"}


def test_mcp_tool_resolves_relative_paths_in_the_workspace(tmp_path, helper, monkeypatch):
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path / "work"))
    (tmp_path / "work/tune").mkdir(parents=True)
    _song(tmp_path / "work/tune", "tune.casalsong")
    res = tool_export_midi("tune/tune.casalsong", "tune/tune.mid", track="Lead")
    assert res["ok"] and (tmp_path / "work/tune/tune.mid").is_file()
    assert not tool_export_midi("../outside.casalsong", "tune/x.mid")["ok"]
    assert "export_midi" in create_mcp_server()._tool_manager._tools


def test_cli_export_midi(tmp_path, helper, capsys):
    song, out = _song(tmp_path, "beat.tradosong"), tmp_path / "beat.mid"
    events = tmp_path / "beat.json"
    assert cli_main(["export-midi", str(song), "--out", str(out), "--bars", "2", "--events-json", str(events)]) == 0
    assert "wrote" in capsys.readouterr().out and out.is_file() and events.is_file()
    assert cli_main(["export-midi", str(song), "--out", str(out)]) == 1
    assert "already exists" in capsys.readouterr().out
    assert cli_main(["export-midi", str(song), "--out", str(out), "--overwrite", "--track", "1"]) == 1


def test_the_run_log_names_the_call_and_nothing_private(tmp_path, helper):
    env = {"HOME": str(tmp_path), "PAZO_LOG": "on"}
    log = runlog.setup_logging("cli", home=tmp_path, platform_name="darwin", env=env)
    try:
        song = _song(tmp_path, "secret-tune.casalsong")
        assert export_song_midi(song, tmp_path / "secret-out.mid", track="Secret Lead")["ok"]
    finally:
        runlog.shutdown_logging()
    text = Path(log).read_text(encoding="utf-8")
    assert "helper=pazo-midi sub=render status=ok exit=0" in text
    assert "secret" not in text.lower()


@pytest.mark.skipif(not _REAL_MIDI.is_file() and not shutil.which(os.environ.get("PAZO_TEST_REAL_MIDI_BIN", "")),
                    reason="no pazo-midi built in ../casal-trado/build")
def test_the_real_pazo_midi_renders_both_plugins(tmp_path):
    from test_mcp_server import _casal_song

    env = {"PAZO_MIDI_BIN": os.environ.get("PAZO_TEST_REAL_MIDI_BIN") or str(_REAL_MIDI)}
    casal = tmp_path / "a.casalsong"
    casal.write_text(json.dumps(_casal_song()), encoding="utf-8")
    trado = tmp_path / "b.tradosong"
    trado.write_text(_TRADO_SONG.read_text(encoding="utf-8"), encoding="utf-8")
    for song, plugin, bars in ((casal, "casal", 4), (trado, "trado", 2)):
        events = song.with_suffix(".events.json")
        res = export_song_midi(song, song.with_suffix(".mid"), events_json_path=events, env=env)
        assert res["ok"], res
        assert (res["plugin"], res["bars"]) == (plugin, bars) and res["events"] > 0
        assert song.with_suffix(".mid").read_bytes().startswith(b"MThd")
        assert json.loads(events.read_text(encoding="utf-8"))
        bpm = json.loads(song.read_text(encoding="utf-8")).get("bpm", 120)
        tempo = song.with_suffix(".mid").read_bytes().split(b"\xff\x51\x03", 1)[1][:3]
        assert int.from_bytes(tempo, "big") == round(60_000_000 / bpm)
