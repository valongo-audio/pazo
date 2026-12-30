"""Unit tests for the Pazo Live Session Bridge (`pazo.link`) against a fake `pazo-link` executable."""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from fake_pazo_midi import write_fake_executable
from pazo import link
from pazo.builders.reza_state import MASTER_PARAM_SPECS, REZA_NUM_VOICES, VOICE_PARAM_SPECS
from pazo.link import (
    BridgeBusyError,
    BridgeUnavailableError,
    LiveBridgeClient,
    LiveSessionManager,
    pazo_link_binary,
    pazo_live_dir,
    pazo_midi_binary,
    pazo_reza_binary,
)


@pytest.mark.parametrize("resolve, name, override_var", [
    (pazo_link_binary, "pazo-link", "PAZO_LINK_BIN"),
    (pazo_midi_binary, "pazo-midi", "PAZO_MIDI_BIN"),
])
def test_native_helper_macos_system_fallback(tmp_path, monkeypatch, resolve, name, override_var):
    system_bin = tmp_path / "system-bin"
    system_bin.mkdir()
    assert link._MACOS_SYSTEM_BIN_DIR == Path("/Library/Application Support/Valongo Audio/bin")
    monkeypatch.setattr(link, "_MACOS_SYSTEM_BIN_DIR", system_bin)
    home = tmp_path / "home"
    user_binary = home / "Library/Application Support/Valongo Audio/bin" / name
    system_binary = system_bin / name
    kw = {"home": home, "platform_name": "darwin"}

    assert resolve(**kw, env={}) == user_binary
    system_binary.touch()
    assert resolve(**kw, env={}) == system_binary
    user_binary.parent.mkdir(parents=True)
    user_binary.touch()
    assert resolve(**kw, env={}) == user_binary
    override = tmp_path / f"custom-{name}"
    assert resolve(**kw, env={override_var: f"  {override}  "}) == override

    assert resolve(home=home, platform_name="linux", env={}) == home / ".local/share/Valongo Audio/bin" / name
    (system_bin / "pazo-reza").touch()
    assert pazo_reza_binary(**kw, env={}) == user_binary.with_name("pazo-reza")


def _valid_casal_song(name: str = "Basalt Live", root: str = "A") -> dict[str, Any]:
    return {
        "format": "casal-song",
        "version": 1,
        "id": "basalt-live",
        "name": name,
        "bpm": 122,
        "key": {"root": root, "scale": "Natural minor"},
        "parts": [
            {"name": "Intro", "bars": 4},
            {"name": "Chorus", "bars": 8},
        ],
        "patterns": [
            {"name": "Intro", "rate": "1/16"},
            {"name": "Chorus", "rate": "1/16"},
        ],
    }


def _valid_trado_song(name: str = "Basalt Live", kick_steps: str = "1000100010001000") -> dict[str, Any]:
    return {
        "schema": 1,
        "type": "song",
        "name": name,
        "bpm": 122,
        "parts": [
            {
                "name": "Intro",
                "length": 16,
                "bars": 4,
                "rows": [{"instrument": "kick", "steps": kick_steps}],
            },
            {
                "name": "Drop",  # intentionally different label at position 2 to test part alignment
                "length": 16,
                "bars": 8,
                "rows": [{"instrument": "kick", "steps": kick_steps}],
            },
        ],
    }


def _valid_reza_xml(kit_name: str = "Basalt Kit", master_vol: float = 0.0) -> str:
    root = ET.Element("REZA", {"version": "1"})
    ET.SubElement(root, "GLOBAL", {"midiChannel": "0", "kitName": kit_name, "ccvoice": "0"})
    master_attrs: dict[str, str] = {}
    for pname, lo, hi in MASTER_PARAM_SPECS:
        val = master_vol if pname == "master_vol" else (0.0 if lo <= 0.0 <= hi else lo)
        master_attrs[pname] = f"{val:.2f}"
    ET.SubElement(root, "MASTER", master_attrs)
    for idx in range(REZA_NUM_VOICES):
        v_attrs: dict[str, str] = {
            "index": str(idx),
            "midiNote": str(36 + idx),
            "chokeGroup": "0",
            "outputBus": "0",
        }
        for pname, lo, hi in VOICE_PARAM_SPECS:
            val = 0.0 if lo <= 0.0 <= hi else lo
            v_attrs[pname] = f"{val:.2f}"
        ET.SubElement(root, "VOICE", v_attrs)
    return ET.tostring(root, encoding="unicode")


_FAKE_PAZO_LINK_SCRIPT = r"""import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if sys.argv[1:] == ["--version"]:
    print(json.dumps({"name": "pazo-link", "contract": 1, "version": "fake"}))
    sys.exit(0)

state_path = Path(os.environ["FAKE_LINK_STATE"])
live_dir = Path(os.environ["PAZO_LIVE_DIR"])
live_dir.mkdir(parents=True, exist_ok=True)

state = json.loads(state_path.read_text(encoding="utf-8"))
cmd = sys.argv[1] if len(sys.argv) > 1 else ""

mode = state.get("mode", "ok")
if mode == "no_bus":
    sys.stderr.write("No Link bus available\n")
    sys.exit(2)
if mode == "busy":
    print(json.dumps({"status": "busy", "error": "live/.lock held by another Pazo session"}))
    sys.exit(3)

if cmd == "list":
    state["list_count"] = state.get("list_count", 0) + 1
    out_list = []
    for inst_id, inst in state["instances"].items():
        if inst.get("gone"):
            continue
        if inst.get("list_omit", 0) > 0:
            inst["list_omit"] -= 1
            continue
        out_list.append({
            "id": inst_id,
            "kind": inst["kind"],
            "track": inst.get("track", ""),
            "song_name": inst.get("song_name", ""),
            "active_part": inst.get("active_part", 1),
            "song_mode": inst.get("song_mode", True),
            "playing": inst.get("playing", False),
            "edit_rev": inst["edit_rev"],
        })
    state_path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "ok", "instances": out_list}))
    sys.exit(0)

if cmd == "pull":
    state["pull_gen"] = state.get("pull_gen", 0) + 1
    gen = state["pull_gen"]
    index = []
    for inst_id, inst in state["instances"].items():
        if inst.get("gone"):
            continue
        snap_gen = inst.get("force_snap_gen", gen)
        if inst["kind"] == "reza":
            fname = f"{inst_id}.xml"
            wrapper = ET.Element("PAZO_LIVE", {
                "id": inst_id,
                "kind": "reza",
                "gen": str(snap_gen),
                "edit_rev": str(inst["edit_rev"]),
                "track": inst.get("track", ""),
                "song_name": inst.get("song_name", ""),
            })
            if inst.get("last_patch_cancelled"):
                wrapper.attrib["last_patch_cancelled"] = str(inst["last_patch_cancelled"])
            wrapper.append(ET.fromstring(inst["payload"]))
            (live_dir / fname).write_text(ET.tostring(wrapper, encoding="unicode"), encoding="utf-8")
        else:
            fname = f"{inst_id}.json"
            doc = {
                "id": inst_id,
                "kind": inst["kind"],
                "gen": snap_gen,
                "edit_rev": inst["edit_rev"],
                "track": inst.get("track", ""),
                "song_name": inst.get("song_name", ""),
                "active_part": inst.get("active_part", 1),
                "song_mode": inst.get("song_mode", True),
                "playing": inst.get("playing", False),
                "payload": inst["payload"],
            }
            if inst.get("note_map") is not None:
                doc["note_map"] = inst["note_map"]
            if inst.get("synth_profile") is not None:
                doc["synth_profile"] = inst["synth_profile"]
            if inst.get("last_patch_cancelled") is not None:
                doc["last_patch_cancelled"] = inst["last_patch_cancelled"]
            (live_dir / fname).write_text(json.dumps(doc), encoding="utf-8")
        inst["last_patch_cancelled"] = None
        index.append({
            "id": inst_id,
            "kind": inst["kind"],
            "track": inst.get("track", ""),
            "song_name": inst.get("song_name", ""),
            "active_part": inst.get("active_part", 1),
            "song_mode": inst.get("song_mode", True),
            "playing": inst.get("playing", False),
            "edit_rev": inst["edit_rev"],
            "file": fname,
        })
    state_path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "ok", "gen": gen, "instances": index}))
    sys.exit(0)

if cmd == "push":
    state["push_gen"] = state.get("push_gen", 0) + 1
    gen = state["push_gen"]
    state["push_count"] = state.get("push_count", 0) + 1
    results = {}

    # Optional simulated late-race user edit right as push arrives (fires once)
    race_edits = state.pop("simulate_race_bump", {})
    for race_id, delta in race_edits.items():
        if race_id in state["instances"]:
            state["instances"][race_id]["edit_rev"] += int(delta)

    for inst_id, inst in state["instances"].items():
        patch_file = live_dir / (f"{inst_id}.patch.xml" if inst["kind"] == "reza" else f"{inst_id}.patch.json")
        if not patch_file.is_file():
            continue
        if inst.get("force_timeout"):
            results[inst_id] = {"status": "timeout", "gen": gen, "message": "simulated timeout"}
            continue
        if inst.get("force_error"):
            results[inst_id] = {"status": "error", "gen": gen, "message": inst["force_error"]}
            continue

        if inst["kind"] == "reza":
            root = ET.fromstring(patch_file.read_text(encoding="utf-8"))
            expected_rev = int(root.attrib["edit_rev"])
            new_payload = ET.tostring(root.find("REZA"), encoding="unicode")
            pdoc = {}
        else:
            pdoc = json.loads(patch_file.read_text(encoding="utf-8"))
            expected_rev = int(pdoc["edit_rev"])
            new_payload = pdoc["payload"]

        if expected_rev != inst["edit_rev"]:
            results[inst_id] = {
                "status": "conflict",
                "gen": gen,
                "current_edit_rev": inst["edit_rev"],
                "message": "edit_rev mismatch",
            }
            continue

        inst["payload"] = new_payload
        for sk in ("song_mode", "note_map", "synth_profile"):
            if sk in pdoc:
                inst[sk] = pdoc[sk]
        # Seen on a real host: replacing a still queued patch keeps the same revision
        if not (inst.get("sticky_queued_rev") and inst.get("queued")):
            inst["edit_rev"] += 1
        inst["queued"] = bool(inst.get("playing"))
        after = inst.pop("after_push", None)
        if after:
            inst.update(after)
        apply_status = "queued" if inst.get("playing") else "applied"
        results[inst_id] = {
            "status": apply_status,
            "gen": gen,
            "new_edit_rev": inst.pop("ack_rev", inst["edit_rev"]),
        }

    state_path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "ok", "gen": gen, "results": results}))
    sys.exit(0)

sys.stderr.write(f"Unknown command: {cmd}\n")
sys.exit(1)
"""


class FakeLinkEnv:
    """Helper creating a temporary executable fake `pazo-link` and state file."""

    def __init__(self, tmp: Path, initial_state: dict[str, Any]) -> None:
        self.tmp = tmp
        self.live_dir = tmp / "live"
        self.live_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = tmp / "fake_link_state.json"
        self.write_state(initial_state)
        self.bin_path = write_fake_executable(tmp / "pazo-link", _FAKE_PAZO_LINK_SCRIPT)

    def write_state(self, state: dict[str, Any]) -> None:
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def read_state(self) -> dict[str, Any]:
        return json.loads(self.state_path.read_text(encoding="utf-8"))


def _base_state() -> dict[str, Any]:
    return {
        "mode": "ok",
        "pull_gen": 0,
        "push_gen": 0,
        "push_count": 0,
        "instances": {
            "casal-1": {
                "kind": "casal",
                "track": "Bass",
                "song_name": "Basalt Live",
                "active_part": 2,
                "song_mode": True,
                "playing": False,
                "edit_rev": 5,
                "payload": _valid_casal_song("Basalt Live", root="A"),
            },
            "trado-1": {
                "kind": "trado",
                "track": "Drums",
                "song_name": "Basalt Live",
                "active_part": 2,
                "song_mode": True,
                "playing": True,
                "edit_rev": 3,
                "payload": _valid_trado_song("Basalt Live"),
            },
            "reza-1": {
                "kind": "reza",
                "track": "Drums",
                "song_name": "Basalt Kit",
                "active_part": 0,
                "song_mode": False,
                "playing": False,
                "edit_rev": 2,
                "payload": _valid_reza_xml("Basalt Kit", master_vol=0.0),
            },
        },
    }


class LinkBridgeUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_env = {
            k: os.environ.get(k)
            for k in ("PAZO_LINK_BIN", "PAZO_LIVE_DIR", "FAKE_LINK_STATE")
        }

    def tearDown(self) -> None:
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _activate(self, fake: FakeLinkEnv) -> LiveSessionManager:
        os.environ["PAZO_LINK_BIN"] = str(fake.bin_path)
        os.environ["PAZO_LIVE_DIR"] = str(fake.live_dir)
        os.environ["FAKE_LINK_STATE"] = str(fake.state_path)
        return LiveSessionManager(LiveBridgeClient())

    @patch.object(link, "_MACOS_SYSTEM_BIN_DIR", Path("/nonexistent-pazo-test-dir"))
    def test_path_helpers_cross_platform(self) -> None:
        home = Path("/Users/tester")
        self.assertEqual(
            pazo_link_binary(home=home, platform_name="darwin", env={}),
            home / "Library/Application Support/Valongo Audio/bin/pazo-link",
        )
        self.assertEqual(
            pazo_live_dir(home=home, platform_name="darwin", env={}),
            home / "Library/Application Support/Valongo Audio/live",
        )
        self.assertEqual(
            pazo_link_binary(home=home, platform_name="win32", env={"APPDATA": "C:/Users/t/AppData/Roaming"}),
            Path("C:/Users/t/AppData/Roaming/Valongo Audio/bin/pazo-link.exe"),
        )
        self.assertEqual(
            pazo_link_binary(env={"PAZO_LINK_BIN": "/custom/bin/pazo-link"}),
            Path("/custom/bin/pazo-link"),
        )

    def test_missing_binary_and_exit_code_2_return_bridge_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Missing binary
            mgr = LiveSessionManager(
                LiveBridgeClient(binary_path=tmp_path / "does-not-exist", live_dir=tmp_path / "live")
            )
            res = mgr.read_session()
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "bridge_unavailable")

            # Binary present but returns exit code 2 (no bus)
            st = _base_state()
            st["mode"] = "no_bus"
            fake = FakeLinkEnv(tmp_path, st)
            mgr2 = self._activate(fake)
            with self.assertRaises(BridgeUnavailableError):
                mgr2.client.list_instances()
            res2 = mgr2.read_session()
            self.assertFalse(res2["ok"])
            self.assertEqual(res2["status"], "bridge_unavailable")

    def test_busy_lock_returns_busy_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = _base_state()
            st["mode"] = "busy"
            fake = FakeLinkEnv(Path(tmp), st)
            mgr = self._activate(fake)
            with self.assertRaises(BridgeBusyError):
                mgr.client.pull()
            res = mgr.read_session()
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "busy")

    def test_pull_reads_deletes_snapshots_checks_gen_and_surfaces_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            st = _base_state()
            st["instances"]["casal-1"]["last_patch_cancelled"] = {"part": "Chorus", "position": 2}
            fake = FakeLinkEnv(tmp_path, st)
            # Drop a stale snapshot from an earlier interrupted run (gen=999) and a stray ack
            (fake.live_dir / "stale-99.json").write_text(
                json.dumps({"id": "stale-99", "kind": "casal", "gen": 999, "edit_rev": 1, "payload": {}}),
                encoding="utf-8",
            )
            (fake.live_dir / "old-1.ack.json").write_text(
                json.dumps({"id": "old-1", "status": "applied", "gen": 999}),
                encoding="utf-8",
            )

            mgr = self._activate(fake)
            session = mgr.read_session()
            self.assertTrue(session["ok"], session)
            self.assertEqual(session["instance_count"], 3)
            self.assertEqual(session["detected_instance_count"], 3)
            self.assertEqual(session["gen"], 1)

            # Every snapshot and stale file MUST have been deleted from live/
            remaining = [p.name for p in fake.live_dir.iterdir()]
            self.assertEqual(remaining, [])
            self.assertIn("stale-99.json", session["stale_files_cleaned"])
            self.assertIn("old-1.ack.json", session["stale_files_cleaned"])

            # Cancelled queued patch surfaced
            self.assertEqual(len(session["cancelled_patches"]), 1)
            self.assertEqual(session["cancelled_patches"][0]["id"], "casal-1")

            # Part alignment pairs by position and flags position 2 ("Chorus" vs "Drop")
            self.assertEqual(len(session["part_alignment"]), 2)
            self.assertFalse(session["part_alignment"][0]["name_mismatch"])
            self.assertTrue(session["part_alignment"][1]["name_mismatch"])

    def test_whole_songs_fill_any_tracks_without_a_fixed_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = _base_state()
            st["instances"]["casal-1"]["track"] = "Wobble thing"
            st["instances"]["casal-2"] = {**st["instances"]["casal-1"], "track": "", "edit_rev": 1}
            fake = FakeLinkEnv(Path(tmp), st)
            mgr = self._activate(fake)
            self.assertEqual(mgr.read_session()["instance_count"], 4)
            result = mgr.apply_edit(
                [
                    {"id": inst_id, "payload": _valid_casal_song("New Song", root=root), "replace_all": True}
                    for inst_id, root in (("casal-1", "D"), ("casal-2", "F"))
                ]
            )
            self.assertTrue(result["ok"], result)
            after = fake.read_state()
            self.assertEqual(after["push_count"], 1)
            self.assertEqual(after["instances"]["casal-2"]["payload"], _valid_casal_song("New Song", root="F"))
            for key in ("edit_rev", "payload"):
                self.assertEqual(after["instances"]["trado-1"][key], st["instances"]["trado-1"][key])

    def test_pull_ignores_and_deletes_indexed_snapshot_with_wrong_gen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = _base_state()
            st["instances"]["casal-1"]["force_snap_gen"] = 42  # mismatch vs pull_gen=1
            fake = FakeLinkEnv(Path(tmp), st)
            mgr = self._activate(fake)
            session = mgr.read_session()
            self.assertFalse(session["ok"])
            self.assertEqual(session["status"], "partial")
            self.assertEqual(session["detected_instance_count"], 3)
            self.assertEqual(session["instance_count"], 2)
            self.assertEqual(
                session["errors"],
                [{"id": "casal-1", "kind": "casal", "track": "Bass",
                  "error": "Snapshot generation 42 does not match pull generation 1."}],
            )
            ids = [i["id"] for i in session["instances"]]
            self.assertNotIn("casal-1", ids)
            self.assertIn("trado-1", ids)
            self.assertIn("reza-1", ids)
            self.assertIn("casal-1.json", session["stale_files_cleaned"])
            self.assertEqual(list(fake.live_dir.iterdir()), [])

            edits = [{"id": "trado-1", "payload": _valid_trado_song(kick_steps="1010100010001010")}]
            self.assertEqual(mgr.apply_edit(edits)["status"], "partial")
            self.assertEqual(fake.read_state()["push_count"], 0)
            st = fake.read_state()
            del st["instances"]["casal-1"]["force_snap_gen"]
            fake.state_path.write_text(json.dumps(st), encoding="utf-8")
            self.assertTrue(mgr.read_session()["ok"])
            self.assertTrue(mgr.apply_edit(edits)["ok"])

    def test_pull_clears_the_error_when_a_late_snapshot_is_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            original_is_file = Path.is_file
            late_snapshot = fake.live_dir / "casal-1.json"
            first_check = True

            def is_file(path: Path) -> bool:
                nonlocal first_check
                if path == late_snapshot and first_check:
                    first_check = False
                    return False
                return original_is_file(path)

            with patch.object(Path, "is_file", is_file):
                session = mgr.read_session()
            self.assertEqual(session["status"], "ok")
            self.assertEqual(session["instance_count"], 3)
            self.assertEqual(session["errors"], [])

    def test_apply_batch_all_three_plugins_and_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)

            pulled = mgr.read_session()
            self.assertTrue(pulled["ok"])

            new_casal = _valid_casal_song("Basalt Live", root="D")
            new_trado = _valid_trado_song("Basalt Live", kick_steps="1010100010001010")
            new_reza = _valid_reza_xml("Basalt Kit", master_vol=-2.5)

            applied = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": new_casal},
                    {"id": "trado-1", "payload": new_trado},
                    {"id": "reza-1", "payload": new_reza},
                ]
            )
            self.assertTrue(applied["ok"], applied)
            # trado-1 is playing -> queued; casal-1 & reza-1 are stopped -> applied
            self.assertEqual(applied["status"], "queued")
            self.assertEqual(applied["results"]["casal-1"]["status"], "applied")
            self.assertEqual(applied["results"]["trado-1"]["status"], "queued")
            self.assertEqual(applied["results"]["reza-1"]["status"], "applied")
            self.assertEqual(applied["results"]["casal-1"]["new_edit_rev"], 6)
            self.assertEqual(applied["results"]["trado-1"]["new_edit_rev"], 4)
            self.assertEqual(applied["results"]["reza-1"]["new_edit_rev"], 3)

            casal, trado, reza = (applied["results"][key] for key in ("casal-1", "trado-1", "reza-1"))
            self.assertEqual(casal["changes"], [{"path": "key/root", "before": "A", "after": "D"}])
            self.assertEqual(casal["view"]["key"]["root"], "D")
            self.assertEqual(casal["view"]["parts"], [])
            self.assertIn({"path": "1/kick/3", "before": 0, "after": 1}, trado["changes"])
            self.assertEqual(trado["view"]["parts"][0]["rows"]["kick"]["steps"], "1010100010001010")
            self.assertEqual(reza["changes"], [{"path": "master/master_vol", "before": 0.0, "after": -2.5}])
            self.assertEqual(reza["view"]["master"]["master_vol"], "-2.50")
            self.assertNotIn("voices", reza["view"])

            # Single push call for all 3 instances & patch files cleaned up
            live_state = fake.read_state()
            self.assertEqual(live_state["push_count"], 1)
            self.assertEqual(live_state["pull_gen"], 2)  # initial read and the existing post-push refresh
            self.assertEqual(live_state["instances"]["casal-1"]["payload"]["key"]["root"], "D")
            self.assertEqual(list(fake.live_dir.iterdir()), [])

            # Revert all 3 instances in one push
            edit_id = applied["edit_id"]
            reverted = mgr.revert_edit(edit_id)
            self.assertTrue(reverted["ok"], reverted)
            self.assertEqual(reverted["status"], "reverted")
            self.assertEqual(set(reverted["reverted_ids"]), {"casal-1", "trado-1", "reza-1"})

            live_after = fake.read_state()
            self.assertEqual(live_after["instances"]["casal-1"]["payload"]["key"]["root"], "A")
            self.assertEqual(live_after["instances"]["trado-1"]["payload"]["parts"][0]["rows"][0]["steps"], "1000100010001000")
            self.assertIn('master_vol="0.00"', live_after["instances"]["reza-1"]["payload"])

            # Reverting the same edit_id twice is cleanly refused
            again = mgr.revert_edit(edit_id)
            self.assertFalse(again["ok"])
            self.assertEqual(again["status"], "already_reverted")

    def test_payload_report_uses_refreshed_parts_even_beyond_the_change_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()

            submitted = _valid_trado_song()
            submitted["parts"][0]["rows"][0]["steps"] = "0" * 24 + "1" * 40
            submitted["parts"][0]["length"] = 64
            submitted["parts"].append(copy.deepcopy(submitted["parts"][1]))
            submitted["parts"][2]["name"] = "Bridge"
            held = copy.deepcopy(submitted)
            held["parts"][2]["name"] = "Bridge normalized"
            state = fake.read_state()
            state["instances"]["trado-1"]["after_push"] = {"payload": held}
            fake.write_state(state)

            applied = mgr.apply_edit([{"id": "trado-1", "payload": submitted}])
            self.assertTrue(applied["ok"], applied)
            result = applied["results"]["trado-1"]
            self.assertEqual(result["status"], "queued")
            self.assertEqual(result["changes"][0], {"path": "parts", "before": 2, "after": 3})
            self.assertEqual(len(result["changes"]), 20)
            self.assertGreater(result["change_count"], len(result["changes"]))
            self.assertEqual([p["path"] for p in result["view"]["parts"]], ["1", "3"])
            self.assertEqual(result["view"]["parts"][1]["name"], "Bridge normalized")
            self.assertEqual(fake.read_state()["pull_gen"], 2)

    def test_validation_failure_aborts_with_zero_writes_or_pushes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()

            bad_casal = _valid_casal_song()
            bad_casal["key"] = {"root": "Z", "scale": "Invalid"}
            res = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": bad_casal},
                    {"id": "trado-1", "payload": _valid_trado_song()},
                ]
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "validation_failed")
            self.assertIn("casal-1", res["validation_errors"])
            self.assertEqual(fake.read_state()["push_count"], 0)
            self.assertEqual(list(fake.live_dir.iterdir()), [])

    def test_precheck_conflict_writes_zero_patches_and_leaves_all_instances_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()

            # Simulate user editing trado-1 while the LLM was thinking
            st = fake.read_state()
            st["instances"]["trado-1"]["edit_rev"] += 1
            fake.write_state(st)

            res = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": _valid_casal_song(root="D")},
                    {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1010101010101010")},
                ]
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "conflict")
            self.assertEqual(res["stage"], "precheck")
            self.assertEqual(len(res["conflicts"]), 1)
            self.assertEqual(res["conflicts"][0]["id"], "trado-1")
            self.assertEqual(res["conflicts"][0]["expected_edit_rev"], 3)
            self.assertEqual(res["conflicts"][0]["current_edit_rev"], 4)

            # ZERO pushes executed, casal-1 untouched!
            after = fake.read_state()
            self.assertEqual(after["push_count"], 0)
            self.assertEqual(after["instances"]["casal-1"]["payload"]["key"]["root"], "A")
            self.assertEqual(after["instances"]["casal-1"]["edit_rev"], 5)

    def test_late_race_conflict_reverts_applied_instances_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()

            # Pre-check will pass (revs match), then trado-1 bumps right as push executes!
            st = fake.read_state()
            st["simulate_race_bump"] = {"trado-1": 1}
            fake.write_state(st)

            res = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": _valid_casal_song(root="G")},
                    {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1111000011110000")},
                ]
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "conflict_reverted")
            self.assertEqual(res["stage"], "push")
            self.assertEqual(res["results"]["casal-1"]["status"], "applied")
            self.assertEqual(res["results"]["trado-1"]["status"], "conflict")
            self.assertEqual(res["rollback"]["casal-1"]["status"], "applied")
            self.assertEqual(
                res["results"]["casal-1"]["attempted_changes"],
                [{"path": "key/root", "before": "A", "after": "G"}],
            )
            for result in res["results"].values():
                self.assertGreater(result["attempted_change_count"], 0)
                self.assertNotIn("changes", result)
                self.assertNotIn("view", result)

            # Verify casal-1 was automatically reverted back to root="A"
            after = fake.read_state()
            self.assertEqual(after["push_count"], 2)  # initial push + rollback push
            self.assertEqual(after["instances"]["casal-1"]["payload"]["key"]["root"], "A")
            self.assertEqual(after["instances"]["casal-1"]["edit_rev"], 7)  # 5 -> 6 (apply) -> 7 (revert)
            self.assertEqual(after["instances"]["trado-1"]["edit_rev"], 4)  # user edit preserved

    def test_revert_blocked_when_user_edited_or_undid_after_pazo_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()

            applied = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": _valid_casal_song(root="E")},
                    {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1000000010000000")},
                ]
            )
            self.assertTrue(applied["ok"], applied)

            # User tweaks casal-1 manually after Pazo's edit (edit_rev bumps 6 -> 7)
            st = fake.read_state()
            st["instances"]["casal-1"]["edit_rev"] += 1
            st["instances"]["casal-1"]["payload"]["key"]["root"] = "F#"
            fake.write_state(st)

            rev = mgr.revert_edit(applied["edit_id"])
            self.assertFalse(rev["ok"])
            self.assertEqual(rev["status"], "partial_revert")
            self.assertEqual(rev["rejected_ids"], ["casal-1"])
            self.assertEqual(rev["reverted_ids"], ["trado-1"])

            # User's manual edit on casal-1 was NOT overwritten; trado-1 reverted cleanly
            after = fake.read_state()
            self.assertEqual(after["instances"]["casal-1"]["payload"]["key"]["root"], "F#")
            self.assertEqual(after["instances"]["trado-1"]["payload"]["parts"][0]["rows"][0]["steps"], "1000100010001000")

    def test_timeout_during_push_triggers_automatic_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = _base_state()
            st["instances"]["trado-1"]["force_timeout"] = True
            fake = FakeLinkEnv(Path(tmp), st)
            mgr = self._activate(fake)
            mgr.read_session()

            res = mgr.apply_edit(
                [
                    {"id": "casal-1", "payload": _valid_casal_song(root="C")},
                    {"id": "trado-1", "payload": _valid_trado_song(kick_steps="1111111111111111")},
                ]
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "conflict_reverted")
            self.assertEqual(res["results"]["trado-1"]["status"], "timeout")
            self.assertEqual(res["rollback"]["casal-1"]["status"], "applied")
            self.assertEqual(fake.read_state()["instances"]["casal-1"]["payload"]["key"]["root"], "A")

    def test_a_rejected_argument_is_reported_as_an_error(self) -> None:
        for extra in ([], [{"id": "casal-1", "payload": _valid_casal_song(root="C")}]):
            with self.subTest(others=bool(extra)), tempfile.TemporaryDirectory() as tmp:
                st = _base_state()
                st["instances"]["trado-1"]["force_error"] = "unknown note map: NoExisteMap"
                fake = FakeLinkEnv(Path(tmp), st)
                mgr = self._activate(fake)
                mgr.read_session()
                res = mgr.apply_edit(
                    [*extra, {"id": "trado-1", "ops": [{"op": "set", "path": "note_map", "value": "NoExisteMap"}]}]
                )
                self.assertEqual((res["ok"], res["status"]), (False, "error"), res)
                self.assertIn("unknown note map", res["results"]["trado-1"]["message"])
                self.assertNotIn("read_live_session", res["message"])
                self.assertEqual(fake.read_state()["instances"]["casal-1"]["payload"]["key"]["root"], "A")

    def test_revert_of_an_instance_that_does_not_answer_is_a_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()
            edit = mgr.apply_edit([{"id": "trado-1", "payload": _valid_trado_song(kick_steps="1111111111111111")}])
            self.assertTrue(edit["ok"], edit)
            state = fake.read_state()
            state["instances"]["trado-1"]["force_timeout"] = True
            fake.write_state(state)
            res = mgr.revert_edit(edit["edit_id"])
            self.assertEqual((res["status"], res["rejected_ids"]), ("timeout", ["trado-1"]), res)
            self.assertIn("did not answer", res["message"])
            self.assertNotIn("state changed", res["message"])

    def test_unknown_entry_keys_are_rejected_not_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeLinkEnv(Path(tmp), _base_state())
            mgr = self._activate(fake)
            mgr.read_session()
            for entry in (
                {"id": "casal-1", "payload": _valid_casal_song(root="C"), "song_mode": False},
                {"id": "casal-1", "ops": [{"op": "set", "path": "song_mode", "value": False}], "synth_profile": "vital"},
            ):
                with self.subTest(sorted(entry)):
                    res = mgr.apply_edit([entry])
                    self.assertEqual(res["status"], "validation_failed", res)
                    self.assertIn("Unknown keys", res["validation_errors"]["casal-1"][0])
            self.assertEqual(fake.read_state()["push_count"], 0)

    def test_instance_setting_ops_apply_validate_and_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = _base_state()
            st["instances"]["trado-1"]["note_map"] = "Reza"
            st["instances"]["trado-1"]["song_mode"] = False
            st["instances"]["casal-1"]["synth_profile"] = ""
            st["instances"]["casal-1"]["song_mode"] = False
            fake = FakeLinkEnv(Path(tmp), st)
            mgr = self._activate(fake)

            read = mgr.read_session()
            by_id = {i["id"]: i for i in read["instances"]}
            self.assertEqual(by_id["trado-1"]["note_map"], "Reza")
            self.assertFalse(by_id["trado-1"]["song_mode"])
            self.assertEqual(by_id["casal-1"]["synth_profile"], "")
            self.assertFalse(by_id["casal-1"]["song_mode"])

            # Invalid value or op fails validation without pushing.
            bad = mgr.apply_edit(
                [
                    {"id": "trado-1", "ops": [{"op": "clear", "path": "note_map"}]},
                    {"id": "casal-1", "ops": [{"op": "set", "path": "song_mode", "value": "yes"}]},
                ]
            )
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["status"], "validation_failed")
            self.assertIn("trado-1", bad["validation_errors"])
            self.assertIn("casal-1", bad["validation_errors"])

            # Unchanged setting-only edit does not push.
            noop = mgr.apply_edit(
                [{"id": "trado-1", "ops": [{"op": "set", "path": "note_map", "value": "Reza"}]}]
            )
            self.assertTrue(noop["ok"])
            self.assertEqual(noop["status"], "unchanged")

            # Apply note_map + song_mode on Trado and synth_profile + song_mode + track/name on Casal.
            res = mgr.apply_edit(
                [
                    {
                        "id": "trado-1",
                        "ops": [
                            {"op": "set", "path": "note_map", "value": "MY DRUM CORE"},
                            {"op": "set", "path": "song_mode", "value": True},
                        ],
                    },
                    {
                        "id": "casal-1",
                        "ops": [
                            {"op": "set", "path": "synth_profile", "value": "arturia"},
                            {"op": "set", "path": "song_mode", "value": True},
                            {"op": "set", "path": "1/name", "value": "Drop"},
                        ],
                    },
                ]
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["results"]["trado-1"]["note_map"], "MY DRUM CORE")
            self.assertTrue(res["results"]["trado-1"]["song_mode"])
            self.assertEqual(res["results"]["casal-1"]["synth_profile"], "arturia")
            self.assertTrue(res["results"]["casal-1"]["song_mode"])
            after = fake.read_state()["instances"]
            self.assertEqual(after["trado-1"]["note_map"], "MY DRUM CORE")
            self.assertTrue(after["trado-1"]["song_mode"])
            self.assertEqual(after["casal-1"]["synth_profile"], "arturia")
            self.assertTrue(after["casal-1"]["song_mode"])

            # Revert restores note_map, song_mode and synth_profile on both instances.
            rev = mgr.revert_edit(res["edit_id"])
            self.assertTrue(rev["ok"], rev)
            reverted = fake.read_state()["instances"]
            self.assertEqual(reverted["trado-1"]["note_map"], "Reza")
            self.assertFalse(reverted["trado-1"]["song_mode"])
            self.assertEqual(reverted["casal-1"]["synth_profile"], "")
            self.assertFalse(reverted["casal-1"]["song_mode"])


if __name__ == "__main__":
    unittest.main()


def test_bridge_refuses_a_pazo_link_without_the_helper_contract(tmp_path: Path) -> None:
    env = FakeLinkEnv(tmp_path, _base_state())
    for body in ('{"name": "pazo-link", "version": "old"}', '{"name": "pazo-link", "contract": 2, "version": "new"}'):
        env.bin_path = write_fake_executable(env.tmp / "pazo-link", f"print({body!r})\n")
        client = LiveBridgeClient(binary_path=env.bin_path, live_dir=env.live_dir)
        with pytest.raises(BridgeUnavailableError, match="contract"):
            client._run_cli("list")
