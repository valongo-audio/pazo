"""Songs checked by the plugin's own loader through `pazo-midi info --song` (SPEC §12.1).

Pazo's Python validators check the shape of a song; Trado and Casal check more when they
load it (a Drummer style pattern longer than 2 bars, for example). `validate_asset` and
`build_session_bundle` ask the same loader, so a song one accepts the other plays.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .link import pazo_midi_binary, probe_native_helper

SONG_PLUGINS = {"trado-song": "trado", "casal-song": "casal"}
CHECK_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class NativeSongCheck:
    status: str  # "passed", "rejected", "unavailable" or "failed"
    message: str = ""


def check_song_natively(
    path: str | Path,
    plugin: str,
    *,
    env: dict[str, str] | None = None,
    kit: str | Path | None = None,
) -> NativeSongCheck:
    """Load a song with the native helper, optionally applying a Trado map first."""
    binary = pazo_midi_binary(env=env)
    available, reason = probe_native_helper(binary)
    if not available:
        return NativeSongCheck("unavailable", reason)
    command = [str(binary), "info", "--song", str(Path(path).expanduser()), "--plugin", plugin]
    if kit is not None:
        command.extend(["--kit", str(Path(kit).expanduser())])
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=CHECK_TIMEOUT_S,
            check=False,
        )
        reply = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return NativeSongCheck("failed", str(exc))
    if not isinstance(reply, dict):
        return NativeSongCheck("failed", f"exit {proc.returncode}, no JSON object")
    if proc.returncode == 0 and reply.get("status") == "ok":
        return NativeSongCheck("passed")
    message = str(reply.get("message", "no message"))
    if proc.returncode == 1 and reply.get("code") == "invalid_input":
        return NativeSongCheck("rejected", message)
    return NativeSongCheck("failed", f"exit {proc.returncode}, {reply.get('code', 'no code')}: {message}")


def native_song_findings(
    path: str | Path, kind: str, *, env: dict[str, str] | None = None, trado_profile: bool = False
) -> tuple[list[str], list[str]]:
    """`(errors, warnings)` for `validate_asset` on a song that passed the Python validator."""
    plugin = SONG_PLUGINS[kind]
    name = plugin.title()
    check = check_song_natively(path, plugin, env=env)
    if check.status == "rejected":
        return [f"{name} rejects this song when loading it: {check.message}"], []
    if check.status == "unavailable":
        if trado_profile:
            return [], [f"Trado native loading unverified (pazo-midi unavailable: {check.message})."]
        return [], [
            f"Not checked by {name}'s own loader (pazo-midi unavailable: {check.message}); "
            "build_session_bundle may still reject it. Run `pazo doctor`."
        ]
    if check.status == "failed":
        return [], [f"{name}'s own loader check did not run: {check.message}"]
    return [], []
