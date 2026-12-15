"""End-to-end over a real Link, nothing mocked.

The chain under test is the one a musician's assistant uses:

    pazo-mcp --profile trado (real stdio, `tools/call`)  ->  pazo.link  ->  pazo-link (the C++ helper)  ->
    shared-memory Link bus  ->  a real TradoProcessor and a real CasalProcessor (casal-trado `pazo_batch_tests
    pazo_e2e_serve`, the engines of the plug-ins in a headless host)

so a divergence between what Python believes a recipe generates and what Trado's engine generates, or between a
patch Pazo builds and one the plug-in accepts, fails here. It needs the casal-trado build beside `PAZO_MIDI_BIN`
(`pazo-midi`, `pazo-link`, `pazo_batch_tests`) and a Link bus with nobody else on it; otherwise it skips.
The files go to a temporary workspace: nothing is written to the user's Valongo Audio folders.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from conftest import RealHelpers, record_stat
from live_recipes import CASAL_STYLE, trado_song
from mcp_stdio import McpClient
from test_midi_invariants import NEW_STYLE

from pazo.builders.trado_state import plan_trado_recipe
from pazo.link import LiveBridgeClient, LiveSessionManager
from pazo.live_ops import _row_from_cells


class Rig:
    """The running harness (a Trado and a Casal on the Link bus) and the environment that reaches it."""

    def __init__(self, helpers: RealHelpers, root: Path) -> None:
        self.helpers = helpers
        self.root = root
        self.live = root / "live"
        self.workspace = root / "workspace"
        self.live.mkdir(parents=True)
        self.workspace.mkdir()
        self.env = {
            "PAZO_LINK_BIN": str(helpers.link),
            "PAZO_LIVE_DIR": str(self.live),
            "PAZO_MIDI_BIN": str(helpers.midi),
            "PAZO_WORKSPACE_DIR": str(self.workspace),
        }
        self.process: subprocess.Popen[bytes] | None = None
        self.ids: dict[str, str] = {}

    def listed(self) -> list[dict[str, Any]]:
        proc = subprocess.run(
            [str(self.helpers.link), "list"], capture_output=True, text=True, timeout=30, check=False,
            env={**os.environ, **self.env},
        )
        data = json.loads(proc.stdout)
        return data.get("instances", []) if isinstance(data, dict) else []

    def start(self) -> None:
        if self.listed():
            pytest.skip("another Trado, Casal or Reza is on the Link bus (a DAW is open?); the gate needs it to itself")
        log = (self.root / "serve.log").open("wb")
        self.process = subprocess.Popen(
            [str(self.helpers.harness), "pazo_e2e_serve"],
            env={**os.environ, **self.env, "PAZO_E2E_SERVE_DIR": str(self.root), "PAZO_E2E_SERVE_SECONDS": "900"},
            stdout=log, stderr=subprocess.STDOUT,
        )
        ready = self.root / "ready.json"
        for _ in range(300):
            if ready.is_file():
                break
            if self.process.poll() is not None:
                pytest.fail(f"the harness ended early: {(self.root / 'serve.log').read_text()[-800:]}")
            time.sleep(0.1)
        else:
            pytest.fail("the harness never became ready")
        self.ids = json.loads(ready.read_text(encoding="utf-8"))

    def stop(self) -> None:
        if self.process is None:
            return
        (self.root / "stop").touch()
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)

    def probe_library(self, trado_files: dict[str, str], casal_files: dict[str, str]) -> dict[str, Any]:
        """What Trado's style library and Casal's user data find in folders holding these files."""
        folder = self.root / "library"
        for name, text in trado_files.items():
            (folder / "trado" / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / "trado" / name).write_text(text, encoding="utf-8")
        for name, text in casal_files.items():
            (folder / "casal" / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / "casal" / name).write_text(text, encoding="utf-8")
        (folder / "trado").mkdir(parents=True, exist_ok=True)
        (folder / "casal").mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [str(self.helpers.harness), "pazo_e2e_library"], capture_output=True, text=True, timeout=120, check=False,
            env={**os.environ, "PAZO_E2E_LIBRARY_DIR": str(folder)},
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads((folder / "library.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    import os as _os
    import sys

    found = _os.environ.get("PAZO_TEST_REAL_MIDI_BIN", "").strip()
    if sys.platform == "win32" or not found or not Path(found).is_file():
        pytest.skip("set PAZO_MIDI_BIN to a built pazo-midi (casal-trado/build/pazo-midi) for the end-to-end gate")
    helpers = RealHelpers(Path(found))
    for binary in (helpers.link, helpers.harness):
        if not binary.is_file():
            pytest.skip(f"{binary.name} is not built beside pazo-midi (ninja pazo_link pazo_batch_tests)")
    the = Rig(helpers, tmp_path_factory.mktemp("link-e2e"))
    the.start()
    patch = pytest.MonkeyPatch()
    for key, value in the.env.items():
        patch.setenv(key, value)
    try:
        yield the
    finally:
        patch.undo()
        the.stop()


@pytest.fixture(scope="module")
def trado_client(rig):
    with McpClient("trado", env=rig.env) as client:
        yield client


# --- helpers ---------------------------------------------------------------------------------------------


def _part(client: McpClient, rig: Rig, position: int) -> dict[str, Any]:
    result = client.call("read_live_part", {"id": rig.ids["trado"], "part": position})
    assert result["ok"] is True, result
    return result["detail"]


def _steps(part: dict[str, Any]) -> dict[str, str]:
    return {role: row["steps"] for role, row in part["rows"].items()}


def _edit(client: McpClient, rig: Rig, ops: list[dict[str, Any]]) -> dict[str, Any]:
    return client.call("apply_live_edit", {"edits": [{"id": rig.ids["trado"], "ops": ops}]})


def _seed(client: McpClient, rig: Rig, song: dict[str, Any] | None = None) -> dict[str, Any]:
    """Replace the live Trado song by `song` without rows, so that Trado's own engine generates every part."""
    song = copy.deepcopy(song or trado_song())
    for part in song["parts"]:
        part.pop("rows", None)
    client.call("read_live_session")
    result = client.call(
        "apply_live_edit", {"edits": [{"id": rig.ids["trado"], "payload": song, "replace_all": True}]}
    )
    assert result["status"] == "applied", result
    client.call("read_live_session")
    return song


def _python_plan(song: dict[str, Any], styles: list[dict[str, Any]], part: dict[str, Any]) -> dict[str, str]:
    """The steps Pazo's own generator makes of the recipe of `part` (what it writes around locks)."""
    style = next(s for s in styles if s["id"] == part["recipe"]["style"])
    plan = plan_trado_recipe(style, part)
    return {role: _row_from_cells(role, cells)["steps"] for role, cells in plan.items()}


def _recipe_part(song: dict[str, Any], position: int, recipe: dict[str, Any]) -> dict[str, Any]:
    part = copy.deepcopy(song["parts"][position - 1])
    part["recipe"] = recipe
    return part


# --- (a) a .style file: saved, validated by the plug-in's own loader, found by the plug-ins' libraries ----


def test_a_saved_style_is_valid_for_trado_and_found_by_the_libraries_of_trado_and_casal(rig, trado_client):
    text = json.dumps(NEW_STYLE, indent=2)
    written = trado_client.call("write_workspace_file", {"relative_path": "e2e/e2e-new-style.style", "content": text})
    assert written["ok"] is True, written
    checked = trado_client.call("validate_asset", {"path": "e2e/e2e-new-style.style"})
    assert checked["valid"] is True and checked["kind"] == "trado-style", checked
    assert not any("not checked" in w.lower() or "predates" in w for w in checked["warnings"]), checked["warnings"]

    # The same tool refuses what the plug-in refuses: proof that the plug-in's loader really ran above.
    clash = copy.deepcopy(NEW_STYLE) | {"id": "e2e-clash"}
    clash["roles"]["hat_open"] = [{"x": [0.6, 0.8], "y": [0.5, 0.7], "pattern": "|x--- ---- ---- ----|"}]
    trado_client.call("write_workspace_file", {"relative_path": "e2e/e2e-clash.style", "content": json.dumps(clash)})
    refused = trado_client.call("validate_asset", {"path": "e2e/e2e-clash.style"})
    assert refused["valid"] is False and refused["errors"][0].startswith("Trado rejects this style"), refused

    on_disk = (rig.workspace / "e2e" / "e2e-new-style.style").read_text(encoding="utf-8")
    casal_style = json.dumps({**CASAL_STYLE, "id": "e2e-casal-style", "name": "E2E Casal style"})
    found = rig.probe_library(
        trado_files={"e2e-new-style.style": on_disk, "twin.json": json.dumps(NEW_STYLE | {"id": "twin", "name": "Twin"})},
        casal_files={"styles/mine/e2e-casal-style.style": casal_style},
    )
    trado_ids = {s["id"]: s for s in found["trado"]["styles"]}
    assert trado_ids["e2e-new-style"]["file"] == "e2e-new-style.style" and trado_ids["e2e-new-style"]["from_user"]
    assert "twin" in trado_ids and found["trado"]["discarded"] == []
    assert "e2e-casal-style" in found["casal"]["styles"] and found["casal"]["accepted"] == 1
    assert found["casal"]["discarded"] == []
    record_stat("link.style_file", {"trado_found": sorted(trado_ids), "casal_accepted": found["casal"]["accepted"]})


# --- (b) styles/<id> and recipe.x / recipe.y change the real steps --------------------------------------------


def test_a_style_by_path_and_recipe_x_y_change_the_steps_the_plugin_plays(rig, trado_client):
    song = _seed(trado_client, rig)
    before = _steps(_part(trado_client, rig, 1))
    assert set(before) == {"kick", "snare", "hat", "ride"}

    # The plug-in's engine and Pazo's generator agree on a part that comes without rows.
    styles = song["styles"]
    for position in (1, 2):
        assert _steps(_part(trado_client, rig, position)) == _python_plan(song, styles, song["parts"][position - 1]), position

    # A new style and a part that uses it, in one batch: the plug-in generates the new roles.
    result = _edit(trado_client, rig, [
        {"op": "set", "path": "styles/e2e-new-style", "value": NEW_STYLE},
        {"op": "set", "path": "1/recipe/style", "value": "e2e-new-style"},
    ])
    assert result["status"] == "applied", result
    assert result["results"][rig.ids["trado"]]["regenerated"] == [{"path": "1", "by": "plugin"}]
    trado_client.call("read_live_session")
    part = _part(trado_client, rig, 1)
    after_style = _steps(part)
    assert part["recipe"]["style"] == "e2e-new-style"
    assert "hat_open" in after_style and after_style != before, "the style changed only the metadata of the recipe"
    assert after_style["kick"] != before["kick"] and after_style["snare"] != before["snare"]
    new_styles = [*styles, NEW_STYLE]
    assert after_style == _python_plan(song, new_styles, part), "Pazo and Trado generate different steps"

    # recipe.x and recipe.y: the lanes move, not just `recipe`.
    moved = {}
    for label, (x, y) in {"low": (0.2, 0.3), "high": (0.85, 0.85)}.items():
        res = _edit(trado_client, rig, [
            {"op": "set", "path": "1/recipe/x", "value": x}, {"op": "set", "path": "1/recipe/y", "value": y},
        ])
        assert res["status"] == "applied", res
        trado_client.call("read_live_session")
        part = _part(trado_client, rig, 1)
        assert (part["recipe"]["x"], part["recipe"]["y"]) == (x, y)
        moved[label] = _steps(part)
        assert moved[label] == _python_plan(song, new_styles, part), f"{label}: Pazo and Trado disagree"
    assert moved["low"] != moved["high"]
    changed_roles = sorted(r for r in moved["high"] if moved["low"].get(r) != moved["high"][r])
    assert changed_roles, "(0.2, 0.3) and (0.85, 0.85) generate the same steps"
    record_stat("link.recipe_xy", {
        "changed_roles": changed_roles, "roles_high": sorted(moved["high"]),
        "hits_low": sum(s.count("1") for s in moved["low"].values()),
        "hits_high": sum(s.count("1") for s in moved["high"].values()),
    })

    # The other part, with the other style, was not touched.
    assert _steps(_part(trado_client, rig, 2)) == _python_plan(song, styles, song["parts"][1])

    # A style edited in place regenerates every part that uses it.
    edited = copy.deepcopy(NEW_STYLE)
    edited["anchor"][1]["pattern"]["kick"] = "|O--- O--- O--- O---|"
    kick_before = _steps(_part(trado_client, rig, 1))["kick"]
    res = _edit(trado_client, rig, [{"op": "set", "path": "styles/e2e-new-style", "value": edited}])
    assert res["status"] == "applied" and res["results"][rig.ids["trado"]]["regenerated"] == [{"path": "1", "by": "plugin"}]
    trado_client.call("read_live_session")
    assert _steps(_part(trado_client, rig, 1))["kick"] != kick_before

    # The plug-in's own parser refuses a clash before anything is pushed; the song is as it was.
    revision = trado_client.call("read_live_session")["instances"][0]["edit_rev"]
    clash = copy.deepcopy(NEW_STYLE) | {"id": "e2e-clash"}
    clash["roles"]["hat_open"] = [{"x": [0.6, 0.8], "y": [0.5, 0.7], "pattern": "|x--- ---- ---- ----|"}]
    res = _edit(trado_client, rig, [{"op": "set", "path": "styles/e2e-clash", "value": clash}])
    assert res["ok"] is False and res["status"] == "validation_failed", res
    assert "Trado rejects" in json.dumps(res)
    assert trado_client.call("read_live_session")["instances"][0]["edit_rev"] == revision


# --- (c) a manual step and a lock survive a change of recipe ----------------------------------------------


def test_a_locked_row_keeps_its_manual_step_while_the_rest_regenerates(rig, trado_client):
    song = trado_song()
    song["styles"].append(copy.deepcopy(NEW_STYLE))
    song["parts"][0]["recipe"]["style"] = "e2e-new-style"
    _seed(trado_client, rig, song)
    styles = song["styles"]
    result = _edit(trado_client, rig, [
        {"op": "set", "path": "1/kick/2", "value": 1}, {"op": "set", "path": "1/locks", "value": ["kick"]},
    ])
    assert result["status"] == "applied", result
    assert "regenerated" not in result["results"][rig.ids["trado"]] or not result["results"][rig.ids["trado"]]["regenerated"]
    trado_client.call("read_live_session")
    locked = _part(trado_client, rig, 1)
    assert locked["locks"] == ["kick"]
    kept = locked["rows"]["kick"]["steps"]
    assert kept[1] == "1", "the manual step is not in the live row"
    before = _steps(locked)

    result = _edit(trado_client, rig, [{"op": "set", "path": "1/recipe/x", "value": 0.9}])
    assert result["status"] == "applied", result
    assert result["results"][rig.ids["trado"]]["regenerated"] == [{"path": "1", "by": "pazo", "kept": ["kick"]}]
    trado_client.call("read_live_session")
    part = _part(trado_client, rig, 1)
    after = _steps(part)
    assert part["locks"] == ["kick"] and part["recipe"]["x"] == 0.9
    assert after["kick"] == kept, "the locked row was rewritten"
    assert after["snare"] != before["snare"], "the unlocked rows did not regenerate"
    expected = _python_plan(song, styles, part)
    assert {r: s for r, s in after.items() if r != "kick"} == {r: s for r, s in expected.items() if r != "kick"}

    # Free the row: the next change of recipe regenerates it too, and the plug-in generates it itself.
    res = _edit(trado_client, rig, [{"op": "set", "path": "1/locks", "value": []}])
    assert res["status"] == "applied", res
    res = _edit(trado_client, rig, [{"op": "set", "path": "1/recipe/x", "value": 0.2}])
    assert res["results"][rig.ids["trado"]]["regenerated"] == [{"path": "1", "by": "plugin"}]
    trado_client.call("read_live_session")
    freed = _steps(_part(trado_client, rig, 1))
    assert freed["kick"] != kept and freed["kick"][1] == "0"
    record_stat("link.locks", {"kept_kick": kept[:16], "freed_kick": freed["kick"][:16]})


# --- (d) revert and concurrent edits ----------------------------------------------------------------------


def test_revert_restores_the_exact_steps_and_recipe(rig, trado_client):
    _seed(trado_client, rig)
    original = _part(trado_client, rig, 1)
    start = trado_client.call("read_live_session")["instances"][0]["edit_rev"]
    result = _edit(trado_client, rig, [
        {"op": "set", "path": "styles/e2e-new-style", "value": NEW_STYLE},
        {"op": "set", "path": "1/recipe/style", "value": "e2e-new-style"},
        {"op": "set", "path": "1/recipe/x", "value": 0.9},
    ])
    assert result["status"] == "applied", result
    trado_client.call("read_live_session")
    changed = _part(trado_client, rig, 1)
    assert _steps(changed) != _steps(original) and changed["recipe"] != original["recipe"]

    reverted = trado_client.call("revert_live_edit", {"edit_id": result["edit_id"]})
    assert reverted["ok"] is True and reverted["status"] == "reverted", reverted
    session = trado_client.call("read_live_session")
    assert session["instances"][0]["edit_rev"] > start, "a revert is a new revision"
    restored = _part(trado_client, rig, 1)
    assert restored["rows"] == original["rows"]
    assert restored["recipe"] == original["recipe"]
    assert [s["id"] for s in session["instances"][0]["view"].get("styles", [])] == ["pulse-test", "second-test"]


def test_an_edit_on_an_old_revision_is_refused_and_changes_nothing(rig, trado_client):
    _seed(trado_client, rig)
    stale = trado_client.call("read_live_session")["instances"][0]["edit_rev"]

    other = LiveSessionManager(kind="trado")
    other.read_session()
    assert other.apply_edit([{"id": rig.ids["trado"], "ops": [{"op": "set", "path": "1/name", "value": "Otro"}]}])["status"] == "applied"

    refused = _edit(trado_client, rig, [{"op": "set", "path": "1/name", "value": "Mine"}])
    assert refused["ok"] is False and refused["status"] == "conflict" and refused["stage"] == "precheck", refused
    assert refused["conflicts"][0]["expected_edit_rev"] == stale and refused["conflicts"][0]["current_edit_rev"] == stale + 1
    session = trado_client.call("read_live_session")
    assert session["instances"][0]["view"]["parts"][0]["name"] == "Otro"

    # Past the pre-check, in front of the plug-in itself: a patch written for an old revision is a `conflict`.
    bridge = LiveBridgeClient()
    payload = _pulled_payload(bridge, rig.ids["trado"])
    current = session["instances"][0]["edit_rev"]
    payload["parts"][0]["name"] = "Late"
    bridge.write_patch_file(instance_id=rig.ids["trado"], kind="trado", expected_edit_rev=current - 1, payload=payload)
    _, acks = bridge.push([rig.ids["trado"]], scoped=True)
    assert acks[rig.ids["trado"]].status == "conflict"
    after = trado_client.call("read_live_session")
    assert after["instances"][0]["view"]["parts"][0]["name"] == "Otro" and after["instances"][0]["edit_rev"] == current
    record_stat("link.conflict", {"precheck": refused["status"], "plugin_ack": acks[rig.ids["trado"]].status})


def _pulled_payload(bridge: LiveBridgeClient, instance_id: str) -> dict[str, Any]:
    """The payload Trado holds, as one more Pazo session pulls it."""
    snapshot = next(s for s in bridge.pull()["snapshots"] if s.id == instance_id)
    return copy.deepcopy(snapshot.payload)


# --- Casal: the same contract over the same bus --------------------------------------------------------------


def test_casal_regenerates_its_lanes_from_a_style_and_a_recipe_and_reverts(rig):
    casal = rig.ids["casal"]
    manager = LiveSessionManager(kind="casal")
    manager.read_session()

    def lanes() -> tuple[dict[str, Any], Any]:
        detail = manager.read_part(casal, 1)["detail"]
        return {name: lane["steps"] for name, lane in detail["lanes"].items()}, detail.get("recipe")

    plain, _ = lanes()
    result = manager.apply_edit([{"id": casal, "ops": [
        {"op": "set", "path": "styles/pulse-bass", "value": CASAL_STYLE},
        {"op": "set", "path": "1/recipe", "value": {"style": "pulse-bass", "seed": 1, "x": 20, "y": 20}},
    ]}])
    assert result["status"] == "applied", result
    assert result["results"][casal]["regenerated"] == [{"path": "1", "by": "plugin"}]
    manager.read_session()
    low, recipe = lanes()
    assert recipe == {"style": "pulse-bass", "seed": 1, "x": 20, "y": 20}
    assert low["gate"] != plain["gate"], "the recipe changed only its own metadata"

    result = manager.apply_edit([{"id": casal, "ops": [
        {"op": "set", "path": "1/recipe/x", "value": 90}, {"op": "set", "path": "1/recipe/y", "value": 90},
    ]}])
    assert result["status"] == "applied" and result["results"][casal]["regenerated"] == [{"path": "1", "by": "plugin"}]
    manager.read_session()
    high, recipe = lanes()
    assert recipe["x"] == 90 and recipe["y"] == 90
    assert high["gate"] != low["gate"] and high["pitchA"] != low["pitchA"]

    reverted = manager.revert_edit(result["edit_id"])
    assert reverted["status"] == "reverted", reverted
    manager.read_session()
    assert lanes() == (low, {"style": "pulse-bass", "seed": 1, "x": 20, "y": 20})
    record_stat("link.casal", {"gate_low": low["gate"][:16], "gate_high": high["gate"][:16]})
