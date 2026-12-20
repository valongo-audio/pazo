import asyncio
import json

import pytest

from pazo.mcp_server import _mark_project_experimental, create_mcp_server


def test_project_report_includes_experimental_notice():
    result = _mark_project_experimental({"report": "Project built."})
    assert "experimental" in result["report"].lower()
    assert "remov" not in result["report"].lower()


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("build_dawproject", {"output_path": "/tmp/unused.dawproject"}),
        ("build_reaper_project", {}),
        ("build_morningdaw_project", {}),
        ("list_arturia_parameters", {"instrument": "not-an-instrument"}),
        ("describe_arturia_preset", {"instrument": "not-an-instrument", "preset_path": "/tmp/missing.vstpreset"}),
        ("export_aupreset", {"kind": "vital", "source_path": "/tmp/missing.vital", "output_path": "/tmp/out.aupreset"}),
    ],
)
def test_registered_tools_report_experimental_on_errors(name, args):
    pytest.importorskip("mcp")
    server = create_mcp_server()
    result = asyncio.run(server.call_tool(name, args))
    content = getattr(result, "content", result)
    payload = json.loads(content[0].text)
    assert payload["experimental"] is True
    assert "experimental" in payload["experimental_notice"].lower()
    assert "remov" not in payload["experimental_notice"].lower()
