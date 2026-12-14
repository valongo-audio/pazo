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
if sys.platform != "win32" and not os.environ.get("PAZO_TEST_REAL_HELPERS"):
    _HELPER_DIR = tempfile.TemporaryDirectory(prefix="pazo-tests-")
    os.environ["PAZO_MIDI_BIN"] = str(write_fake_pazo_midi(Path(_HELPER_DIR.name) / "pazo-midi"))
