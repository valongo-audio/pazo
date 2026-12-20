"""The rule against operating the DAW or plug-in UI is in everything a client reads."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pazo.mcp_server import _FORMAT_GUIDE_MAP, _TRADO_GUIDES, create_mcp_server

ROOT = Path(__file__).resolve().parent.parent
DAWS = ("Logic Pro", "LUNA", "REAPER", "Bitwig", "Cubase", "Studio Pro")
# What every copy of the rule says, in the words each one uses.
MARKERS = ("osascript", "Accessibility", "Computer Use")
ASK = "one short sentence"


def _assert_rule(text: str, where: str, *, daws: bool = True) -> None:
    for marker in MARKERS:
        assert marker in text, f"{where} does not mention {marker!r}"
    assert "Never operate the DAW or plug-in UI" in text or "NEVER automate" in text, where
    assert "Reload" in text, f"{where} does not name the Reload click as a request to the user"
    if daws:
        for daw in DAWS:
            assert daw in text, f"{where} does not name {daw}"


@pytest.mark.parametrize("profile", ["trado", "full"])
def test_the_mcp_server_states_the_rule_in_its_instructions_and_in_apply_live_edit(profile):
    pytest.importorskip("mcp")
    server = create_mcp_server(profile=profile)
    _assert_rule(server.instructions, f"{profile} instructions")
    assert ASK in server.instructions
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    description = tools["apply_live_edit"].description
    _assert_rule(description, f"{profile} apply_live_edit")
    assert ASK in description
    for path in ("styles/<id>", "<part>/recipe"):
        assert path in description, f"{profile} apply_live_edit does not document {path}"


@pytest.mark.parametrize(
    "relative",
    [
        "skills/trado/references/LIVE-EDITING.md",
        "skills/trado/references/PROFILE.md",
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


def test_the_guides_the_trado_profile_serves_carry_the_rule():
    """`format_guide("live")` and `format_guide("trado")` of `--profile trado` return these files."""
    assert "skills/trado/references/LIVE-EDITING.md" in _TRADO_GUIDES["live"]
    assert "skills/trado/references/PROFILE.md" in _TRADO_GUIDES["trado"]
    assert "skills/pazo/references/LIVE-EDITING.md" in _FORMAT_GUIDE_MAP["live"]


def test_live_editing_documents_recipes_and_styles():
    for relative in ("skills/trado/references/LIVE-EDITING.md", "skills/pazo/references/LIVE-EDITING.md"):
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
        "When metering is available",
    ):
        assert needle in live_text, f"skills/pazo/references/LIVE-EDITING.md missing {needle!r}"
    mix_text = (ROOT / "skills/mix/SKILL.md").read_text(encoding="utf-8")
    assert "documented mixing and metering capabilities" in mix_text


def test_skills_do_not_depend_on_specific_daw_mcps():
    for path in [*ROOT.glob("skills/**/*.md"), ROOT / "rules/AGENTS.md"]:
        text = path.read_text(encoding="utf-8").lower()
        for name in ("wigai", "reaper-mcp", "ableton-mcp", "set_fx_preset", "measure_tracks"):
            assert name not in text, f"{path} depends on {name}"
