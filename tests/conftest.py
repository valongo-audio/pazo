"""Session-wide test setup."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from fake_pazo_midi import write_fake_pazo_midi

# Never reach a real pazo-midi installed on this machine: `validate_asset` asks it about
# every song (SPEC §12.1). This fake accepts every song; tests that need another one
# patch PAZO_MIDI_BIN themselves.
#
# The end-to-end gate needs the real one: `PAZO_MIDI_BIN=<built pazo-midi> pytest` keeps it
# aside as PAZO_TEST_REAL_MIDI_BIN, for the tests that ask for the `real_helpers` fixture, while every other test
# still runs against the fake.
_REAL = os.environ.get("PAZO_MIDI_BIN", "").strip()
if _REAL and not os.environ.get("PAZO_TEST_REAL_MIDI_BIN") and Path(_REAL).is_file():
    os.environ["PAZO_TEST_REAL_MIDI_BIN"] = _REAL
if sys.platform != "win32" and not os.environ.get("PAZO_TEST_REAL_HELPERS"):
    _HELPER_DIR = tempfile.TemporaryDirectory(prefix="pazo-tests-")
    os.environ["PAZO_MIDI_BIN"] = str(write_fake_pazo_midi(Path(_HELPER_DIR.name) / "pazo-midi"))


# --- the real helpers of the end-to-end gate --------------------------------------


class RealHelpers:
    """The built `pazo-midi` (and, beside it, `pazo-link` and the `pazo_batch_tests` harness) of a casal-trado build."""

    def __init__(self, midi: Path) -> None:
        self.midi = midi
        self.link = midi.with_name("pazo-link")
        self.harness = midi.with_name("pazo_batch_tests")


def record_stat(section: str, data: object) -> None:
    """Append one measurement to the JSON-lines file named by PAZO_E2E_STATS (the quality report reads it)."""
    import json

    target = os.environ.get("PAZO_E2E_STATS", "").strip()
    if target:
        with open(target, "a", encoding="utf-8") as out:
            out.write(json.dumps({"section": section, "data": data}, sort_keys=True) + "\n")


import pytest  # noqa: E402


@pytest.fixture
def real_helpers(monkeypatch: pytest.MonkeyPatch) -> RealHelpers:
    """The real `pazo-midi` from PAZO_MIDI_BIN (kept aside by this file), selected for the test; skip without one."""
    if sys.platform == "win32":
        pytest.skip("the real helpers are built for macOS and Linux")
    found = os.environ.get("PAZO_TEST_REAL_MIDI_BIN", "").strip()
    if not found or not Path(found).is_file():
        pytest.skip("set PAZO_MIDI_BIN to a built pazo-midi (casal-trado/build/pazo-midi) for the end-to-end gate")
    monkeypatch.setenv("PAZO_MIDI_BIN", found)
    return RealHelpers(Path(found))
