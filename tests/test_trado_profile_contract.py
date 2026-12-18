"""Contract between the Trado skill and docs and the real `pazo-mcp --profile trado` over stdio.

The server is spawned as a client does (`initialize`, then `tools/list`, then `tools/call`): a skill that names a tool
the profile does not offer, or instructions without the UI rule, would only show up in front of a musician otherwise.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from mcp_stdio import McpClient, field

from pazo.mcp_server import create_mcp_server

ROOT = Path(__file__).resolve().parents[1]
DOCS = (
    ROOT / "skills" / "trado" / "SKILL.md",
    ROOT / "skills" / "trado" / "references" / "PROFILE.md",
    ROOT / "skills" / "trado" / "references" / "LIVE-EDITING.md",
)
UI_RULE_MARKERS = ("NEVER automate", "Computer Use", "AppleScript", "plug-in", "stop")


@pytest.fixture(scope="module")
def client():
    with McpClient("trado") as c:
        yield c


@pytest.fixture(scope="module")
def trado_tools(client) -> set[str]:
    return {t.name for t in client.tools()}


def _full_profile_tools() -> set[str]:
    import asyncio

    return {t.name for t in asyncio.run(create_mcp_server("full").list_tools())}


def _referenced_tools(text: str, universe: set[str]) -> set[str]:
    """Backticked names that are tools of any profile, or that are called like one (`name(...)`)."""
    found: set[str] = set()
    for token in re.findall(r"`([^`\n]+)`", text):
        name = re.match(r"^([a-z][a-z0-9]*(?:_[a-z0-9]+)+|[a-z]+)(\(.*\))?$", token)
        if not name:
            continue
        if name.group(1) in universe or (name.group(2) and "_" in name.group(1)):
            found.add(name.group(1))
    return found


def test_the_handshake_carries_instructions_with_the_ui_prohibition(client):
    init = client.init
    assert field(init, "server_info", "serverInfo").name == "pazo"
    text = init.instructions or ""
    assert text, "the server sent no instructions"
    for marker in ("NEVER automate", "Computer Use", "AppleScript", "osascript", "Accessibility"):
        assert marker in text, f"instructions lack {marker!r}"
    assert "stop and ask" in text.lower() or "stop" in text.lower()
    for tool in ("read_live_session", "apply_live_edit", "revert_live_edit"):
        assert tool in text


def test_tools_list_is_the_trado_profile_and_apply_live_edit_repeats_the_rule(client, trado_tools):
    assert trado_tools == {
        "apply_live_edit", "create_trado_note_map", "doctor", "format_guide", "generate_trado_song", "list_catalog",
        "load_trado_note_map", "read_live_part", "read_live_session", "read_workspace_file", "revert_live_edit",
        "validate_asset", "validate_trado_note_map", "write_workspace_file", "save_style",
    }
    described = {t.name: t.description or "" for t in client.tools()}
    assert "NEVER automate" in described["apply_live_edit"]
    assert "styles/<id>" in described["apply_live_edit"] and "recipe" in described["apply_live_edit"]


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_every_tool_a_trado_doc_names_exists_in_the_trado_profile(doc, trado_tools):
    universe = _full_profile_tools() | trado_tools
    referenced = _referenced_tools(doc.read_text(encoding="utf-8"), universe)
    assert referenced, f"{doc.name} names no tool: the extraction is broken"
    missing = sorted(referenced - trado_tools)
    assert not missing, f"{doc.relative_to(ROOT)} names tools `pazo-mcp --profile trado` does not offer: {missing}"


def test_the_docs_together_name_the_live_tools(trado_tools):
    universe = _full_profile_tools() | trado_tools
    names: set[str] = set()
    for doc in DOCS:
        names |= _referenced_tools(doc.read_text(encoding="utf-8"), universe)
    assert {"validate_asset", "list_catalog", "format_guide", "read_live_session", "read_live_part",
            "apply_live_edit", "revert_live_edit"} <= names


@pytest.mark.parametrize("kind", ["trado", "live"])
def test_format_guide_returns_the_ui_rule_and_the_styles_recipe_flow(client, kind):
    guide = client.call("format_guide", {"kind": kind})
    text = guide if isinstance(guide, str) else str(guide)
    for marker in ("NEVER automate", "Computer Use", "AppleScript", "osascript"):
        assert marker in text, f"format_guide({kind!r}) lacks {marker!r}"
    assert "styles/<id>" in text, f"format_guide({kind!r}) lacks the styles/<id> flow"
    assert "recipe" in text
    assert "<part>/recipe" in text or "/recipe" in text
    assert "ask" in text.lower()


def test_format_guide_list_names_both_guides(client):
    guide = client.call("format_guide", {"kind": "list"})
    assert "trado" in str(guide) and "live" in str(guide)
