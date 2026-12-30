"""Live Session Bridge (`pazo.link`) for editing open Valongo Audio sessions over the Link bus.

Wraps the C++ `pazo-link` CLI (`list`, `pull`, `push`) and manages atomic file exchange
in `<userApplicationDataDirectory>/Valongo Audio/live/` without ever touching shared memory
from Python. All snapshots are deleted from disk immediately after reading and held only
in memory for the lifetime of the Pazo session.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .builders.casal_state import validate_casal_song
from .builders.reza_state import validate_reza_xml
from .builders.trado_state import validate_trado_song
from .live_files import kit_key_op, load_live_file
from .live_ops import (
    LiveOpError,
    OpsResult,
    WouldClearError,
    apply_ops,
    check_whole_payload,
    payload_changes,
)
from .live_validate import casal_overridden_edits, validate_casal_live, validate_trado_live
from .live_view import LivePathError, part_detail, song_styles, summarize
from .paths import normalize_platform, valongo_app_support_dir, valongo_system_dir
from .runlog import log_helper_run

SUPPORTED_LIVE_KINDS: frozenset[str] = frozenset({"casal", "trado", "reza"})
_MACOS_SYSTEM_BIN_DIR = Path("/Library/Application Support/Valongo Audio/bin")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_PART_BARS_ERROR_RE = re.compile(r"^parts\[([0-9]+)\]\.bars ")
# `pazo-link list` can briefly omit a live instance: ask again before calling it gone.
_LIST_ATTEMPTS = 3
_LIST_RETRY_SECONDS = 0.2
_BRIDGE_JSON_META_KEYS: frozenset[str] = frozenset(
    {
        "gen",
        "editRev",
        "edit_rev",
        "last_patch_cancelled",
        "lastPatchCancelled",
        "instance_id",
        "bridge_id",
        "note_map",
        "noteMap",
        "synth_profile",
        "synthProfile",
    }
)
_INSTANCE_SETTING_PATHS: dict[str, frozenset[str]] = {
    "trado": frozenset({"note_map", "song_mode"}),
    "casal": frozenset({"song_mode", "synth_profile"}),
}
_PAZO_XML_ATTRS: tuple[str, ...] = (
    "pazoId",
    "pazoKind",
    "pazoGen",
    "pazoEditRev",
    "pazoLastPatchCancelled",
    "id",
    "gen",
    "edit_rev",
    "editRev",
)


class LinkBridgeError(RuntimeError):
    """Base error for `pazo-link` bridge failures."""

    def __init__(self, status: str, message: str, detail: dict[str, Any] | None = None) -> None:
        self.status = status
        self.message = message
        self.detail = detail or {}
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ok": False,
            "status": self.status,
            "error": self.message,
        }
        if self.detail:
            out.update(self.detail)
        return out


class BridgeUnavailableError(LinkBridgeError):
    """Raised when `pazo-link` is missing or reports no live Link bus (exit code 2)."""

    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__("bridge_unavailable", message, detail)


class BridgeBusyError(LinkBridgeError):
    """Raised when another Pazo session holds `live/.lock`."""

    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__("busy", message, detail)


@dataclass
class LiveInstanceInfo:
    """Metadata reported by `pazo-link list` (or snapshot headers)."""

    id: str
    kind: str
    track: str = ""
    song_name: str = ""
    active_part: int = 0
    song_mode: bool = False
    playing: bool = False
    edit_rev: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "track": self.track,
            "song_name": self.song_name,
            "active_part": self.active_part,
            "song_mode": self.song_mode,
            "playing": self.playing,
            "edit_rev": self.edit_rev,
        }
        if self.extra:
            data["extra"] = dict(self.extra)
        return data


@dataclass
class LiveSnapshot:
    """In-memory snapshot captured from one live plugin instance during `pull`."""

    id: str
    kind: str
    edit_rev: int
    gen: int | None
    payload: dict[str, Any] | str
    track: str = ""
    song_name: str = ""
    active_part: int = 0
    song_mode: bool = False
    playing: bool = False
    note_map: str | None = None
    synth_profile: str | None = None
    last_patch_cancelled: Any = None

    def to_view_dict(self) -> dict[str, Any]:
        """Instance metadata plus the compact `view` of the payload, never the payload itself."""
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "track": self.track,
            "song_name": self.song_name,
            "active_part": self.active_part,
            "song_mode": self.song_mode,
            "playing": self.playing,
            "edit_rev": self.edit_rev,
        }
        if self.note_map is not None:
            out["note_map"] = self.note_map
        if self.synth_profile is not None:
            out["synth_profile"] = self.synth_profile
        try:
            out["view"] = summarize(self.kind, self.payload)
        except Exception as exc:  # noqa: BLE001 - one odd payload must not hide the session
            out["view_error"] = str(exc)
        return out


@dataclass
class PushAck:
    """Normalized per-instance acknowledgement returned by `pazo-link push`."""

    id: str
    status: str  # applied | queued | conflict | timeout | error
    new_edit_rev: int | None = None
    current_edit_rev: int | None = None
    gen: int | None = None
    message: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        return self.status in ("applied", "queued")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "status": self.status,
        }
        if self.new_edit_rev is not None:
            out["new_edit_rev"] = self.new_edit_rev
        if self.current_edit_rev is not None:
            out["current_edit_rev"] = self.current_edit_rev
        if self.gen is not None:
            out["gen"] = self.gen
        if self.message:
            out["message"] = self.message
        if self.extra:
            out.update(self.extra)
        return out


@dataclass
class LiveEditEntry:
    """One instance's before/after record inside a multi-instance live edit batch."""

    id: str
    kind: str
    before_payload: dict[str, Any] | str
    before_edit_rev: int
    after_edit_rev: int
    apply_status: str
    before_settings: dict[str, Any] = field(default_factory=dict)
    after_settings: dict[str, Any] = field(default_factory=dict)
    reverted: bool = False


@dataclass
class _PendingEdit:
    """One validated `apply_live_edit` entry, ready to push."""

    id: str
    kind: str
    expected_rev: int
    payload: dict[str, Any] | str
    ops: OpsResult | None = None
    unchanged: bool = False
    settings: dict[str, Any] = field(default_factory=dict)
    before_settings: dict[str, Any] = field(default_factory=dict)
    setting_changes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class LiveEditRecord:
    """Recorded multi-instance edit batch enabling `revert_live_edit(edit_id)`."""

    edit_id: str
    created_at: str
    entries: dict[str, LiveEditEntry]
    reverted: bool = False


def pazo_link_binary(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Resolve `pazo-link` from the override, user home, or system directory."""
    return _native_helper_binary(
        "pazo-link", "PAZO_LINK_BIN", home=home, platform_name=platform_name, env=env,
        system_fallback=True,
    )


def _native_helper_binary(
    name: str,
    env_var: str,
    *,
    home: Path | None,
    platform_name: str | None,
    env: dict[str, str] | None,
    system_fallback: bool = False,
) -> Path:
    source = env if env is not None else os.environ
    override = source.get(env_var, "").strip()
    if override:
        return Path(override).expanduser()
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    exe_name = f"{name}.exe" if plat == "win32" else name
    user_binary = valongo_app_support_dir(resolved_home, platform_name=plat, env=source) / "bin" / exe_name
    if system_fallback and not user_binary.is_file():
        if plat == "darwin":
            system_bin = _MACOS_SYSTEM_BIN_DIR
        else:
            system_bin = valongo_system_dir(platform_name=plat, env=source) / "bin"
        system_binary = system_bin / exe_name
        if system_binary.is_file():
            return system_binary
    return user_binary


def pazo_midi_binary(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Resolve `pazo-midi` from the override, user home, or system directory."""
    return _native_helper_binary(
        "pazo-midi", "PAZO_MIDI_BIN", home=home, platform_name=platform_name, env=env,
        system_fallback=True,
    )


def pazo_reza_binary(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Resolve the `pazo-reza` helper binary path (`PAZO_REZA_BIN` overrides default)."""
    return _native_helper_binary(
        "pazo-reza", "PAZO_REZA_BIN", home=home, platform_name=platform_name, env=env
    )


HELPER_CONTRACT_VERSION = 1


def probe_native_helper(binary: Path, *, timeout: float = 15.0) -> tuple[bool, str]:
    """Return `(available, reason)`: executable and `--version` reports contract 1."""
    if not binary.is_file():
        return False, f"Not found: {binary}"
    if not os.access(binary, os.X_OK):
        return False, f"Not executable: {binary}"
    started = time.monotonic()
    returncode: int | None = None
    try:
        proc = subprocess.run(
            [str(binary), "--version"], capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False
        )
        returncode = proc.returncode
        info = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log_version_call(binary, started, returncode, error=exc)
        return False, f"`{binary.name} --version` failed: {exc}"
    log_version_call(binary, started, returncode, info=info)
    if proc.returncode != 0 or not isinstance(info, dict):
        return False, f"`{binary.name} --version` failed (exit {proc.returncode})."
    contract = info.get("contract")
    if type(contract) is not int or contract != HELPER_CONTRACT_VERSION:
        return False, (
            f"{binary.name} speaks contract {contract!r}; this Pazo needs {HELPER_CONTRACT_VERSION}."
        )
    return True, f"Ready ({binary.name} {info.get('version', '?')})."


def helper_build_version(binary: Path, *, timeout: float = 5.0) -> str | None:
    """The `version` a helper reports for `--version`, or None if it cannot be read."""
    started = time.monotonic()
    returncode: int | None = None
    try:
        proc = subprocess.run(
            [str(binary), "--version"], capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False
        )
        returncode = proc.returncode
        info = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log_version_call(binary, started, returncode, error=exc)
        return None
    log_version_call(binary, started, returncode, info=info)
    version = info.get("version") if isinstance(info, dict) else None
    return version if isinstance(version, str) and version else None


def log_version_call(
    binary: Path, started: float, returncode: int | None, *, info: Any = None, error: Exception | None = None
) -> None:
    """One `helper` line for a `--version` call; an answer without this Pazo's contract is `bad_contract`."""
    status = None
    if returncode == 0 or (returncode is None and isinstance(error, ValueError)):
        contract = info.get("contract") if isinstance(info, dict) else None
        status = "ok" if type(contract) is int and contract == HELPER_CONTRACT_VERSION else "bad_contract"
    log_helper_run(
        binary.stem, "version", started,
        returncode=returncode, error=error if returncode is None else None, status=status,
    )


def pazo_live_dir(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Resolve the on-demand live exchange directory (`PAZO_LIVE_DIR` overrides default)."""
    source = env if env is not None else os.environ
    override = source.get("PAZO_LIVE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    return valongo_app_support_dir(resolved_home, platform_name=plat, env=source) / "live"


def _validate_instance_id(instance_id: str) -> str:
    cleaned = str(instance_id or "").strip()
    if not cleaned or cleaned in (".", "..") or not _SAFE_ID_RE.match(cleaned):
        raise ValueError(f"Unsafe or empty live instance id: {instance_id!r}")
    return cleaned


def _coerce_int(value: Any, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off", ""):
            return False
    return default


def _parse_instance_info(raw: dict[str, Any]) -> LiveInstanceInfo:
    inst_id = _validate_instance_id(raw.get("id", ""))
    kind = str(raw.get("kind") or "").strip().lower()
    edit_rev = _coerce_int(raw.get("edit_rev", raw.get("editRev")), 0) or 0
    active_part = _coerce_int(raw.get("active_part", raw.get("activePart")), 0) or 0
    known = {
        "id",
        "kind",
        "track",
        "song_name",
        "songName",
        "active_part",
        "activePart",
        "song_mode",
        "songMode",
        "playing",
        "edit_rev",
        "editRev",
        "file",
        "path",
        "ext",
        "format",
    }
    extra = {k: v for k, v in raw.items() if k not in known}
    return LiveInstanceInfo(
        id=inst_id,
        kind=kind,
        track=str(raw.get("track") or ""),
        song_name=str(raw.get("song_name", raw.get("songName")) or ""),
        active_part=active_part,
        song_mode=_coerce_bool(raw.get("song_mode", raw.get("songMode")), False),
        playing=_coerce_bool(raw.get("playing"), False),
        edit_rev=edit_rev,
        extra=extra,
    )


def _atomic_write_text(target: Path, content: str) -> None:
    """Write UTF-8 text atomically via sibling temp file + `os.replace`."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".tmp-{target.name}-{uuid.uuid4().hex[:8]}"
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _is_snapshot_filename(name: str) -> bool:
    if name.startswith("."):
        return False
    if name.endswith(".ack.json"):
        return False
    if ".patch." in name:
        return False
    return name.endswith(".json") or name.endswith(".xml")


def _extract_json_snapshot(
    raw_data: dict[str, Any],
    fallback_info: LiveInstanceInfo | None,
) -> tuple[str, str, int, int | None, dict[str, Any], Any, dict[str, Any]]:
    """Parse a JSON snapshot file (canonical envelope or flat fallback)."""
    inst_id = _validate_instance_id(
        raw_data.get("id")
        if "payload" in raw_data or "song" in raw_data or "state" in raw_data
        else (raw_data.get("instance_id") or (fallback_info.id if fallback_info else raw_data.get("id", "")))
    )
    kind = str(
        raw_data.get("kind") or (fallback_info.kind if fallback_info else "")
    ).strip().lower()
    snap_gen = _coerce_int(raw_data.get("gen"))
    edit_rev = _coerce_int(
        raw_data.get("edit_rev", raw_data.get("editRev")),
        fallback_info.edit_rev if fallback_info else 0,
    )
    if edit_rev is None:
        edit_rev = 0
    cancelled = raw_data.get("last_patch_cancelled", raw_data.get("lastPatchCancelled"))

    if isinstance(raw_data.get("payload"), dict):
        payload = copy.deepcopy(raw_data["payload"])
    elif isinstance(raw_data.get("song"), dict):
        payload = copy.deepcopy(raw_data["song"])
    elif isinstance(raw_data.get("state"), dict):
        payload = copy.deepcopy(raw_data["state"])
    else:
        payload = {
            k: copy.deepcopy(v)
            for k, v in raw_data.items()
            if k not in _BRIDGE_JSON_META_KEYS
        }

    raw_note_map = raw_data.get("note_map", raw_data.get("noteMap"))
    raw_synth_profile = raw_data.get("synth_profile", raw_data.get("synthProfile"))
    meta = {
        "track": str(raw_data.get("track") or (fallback_info.track if fallback_info else "")),
        "song_name": str(
            raw_data.get("song_name", raw_data.get("songName"))
            or (fallback_info.song_name if fallback_info else "")
            or (payload.get("name") if isinstance(payload, dict) else "")
            or ""
        ),
        "active_part": _coerce_int(
            raw_data.get("active_part", raw_data.get("activePart")),
            fallback_info.active_part if fallback_info else 0,
        )
        or 0,
        "song_mode": _coerce_bool(
            raw_data.get("song_mode", raw_data.get("songMode")),
            fallback_info.song_mode if fallback_info else False,
        ),
        "playing": _coerce_bool(
            raw_data.get("playing"),
            fallback_info.playing if fallback_info else False,
        ),
        "note_map": str(raw_note_map) if isinstance(raw_note_map, str) else None,
        "synth_profile": str(raw_synth_profile) if isinstance(raw_synth_profile, str) else None,
    }
    return inst_id, kind, edit_rev, snap_gen, payload, cancelled, meta


def _extract_xml_snapshot(
    xml_text: str,
    fallback_info: LiveInstanceInfo | None,
    stem_id: str,
) -> tuple[str, str, int, int | None, str, Any, dict[str, Any]]:
    """Parse an XML snapshot file (Reza `<PAZO_LIVE><REZA .../></PAZO_LIVE>` or `<REZA pazoGen=...>`)."""
    root = ET.fromstring(xml_text)
    if root.tag == "PAZO_LIVE":
        inst_id = _validate_instance_id(
            root.attrib.get("id") or (fallback_info.id if fallback_info else stem_id)
        )
        kind = str(root.attrib.get("kind") or (fallback_info.kind if fallback_info else "reza")).strip().lower()
        snap_gen = _coerce_int(root.attrib.get("gen"))
        edit_rev = _coerce_int(
            root.attrib.get("edit_rev", root.attrib.get("editRev")),
            fallback_info.edit_rev if fallback_info else 0,
        )
        if edit_rev is None:
            edit_rev = 0
        cancelled = root.attrib.get("last_patch_cancelled") or root.attrib.get("lastPatchCancelled")
        reza_elem = root.find("REZA")
        if reza_elem is None:
            raise ValueError("XML snapshot wrapper <PAZO_LIVE> is missing child <REZA> element.")
        payload_xml = ET.tostring(reza_elem, encoding="unicode")
        meta_src = root.attrib
    else:
        inst_id = _validate_instance_id(
            root.attrib.get("pazoId")
            or (fallback_info.id if fallback_info else stem_id)
        )
        kind = str(
            root.attrib.get("pazoKind") or (fallback_info.kind if fallback_info else "reza")
        ).strip().lower()
        snap_gen = _coerce_int(root.attrib.get("pazoGen", root.attrib.get("gen")))
        edit_rev = _coerce_int(
            root.attrib.get("pazoEditRev", root.attrib.get("edit_rev", root.attrib.get("editRev"))),
            fallback_info.edit_rev if fallback_info else 0,
        )
        if edit_rev is None:
            edit_rev = 0
        cancelled = root.attrib.get("pazoLastPatchCancelled") or root.attrib.get("last_patch_cancelled")
        meta_src = dict(root.attrib)
        for attr in _PAZO_XML_ATTRS:
            root.attrib.pop(attr, None)
        payload_xml = ET.tostring(root, encoding="unicode")

    meta = {
        "track": str(meta_src.get("track") or (fallback_info.track if fallback_info else "")),
        "song_name": str(
            meta_src.get("song_name")
            or meta_src.get("kit_name")
            or (fallback_info.song_name if fallback_info else "")
        ),
        "active_part": _coerce_int(
            meta_src.get("active_part"),
            fallback_info.active_part if fallback_info else 0,
        )
        or 0,
        "song_mode": _coerce_bool(
            meta_src.get("song_mode"),
            fallback_info.song_mode if fallback_info else False,
        ),
        "playing": _coerce_bool(
            meta_src.get("playing"),
            fallback_info.playing if fallback_info else False,
        ),
    }
    return inst_id, kind, edit_rev, snap_gen, payload_xml, cancelled, meta


_PUSH_FAILURE_MESSAGES = {
    "conflict": "The instance(s) changed since they were read. Call read_live_session() to re-pull and reapply.",
    "timeout": "The instance(s) did not answer the push: closed, removed or busy. Check that they are still open.",
    "error": "The plugin rejected the edit (see each result's message). Fix the value before sending it again.",
}


def _push_failure(acks: list[PushAck]) -> str:
    """The status of a failed push: a conflict first, then a rejected argument, else no answer."""
    statuses = {ack.status for ack in acks}
    return "conflict" if "conflict" in statuses else "error" if "error" in statuses else "timeout"


def _parse_push_ack(inst_id: str, raw: dict[str, Any], expected_gen: int | None) -> PushAck:
    ack_gen = _coerce_int(raw.get("gen"))
    if expected_gen is not None and ack_gen is not None and ack_gen != expected_gen:
        return PushAck(
            id=inst_id,
            status="timeout",
            gen=ack_gen,
            message=f"Ignored stale ack generation {ack_gen} (expected {expected_gen}).",
        )
    status = str(raw.get("status") or "error").strip().lower()
    if status not in ("applied", "queued", "conflict", "timeout", "error"):
        status = "error"
    new_rev = _coerce_int(raw.get("new_edit_rev", raw.get("newEditRev")))
    curr_rev = _coerce_int(
        raw.get("current_edit_rev", raw.get("currentEditRev", raw.get("edit_rev", raw.get("editRev"))))
    )
    known = {
        "id",
        "status",
        "new_edit_rev",
        "newEditRev",
        "current_edit_rev",
        "currentEditRev",
        "edit_rev",
        "editRev",
        "gen",
        "message",
        "reason",
    }
    extra = {k: v for k, v in raw.items() if k not in known}
    msg = str(raw.get("message") or raw.get("reason") or "")
    return PushAck(
        id=inst_id,
        status=status,
        new_edit_rev=new_rev,
        current_edit_rev=curr_rev,
        gen=ack_gen,
        message=msg,
        extra=extra,
    )


def validate_live_payload(kind: str, payload: Any) -> list[str]:
    """Validate a live payload: the suite validators, then the plugin loaders' limits (`live_validate`)."""
    norm = (kind or "").strip().lower()
    if norm == "casal":
        if not isinstance(payload, dict):
            return ["Casal live payload must be a JSON object (.casalsong dict)."]
        errors = validate_casal_song(payload) or validate_casal_live(payload)
    elif norm == "trado":
        if not isinstance(payload, dict):
            return ["Trado live payload must be a JSON object (.tradosong dict)."]
        errors = validate_trado_song(payload) or validate_trado_live(payload)
    elif norm == "reza":
        if not isinstance(payload, str):
            return ["Reza live payload must be an XML string (<REZA version=\"1\">...</REZA>)."]
        return validate_reza_xml(payload)
    else:
        return [f"Unsupported live plugin kind {kind!r}; expected one of {sorted(SUPPORTED_LIVE_KINDS)}."]

    # Asset validators use array indices; show the editable bars field by its live path.
    return [_PART_BARS_ERROR_RE.sub(lambda match: f"{int(match[1]) + 1}/bars: ", error) for error in errors]


def native_style_errors(kind: str, before: Any, after: Any) -> list[str]:
    """What the plugin's own style parser rejects in the embedded styles `after` adds or changes.

    Run after the Python checks, as they are more permissive than the plugin (a choke clash of two
    hi-hats, a gap in the coverage of `anchor`). Without a `pazo-midi` that has `info --style` the
    styles are not checked here and the plugin still decides when it loads the patch.

    Casal is checked as the whole song, as its Link reads the patch: a song's styles may carry
    voicings, strums and passing chords of their own, which the song adds to the library. A style
    checked alone knows only the factory blocks and would reject them.
    """
    from .native_check import check_song_natively, check_style_natively  # native_check imports this module

    if kind not in ("casal", "trado") or not isinstance(after, dict):
        return []
    known = {s["id"]: s for s in song_styles(kind, before) if isinstance(s, dict) and isinstance(s.get("id"), str)}
    changed = [
        s for s in song_styles(kind, after)
        if isinstance(s, dict) and isinstance(s.get("id"), str) and known.get(s["id"]) != s
    ]
    errors: list[str] = []
    if kind == "casal":
        if not changed:
            return errors
        with tempfile.TemporaryDirectory(prefix="pazo-song-") as folder:
            path = Path(folder) / "song.casalsong"
            path.write_text(json.dumps(after), encoding="utf-8")
            check = check_song_natively(path, "casal")
            if check.status == "rejected":
                errors.append(f"Casal rejects this song when loading it: {check.message}")
        return errors
    with tempfile.TemporaryDirectory(prefix="pazo-style-") as folder:
        for style in changed:
            path = Path(folder) / "style.style"
            path.write_text(json.dumps(style), encoding="utf-8")
            check = check_style_natively(path, kind)
            if check.status == "rejected":
                errors.append(f"styles/{style['id']}: {kind.title()} rejects this style when loading it: {check.message}")
            elif check.status != "passed":
                break  # no usable pazo-midi: the same answer for every style
    return errors


def _same_xml(a: ET.Element, b: ET.Element) -> bool:
    """Same elements and attributes; formatting, attribute order and `5` vs `5.0` do not count."""

    def same_value(x: str, y: str) -> bool:
        if x == y:
            return True
        try:
            return float(x) == float(y)
        except ValueError:
            return False

    return (
        a.tag == b.tag
        and a.attrib.keys() == b.attrib.keys()
        and all(same_value(v, b.attrib[k]) for k, v in a.attrib.items())
        and (a.text or "").strip() == (b.text or "").strip()
        and len(a) == len(b)
        and all(_same_xml(x, y) for x, y in zip(a, b))
    )


def _same_payload(kind: str, before: Any, after: Any) -> bool:
    if kind == "reza":
        return _same_xml(ET.fromstring(before), ET.fromstring(after))
    return before == after


_REGENERATED_NOTE = (
    "`regenerated` parts follow their new recipe: by `plugin` means Pazo dropped their old steps and the "
    "plugin generated new ones on this push (`view` is read back from it; Casal also dropped the rate, pitch modes "
    "and voice the style decides); by `pazo` means the unlocked "
    "rows were rewritten here and every locked row kept as it was."
)

# Every key an entry of `apply_live_edit` can carry; anything else is rejected, never ignored.
_EDIT_ENTRY_KEYS = frozenset(
    {"id", "kind", "ops", "payload", "path", "track", "replace_all", "expected_edit_rev", "edit_rev", "kit_key"}
)


def _unknown_entry_keys(kind: str, item: dict[str, Any]) -> str | None:
    unknown = sorted(set(item) - _EDIT_ENTRY_KEYS)
    if not unknown:
        return None
    error = f"Unknown keys {unknown} in the edit entry."
    settings = [key for key in unknown if key in _INSTANCE_SETTING_PATHS.get(kind, frozenset()) or key == "track_name"]
    if settings:
        path = "track/name" if settings[0] == "track_name" else settings[0]
        error += (
            f" Instance settings are ops, not entry keys: {{\"op\": \"set\", \"path\": \"{path}\", \"value\": ...}}. "
            "With a 'path' or 'payload' entry, send them in a later call."
        )
    return error


def _touched_view(kind: str, payload: Any, touched: Collection[str], *, include_song: bool = False) -> dict[str, Any]:
    """`summarize()` cut to the parts (Casal, Trado) or master and voices (Reza) in `touched`."""
    view = summarize(kind, payload)
    song = {key: view[key] for key in ("name", "bpm", "key") if include_song and key in view}
    if kind == "reza":
        out = song
        if "master" in touched:
            out["master"] = view["master"]
        voices = [v for v in view["voices"] if v["path"] in touched]
        if voices:
            out["voices"] = voices
        return out
    if include_song and "bpm" in payload:
        song["bpm"] = payload["bpm"]
    out = {**song, "parts": [p for p in view["parts"] if p["path"] in touched], "hidden": view["hidden"]}
    styles = [st for st in view.get("styles", []) if "styles" in touched or st["path"] in touched]
    if styles:
        out["styles"] = styles
    return out


def _payload_edit_report(kind: str, before: Any, after: Any) -> dict[str, Any]:
    changes, count, touched = payload_changes(kind, before, after)
    return {
        "changes": changes,
        "change_count": count,
        "view": _touched_view(kind, after, touched, include_song=True),
    }


def _cancelled_patches(snapshots: list[LiveSnapshot]) -> list[dict[str, Any]]:
    return [
        {
            "id": s.id,
            "kind": s.kind,
            "track": s.track,
            "song_name": s.song_name,
            "cancelled": s.last_patch_cancelled,
        }
        for s in snapshots
        if s.last_patch_cancelled
    ]


def compute_part_alignment(snapshots: list[LiveSnapshot]) -> list[dict[str, Any]]:
    """Pair parts by 1-based position across live Trado and Casal instances.

    Trado and Casal follow each other's active part by index (1..32). Names are labels
    only; name and bar-length discrepancies compare the parts present at each position.
    A row is marked missing when any sequencer lacks that part.
    """
    sequencers = [
        s
        for s in snapshots
        if s.kind in ("trado", "casal") and isinstance(s.payload, dict) and isinstance(s.payload.get("parts"), list)
    ]
    if not sequencers:
        return []

    max_parts = max(len(s.payload["parts"]) for s in sequencers)  # type: ignore[index]
    rows: list[dict[str, Any]] = []
    for idx in range(max_parts):
        pos = idx + 1
        by_inst: dict[str, dict[str, Any]] = {}
        names: set[str] = set()
        bars_set: set[int] = set()
        missing = False
        for snap in sequencers:
            parts = snap.payload["parts"]  # type: ignore[index]
            if idx < len(parts) and isinstance(parts[idx], dict):
                part = parts[idx]
                name = str(part.get("name") or f"Part {pos}")
                bars = _coerce_int(part.get("bars"))
                by_inst[snap.id] = {
                    "kind": snap.kind,
                    "track": snap.track,
                    "name": name,
                    "bars": bars,
                    "active": snap.active_part == pos,
                }
                names.add(name.strip().lower())
                if bars is not None:
                    bars_set.add(bars)
            else:
                missing = True
                by_inst[snap.id] = {
                    "kind": snap.kind,
                    "track": snap.track,
                    "missing": True,
                }
        rows.append(
            {
                "position": pos,
                "instances": by_inst,
                "missing": missing,
                "name_mismatch": len(names) > 1,
                "bars_mismatch": len(bars_set) > 1,
            }
        )
    return rows


class LiveBridgeClient:
    """Thin subprocess wrapper around `pazo-link` + atomic `live/` exchange folder."""

    def __init__(
        self,
        *,
        binary_path: Path | str | None = None,
        live_dir: Path | str | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._binary_override = Path(binary_path).expanduser() if binary_path is not None else None
        self._live_dir_override = Path(live_dir).expanduser() if live_dir is not None else None
        self.timeout_seconds = timeout_seconds
        self._contract_ok_for: Path | None = None

    def _require_contract(self, exe: Path) -> None:
        """Refuse a `pazo-link` that does not speak this Pazo's helper contract (checked once per binary)."""
        if self._contract_ok_for == exe:
            return
        available, reason = probe_native_helper(exe, timeout=min(self.timeout_seconds, 15.0))
        if not available:
            raise BridgeUnavailableError(
                f"{reason} Reinstall Trado/Casal from the same release as Pazo.",
                {"binary_path": str(exe)},
            )
        self._contract_ok_for = exe

    @property
    def binary_path(self) -> Path:
        if self._binary_override is not None:
            return self._binary_override
        return pazo_link_binary()

    @property
    def live_dir(self) -> Path:
        if self._live_dir_override is not None:
            return self._live_dir_override
        return pazo_live_dir()

    def _run_cli(self, command: str) -> dict[str, Any] | list[Any]:
        exe = self.binary_path
        started = time.monotonic()
        if not exe.is_file():
            log_helper_run("pazo-link", command, started, status="spawn_failed")
            raise BridgeUnavailableError(
                f"pazo-link binary not found at {exe}. Install Trado/Casal with live bridge support.",
                {"binary_path": str(exe)},
            )
        if not os.access(exe, os.X_OK):
            log_helper_run("pazo-link", command, started, status="spawn_failed")
            raise BridgeUnavailableError(
                f"pazo-link binary is not executable: {exe}",
                {"binary_path": str(exe)},
            )
        self._require_contract(exe)

        started = time.monotonic()
        try:
            proc = subprocess.run(
                [str(exe), command],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            log_helper_run("pazo-link", command, started, error=exc)
            raise LinkBridgeError(
                "timeout",
                f"pazo-link {command} timed out after {self.timeout_seconds}s.",
                {"command": command},
            ) from exc
        except OSError as exc:
            log_helper_run("pazo-link", command, started, error=exc)
            raise BridgeUnavailableError(
                f"Failed to launch pazo-link {command}: {exc}",
                {"binary_path": str(exe)},
            ) from exc

        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        parsed: Any = None
        if stdout:
            try:
                parsed = json.loads(stdout)
            except json.JSONDecodeError:
                parsed = None

        reported = str(parsed.get("status", "")).lower() if isinstance(parsed, dict) else ""
        code = proc.returncode
        status = None
        if reported == "busy":
            status = "busy"
        elif reported == "bridge_unavailable" or code == 2:
            status = "no_link"
        elif code == 3 or (code != 0 and "busy" in stderr.lower()):
            status = "busy"
        log_helper_run("pazo-link", command, started, returncode=code, status=status)

        if isinstance(parsed, dict) and str(parsed.get("status", "")).lower() == "busy":
            raise BridgeBusyError(
                str(parsed.get("error") or parsed.get("message") or "Another Pazo session is using the live bridge (live/.lock held)."),
                {"command": command, "exit_code": proc.returncode},
            )
        if isinstance(parsed, dict) and str(parsed.get("status", "")).lower() == "bridge_unavailable":
            raise BridgeUnavailableError(
                str(parsed.get("error") or parsed.get("message") or "No live Link bus available."),
                {"command": command, "exit_code": proc.returncode},
            )

        if proc.returncode == 2:
            raise BridgeUnavailableError(
                stderr or "No live Link bus available (open a DAW session with Casal, Trado, or Reza).",
                {"command": command, "exit_code": 2},
            )
        if proc.returncode == 3 or (proc.returncode != 0 and "busy" in stderr.lower()):
            raise BridgeBusyError(
                stderr or "Live bridge is busy (live/.lock held by another Pazo session).",
                {"command": command, "exit_code": proc.returncode},
            )
        if proc.returncode != 0:
            error = parsed.get("error") if isinstance(parsed, dict) else None
            raise LinkBridgeError(
                "error",
                stderr or str(error or f"pazo-link {command} failed with exit code {proc.returncode}."),
                {"command": command, "exit_code": proc.returncode, "stdout": stdout},
            )
        if parsed is None:
            raise LinkBridgeError(
                "error",
                f"pazo-link {command} returned invalid or empty JSON.",
                {"command": command, "stdout": stdout, "stderr": stderr},
            )
        return parsed

    def list_instances(self) -> list[LiveInstanceInfo]:
        """Call `pazo-link list` and return normalized live plugin instance metadata."""
        data = self._run_cli("list")
        if isinstance(data, list):
            raw_list = data
        elif isinstance(data, dict):
            raw_list = data.get("instances", [])
        else:
            raw_list = []

        instances: list[LiveInstanceInfo] = []
        for item in raw_list:
            if isinstance(item, dict):
                instances.append(_parse_instance_info(item))
        return instances

    def pull(self, *, kind: str | None = None) -> dict[str, Any]:
        """Run `pazo-link pull`, load matching snapshots from `live/`, delete them, and clean stale files."""
        data = self._run_cli("pull")
        if not isinstance(data, dict):
            raise LinkBridgeError("error", "pazo-link pull must return a JSON object.")

        pull_gen = _coerce_int(data.get("gen"))
        raw_instances = data.get("instances", [])
        index_by_id: dict[str, tuple[LiveInstanceInfo, str | None]] = {}
        if isinstance(raw_instances, list):
            for item in raw_instances:
                if not isinstance(item, dict):
                    continue
                info = _parse_instance_info(item)
                raw_file = item.get("file") or item.get("path")
                index_by_id[info.id] = (info, str(raw_file) if raw_file else None)

        live_path = self.live_dir
        snapshots: list[LiveSnapshot] = []
        stale_files_cleaned: list[str] = []
        errors: dict[str, str] = {}
        visited_files: set[Path] = set()

        # 1. Read every snapshot referenced by the pull index
        for inst_id, (info, explicit_file) in index_by_id.items():
            candidates: list[Path] = []
            if explicit_file:
                p = Path(explicit_file)
                if not p.is_absolute():
                    p = live_path / p
                candidates.append(p)
            else:
                if info.kind == "reza":
                    candidates.extend([live_path / f"{inst_id}.xml", live_path / f"{inst_id}.json"])
                else:
                    candidates.extend([live_path / f"{inst_id}.json", live_path / f"{inst_id}.xml"])

            if kind is not None:
                candidates = [p for p in candidates if p.parent.resolve() == live_path.resolve()
                              and p.name in {f"{inst_id}.json", f"{inst_id}.xml"} and not p.is_symlink()]
                if info.kind != kind:
                    # The native helper pulls the whole bus. Discard its other indexed files unread.
                    for candidate in candidates:
                        _safe_unlink(candidate)
                    continue
            snap_file = next((c for c in candidates if c.is_file()), None)
            if snap_file is None:
                errors[inst_id] = "Snapshot file missing after pull."
                continue

            visited_files.add(snap_file.resolve())
            try:
                text = snap_file.read_text(encoding="utf-8")
            except OSError as exc:
                errors[inst_id] = f"Failed to read snapshot: {exc}"
                continue
            finally:
                # Snapshots contain user songs — always delete immediately once read
                _safe_unlink(snap_file)

            try:
                if snap_file.suffix.lower() == ".xml":
                    s_id, s_kind, s_rev, s_gen, payload, cancelled, meta = _extract_xml_snapshot(
                        text, info, inst_id
                    )
                else:
                    raw_obj = json.loads(text)
                    if not isinstance(raw_obj, dict):
                        raise ValueError("JSON snapshot root must be an object.")
                    s_id, s_kind, s_rev, s_gen, payload, cancelled, meta = _extract_json_snapshot(
                        raw_obj, info
                    )
            except Exception as exc:  # noqa: BLE001
                errors[inst_id] = f"Malformed snapshot: {exc}"
                continue

            if pull_gen is not None and s_gen is not None and s_gen != pull_gen:
                stale_files_cleaned.append(snap_file.name)
                errors[inst_id] = f"Snapshot generation {s_gen} does not match pull generation {pull_gen}."
                continue
            if s_id != inst_id:
                errors[inst_id] = f"Snapshot belongs to instance {s_id}, not {inst_id}."
                continue

            if kind is not None and (s_kind or info.kind) != kind:
                errors[inst_id] = "Snapshot kind does not match the requested product."
                continue

            snapshots.append(
                LiveSnapshot(
                    id=s_id,
                    kind=s_kind or info.kind,
                    edit_rev=s_rev,
                    gen=s_gen if s_gen is not None else pull_gen,
                    payload=payload,
                    track=meta["track"],
                    song_name=meta["song_name"],
                    active_part=meta["active_part"],
                    song_mode=meta["song_mode"],
                    playing=meta["playing"],
                    note_map=meta.get("note_map"),
                    synth_profile=meta.get("synth_profile"),
                    last_patch_cancelled=cancelled,
                )
            )

        # 2. Sweep any stray snapshot files left in live/ (e.g., from an interrupted run / wrong gen)
        if kind is None and live_path.is_dir():
            for entry in sorted(live_path.iterdir()):
                if not entry.is_file():
                    continue
                if entry.resolve() in visited_files:
                    continue
                if entry.name.endswith(".ack.json"):
                    # Stray ack from an interrupted push: inspect & delete
                    stale_files_cleaned.append(entry.name)
                    _safe_unlink(entry)
                    continue
                if not _is_snapshot_filename(entry.name):
                    continue
                # Snapshot file not listed in index: check gen; if wrong gen (or unindexed), ignore & delete
                try:
                    text = entry.read_text(encoding="utf-8")
                except OSError:
                    _safe_unlink(entry)
                    stale_files_cleaned.append(entry.name)
                    continue
                finally:
                    _safe_unlink(entry)

                file_gen: int | None = None
                try:
                    if entry.suffix.lower() == ".xml":
                        _, _, _, file_gen, _, _, _ = _extract_xml_snapshot(text, None, entry.stem)
                    else:
                        raw_obj = json.loads(text)
                        if isinstance(raw_obj, dict):
                            file_gen = _coerce_int(raw_obj.get("gen"))
                except Exception:  # noqa: BLE001
                    file_gen = None

                if pull_gen is None or file_gen != pull_gen:
                    stale_files_cleaned.append(entry.name)
                else:
                    # Matching gen even if omitted from index: recover it cleanly
                    try:
                        if entry.suffix.lower() == ".xml":
                            s_id, s_kind, s_rev, s_gen, payload, cancelled, meta = _extract_xml_snapshot(
                                text, None, entry.stem
                            )
                        else:
                            s_id, s_kind, s_rev, s_gen, payload, cancelled, meta = _extract_json_snapshot(
                                json.loads(text), None
                            )
                        snapshots.append(
                            LiveSnapshot(
                                id=s_id,
                                kind=s_kind,
                                edit_rev=s_rev,
                                gen=s_gen,
                                payload=payload,
                                track=meta["track"],
                                song_name=meta["song_name"],
                                active_part=meta["active_part"],
                                song_mode=meta["song_mode"],
                                playing=meta["playing"],
                                last_patch_cancelled=cancelled,
                            )
                        )
                    except Exception:  # noqa: BLE001
                        stale_files_cleaned.append(entry.name)

        if kind is not None:
            index_by_id = {i: indexed for i, indexed in index_by_id.items() if indexed[0].kind == kind}
        received_ids = {snap.id for snap in snapshots}
        return {
            "gen": pull_gen,
            "snapshots": snapshots,
            "detected_instance_count": len(index_by_id.keys() | received_ids),
            "stale_files_cleaned": stale_files_cleaned,
            "errors": [
                {"id": inst_id, "kind": info.kind, "track": info.track, "error": errors[inst_id]}
                for inst_id, (info, _) in index_by_id.items()
                if inst_id not in received_ids
            ],
        }

    def write_patch_file(
        self,
        *,
        instance_id: str,
        kind: str,
        expected_edit_rev: int,
        payload: dict[str, Any] | str,
        settings: dict[str, Any] | None = None,
    ) -> Path:
        """Atomically write `live/<id>.patch.{json,xml}` tagged with expected `edit_rev`."""
        inst_id = _validate_instance_id(instance_id)
        norm_kind = kind.strip().lower()
        live_path = self.live_dir
        live_path.mkdir(parents=True, exist_ok=True)

        if norm_kind == "reza":
            if not isinstance(payload, str):
                raise ValueError("Reza patch payload must be an XML string.")
            reza_elem = ET.fromstring(payload)
            wrapper = ET.Element(
                "PAZO_PATCH",
                {
                    "id": inst_id,
                    "kind": "reza",
                    "edit_rev": str(int(expected_edit_rev)),
                },
            )
            wrapper.append(reza_elem)
            xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(wrapper, encoding="unicode") + "\n"
            target = live_path / f"{inst_id}.patch.xml"
            _atomic_write_text(target, xml_text)
            return target

        if not isinstance(payload, dict):
            raise ValueError(f"{norm_kind} patch payload must be a JSON object.")
        doc: dict[str, Any] = {
            "id": inst_id,
            "kind": norm_kind,
            "edit_rev": int(expected_edit_rev),
            "payload": payload,
        }
        if settings:
            for key in ("song_mode", "note_map", "synth_profile"):
                if key in settings:
                    doc[key] = settings[key]
        target = live_path / f"{inst_id}.patch.json"
        _atomic_write_text(target, json.dumps(doc, indent=2) + "\n")
        return target

    def push(
        self, touched_ids: list[str] | None = None, *, scoped: bool = False,
    ) -> tuple[int | None, dict[str, PushAck]]:
        """Run a single `pazo-link push` and return `(push_gen, {id: PushAck})`."""
        allowed = set(touched_ids or [])
        if scoped and any(path.name not in {f"{i}.patch.json" for i in allowed}
                          for path in self.live_dir.glob("*.patch.*")):
            raise BridgeBusyError("Other patches are present in the Link exchange folder. Retry after they finish.")
        data = self._run_cli("push")
        if not isinstance(data, dict):
            raise LinkBridgeError("error", "pazo-link push must return a JSON object.")

        push_gen = _coerce_int(data.get("gen"))
        raw_results = data.get("results", data.get("acks", {}))
        acks: dict[str, PushAck] = {}

        if isinstance(raw_results, dict):
            for inst_id, raw_ack in raw_results.items():
                if isinstance(raw_ack, dict):
                    clean_id = _validate_instance_id(inst_id)
                    if not scoped or clean_id in allowed:
                        acks[clean_id] = _parse_push_ack(clean_id, raw_ack, push_gen)
        elif isinstance(raw_results, list):
            for raw_ack in raw_results:
                if isinstance(raw_ack, dict) and raw_ack.get("id"):
                    clean_id = _validate_instance_id(raw_ack["id"])
                    if not scoped or clean_id in allowed:
                        acks[clean_id] = _parse_push_ack(clean_id, raw_ack, push_gen)

        if touched_ids:
            for inst_id in touched_ids:
                if inst_id not in acks:
                    acks[inst_id] = PushAck(
                        id=inst_id,
                        status="timeout",
                        gen=push_gen,
                        message="Instance did not acknowledge push before timeout.",
                    )

        # Clean up any stray ack files that might have been left behind in live/
        live_path = self.live_dir
        if live_path.is_dir():
            for entry in live_path.glob("*.ack.json"):
                if not scoped or entry.name.removesuffix(".ack.json") in allowed:
                    _safe_unlink(entry)

        return push_gen, acks


class LiveSessionManager:
    """In-memory coordinator for the live tools: read session, read part, apply edit, revert edit."""

    def __init__(self, client: LiveBridgeClient | None = None, *, kind: str | None = None) -> None:
        self.client = client or LiveBridgeClient()
        self.kind = kind
        self.snapshots: dict[str, LiveSnapshot] = {}
        self.edits: dict[str, LiveEditRecord] = {}
        self.last_pull_gen: int | None = None
        self.last_pull_partial = False

    def reset(self) -> None:
        self.snapshots.clear()
        self.edits.clear()
        self.last_pull_gen = None
        self.last_pull_partial = False

    def _pull(self) -> dict[str, Any]:
        if self.kind is None:
            return self.client.pull()
        try:
            return self.client.pull(kind=self.kind)
        except BridgeUnavailableError as exc:
            raise BridgeUnavailableError("Open a Trado instance with Link support, or continue with offline authoring.") from exc

    def _push(self, ids: list[str]) -> tuple[int | None, dict[str, PushAck]]:
        if self.kind is None:
            return self.client.push(touched_ids=ids)
        return self.client.push(touched_ids=ids, scoped=True)

    def read_session(self) -> dict[str, Any]:
        """Pull all live plugin states into memory, delete disk snapshots, and return compact views."""
        try:
            pulled = self._pull()
        except LinkBridgeError as exc:
            return exc.to_dict()

        snaps: list[LiveSnapshot] = pulled["snapshots"]
        self.last_pull_gen = pulled["gen"]
        self.last_pull_partial = bool(pulled["errors"])
        self.snapshots = {s.id: copy.deepcopy(s) for s in snaps}

        part_alignment = compute_part_alignment(snaps)

        out: dict[str, Any] = {
            "ok": not self.last_pull_partial,
            "status": "partial" if self.last_pull_partial else "ok",
            "gen": pulled["gen"],
            "detected_instance_count": pulled["detected_instance_count"],
            "instance_count": len(snaps),
            "instances": [s.to_view_dict() for s in snaps],
            "part_alignment": part_alignment,
            "cancelled_patches": _cancelled_patches(snaps),
            "stale_files_cleaned": pulled["stale_files_cleaned"],
            "errors": pulled["errors"],
        }
        return out

    def read_part(self, instance_id: str, part: int | str) -> dict[str, Any]:
        """One whole part (or Reza `master` / voice) from the in-memory snapshot. Never pulls."""
        snap = self.snapshots.get(str(instance_id or "").strip())
        if snap is None:
            return {
                "ok": False,
                "status": "not_pulled",
                "error": f"No pulled snapshot of instance {instance_id!r}. Call read_live_session() first.",
            }
        try:
            detail = part_detail(snap.kind, snap.payload, part)
        except LivePathError as exc:
            return {"ok": False, "status": "invalid_path", "error": str(exc)}
        return {
            "ok": True,
            "status": "ok",
            "id": snap.id,
            "kind": snap.kind,
            "edit_rev": snap.edit_rev,
            "detail": detail,
        }

    def _list_live(self, wanted: list[str]) -> dict[str, LiveInstanceInfo]:
        """`pazo-link list` by id, asked again while a wanted instance is missing."""
        for attempt in range(_LIST_ATTEMPTS):
            if attempt:
                time.sleep(_LIST_RETRY_SECONDS)
            live = {
                inst.id: inst for inst in self.client.list_instances()
                if self.kind is None or inst.kind == self.kind
            }
            if all(inst_id in live for inst_id in wanted):
                break
        return live

    def _refresh_after_push(self, pushed_revs: dict[str, int | None]) -> dict[str, Any]:
        """Pull once after a push and rebase the pushed instances on what the plugins hold.

        The pulled payload wins even at an unchanged revision: replacing a queued patch can
        return the same `new_edit_rev`. An instance at another revision was changed after the
        push and keeps the pushed payload, so the next edit reports a conflict. The pull also
        clears the plugins' cancellation flags, so every one of them is returned here.
        """
        try:
            pulled = self._pull()
        except (LinkBridgeError, OSError, ValueError) as exc:
            return {"cancelled_patches": [], "refresh_error": str(exc)}
        for snap in pulled["snapshots"]:
            if snap.id in pushed_revs and snap.edit_rev == pushed_revs[snap.id]:
                self.snapshots[snap.id] = copy.deepcopy(snap)
        return {"cancelled_patches": _cancelled_patches(pulled["snapshots"])}

    @staticmethod
    def _extract_instance_setting_ops(
        kind: str,
        snap: LiveSnapshot,
        raw_ops: Any,
    ) -> tuple[list[Any], dict[str, Any], dict[str, Any], list[dict[str, Any]], bool]:
        """Split instance-level ops (`note_map`, `song_mode`, `synth_profile`) from payload ops.

        Returns `(remaining_ops, settings_to_send, before_settings, changes, saw_setting_op)`.
        """
        allowed = _INSTANCE_SETTING_PATHS.get(kind, frozenset())
        if not allowed or not isinstance(raw_ops, list):
            return raw_ops, {}, {}, [], False

        remaining: list[Any] = []
        requested: dict[str, Any] = {}
        saw_setting = False
        for idx, item in enumerate(raw_ops):
            if not isinstance(item, dict):
                remaining.append(item)
                continue
            raw_path = item.get("path")
            path = raw_path.strip() if isinstance(raw_path, str) else ""
            if path not in allowed:
                remaining.append(item)
                continue
            saw_setting = True
            op = item.get("op")
            if op != "set":
                raise LiveOpError(f"ops[{idx}]: {path!r} only supports op 'set', got {op!r}")
            extra = sorted(set(item) - {"op", "path", "value"})
            if extra or "value" not in item:
                raise LiveOpError(f"ops[{idx}]: 'set' on {path!r} requires only 'op', 'path', and 'value'")
            val = item["value"]
            if path == "song_mode":
                if not isinstance(val, bool):
                    raise LiveOpError(f"ops[{idx}]: 'song_mode' must be a boolean")
                requested[path] = val
            elif path == "note_map":
                if not isinstance(val, str) or not val.strip() or len(val.strip()) > 64:
                    raise LiveOpError(f"ops[{idx}]: 'note_map' must be a non-empty string (1..64 chars)")
                requested[path] = val.strip()
            elif path == "synth_profile":
                if not isinstance(val, str) or len(val.strip()) > 64:
                    raise LiveOpError(f"ops[{idx}]: 'synth_profile' must be a string (0..64 chars; '' for Generic)")
                requested[path] = val.strip()

        settings: dict[str, Any] = {}
        before: dict[str, Any] = {}
        changes: list[dict[str, Any]] = []
        for key, new_val in requested.items():
            old_val = getattr(snap, key)
            if old_val == new_val:
                continue
            settings[key] = new_val
            if old_val is not None and not (key == "note_map" and old_val == "Custom"):
                before[key] = old_val
            changes.append({"path": key, "before": old_val, "after": new_val})
        return remaining, settings, before, changes, saw_setting

    def _prepare_edit(
        self, inst_id: str, snap: LiveSnapshot, item: dict[str, Any]
    ) -> tuple[_PendingEdit | None, list[str], list[str]]:
        """(pending edit, validation errors, paths a whole payload would clear)."""
        kind = str(item.get("kind") or snap.kind).strip().lower()
        if kind != snap.kind:
            return None, [f"Kind mismatch for instance {inst_id!r}: got {kind!r}, live instance is {snap.kind!r}."], []
        unknown = _unknown_entry_keys(kind, item)
        if unknown:
            return None, [unknown], []
        kit_key = item.get("kit_key")
        if "kit_key" in item and kind != "reza":
            return None, ["'kit_key' only applies to a Reza instance."], []
        sources = [key for key in ("ops", "payload", "path") if key in item]
        if len(sources) > 1 or (not sources and "kit_key" not in item):
            return None, ["Each edit entry needs exactly one of 'ops', 'payload' or 'path'."], []
        if "track" in item and (kind != "casal" or "path" not in item):
            return None, ["'track' only applies to a Casal song loaded with 'path'."], []

        if "ops" in item or not sources:
            extra = sorted({"replace_all", "expected_edit_rev", "edit_rev"} & set(item))
            if extra:
                return None, [f"{extra} only apply to a whole 'payload' or 'path', not to 'ops'."], []
            try:
                raw_ops = item.get("ops", [])
                if "kit_key" in item:
                    # Tuned last: the other ops may change Kick A.
                    tuned = apply_ops(kind, snap.payload, raw_ops).payload if "ops" in item else snap.payload
                    errs = validate_live_payload(kind, tuned)
                    if errs:
                        return None, errs, []
                    raw_ops = [*raw_ops, kit_key_op(tuned, kit_key)]
                remaining_ops, settings, before_settings, setting_changes, saw_setting = (
                    self._extract_instance_setting_ops(kind, snap, raw_ops)
                )
                if remaining_ops or not saw_setting:
                    result = apply_ops(kind, snap.payload, remaining_ops)
                else:
                    result = OpsResult(
                        payload=copy.deepcopy(snap.payload),
                        changes=[],
                        change_count=0,
                        revealed=[],
                        touched=[],
                    )
            except ValueError as exc:
                return None, [str(exc)], []
            payload_same = _same_payload(kind, snap.payload, result.payload)
            if payload_same and not settings:
                return _PendingEdit(inst_id, kind, snap.edit_rev, snap.payload, result, True), [], []
            if not payload_same:
                errs = validate_live_payload(kind, result.payload)
                if not errs and kind == "casal":
                    errs = casal_overridden_edits(result.baseline, result.payload)
                errs = errs or native_style_errors(kind, snap.payload, result.payload)
                if errs:
                    return None, errs, []
            return (
                _PendingEdit(
                    inst_id,
                    kind,
                    snap.edit_rev,
                    result.payload,
                    result,
                    False,
                    settings,
                    before_settings,
                    setting_changes,
                ),
                [],
                [],
            )

        try:
            payload = (
                load_live_file(kind, item["path"], track=item.get("track"), live_track=snap.track)
                if "path" in item
                else item["payload"]
            )
            errs = validate_live_payload(kind, payload) or native_style_errors(kind, snap.payload, payload)
            if errs:
                return None, errs, []
            if "kit_key" in item:
                payload = apply_ops(kind, payload, [kit_key_op(payload, kit_key)]).payload
        except ValueError as exc:
            return None, [str(exc)], []
        try:
            check_whole_payload(kind, snap.payload, payload, replace_all=item.get("replace_all") is True)
        except WouldClearError as exc:
            return None, [], exc.paths
        expected_rev = _coerce_int(item.get("expected_edit_rev", item.get("edit_rev")), snap.edit_rev)
        if expected_rev is None:
            expected_rev = snap.edit_rev
        return _PendingEdit(inst_id, kind, expected_rev, payload), [], []

    def apply_edit(self, edits: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate, pre-check `edit_rev`, push atomically as one batch, and rollback on late-race conflict."""
        if self.last_pull_partial:
            return {
                "ok": False,
                "status": "partial",
                "error": "The last live read was incomplete. Call read_live_session() again before editing; nothing was pushed.",
            }
        if not isinstance(edits, list) or not edits:
            return {
                "ok": False,
                "status": "validation_failed",
                "error": "edits must be a non-empty list of {id, ops}, {id, path} or {id, payload} objects.",
            }

        pending: list[_PendingEdit] = []
        seen_ids: set[str] = set()
        validation_errors: dict[str, list[str]] = {}
        cleared: dict[str, list[str]] = {}

        for idx, item in enumerate(edits):
            if not isinstance(item, dict):
                validation_errors[f"edits[{idx}]"] = ["Each edit entry must be an object with 'id' and 'ops', 'path' or 'payload'."]
                continue
            raw_id = item.get("id")
            try:
                inst_id = _validate_instance_id(str(raw_id or ""))
            except ValueError as exc:
                validation_errors[f"edits[{idx}]"] = [str(exc)]
                continue
            if inst_id in seen_ids:
                validation_errors[inst_id] = [f"Duplicate edit entry for instance {inst_id!r}."]
                continue
            seen_ids.add(inst_id)

            snap = self.snapshots.get(inst_id)
            if snap is None:
                validation_errors[inst_id] = [
                    f"Instance {inst_id!r} has not been pulled in this session. Call read_live_session() first."
                ]
                continue

            entry, errs, lost = self._prepare_edit(inst_id, snap, item)
            if errs:
                validation_errors[inst_id] = errs
            elif lost:
                cleared[inst_id] = lost
            elif entry is not None:
                pending.append(entry)

        if validation_errors or cleared:
            out: dict[str, Any] = {
                "ok": False,
                "status": "validation_failed" if validation_errors else "would_clear",
                "error": "One or more edits failed Pazo checks; nothing was pushed.",
            }
            if validation_errors:
                out["validation_errors"] = validation_errors
            if cleared:
                out["would_clear"] = cleared
                out["hint"] = (
                    "The new song or kit drops content the live instance holds (listed by path). Edit with 'ops', "
                    "or add \"replace_all\": true to that entry to replace the whole song or kit."
                )
            return out

        # Step 2: All-or-nothing pre-check against `pazo-link list` (unchanged entries too:
        # "nothing to do" is only true while the snapshot they were computed on still holds)
        try:
            live_by_id = self._list_live([p.id for p in pending])
        except LinkBridgeError as exc:
            return exc.to_dict()

        conflicts: list[dict[str, Any]] = []
        for p in pending:
            live_inst = live_by_id.get(p.id)
            if live_inst is None:
                conflicts.append(
                    {
                        "id": p.id,
                        "kind": p.kind,
                        "expected_edit_rev": p.expected_rev,
                        "current_edit_rev": None,
                        "reason": "instance_gone",
                    }
                )
            elif live_inst.edit_rev != p.expected_rev:
                conflicts.append(
                    {
                        "id": p.id,
                        "kind": p.kind,
                        "track": live_inst.track,
                        "song_name": live_inst.song_name,
                        "expected_edit_rev": p.expected_rev,
                        "current_edit_rev": live_inst.edit_rev,
                        "reason": "user_edited",
                    }
                )

        if conflicts:
            names = ", ".join(
                f"{c['id']} ({c.get('track') or c['kind']})" for c in conflicts
            )
            return {
                "ok": False,
                "status": "conflict",
                "stage": "precheck",
                "conflicts": conflicts,
                "message": (
                    f"Aborted before writing patches because {names} changed since the last "
                    "read_live_session(). Call read_live_session() to re-pull and reapply."
                ),
            }

        unchanged = {p.id: {"id": p.id, "status": "unchanged"} for p in pending if p.unchanged}
        pending = [p for p in pending if not p.unchanged]
        if not pending:
            return {
                "ok": True,
                "status": "unchanged",
                "results": unchanged,
                "message": "The ops change nothing; nothing was pushed.",
            }

        # Step 3: Write all patch files atomically, then run ONE `pazo-link push`
        written_files: list[Path] = []
        touched_ids = [p.id for p in pending]
        try:
            for p in pending:
                patch_path = self.client.write_patch_file(
                    instance_id=p.id,
                    kind=p.kind,
                    expected_edit_rev=p.expected_rev,
                    payload=p.payload,
                    settings=p.settings or None,
                )
                written_files.append(patch_path)
            push_gen, acks = self._push(touched_ids)
        except LinkBridgeError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "status": "error", "error": f"Failed to write/push live patches: {exc}"}
        finally:
            for p in written_files:
                _safe_unlink(p)

        succeeded_ids = [i for i in touched_ids if acks[i].succeeded]
        failed_ids = [i for i in touched_ids if not acks[i].succeeded]

        # Case A: All succeeded
        if not failed_ids:
            edit_id = f"edit-{uuid.uuid4().hex[:8]}"
            entries: dict[str, LiveEditEntry] = {}
            for p in pending:
                snap = self.snapshots[p.id]
                ack = acks[p.id]
                after_rev = ack.new_edit_rev if ack.new_edit_rev is not None else (p.expected_rev + 1)
                entries[p.id] = LiveEditEntry(
                    id=p.id,
                    kind=p.kind,
                    before_payload=copy.deepcopy(snap.payload),
                    before_edit_rev=p.expected_rev,
                    after_edit_rev=after_rev,
                    apply_status=ack.status,
                    before_settings=dict(p.before_settings),
                    after_settings=dict(p.settings),
                )
                # Fallback base if the pull below cannot confirm what the plugin holds
                snap.payload = copy.deepcopy(p.payload)
                snap.edit_rev = after_rev
                for sk, sv in p.settings.items():
                    setattr(snap, sk, sv)

            self.edits[edit_id] = LiveEditRecord(
                edit_id=edit_id,
                created_at=datetime.now(timezone.utc).isoformat(),
                entries=entries,
            )
            refreshed = self._refresh_after_push({i: e.after_edit_rev for i, e in entries.items()})

            results = {i: acks[i].to_dict() for i in touched_ids}
            for p in pending:
                after_snap = self.snapshots[p.id]
                after = after_snap.payload
                if p.ops is None:
                    results[p.id].update(_payload_edit_report(p.kind, entries[p.id].before_payload, after))
                    continue
                result = results[p.id]
                result["changes"] = [*p.setting_changes, *p.ops.changes]
                result["change_count"] = len(p.setting_changes) + p.ops.change_count
                if p.settings:
                    for sk in p.settings:
                        result[sk] = getattr(after_snap, sk)
                if p.ops.revealed:
                    result["revealed"] = p.ops.revealed
                if p.ops.warnings:
                    result["warnings"] = p.ops.warnings
                if p.ops.regenerated:
                    result["regenerated"] = p.ops.regenerated
                    result["regenerated_note"] = _REGENERATED_NOTE
                result["view"] = _touched_view(p.kind, after, p.ops.touched)
            results.update(unchanged)
            any_queued = any(acks[i].status == "queued" for i in touched_ids)
            return {
                "ok": True,
                "status": "queued" if any_queued else "applied",
                "edit_id": edit_id,
                "gen": push_gen,
                "results": results,
                **refreshed,
            }

        def attempted_results() -> dict[str, Any]:
            results = {i: acks[i].to_dict() for i in touched_ids}
            for p in pending:
                if p.ops is None:
                    changes, count, _ = payload_changes(p.kind, self.snapshots[p.id].payload, p.payload)
                    results[p.id].update(attempted_changes=changes, attempted_change_count=count)
            return results

        # Case B: Late-race partial failure -> revert every instance that succeeded
        push_conflicts = [
            {
                "id": i,
                "kind": self.snapshots[i].kind,
                "track": self.snapshots[i].track,
                "status": acks[i].status,
                "current_edit_rev": acks[i].current_edit_rev,
                "message": acks[i].message,
            }
            for i in failed_ids
        ]

        rollback_acks: dict[str, PushAck] = {}
        rollback_error: str | None = None
        if succeeded_ids:
            pending_by_id = {p.id: p for p in pending}
            rb_files: list[Path] = []
            try:
                for inst_id in succeeded_ids:
                    snap = self.snapshots[inst_id]
                    ack = acks[inst_id]
                    expected_rb_rev = ack.new_edit_rev if ack.new_edit_rev is not None else (snap.edit_rev + 1)
                    rb_path = self.client.write_patch_file(
                        instance_id=inst_id,
                        kind=snap.kind,
                        expected_edit_rev=expected_rb_rev,
                        payload=snap.payload,
                        settings=pending_by_id[inst_id].before_settings or None,
                    )
                    rb_files.append(rb_path)
                _, rollback_acks = self._push(succeeded_ids)
            except LinkBridgeError as exc:
                rollback_error = exc.message
            except Exception as exc:  # noqa: BLE001
                rollback_error = str(exc)
            finally:
                for p in rb_files:
                    _safe_unlink(p)

            for inst_id, rb_ack in rollback_acks.items():
                if rb_ack.succeeded and rb_ack.new_edit_rev is not None:
                    self.snapshots[inst_id].edit_rev = rb_ack.new_edit_rev

            all_rolled_back = (
                rollback_error is None
                and all(rollback_acks.get(i, PushAck(i, "error")).succeeded for i in succeeded_ids)
            )
            status = "conflict_reverted" if all_rolled_back else "partial_rollback_failed"
            msg = (
                "Late-race conflict during push; reverted applied instance(s) back to their pulled snapshot. "
                "Call read_live_session() to re-pull and reapply."
                if all_rolled_back
                else "Late-race conflict during push and automatic rollback did not complete on all instances. "
                "Call read_live_session() to inspect current live state."
            )
            failure = _push_failure([acks[i] for i in failed_ids])
            if failure == "error" and all_rolled_back:
                status = failure
                msg = (
                    f"{_PUSH_FAILURE_MESSAGES[failure]} The instance(s) already applied were reverted to "
                    "their pulled snapshot."
                )
            out: dict[str, Any] = {
                "ok": False,
                "status": status,
                "stage": "push",
                "gen": push_gen,
                "results": attempted_results(),
                "conflicts": push_conflicts,
                "rollback": {i: rb.to_dict() for i, rb in rollback_acks.items()},
                "message": msg,
            }
            if rollback_error:
                out["rollback_error"] = rollback_error
            return out

        # Case C: None succeeded (no rollback needed)
        overall = _push_failure([acks[i] for i in failed_ids])
        out = {
            "ok": False,
            "status": overall,
            "stage": "push",
            "gen": push_gen,
            "results": attempted_results(),
            "conflicts": push_conflicts,
            "message": f"{_PUSH_FAILURE_MESSAGES[overall]} Nothing was modified.",
        }
        if overall == "error":
            out["error"] = "; ".join(f"{i}: {acks[i].message or 'rejected by the plugin'}" for i in failed_ids)
        return out

    def _rebase_previous_edit(self, edit_id: str, inst_id: str, new_rev: int) -> None:
        """After a revert, the previous edit of the instance is its latest: expect the revert's revision.

        Only if nothing changed the instance between the two edits; else its revert stays a conflict.
        """
        undone = self.edits[edit_id].entries[inst_id]
        ids = list(self.edits)
        for earlier_id in reversed(ids[: ids.index(edit_id)]):
            previous = self.edits[earlier_id].entries.get(inst_id)
            if previous is None or previous.reverted:
                continue
            if previous.after_edit_rev == undone.before_edit_rev:
                previous.after_edit_rev = new_rev
            return

    def revert_edit(self, edit_id: str) -> dict[str, Any]:
        """Push the pulled pre-edit snapshot for every instance touched by `edit_id` expecting each `new_edit_rev`."""
        key = (edit_id or "").strip()
        record = self.edits.get(key)
        if record is None:
            return {
                "ok": False,
                "status": "not_found",
                "error": f"Unknown edit_id {edit_id!r}. Available in this session: {sorted(self.edits.keys())}",
            }
        if record.reverted:
            return {
                "ok": False,
                "status": "already_reverted",
                "edit_id": key,
                "error": f"Edit {key!r} has already been reverted.",
            }

        touched_ids = [i for i, e in record.entries.items() if not e.reverted]
        # Pazo itself refuses to revert past a later edit: a replaced queued patch can keep
        # the same revision, so the plugin's `edit_rev` check alone would let it through.
        later_ids = list(self.edits)[list(self.edits).index(key) + 1 :]
        superseded: dict[str, PushAck] = {}
        for inst_id in touched_ids:
            for later_id in later_ids:
                later = self.edits[later_id].entries.get(inst_id)
                if later is not None and not later.reverted:
                    superseded[inst_id] = PushAck(
                        id=inst_id,
                        status="conflict",
                        message=f"The later edit {later_id} changed this instance; only its latest edit can be reverted.",
                    )
        push_ids = [i for i in touched_ids if i not in superseded]

        if self.kind is not None and push_ids:
            try:
                live = self._list_live(push_ids)
            except LinkBridgeError as exc:
                return exc.to_dict()
            if any(inst_id not in live for inst_id in push_ids):
                return {"ok": False, "status": "timeout", "error": "A Trado instance is no longer available."}

        push_gen: int | None = None
        acks: dict[str, PushAck] = {}
        written_files: list[Path] = []
        try:
            for inst_id in push_ids:
                entry = record.entries[inst_id]
                patch_path = self.client.write_patch_file(
                    instance_id=inst_id,
                    kind=entry.kind,
                    expected_edit_rev=entry.after_edit_rev,
                    payload=entry.before_payload,
                    settings=entry.before_settings or None,
                )
                written_files.append(patch_path)
            if push_ids:
                push_gen, acks = self._push(push_ids)
        except LinkBridgeError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "status": "error", "error": f"Failed to push revert batch: {exc}"}
        finally:
            for p in written_files:
                _safe_unlink(p)
        acks.update(superseded)

        reverted_ids: list[str] = []
        rejected_ids: list[str] = []
        pushed_revs: dict[str, int | None] = {}
        for inst_id in touched_ids:
            ack = acks[inst_id]
            if ack.succeeded:
                reverted_ids.append(inst_id)
                record.entries[inst_id].reverted = True
                if ack.new_edit_rev is not None:
                    self._rebase_previous_edit(key, inst_id, ack.new_edit_rev)
                snap = self.snapshots.get(inst_id)
                if snap is not None:
                    snap.payload = copy.deepcopy(record.entries[inst_id].before_payload)
                    for sk, sv in record.entries[inst_id].before_settings.items():
                        setattr(snap, sk, sv)
                    if ack.new_edit_rev is not None:
                        snap.edit_rev = ack.new_edit_rev
                    pushed_revs[inst_id] = snap.edit_rev
            else:
                rejected_ids.append(inst_id)
        refreshed = self._refresh_after_push(pushed_revs) if reverted_ids else {}

        if not rejected_ids:
            record.reverted = True
            return {
                "ok": True,
                "status": "reverted",
                "edit_id": key,
                "gen": push_gen,
                "reverted_ids": reverted_ids,
                "rejected_ids": [],
                "results": {i: acks[i].to_dict() for i in touched_ids},
                **refreshed,
            }

        failure = _push_failure([acks[i] for i in rejected_ids])
        status = "partial_revert" if reverted_ids else failure
        reasons = {
            "conflict": "their state changed after the Pazo edit (user edit, undo or a later Pazo edit)",
            "timeout": "they did not answer: closed, removed or busy",
            "error": "the plugin rejected the previous state: " + "; ".join(
                acks[i].message for i in rejected_ids if acks[i].message
            ),
        }
        message = " ".join(
            f"Did not revert {len(ids)} instance(s) ({', '.join(ids)}) because {reason}."
            for kind, reason in reasons.items()
            if (ids := [i for i in rejected_ids if _push_failure([acks[i]]) == kind])
        )
        return {
            "ok": False,
            "status": status,
            "edit_id": key,
            "gen": push_gen,
            "reverted_ids": reverted_ids,
            "rejected_ids": rejected_ids,
            "results": {i: acks[i].to_dict() for i in touched_ids},
            "message": message,
            **refreshed,
        }
