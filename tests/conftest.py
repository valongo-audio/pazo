"""Session-wide test setup."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from fake_pazo_midi import write_fake_pazo_midi

# On Windows these win over the fake home a test passes: without them every path derives from that home.
if sys.platform == "win32":
    for _name in ("APPDATA", "LOCALAPPDATA"):
        os.environ.pop(_name, None)

# Tests never write the real support log; runlog tests pass their own env and home.
os.environ["PAZO_LOG"] = "off"

# Nor the factory styles installed on this machine: a test that wants some points this at its own folder.
os.environ["PAZO_FACTORY_DIR"] = str(Path(tempfile.gettempdir()) / "pazo-tests-no-factory-styles")

# Never reach a real pazo-midi installed on this machine: `validate_asset` asks it about
# every song (SPEC §12.1). This fake accepts every song; tests that need another one
# patch PAZO_MIDI_BIN themselves.
_REAL = os.environ.get("PAZO_MIDI_BIN", "").strip()
if _REAL and not os.environ.get("PAZO_TEST_REAL_MIDI_BIN") and Path(_REAL).is_file():
    os.environ["PAZO_TEST_REAL_MIDI_BIN"] = _REAL
if not os.environ.get("PAZO_TEST_REAL_HELPERS"):
    _HELPER_DIR = tempfile.TemporaryDirectory(prefix="pazo-tests-")
    os.environ["PAZO_MIDI_BIN"] = str(write_fake_pazo_midi(Path(_HELPER_DIR.name) / "pazo-midi"))
