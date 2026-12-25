"""Contract between the skills and the real `pazo-mcp` over stdio.

The server is spawned as a client does (`initialize`, then `tools/list`, then `tools/call`): a skill that names a tool
the server does not offer, or instructions without the UI rule, would only show up in front of a musician otherwise.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from mcp_stdio import McpClient, field

ROOT = Path(__file__).resolve().parents[1]
DOCS = tuple(sorted((ROOT / "skills").glob("*/SKILL.md")) + sorted((ROOT / "skills").glob("*/references/*.md")))


@pytest.fixture(scope="module")
def client():
    with McpClient() as c:
        yield c


@pytest.fixture(scope="module")
def tools(client) -> set[str]:
    return {t.name for t in client.tools()}


def _referenced_tools(text: str, universe: set[str]) -> set[str]:
    """Backticked names that are tools, or that are called like one (`name(...)`)."""
    found: set[str] = set()
    for token in re.findall(r"`([^`\n]+)`", text):
        name = re.match(r"^([a-z][a-z0-9]*(?:_[a-z0-9]+)+|[a-z]+)(\(.*\))?$", token)
        if not name:
            continue
        if name.group(1) in universe or (name.group(2) and "_" in name.group(1)):
            found.add(name.group(1))
    return found


def test_the_handshake_carries_instructions_with_the_ui_rule(client):
    init = client.init
    assert field(init, "server_info", "serverInfo").name == "pazo"
    text = init.instructions or ""
    assert text, "the server sent no instructions"
    for marker in ("only when the user explicitly asks", "NEVER on your own initiative", "Computer Use", "AppleScript", "osascript", "Accessibility",
                   "Never change the mixer, levels, effects or an open synth's sound unless the user asks"):
        assert marker in text, f"instructions lack {marker!r}"
    assert "stop and ask" in text.lower() or "stop" in text.lower()
    for tool in ("read_live_session", "apply_live_edit", "revert_live_edit"):
        assert tool in text


def test_apply_live_edit_repeats_the_rule_and_the_recipe_flow(client):
    described = {t.name: t.description or "" for t in client.tools()}
    assert "NEVER on your own initiative" in described["apply_live_edit"]
    assert "styles/<id>" in described["apply_live_edit"] and "recipe" in described["apply_live_edit"]


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: str(p.relative_to(ROOT / "skills")))
def test_every_tool_a_skill_names_exists(doc, tools):
    referenced = _referenced_tools(doc.read_text(encoding="utf-8"), tools)
    missing = sorted(referenced - tools)
    assert not missing, f"{doc.relative_to(ROOT)} names tools `pazo-mcp` does not offer: {missing}"


def test_the_trado_skill_and_live_guide_name_the_live_tools(tools):
    names: set[str] = set()
    for doc in (ROOT / "skills/trado/SKILL.md", ROOT / "skills/pazo/references/LIVE-EDITING.md"):
        names |= _referenced_tools(doc.read_text(encoding="utf-8"), tools)
    assert {"validate_asset", "list_catalog", "format_guide", "read_live_session", "read_live_part",
            "apply_live_edit", "revert_live_edit"} <= names


def test_format_guide_live_returns_the_ui_rule_and_the_styles_recipe_flow(client):
    text = str(client.call("format_guide", {"kind": "live"}))
    for marker in ("only when the user explicitly asks", "own initiative", "Computer Use", "AppleScript", "osascript",
                   "Mix and sound on demand", "wait for the OK"):
        assert marker in text, f"format_guide('live') lacks {marker!r}"
    assert "styles/<id>" in text and "<part>/recipe" in text
    assert "ask" in text.lower()


def test_format_guide_trado_carries_the_note_map_guidance(client):
    text = str(client.call("format_guide", {"kind": "trado"}))
    for marker in ("create_trado_note_map", "validate_trado_note_map", "TRADOKIT", "evidence", "osascript"):
        assert marker in text, f"format_guide('trado') lacks {marker!r}"
