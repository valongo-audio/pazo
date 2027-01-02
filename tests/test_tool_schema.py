"""What a client sees of each tool: parameter descriptions, behaviour hints, size and server version."""

from __future__ import annotations

import json

import pytest
from mcp_stdio import McpClient, field

from pazo import __version__

# Every session pays for these texts. Raise it only for something a client gets wrong without it.
VISIBLE_MAX_BYTES = 42_000

READ_ONLY = {
    "doctor", "list_catalog", "format_guide", "read_workspace_file", "validate_trado_note_map", "validate_asset",
    "validate_audio", "describe_vital_preset", "describe_surge_preset", "describe_arturia_preset",
    "list_vital_parameters", "list_surge_parameters", "list_arturia_parameters", "read_live_session", "read_live_part",
}


@pytest.fixture(scope="module")
def client():
    with McpClient() as c:
        yield c


@pytest.fixture(scope="module")
def tools(client) -> dict[str, dict]:
    return {t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in client.tools()}


def test_every_parameter_is_described(tools):
    missing = [f"{name}.{key}" for name, tool in tools.items()
               for key, spec in tool["inputSchema"].get("properties", {}).items() if not spec.get("description")]
    assert not missing


def test_every_tool_says_whether_it_changes_anything(tools):
    for name, tool in tools.items():
        hints = tool["annotations"]
        assert hints["readOnlyHint"] is (name in READ_ONLY), name
        assert hints["openWorldHint"] is False, name
        # A tool that can replace a file has to say so.
        if "overwrite" in tool["inputSchema"].get("properties", {}):
            assert hints["destructiveHint"] is True, name
            assert tool["inputSchema"]["properties"]["overwrite"]["default"] is False, name


def test_the_catalog_categories_are_in_the_schema(client, tools):
    categories = tools["list_catalog"]["inputSchema"]["properties"]["category"]["enum"]
    assert {"all", "trado_styles", "casal_songs", "reza_kits", "arturia_presets"} <= set(categories)
    assert client.call("list_catalog", {"category": "trado_styles", "limit": 1})["ok"]


def test_the_definitions_stay_small(tools):
    visible = sum(len(json.dumps({k: t[k] for k in ("name", "description", "inputSchema")}).encode()) for t in tools.values())
    assert visible <= VISIBLE_MAX_BYTES, visible


def test_the_server_reports_pazo_s_version(client):
    assert field(client.init, "server_info", "serverInfo").version == __version__
