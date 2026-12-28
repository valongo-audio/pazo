"""Songs and styles checked by the plugin's own loader through `pazo-midi info --song|--style` (SPEC §12.1).

Pazo's Python validators check the shape of a song; Trado and Casal check more when they
load it (a Drummer style pattern longer than 2 bars, for example). `validate_asset` asks the same loader, so a song it accepts is a song the plugin plays.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .link import pazo_midi_binary, probe_native_helper
from .runlog import log_helper_run

SONG_PLUGINS = {"trado-song": "trado", "casal-song": "casal"}
CHECK_TIMEOUT_S = 30.0


def _run_midi_info(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Run `pazo-midi info` and leave one `helper` line in the run log, without the command."""
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command, capture_output=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT_S, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log_helper_run("pazo-midi", "info", started, error=exc)
        raise
    log_helper_run("pazo-midi", "info", started, returncode=proc.returncode)
    return proc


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
        proc = _run_midi_info(command)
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


STYLE_PLUGINS = {"trado-style": "trado"}
# What a `pazo-midi` older than `info --style` says: a usage error (exit 2) for the option.
_OLD_STYLE_OPTION = "unknown option --style"


@dataclass(frozen=True)
class NativeStyleCheck:
    status: str  # "passed", "rejected", "outdated", "unavailable" or "failed"
    message: str = ""
    warnings: tuple[str, ...] = ()


def check_style_natively(
    path: str | Path, plugin: str = "trado", *, env: dict[str, str] | None = None
) -> NativeStyleCheck:
    """Load a standalone style with the plugin's own parser through `pazo-midi info --style`."""
    binary = pazo_midi_binary(env=env)
    available, reason = probe_native_helper(binary)
    if not available:
        return NativeStyleCheck("unavailable", reason)
    command = [str(binary), "info", "--style", str(Path(path).expanduser()), "--plugin", plugin]
    try:
        proc = _run_midi_info(command)
    except (OSError, subprocess.SubprocessError) as exc:
        return NativeStyleCheck("failed", str(exc))
    try:
        reply = json.loads(proc.stdout)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        if proc.returncode == 2 and _OLD_STYLE_OPTION in proc.stderr:
            return NativeStyleCheck("outdated", _OLD_STYLE_OPTION)
        return NativeStyleCheck("failed", f"exit {proc.returncode}, no JSON object")
    message = str(reply.get("message", "no message"))
    if proc.returncode == 0 and reply.get("status") == "ok":
        found = reply.get("warnings")
        warnings = tuple(str(w) for w in found) if isinstance(found, list) else ()
        return NativeStyleCheck("passed", warnings=warnings)
    if proc.returncode == 2 and (_OLD_STYLE_OPTION in message or _OLD_STYLE_OPTION in proc.stderr):
        return NativeStyleCheck("outdated", _OLD_STYLE_OPTION)
    if proc.returncode == 1 and reply.get("code") == "invalid_input":
        return NativeStyleCheck("rejected", message)
    return NativeStyleCheck("failed", f"exit {proc.returncode}, {reply.get('code', 'no code')}: {message}")


def native_style_findings(
    path: str | Path, kind: str = "trado-style", *, env: dict[str, str] | None = None
) -> tuple[list[str], list[str]]:
    """`(errors, warnings)` for `validate_asset` on a style that passed the Python validator.

    An installed `pazo-midi` that predates `info --style`, or none at all, only warns:
    it never turns a style the plugin may well accept into an error.
    """
    plugin = STYLE_PLUGINS[kind]
    name = plugin.title()
    check = check_style_natively(path, plugin, env=env)
    if check.status == "rejected":
        return [f"{name} rejects this style when loading it: {check.message}"], []
    if check.status == "outdated":
        return [], [
            f"Not checked by {name}'s own style loader: the installed pazo-midi predates `info --style`. "
            "Update the Valongo Audio installer, then run `pazo doctor`."
        ]
    if check.status == "unavailable":
        return [], [f"Not checked by {name}'s own style loader (pazo-midi unavailable: {check.message})."]
    if check.status == "failed":
        return [], [f"{name}'s own style loader check did not run: {check.message}"]
    return [], [f"{name} style loader: {warning}" for warning in check.warnings]


def native_song_findings(
    path: str | Path, kind: str, *, env: dict[str, str] | None = None
) -> tuple[list[str], list[str]]:
    """`(errors, warnings)` for `validate_asset` on a song that passed the Python validator."""
    plugin = SONG_PLUGINS[kind]
    name = plugin.title()
    check = check_song_natively(path, plugin, env=env)
    if check.status == "rejected":
        return [f"{name} rejects this song when loading it: {check.message}"], []
    if check.status == "unavailable":
        return [], [
            f"Not checked by {name}'s own loader (pazo-midi unavailable: {check.message}); "
            "the plugin may still reject it. Run `pazo doctor`."
        ]
    if check.status == "failed":
        return [], [f"{name}'s own loader check did not run: {check.message}"]
    return [], []
