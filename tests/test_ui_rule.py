"""The rule that the DAW or plug-in UI is operated only on the user's request is in everything a client reads."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pazo.mcp_server import _FORMAT_GUIDE_MAP, create_mcp_server

ROOT = Path(__file__).resolve().parent.parent
DAWS = ("Logic Pro", "LUNA", "REAPER", "Bitwig", "Cubase", "Studio Pro")
# What every copy of the rule says, in the words each one uses.
MARKERS = ("osascript", "Accessibility", "Computer Use")
ASK = "one short sentence"


def _assert_rule(text: str, where: str, *, daws: bool = True) -> None:
    for marker in MARKERS:
        assert marker in text, f"{where} does not mention {marker!r}"
    lowered = text.lower()
    assert "only when the user" in lowered, f"{where} does not limit UI control to the user's request"
    assert "own initiative" in lowered, f"{where} does not forbid UI control on the assistant's own initiative"
    assert "Reload" in text, f"{where} does not name the Reload click as a step for the user"
    if daws:
        for daw in DAWS:
            assert daw in text, f"{where} does not name {daw}"


def test_the_mcp_server_states_the_rule_in_its_instructions_and_in_apply_live_edit():
    pytest.importorskip("mcp")
    server = create_mcp_server()
    _assert_rule(server.instructions, "instructions")
    assert ASK in server.instructions
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    description = tools["apply_live_edit"].description
    _assert_rule(description, "apply_live_edit")
    assert ASK in description
    for path in ("styles/<id>", "<part>/recipe"):
        assert path in description, f"apply_live_edit does not document {path}"


@pytest.mark.parametrize(
    "relative",
    [
        "skills/pazo/references/LIVE-EDITING.md",
        "rules/AGENTS.md",
    ],
)
def test_the_guides_and_rules_state_it_in_full(relative):
    text = (ROOT / relative).read_text(encoding="utf-8")
    _assert_rule(text, relative)
    assert ASK in text


@pytest.mark.parametrize("skill", ["trado", "casal", "pazo"])
def test_the_skills_state_it_and_keep_style_as_the_extension(skill):
    text = (ROOT / f"skills/{skill}/SKILL.md").read_text(encoding="utf-8")
    _assert_rule(text, f"skills/{skill}/SKILL.md", daws=False)
    assert "`.style`" in text and "`.json`" in text


def test_format_guide_live_serves_the_guide_with_the_rule():
    assert "skills/pazo/references/LIVE-EDITING.md" in _FORMAT_GUIDE_MAP["live"]


def test_live_editing_documents_recipes_and_styles():
    for relative in ("skills/pazo/references/LIVE-EDITING.md",):
        text = (ROOT / relative).read_text(encoding="utf-8")
        for needle in ("styles/<id>", "<part>/recipe", "2/recipe/x", "regenerated", "locks", "Reload", "note_map", "song_mode", "MY DRUM CORE"):
            assert needle in text, f"{relative} does not document {needle!r}"


def test_live_editing_documents_daw_mcp_guardrails_and_metering():
    live_text = (ROOT / "skills/pazo/references/LIVE-EDITING.md").read_text(encoding="utf-8")
    for needle in (
        "synth_profile",
        "track/name",
        "discover its available operations",
        "Verify the resulting track, device order and routing",
        "check every element of that host's line",
        "wired, not heard",
        "When metering is available",
    ):
        assert needle in live_text, f"skills/pazo/references/LIVE-EDITING.md missing {needle!r}"


def test_skills_do_not_depend_on_specific_daw_mcps():
    for path in [*ROOT.glob("skills/**/*.md"), ROOT / "rules/AGENTS.md"]:
        text = path.read_text(encoding="utf-8").lower()
        for name in ("wigai", "reaper-mcp", "ableton-mcp", "set_fx_preset", "measure_tracks"):
            assert name not in text, f"{path} depends on {name}"
