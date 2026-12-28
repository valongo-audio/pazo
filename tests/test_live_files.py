"""`apply_live_edit` with a file `path` and with Reza's `kit_key`."""

from __future__ import annotations

import copy
import json
import os
import xml.etree.ElementTree as ET

import pytest

from pazo.builders.reza_state import KICK_A_BASE_FREQ_HZ, RezaBuildOptions, build_reza_state_xml
from pazo.link import LiveBridgeClient, LiveSessionManager
from pazo.paths import casal_songs_dir, reza_kits_dir
from test_link import FakeLinkEnv, _base_state, _valid_casal_song, _valid_reza_xml, _valid_trado_song


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home/AppData/Roaming"))
    monkeypatch.setenv("PAZO_WORKSPACE_DIR", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "link").mkdir()
    fake = FakeLinkEnv(tmp_path / "link", _base_state())
    monkeypatch.setenv("PAZO_LINK_BIN", str(fake.bin_path))
    monkeypatch.setenv("PAZO_LIVE_DIR", str(fake.live_dir))
    monkeypatch.setenv("FAKE_LINK_STATE", str(fake.state_path))
    mgr = LiveSessionManager(LiveBridgeClient())
    assert mgr.read_session()["ok"]
    return fake, mgr, tmp_path / "ws"


def _put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return path


def _payload(fake, inst_id):
    return fake.read_state()["instances"][inst_id]["payload"]


def _macro_tune(xml):
    return float(ET.fromstring(xml).find("MASTER").attrib["master_macro_tune"])


def _multitrack():
    song = _valid_casal_song("Two tracks")
    patterns = song.pop("patterns")
    song["tracks"] = [{"name": n, "patterns": copy.deepcopy(patterns)} for n in ("Low", "Pad")]
    return song


def _error(result, inst_id):
    assert not result["ok"], result
    return " ".join(result["validation_errors"][inst_id])


def test_workspace_and_library_files_fill_instances_in_one_push(live):
    fake, mgr, ws = live
    drums, chords = _valid_trado_song("From disk", "1111000011110000"), _valid_casal_song("Library", root="F")
    _put(ws / "tune/drums.tradosong", drums)
    chords_path = _put(casal_songs_dir() / "chords.casalsong", chords)
    kit_path = _put(reza_kits_dir() / "Factory/club/kit.rezakit", _valid_reza_xml("Factory kit"))
    result = mgr.apply_edit([
        {"id": "trado-1", "path": "tune/drums.tradosong", "replace_all": True},
        {"id": "casal-1", "path": str(chords_path), "replace_all": True},
        {"id": "reza-1", "path": str(kit_path), "replace_all": True},
    ])
    assert result["ok"], result
    assert fake.read_state()["push_count"] == 1
    assert _payload(fake, "trado-1") == drums
    assert _payload(fake, "casal-1") == chords
    assert "Factory kit" in _payload(fake, "reza-1")


def test_a_file_that_drops_live_content_still_needs_replace_all(live):
    fake, mgr, ws = live
    song = _valid_trado_song()
    song["parts"] = song["parts"][:1]
    _put(ws / "short.tradosong", song)
    result = mgr.apply_edit([{"id": "trado-1", "path": "short.tradosong"}])
    assert result["status"] == "would_clear", result
    assert fake.read_state()["push_count"] == 0


@pytest.mark.parametrize("track", ["pad", 2])
def test_one_track_of_a_casal_song_is_loaded(live, track):
    fake, mgr, ws = live
    song = _multitrack()
    _put(ws / "band.casalsong", song)
    edit = {"id": "casal-1", "path": "band.casalsong", "replace_all": True}
    message = _error(mgr.apply_edit([edit]), "casal-1")
    assert "Low" in message and "Pad" in message
    for wrong in ("Nope", 0, 3, True):
        assert "'track'" in _error(mgr.apply_edit([{**edit, "track": wrong}]), "casal-1")
    result = mgr.apply_edit([{**edit, "track": track}])
    assert result["ok"], result
    assert _payload(fake, "casal-1")["tracks"] == [song["tracks"][1]]


def test_the_live_track_name_picks_the_casal_track(live):
    fake, mgr, ws = live
    song = _multitrack()
    song["tracks"][1]["name"] = "BASS"  # the open instance is labelled "Bass"
    _put(ws / "band.casalsong", song)
    assert mgr.apply_edit([{"id": "casal-1", "path": "band.casalsong", "replace_all": True}])["ok"]
    assert _payload(fake, "casal-1")["tracks"][0]["name"] == "BASS"


def test_files_outside_the_allowed_folders_or_of_another_kind_are_refused(live, tmp_path):
    fake, mgr, ws = live
    outside = _put(tmp_path / "secret.tradosong", _valid_trado_song())
    os.symlink(outside, ws / "link.tradosong")
    _put(ws / "kit.rezakit", _valid_reza_xml())
    _put(ws / "broken.tradosong", "{")
    for path, expected in (
        (str(outside), "must be inside"), ("../secret.tradosong", "must be inside"),
        ("link.tradosong", "must be inside"), ("kit.rezakit", "loads"), ("gone.tradosong", "not found"),
        ("broken.tradosong", "Could not read"), ("", "non-empty"),
    ):
        assert expected in _error(mgr.apply_edit([{"id": "trado-1", "path": path}]), "trado-1"), path
    assert fake.read_state()["push_count"] == 0


def test_kit_key_matches_the_kit_builder_alone_and_with_a_file(live):
    fake, mgr, ws = live
    kit = _valid_reza_xml("Tuned")
    _put(ws / "kit.rezakit", kit)
    expected = _macro_tune(build_reza_state_xml(kit, RezaBuildOptions(kit_key="F#")))
    assert expected != 0
    loaded = mgr.apply_edit([{"id": "reza-1", "path": "kit.rezakit", "kit_key": "f#", "replace_all": True}])
    assert loaded["ok"], loaded
    assert _macro_tune(_payload(fake, "reza-1")) == pytest.approx(expected)
    assert mgr.read_session()["ok"]
    alone = mgr.apply_edit([{"id": "reza-1", "kit_key": "A"}])
    assert alone["ok"], alone
    expected = _macro_tune(build_reza_state_xml(kit, RezaBuildOptions(kit_key="A")))
    assert _macro_tune(_payload(fake, "reza-1")) == pytest.approx(expected)


def test_kit_key_follows_kick_changes_in_the_same_edit(live):
    fake, mgr, _ = live
    result = mgr.apply_edit([
        {"id": "reza-1", "kit_key": "C", "ops": [{"op": "set", "path": "voice/0/tune", "value": 3}]}
    ])
    assert result["ok"], result
    xml = _payload(fake, "reza-1")
    kick = ET.fromstring(xml).find("VOICE[@index='0']")
    assert float(kick.attrib["tune"]) == 3
    expected = _macro_tune(build_reza_state_xml(xml, RezaBuildOptions(kit_key="C")))
    assert _macro_tune(xml) == pytest.approx(expected)
    assert int(float(kick.attrib["model"])) in KICK_A_BASE_FREQ_HZ


def test_entry_fields_are_checked(live):
    _, mgr, _ = live
    assert "only applies to a Reza" in _error(mgr.apply_edit([{"id": "trado-1", "ops": [], "kit_key": "A"}]), "trado-1")
    assert "note name" in _error(mgr.apply_edit([{"id": "reza-1", "kit_key": "H"}]), "reza-1")
    assert "exactly one" in _error(mgr.apply_edit([{"id": "trado-1", "path": "a", "payload": {}}]), "trado-1")
    assert "'track'" in _error(mgr.apply_edit([{"id": "trado-1", "path": "a", "track": "x"}]), "trado-1")
