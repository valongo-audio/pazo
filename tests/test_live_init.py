"""Unit tests for `init_live_session` MCP tool and `pazo link init` CLI."""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from synth_sketch import surge_sketch, vital_sketch
from pazo.builders.casal_state import apply_casal_arrangement, validate_casal_song
from pazo.builders.reza_state import MASTER_PARAM_SPECS, VOICE_PARAM_SPECS, compute_macro_tune_for_key
from pazo.builders.trado_state import apply_trado_arrangement, validate_trado_song
from pazo.cli import main as cli_main
from pazo.link import (
    LiveBridgeClient,
    build_silent_casal_song,
    build_silent_trado_song,
    init_live_session,
    validate_live_payload,
)
from pazo.manifest import load_manifest
from pazo.mcp_server import create_mcp_server, tool_init_live_session
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset
from test_link import FakeLinkEnv, _valid_casal_song, _valid_reza_xml, _valid_trado_song


def _five_track_casal_song() -> dict[str, Any]:
    def _track(name: str, voice_mode: str = "mono", pitch: int = 0) -> dict[str, Any]:
        return {
            "name": name,
            "patterns": [
                {
                    "name": "Intro",
                    "rate": "1/16",
                    "voice": {"mode": voice_mode},
                    "lanes": {
                        "gate": {"length": 16, "steps": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]},
                        "pitchA": {"length": 16, "steps": [pitch] * 16},
                    },
                },
                {
                    "name": "Main",
                    "rate": "1/16",
                    "voice": {"mode": voice_mode},
                    "lanes": {
                        "gate": {"length": 16, "steps": [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0]},
                        "pitchA": {"length": 16, "steps": [pitch] * 16},
                    },
                },
            ],
        }

    return {
        "format": "casal-song",
        "version": 1,
        "id": "template-demo",
        "name": "Template Demo",
        "bpm": 124,
        "key": {"root": "F#", "scale": "Natural minor"},
        "parts": [
            {"name": "Intro", "bars": 4},
            {"name": "Main", "bars": 8},
        ],
        "tracks": [
            _track("Bass", "mono", 0),
            _track("Chords", "chord", 2),
            _track("Arp", "mono", 4),
            _track("Lead", "mono", 7),
            _track("Pad", "chord", 0),
        ],
    }


def _build_session_fixtures(
    session_dir: Path,
    *,
    include_tracks: tuple[str, ...] = ("drums", "bass", "chords", "arpeggio", "melody", "pad"),
    tempo: float = 124.0,
    time_signature: str = "4/4",
    use_arrangement: bool = True,
) -> Path:
    session_dir.mkdir(parents=True, exist_ok=True)

    trado_path = session_dir / "drums.song"
    trado_path.write_text(json.dumps(_valid_trado_song("Template Demo")), encoding="utf-8")

    casal_path = session_dir / "harmony.casalsong"
    casal_path.write_text(json.dumps(_five_track_casal_song()), encoding="utf-8")

    reza_path = session_dir / "kit.rezakit"
    reza_path.write_text(_valid_reza_xml("Template Kit"), encoding="utf-8")

    vital_bass = session_dir / "bass.vital"
    create_vital_preset(
        output_path=vital_bass,
        preset_name="Live Bass",
        role="bass",
        comments="Warm mono bass for live template test.",
        **vital_sketch("bass"),
    )

    vital_lead = session_dir / "lead.vital"
    create_vital_preset(
        output_path=vital_lead,
        preset_name="Live Lead",
        role="melody",
        comments="Expressive lead for live template test.",
        **vital_sketch("melody"),
    )

    surge_chords = session_dir / "chords.fxp"
    create_surge_preset(
        output_path=surge_chords,
        preset_name="Live Chords",
        role="chords",
        comments="Rich polyphonic chords for live template test.",
        **surge_sketch("chords"),
    )

    surge_arp = session_dir / "arp.fxp"
    create_surge_preset(
        output_path=surge_arp,
        preset_name="Live Arp",
        role="arpeggio",
        comments="Crisp pluck arp for live template test.",
        **surge_sketch("arpeggio"),
    )

    vital_pad = session_dir / "pad.vital"
    create_vital_preset(
        output_path=vital_pad,
        preset_name="Live Pad",
        role="pad",
        comments="Lush wide pad for live template test.",
        **vital_sketch("pad"),
    )

    tracks: list[dict[str, Any]] = []
    if "drums" in include_tracks:
        tracks.append(
            {
                "name": "Drums",
                "role": "drums",
                "chain": "trado",
                "trado": {"song": "drums.song"},
            }
        )
    if "reza" in include_tracks:
        # Reza is its own chain: it does not ride on a Trado track.
        tracks.append(
            {
                "name": "Kit",
                "role": "drums",
                "chain": "reza",
                "reza": {"kit": "kit.rezakit", "tune_scope": "tonal"},
            }
        )
    if "bass" in include_tracks:
        tracks.append(
            {
                "name": "Bass",
                "role": "bass",
                "chain": "casal_vital",
                "casal": {"song": "harmony.casalsong", "track": "Bass"},
                "vital": {"preset": "bass.vital"},
            }
        )
    if "chords" in include_tracks:
        tracks.append(
            {
                "name": "Chords",
                "role": "chords",
                "chain": "casal_surge",
                "casal": {"song": "harmony.casalsong", "track": "Chords"},
                "surge": {"preset": "chords.fxp"},
            }
        )
    if "arpeggio" in include_tracks:
        tracks.append(
            {
                "name": "Arp",
                "role": "arpeggio",
                "chain": "casal_surge",
                "casal": {"song": "harmony.casalsong", "track": "Arp"},
                "surge": {"preset": "arp.fxp"},
            }
        )
    if "melody" in include_tracks:
        tracks.append(
            {
                "name": "Lead",
                "role": "melody",
                "chain": "casal_vital",
                "casal": {"song": "harmony.casalsong", "track": "Lead"},
                "vital": {"preset": "lead.vital"},
            }
        )
    if "pad" in include_tracks:
        tracks.append(
            {
                "name": "Pad",
                "role": "pad",
                "chain": "casal_vital",
                "casal": {"song": "harmony.casalsong", "track": "Pad"},
                "vital": {"preset": "pad.vital"},
            }
        )

    manifest_data: dict[str, Any] = {
        "schema": 1,
        "title": "Midnight Drive",
        "tempo": tempo,
        "time_signature": time_signature,
        "key": "F# Natural minor",
        "tracks": tracks,
    }
    if use_arrangement:
        manifest_data["arrangement"] = [
            {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
            {"name": "Chorus", "bars": 8, "trado_part": 1, "casal_part": 1},
        ]

    manifest_path = session_dir / "session.pazo.json"
    manifest_path.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")
    return manifest_path


def _template_6track_state(*, include_reza: bool = True, playing: bool = False) -> dict[str, Any]:
    instances: dict[str, dict[str, Any]] = {
        "trado-1": {
            "kind": "trado",
            "track": "Drums",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 3,
            "payload": _valid_trado_song("Old Song"),
        },
        "casal-1": {
            "kind": "casal",
            "track": "Bass",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 5,
            "payload": _valid_casal_song("Old Song"),
        },
        "casal-2": {
            "kind": "casal",
            "track": "Chords",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 2,
            "payload": _valid_casal_song("Old Song"),
        },
        "casal-3": {
            "kind": "casal",
            "track": "Arp",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 4,
            "payload": _valid_casal_song("Old Song"),
        },
        "casal-4": {
            "kind": "casal",
            "track": "Lead",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 6,
            "payload": _valid_casal_song("Old Song"),
        },
        "casal-5": {
            "kind": "casal",
            "track": "Pad",
            "song_name": "Old Song",
            "active_part": 1,
            "song_mode": True,
            "playing": playing,
            "edit_rev": 7,
            "payload": _valid_casal_song("Old Song"),
        },
    }
    if include_reza:
        instances["reza-1"] = {
            "kind": "reza",
            "track": "Drums",
            "song_name": "Old Kit",
            "active_part": 0,
            "song_mode": False,
            "playing": False,
            "edit_rev": 1,
            "payload": _valid_reza_xml("Old Kit"),
        }
    return {
        "mode": "ok",
        "pull_gen": 0,
        "push_gen": 0,
        "push_count": 0,
        "instances": instances,
    }


def _wire_fake_env(monkeypatch: pytest.MonkeyPatch, fake: FakeLinkEnv, home: Path) -> LiveBridgeClient:
    monkeypatch.setenv("PAZO_LINK_BIN", str(fake.bin_path))
    monkeypatch.setenv("PAZO_LIVE_DIR", str(fake.live_dir))
    monkeypatch.setenv("FAKE_LINK_STATE", str(fake.state_path))
    monkeypatch.setenv("HOME", str(home))
    return LiveBridgeClient(binary_path=fake.bin_path, live_dir=fake.live_dir)


@pytest.mark.parametrize(("kind", "limit"), [("trado", 24), ("casal", 32)])
@pytest.mark.parametrize("paired", [True, False], ids=["paired", "silent"])
@pytest.mark.parametrize("character", ["A", "é"], ids=["ascii", "multibyte"])
@pytest.mark.parametrize("overflow", [0, 1, None], ids=["exact", "one-byte-over", "64-characters"])
def test_live_arrangement_label_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    limit: int,
    paired: bool,
    character: str,
    overflow: int | None,
) -> None:
    unit_bytes = len(character.encode("utf-8"))
    prefix = character * (limit // unit_bytes)
    if overflow == 0:
        # Two distinct labels that exactly fill the limit.
        names = [prefix, prefix[:-1] + ("B" if character == "A" else "ñ")]
    elif overflow == 1 and unit_bytes == 1:
        # Both labels would become the same label after truncation.
        names = [prefix + "X", prefix + "Y"]
    elif overflow == 1:
        # The final code point straddles the byte limit.
        names = [prefix[:-1] + "A" + suffix for suffix in ("é", "ñ")]
    else:
        names = [character * 63 + suffix for suffix in ("X", "Y")]

    inst_id = f"{kind}-1"
    state = _template_6track_state(include_reza=False)
    if not paired:
        state["instances"] = {inst_id: state["instances"][inst_id]}
    preset = tmp_path / "bass.vital"
    preset.write_text("{}", encoding="utf-8")  # Preset preparation is disabled.
    track: dict[str, Any] = {"name": "Bass", "role": "bass", "vital": {"preset": preset.name}}
    if paired:
        song = tmp_path / ("drums.song" if kind == "trado" else "bass.casalsong")
        song.write_text(json.dumps(state["instances"][inst_id]["payload"]), encoding="utf-8")
        if kind == "trado":
            track = {
                "name": "Drums",
                "role": "drums",
                "trado": {"song": song.name},
            }
        else:
            track["casal"] = {"song": song.name}

    manifest_path = tmp_path / "session.pazo.json"
    manifest_path.write_text(json.dumps({
        "schema": 1,
        "title": "Label Limits",
        "tempo": 124,
        "tracks": [track],
        "arrangement": [{"name": name, "bars": bars} for name, bars in zip(names, (4, 8))],
    }), encoding="utf-8")
    arrangement = load_manifest(manifest_path).arrangement
    assert [section.name for section in arrangement] == names
    if paired:
        apply_arrangement = apply_trado_arrangement if kind == "trado" else apply_casal_arrangement
        offline = apply_arrangement(song, arrangement)
        assert [part["name"] for part in offline["parts"]] == names

    fake = FakeLinkEnv(tmp_path / "bridge", state)
    client = _wire_fake_env(monkeypatch, fake, tmp_path)
    result = init_live_session(
        manifest_path, client=client, silence_unused=not paired, prepare_presets=False
    )
    pushed = fake.read_state()
    assert list(fake.live_dir.iterdir()) == []
    if overflow == 0:
        assert result["status"] == "applied", result
        assert pushed["push_count"] == 1
        payload = pushed["instances"][inst_id]["payload"]
        assert [(part["name"], part["bars"]) for part in payload["parts"]] == list(zip(names, (4, 8)))
        if kind == "casal":
            assert [pattern["name"] for pattern in payload["patterns"]] == names
            if paired:
                # The same names only exceed the limit when the spare Trado is silenced.
                retry = init_live_session(manifest_path, client=client, prepare_presets=False)
                assert retry["status"] == "validation_failed", retry
                assert "arrangement[0].name (Trado)" in retry["error"]
                assert fake.read_state()["push_count"] == 1
                assert list(fake.live_dir.iterdir()) == []
    else:
        assert result["status"] == "validation_failed", result
        assert pushed["push_count"] == 0
        assert pushed["instances"] == state["instances"]
        errors = result["validation_errors"]
        assert errors[0] in result["error"]
        for index in range(len(names)):
            assert any(
                f"arrangement[{index}].name ({kind.title()})" in error
                and f"{limit} UTF-8 bytes" in error
                for error in errors
            ), result


def test_full_6track_bootstrap_atomic_push_presets_and_checklist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        tempo=126,
        time_signature="6/8",
        include_tracks=("drums", "reza", "bass", "chords", "arpeggio", "melody", "pad"),
    )
    fake = FakeLinkEnv(tmp_path / "bridge", _template_6track_state(include_reza=True))
    client = _wire_fake_env(monkeypatch, fake, home)

    res = init_live_session(
        manifest_path,
        client=client,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res["ok"] is True, res
    assert res["status"] == "applied"
    assert res["gen"] == 1
    assert res["bpm"] == 126
    assert res["time_signature"] == "6/8"
    assert len(res["paired"]) == 7  # Trado + Reza (its own track) + 5 Casal tracks
    assert res["silenced"] == []

    # Exactly ONE atomic pazo-link push and zero leftover files in live/
    state = fake.read_state()
    assert state["push_count"] == 1
    assert list(fake.live_dir.iterdir()) == []

    # Every Casal instance received a projected single-track .casalsong with arrangement applied
    for inst_id, expected_track in (
        ("casal-1", "Bass"),
        ("casal-2", "Chords"),
        ("casal-3", "Arp"),
        ("casal-4", "Lead"),
        ("casal-5", "Pad"),
    ):
        payload = state["instances"][inst_id]["payload"]
        assert validate_casal_song(payload) == []
        assert len(payload["tracks"]) == 1
        assert payload["tracks"][0]["name"] == expected_track
        assert [p["name"] for p in payload["parts"]] == ["Intro", "Chorus"]
        assert [p["bars"] for p in payload["parts"]] == [4, 8]

    # Reza received Kit-Key-tuned <REZA version="16"> XML (F# = pitch class 6)
    reza_xml = state["instances"]["reza-1"]["payload"]
    reza_root = ET.fromstring(reza_xml)
    master_el = reza_root.find("MASTER")
    assert master_el is not None
    expected_tune = compute_macro_tune_for_key(0, 0.0, 6)
    assert float(master_el.attrib["master_macro_tune"]) == pytest.approx(expected_tune, abs=0.05)
    assert float(master_el.attrib["master_macro_tune_scope"]) == 1.0

    # Prepared Vital & Surge XT presets exist in Pazo/ user folders
    vital_presets = [p for p in res["presets"] if p["plugin"] == "vital"]
    surge_presets = [p for p in res["presets"] if p["plugin"] == "surge"]
    assert len(vital_presets) == 3  # Bass, Lead, Pad
    assert len(surge_presets) == 2  # Chords, Arp
    for item in (*vital_presets, *surge_presets):
        assert Path(item["path"]).is_file()

    # Checklist has BPM + 6/8 + all 5 synth presets, and does NOT mention Reza (since Reza was on bus)
    checklist_text = "\n".join(res["checklist"])
    assert "126 BPM" in checklist_text
    assert "6/8" in checklist_text
    assert "Midnight Drive · Bass.vital" in checklist_text
    assert "Midnight Drive · Chords.fxp" in checklist_text
    assert "Midnight Drive · Arp.fxp" in checklist_text
    assert "Midnight Drive · Lead.vital" in checklist_text
    assert "Midnight Drive · Pad.vital" in checklist_text
    assert "(Reza)" not in checklist_text


def test_smaller_song_silences_unused_casal_slots_and_aligns_bars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("drums", "bass", "melody"),
    )
    fake = FakeLinkEnv(tmp_path / "bridge", _template_6track_state(include_reza=True))
    client = _wire_fake_env(monkeypatch, fake, home)

    res = init_live_session(
        manifest_path,
        client=client,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res["ok"] is True, res
    assert len(res["paired"]) == 3  # Trado + Bass + Lead
    silenced_ids = {s["id"] for s in res["silenced"]}
    assert silenced_ids == {"casal-2", "casal-3", "casal-5"}  # Chords, Arp, Pad

    state = fake.read_state()
    assert state["push_count"] == 1
    for sid in silenced_ids:
        payload = state["instances"][sid]["payload"]
        assert validate_casal_song(payload) == []
        assert payload["format"] == "casal-song"
        assert payload["version"] == 1
        assert [p["bars"] for p in payload["parts"]] == [4, 8]
        assert len(payload["patterns"]) == 2
        for pat in payload["patterns"]:
            gate = pat["lanes"]["gate"]
            assert gate["on"] is True
            assert gate["steps"] == [0] * 16


def test_synth_only_manifest_silences_unpaired_trado_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("bass",),
    )
    fake = FakeLinkEnv(tmp_path / "bridge", _template_6track_state(include_reza=False))
    client = _wire_fake_env(monkeypatch, fake, home)

    res = init_live_session(
        manifest_path,
        client=client,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res["ok"] is True, res
    silenced_by_id = {s["id"]: s for s in res["silenced"]}
    assert "trado-1" in silenced_by_id
    trado_payload = fake.read_state()["instances"]["trado-1"]["payload"]
    assert validate_trado_song(trado_payload) == []
    assert all(part["rows"] == [] for part in trado_payload["parts"])


def test_reza_absent_from_bus_warns_and_adds_rezakit_to_checklist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("reza", "bass"),
    )
    fake = FakeLinkEnv(tmp_path / "bridge", _template_6track_state(include_reza=False))
    client = _wire_fake_env(monkeypatch, fake, home)

    res = init_live_session(
        manifest_path,
        client=client,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res["ok"] is True, res
    assert any("reza_not_on_bus" in w for w in res["warnings"])
    assert fake.read_state()["push_count"] == 1

    reza_entries = [p for p in res["presets"] if p["plugin"] == "reza"]
    assert len(reza_entries) == 1
    rezakit_path = Path(reza_entries[0]["path"])
    assert rezakit_path.is_file()
    assert any(str(rezakit_path) in line for line in res["checklist"])


def test_pairing_token_aliases_duplicate_slots_and_sole_unlabeled_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("bass", "chords"),
    )
    # Token-based names + duplicate Bass slot
    st = {
        "mode": "ok",
        "pull_gen": 0,
        "push_gen": 0,
        "push_count": 0,
        "instances": {
            "casal-b": {
                "kind": "casal",
                "track": "02 Casal Sub",
                "edit_rev": 1,
                "payload": _valid_casal_song(),
            },
            "casal-a": {
                "kind": "casal",
                "track": "02 Casal Sub",
                "edit_rev": 1,
                "payload": _valid_casal_song(),
            },
            "casal-k": {
                "kind": "casal",
                "track": "03 Synth Keys",
                "edit_rev": 1,
                "payload": _valid_casal_song(),
            },
        },
    }
    fake = FakeLinkEnv(tmp_path / "bridge1", st)
    client = _wire_fake_env(monkeypatch, fake, home)
    res = init_live_session(
        manifest_path,
        client=client,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res["ok"] is True, res
    assert any("duplicate_live_slots" in w for w in res["warnings"])
    paired_map = {p["track_name"]: p["id"] for p in res["paired"]}
    # Deterministic ascending id tie-break picks casal-a and silences casal-b
    assert paired_map == {"Bass": "casal-a", "Chords": "casal-k"}
    assert [s["id"] for s in res["silenced"]] == ["casal-b"]

    # Sole unlabeled Casal fallback (1 Casal track + 1 unlabeled live Casal)
    manifest_single = _build_session_fixtures(tmp_path / "session2", include_tracks=("bass",))
    st_unlabeled = {
        "mode": "ok",
        "pull_gen": 0,
        "push_gen": 0,
        "push_count": 0,
        "instances": {
            "casal-only": {
                "kind": "casal",
                "track": "",
                "edit_rev": 2,
                "payload": _valid_casal_song(),
            }
        },
    }
    fake2 = FakeLinkEnv(tmp_path / "bridge2", st_unlabeled)
    client2 = _wire_fake_env(monkeypatch, fake2, home)
    res2 = init_live_session(
        manifest_single,
        client=client2,
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res2["ok"] is True, res2
    assert any("unlabeled_casal_fallback" in w for w in res2["warnings"])
    assert res2["paired"][0]["id"] == "casal-only"


def test_error_conditions_missing_unmatched_unavailable_busy_conflict_and_queued(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("drums", "bass", "melody"),
    )

    # 1. bridge_unavailable (missing binary)
    missing_client = LiveBridgeClient(
        binary_path=tmp_path / "no-such-bin",
        live_dir=tmp_path / "live-empty",
    )
    res_unavail = init_live_session(manifest_path, client=missing_client, home=home)
    assert res_unavail["ok"] is False
    assert res_unavail["status"] == "bridge_unavailable"

    # 2. bridge_unavailable (exit code 2)
    st_no_bus = _template_6track_state()
    st_no_bus["mode"] = "no_bus"
    fake_nb = FakeLinkEnv(tmp_path / "b_nb", st_no_bus)
    res_nb = init_live_session(manifest_path, client=_wire_fake_env(monkeypatch, fake_nb, home), home=home)
    assert res_nb["ok"] is False
    assert res_nb["status"] == "bridge_unavailable"
    assert list(fake_nb.live_dir.iterdir()) == []

    # 3. busy (exit code 3)
    st_busy = _template_6track_state()
    st_busy["mode"] = "busy"
    fake_busy = FakeLinkEnv(tmp_path / "b_busy", st_busy)
    res_busy = init_live_session(manifest_path, client=_wire_fake_env(monkeypatch, fake_busy, home), home=home)
    assert res_busy["ok"] is False
    assert res_busy["status"] == "busy"
    assert list(fake_busy.live_dir.iterdir()) == []

    # 4. missing_instances (no Trado on bus)
    st_missing = _template_6track_state()
    del st_missing["instances"]["trado-1"]
    fake_miss = FakeLinkEnv(tmp_path / "b_miss", st_missing)
    res_miss = init_live_session(manifest_path, client=_wire_fake_env(monkeypatch, fake_miss, home), home=home)
    assert res_miss["ok"] is False
    assert res_miss["status"] == "missing_instances"
    assert fake_miss.read_state()["push_count"] == 0
    assert list(fake_miss.live_dir.iterdir()) == []

    # 5. unmatched_roles (2 Casal slots named Unrelated A/B)
    st_unmatched = {
        "mode": "ok",
        "pull_gen": 0,
        "push_gen": 0,
        "push_count": 0,
        "instances": {
            "trado-1": {"kind": "trado", "track": "Drums", "edit_rev": 1, "payload": _valid_trado_song()},
            "casal-1": {"kind": "casal", "track": "Alpha", "edit_rev": 1, "payload": _valid_casal_song()},
            "casal-2": {"kind": "casal", "track": "Beta", "edit_rev": 1, "payload": _valid_casal_song()},
        },
    }
    fake_unm = FakeLinkEnv(tmp_path / "b_unm", st_unmatched)
    res_unm = init_live_session(manifest_path, client=_wire_fake_env(monkeypatch, fake_unm, home), home=home)
    assert res_unm["ok"] is False
    assert res_unm["status"] == "unmatched_roles"
    assert len(res_unm["unmatched_tracks"]) == 2
    assert fake_unm.read_state()["push_count"] == 0
    assert list(fake_unm.live_dir.iterdir()) == []

    # 6. conflict / partial_conflict on edit_rev mismatch during push
    st_conf = _template_6track_state()
    st_conf["simulate_race_bump"] = {"casal-1": 1}
    fake_conf = FakeLinkEnv(tmp_path / "b_conf", st_conf)
    res_conf = init_live_session(manifest_path, client=_wire_fake_env(monkeypatch, fake_conf, home), home=home)
    assert res_conf["ok"] is False
    assert res_conf["status"] == "partial_conflict"
    assert len(res_conf["conflicts"]) == 1
    assert res_conf["conflicts"][0]["id"] == "casal-1"
    assert res_conf["conflicts"][0]["expected_edit_rev"] == 5
    assert res_conf["conflicts"][0]["current_edit_rev"] == 6
    assert list(fake_conf.live_dir.iterdir()) == []

    # 7. queued status (playing: true is valid non-error)
    st_playing = _template_6track_state(playing=True)
    fake_play = FakeLinkEnv(tmp_path / "b_play", st_playing)
    res_play = init_live_session(
        manifest_path,
        client=_wire_fake_env(monkeypatch, fake_play, home),
        home=home,
        platform_name="darwin",
        vst3_dirs=[],
    )
    assert res_play["ok"] is True, res_play
    assert res_play["status"] == "queued"
    assert res_play["results"]["trado-1"]["status"] == "queued"
    assert res_play["results"]["casal-1"]["status"] == "queued"


def test_mcp_tool_and_cli_link_init_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    manifest_path = _build_session_fixtures(
        tmp_path / "session",
        include_tracks=("drums", "bass"),
    )
    fake = FakeLinkEnv(tmp_path / "bridge", _template_6track_state(include_reza=True))
    _wire_fake_env(monkeypatch, fake, home)

    # MCP tool function smoke test
    mcp_res = tool_init_live_session(manifest_path=str(manifest_path), sync_vstpresets=False)
    assert mcp_res["ok"] is True, mcp_res
    assert mcp_res["status"] == "applied"
    assert len(mcp_res["paired"]) == 2

    # Verify MCP server registers init_live_session if mcp SDK is installed
    try:
        server = create_mcp_server()
        assert server is not None
    except ImportError:
        pass

    # CLI `pazo link init <manifest> --no-presets --json` smoke test
    rc = cli_main(["link", "init", str(manifest_path), "--no-presets", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["status"] == "applied"
    assert out["presets"] == []
    assert len(out["checklist"]) == 1  # only BPM when --no-presets and Reza is on bus

    # CLI human-readable output smoke test
    rc2 = cli_main(["link", "init", str(manifest_path), "--vstpresets"])
    assert rc2 == 0
    human_out = capsys.readouterr().out
    assert "[OK] Initialized live session: Midnight Drive" in human_out
    assert "Checklist:" in human_out


@pytest.mark.parametrize("tempo", [24.0, 480.0])
def test_silent_slot_songs_pass_the_live_checks(tempo: float) -> None:
    spec = SimpleNamespace(title="Ñandú nocturno " * 8, tempo=tempo, key=None, arrangement=())
    parts = [{"name": "Estribillo con una sección larguísima añadida", "bars": 8}]
    assert validate_live_payload("casal", build_silent_casal_song(spec, parts=parts)) == []
    assert validate_live_payload("trado", build_silent_trado_song(spec, parts=parts)) == []
