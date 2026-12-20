"""Third-party MCP installation belongs to the upstream projects."""

import pytest

from pazo import cli
from pazo.setup_env import run_setup


@pytest.mark.parametrize("flag", ["reaper_mcp", "ableton_mcp", "bitwig_mcp"])
def test_legacy_setup_flags_direct_users_upstream(tmp_path, capsys, flag):
    assert run_setup(home=tmp_path, **{flag: True}) == 2
    assert "own installation and connection documentation" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    assert cli.main(["setup", "--" + flag.replace("_", "-")]) == 2
