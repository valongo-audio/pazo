"""Zero-telemetry local diagnostic support bundle builder for Pazo."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import __version__
from .doctor import run_doctor
from .link import HELPER_CONTRACT_VERSION, log_version_call, pazo_link_binary, pazo_midi_binary
from .paths import pazo_logs_dir, valongo_app_support_dir, trado_logs_dir

DIAGNOSTICS_SCHEMA_VERSION = 1
MAX_LOG_FILE_BYTES = 512 * 1024  # Read at most this much of each log, plus one boundary byte.

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{16,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\b(?:github_pat|ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"(?i)\bBearer[ \t]+[A-Za-z0-9._~+/=-]+"), "[REDACTED_TOKEN]"),
)

# Logs may contain environment assignments or credentials formatted as JSON, shell, or plain text.
_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"""(?<![\w-])["']?(?:[A-Z][A-Z0-9_]*|(?i:(?:[\w-]+[_-])?"""
    r"""(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|auth[_-]?token|access[_-]?token|"""
    r"""password|private[_-]?key|authorization|token|env|environ|environment)))["']?[ \t]*[=:][ \t]*"""
    r"""(?:"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|[^\r\n]*)"""
)
_HOME_PATH_RE = re.compile(r"(?<![\w.-])(?:/[Uu]sers/|/home/)[\w.-]+")
# C:\Users\Name, C:/Users/Name and the doubled backslashes of JSON. A name with spaces counts when a separator follows.
_WINDOWS_HOME_RE = re.compile(
    r"""(?i)(?<![\w])[a-z]:[\\/]+Users[\\/]+(?:[^\\/\s"'<>|:*?]+(?: [^\\/\s"'<>|:*?]+)*(?=[\\/])|[^\\/\s"'<>|:*?]+)"""
)
_TRADO_LOG_NAME = re.compile(r"trado\.log(?:\.[0-9]+)?")

_PATH_NAME_RE = re.compile(r"[A-Za-z0-9_.-]")


def _strip_trailing_seps(raw: str) -> str:
    cleaned = raw.strip()
    while len(cleaned) > 1 and cleaned[-1] in ("/", "\\"):
        cleaned = cleaned[:-1]
    return cleaned


def _home_candidates(home: Path, extra_homes: Iterable[str] = ()) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def add(raw: str | None) -> None:
        if not raw:
            return
        norm = _strip_trailing_seps(raw)
        if len(norm) <= 1 or norm in seen:
            return
        seen.add(norm)
        candidates.append(norm)

    add(str(home))
    add(str(home).replace("\\", "/"))  # Windows paths are also written with forward slashes
    try:
        add(str(home.resolve()))
    except OSError:
        pass
    for item in extra_homes:
        add(item)

    # Longer prefixes first so nested paths are matched before shorter prefixes.
    candidates.sort(key=len, reverse=True)
    return candidates


def _replace_home_prefix(text: str, home_prefix: str) -> str:
    if not text or not home_prefix or home_prefix not in text:
        return text

    out: list[str] = []
    pos = 0
    prefix_len = len(home_prefix)
    total_len = len(text)

    while pos < total_len:
        found = text.find(home_prefix, pos)
        if found < 0:
            out.append(text[pos:])
            break

        after = found + prefix_len
        left_ok = found == 0 or not _PATH_NAME_RE.match(text[found - 1])
        right_ok = after >= total_len or not _PATH_NAME_RE.match(text[after])

        if left_ok and right_ok:
            out.append(text[pos:found])
            out.append("~")
            pos = after
        else:
            out.append(text[pos:after])
            pos = after

    return "".join(out)


def sanitize_text(
    text: str,
    *,
    home: Path | None = None,
    extra_homes: Iterable[str] = (),
) -> str:
    """Replace user home directory prefixes with '~' and redact inline secret patterns."""
    if not text:
        return text

    resolved_home = (home or Path.home()).expanduser()
    extras = list(extra_homes)
    if home is None:
        env_home = os.environ.get("HOME", "").strip()
        if env_home:
            extras.append(env_home)

    out = text
    home_paths = _home_candidates(resolved_home, extras)
    for prefix in home_paths:
        out = _replace_home_prefix(out, prefix)
    out = _WINDOWS_HOME_RE.sub("~", out)
    out = _HOME_PATH_RE.sub("~", out)

    for username in {re.split(r"[/\\]", path)[-1] for path in home_paths if "/" in path or "\\" in path}:
        if username:
            out = re.sub(rf"(?<![\w.-]){re.escape(username)}(?![\w.-])", "~", out)

    out = _SENSITIVE_ASSIGNMENT_RE.sub("[REDACTED]", out)
    for pattern, replacement in _SECRET_PATTERNS:
        out = pattern.sub(replacement, out)

    return out


def sanitize_obj(
    obj: Any,
    *,
    home: Path | None = None,
    extra_homes: Iterable[str] = (),
) -> Any:
    """Recursively sanitize all strings in a JSON-compatible data structure."""
    if isinstance(obj, str):
        return sanitize_text(obj, home=home, extra_homes=extra_homes)
    if isinstance(obj, list):
        return [sanitize_obj(item, home=home, extra_homes=extra_homes) for item in obj]
    if isinstance(obj, tuple):
        return [sanitize_obj(item, home=home, extra_homes=extra_homes) for item in obj]
    if isinstance(obj, dict):
        return {
            (sanitize_text(k, home=home, extra_homes=extra_homes) if isinstance(k, str) else k): sanitize_obj(
                v, home=home, extra_homes=extra_homes
            )
            for k, v in obj.items()
        }
    return obj


def _probe_helper_version(
    binary: Path,
    *,
    home: Path,
    extra_homes: Iterable[str] = (),
    timeout: float = 5.0,
) -> dict[str, Any]:
    sanitized_path = sanitize_text(str(binary), home=home, extra_homes=extra_homes)
    if not binary.is_file():
        return {
            "installed": False,
            "executable": False,
            "path": sanitized_path,
            "version": None,
            "contract": None,
            "status": "missing",
        }
    if not os.access(binary, os.X_OK):
        return {
            "installed": True,
            "executable": False,
            "path": sanitized_path,
            "version": None,
            "contract": None,
            "status": "not_executable",
        }

    started = time.monotonic()
    try:
        proc = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log_version_call(binary, started, None, error=exc)
        return {
            "installed": True,
            "executable": True,
            "path": sanitized_path,
            "version": None,
            "contract": None,
            "status": "probe_failed",
        }

    stdout = (proc.stdout or "").strip()
    try:
        payload = json.loads(stdout)
    except ValueError:
        payload = None
    log_version_call(binary, started, proc.returncode, info=payload)
    if proc.returncode == 0:
        if isinstance(payload, dict):
            contract = payload.get("contract")
            if type(contract) is not int:
                contract = None
            version = payload.get("version")
            status = "ok" if isinstance(version, str) and version else "version_unavailable"
            if contract is not None and contract != HELPER_CONTRACT_VERSION:
                status = f"contract_mismatch ({contract} != {HELPER_CONTRACT_VERSION})"
            return {
                "installed": True,
                "executable": True,
                "path": sanitized_path,
                "version": sanitize_text(version, home=home, extra_homes=extra_homes) if isinstance(version, str) and version else None,
                "contract": contract,
                "status": status,
            }

    return {
        "installed": True,
        "executable": True,
        "path": sanitized_path,
        "version": None,
        "contract": None,
        "status": "installed (no --version support)",
    }


def _helpers_version_skew(midi: dict[str, Any], link: dict[str, Any]) -> bool | None:
    """True when both helpers report a version and the two differ (they ship from one build); None if unknown."""
    a, b = midi.get("version"), link.get("version")
    if not a or not b:
        return None
    return a != b


def _find_trado_logs(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> list[Path]:
    logs_dir = trado_logs_dir(home, platform_name=platform_name, env=env)
    try:
        entries = sorted(logs_dir.iterdir())
    except OSError:
        return []
    return [
        entry for entry in entries
        if _TRADO_LOG_NAME.fullmatch(entry.name) and not entry.is_symlink() and entry.is_file()
    ]


def _find_pazo_log(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path | None:
    app_root = valongo_app_support_dir(home, platform_name=platform_name, env=env)
    candidates = (
        pazo_logs_dir(home, platform_name=platform_name, env=env) / "pazo.log",
        app_root / "Pazo" / "pazo.log",
        app_root / "pazo.log",
    )
    for candidate in candidates:
        if not candidate.is_symlink() and candidate.is_file():
            return candidate
    return None


def _read_bounded_sanitized_log(
    path: Path,
    *,
    home: Path,
    extra_homes: Iterable[str] = (),
    max_bytes: int = MAX_LOG_FILE_BYTES,
) -> str:
    with path.open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        truncated = size > max_bytes
        stream.seek(max(0, size - max_bytes - 1))
        raw = stream.read(max_bytes + 1)
    if truncated:
        # A partial line may have lost the key name or prefix that marks it as sensitive.
        raw = raw.partition(b"\n")[2]
    text = raw.decode("utf-8", errors="replace")
    if truncated:
        text = f"[truncated to last {max_bytes} bytes]\n" + text
    return sanitize_text(text, home=home, extra_homes=extra_homes)


def default_bundle_path(*, cwd: Path | None = None) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    base = cwd or Path.cwd()
    return base / f"pazo-diagnostics-{stamp}.zip"


def mcp_bundle_path(*, home: Path | None = None) -> Path:
    """Fixed output location for the MCP tool: the Desktop when it exists, else the home folder.

    The tool takes no path argument, so a connected agent cannot choose where the ZIP is written.
    """
    base = (home or Path.home()).expanduser()
    desktop = base / "Desktop"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return (desktop if desktop.is_dir() else base) / f"pazo-diagnostics-{stamp}.zip"


@dataclass(frozen=True)
class DiagnosticsBundleResult:
    out_path: Path
    entries: list[tuple[str, int]]
    included_logs: list[str]
    absent_logs: list[str]


def build_diagnostics_bundle(
    *,
    out_path: Path | str | None = None,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> DiagnosticsBundleResult:
    """Create a local, sanitized ZIP support bundle. Never makes network calls."""
    resolved_home = (home or Path.home()).expanduser()
    extra_homes: list[str] = []
    if env and env.get("HOME"):
        extra_homes.append(env["HOME"])
    elif home is None and os.environ.get("HOME"):
        extra_homes.append(os.environ["HOME"])

    kw = {"home": resolved_home, "platform_name": platform_name, "env": env}

    raw_doctor = run_doctor(**kw)
    doctor_data = sanitize_obj(raw_doctor, home=resolved_home, extra_homes=extra_homes)

    pazo_midi = _probe_helper_version(
        pazo_midi_binary(**kw), home=resolved_home, extra_homes=extra_homes
    )
    pazo_link = _probe_helper_version(
        pazo_link_binary(**kw), home=resolved_home, extra_homes=extra_homes
    )

    helper_skew = _helpers_version_skew(pazo_midi, pazo_link)

    trado_logs = _find_trado_logs(resolved_home, platform_name=platform_name, env=env)
    pazo_log = _find_pazo_log(resolved_home, platform_name=platform_name, env=env)

    included_logs: list[str] = []
    absent_logs: list[str] = []
    log_payloads: list[tuple[str, bytes]] = []

    if trado_logs:
        for log_file in trado_logs:
            arcname = f"logs/{log_file.name}"
            try:
                content = _read_bounded_sanitized_log(
                    log_file, home=resolved_home, extra_homes=extra_homes
                )
            except OSError:
                continue
            log_payloads.append((arcname, content.encode("utf-8")))
            included_logs.append(arcname)
    if not any(name.startswith("logs/trado.log") for name in included_logs):
        absent_logs.append("logs/trado.log*")

    if pazo_log is not None:
        try:
            content = _read_bounded_sanitized_log(
                pazo_log, home=resolved_home, extra_homes=extra_homes
            )
        except OSError:
            absent_logs.append("logs/pazo.log")
        else:
            log_payloads.append(("logs/pazo.log", content.encode("utf-8")))
            included_logs.append("logs/pazo.log")
    else:
        absent_logs.append("logs/pazo.log")

    versions_data: dict[str, Any] = {
        "bundle_schema": DIAGNOSTICS_SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pazo_version": __version__,
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable_name": Path(sys.executable).name if sys.executable else "",
        },
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": sanitize_text(platform.version(), home=resolved_home, extra_homes=extra_homes),
            "platform": sanitize_text(platform.platform(), home=resolved_home, extra_homes=extra_homes),
            "machine": platform.machine(),
        },
        "helpers": {
            "pazo_midi": pazo_midi,
            "pazo_link": pazo_link,
            "version_skew": helper_skew,
        },
        "logs": {
            "included": included_logs,
            "absent": absent_logs,
        },
    }

    target = Path(out_path).expanduser() if out_path is not None else default_bundle_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    files_to_write: list[tuple[str, bytes]] = [
        ("versions.json", (json.dumps(versions_data, indent=2, sort_keys=False) + "\n").encode("utf-8")),
        ("doctor.json", (json.dumps(doctor_data, indent=2, sort_keys=False) + "\n").encode("utf-8")),
        *log_payloads,
    ]

    tmp_file = tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False)
    tmp_path = Path(tmp_file.name)
    entries: list[tuple[str, int]] = []
    try:
        with tmp_file, zipfile.ZipFile(tmp_file, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for arcname, payload in files_to_write:
                zf.writestr(arcname, payload)
                entries.append((arcname, len(payload)))
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return DiagnosticsBundleResult(
        out_path=target.resolve(),
        entries=entries,
        included_logs=included_logs,
        absent_logs=absent_logs,
    )
