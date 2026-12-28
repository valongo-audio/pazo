"""Local rotating run log for the Pazo CLI and the pazo-mcp server (``pazo.log``).

The log exists so a support bundle (``pazo diagnostics``) has something useful to include.
It is deliberately small and boring:

* Local only: a file under the Valongo application-support folder; never transmitted.
* Events only: entry point, version, command or tool *name*, outcome, duration, and an
  exception *type*. Calls to the native helpers add an exit code, signal or status. Arguments, prompts, paths, file contents and exception messages are never
  written, so nothing the user typed or produced can end up in it.
* Never in the way: it writes nothing to stdout or stderr (stdio MCP needs a clean stdout),
  and any failure to create or write the file silently turns logging off.
"""

from __future__ import annotations

import functools
import logging
import logging.handlers
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .paths import pazo_logs_dir

LOGGER_NAME = "pazo.run"
LOG_NAME = "pazo.log"
MAX_BYTES = 256 * 1024
BACKUP_COUNT = 2
_DISABLE_VALUES = {"0", "off", "false", "no", "none"}
_SAFE_KEYS = frozenset(
    {
        "entry", "version", "command", "tool", "ok", "ms", "exit", "error", "python", "os",
        "helper", "sub", "status", "signal",
    }
)
# Closed sets: any other value is written as "other", so a path or a message can never reach the log.
HELPER_NAMES = frozenset({"pazo-link", "pazo-midi", "pazo-reza"})
HELPER_SUBCOMMANDS = frozenset({"version", "list", "pull", "push", "info", "render"})
HELPER_STATUSES = frozenset({"ok", "nonzero", "timeout", "spawn_failed", "no_link", "busy", "bad_contract"})

_state: dict[str, Any] = {"path": None, "handler": None}


class _UtcFormatter(logging.Formatter):
    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return f"{stamp} {record.levelname} {record.getMessage()}"


def log_path(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    return pazo_logs_dir(home, platform_name=platform_name, env=env) / LOG_NAME


def is_disabled(env: dict[str, str] | None = None) -> bool:
    values = os.environ if env is None else env
    return str(values.get("PAZO_LOG", "")).strip().lower() in _DISABLE_VALUES


def setup_logging(
    entry: str,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path | None:
    """Attach the rotating file handler once and log the start of this run.

    Returns the log path, or ``None`` when logging is disabled (``PAZO_LOG=off``) or the
    file cannot be created. Calling it again with the same target does nothing.
    """
    if is_disabled(env):
        shutdown_logging()
        return None
    try:
        path = log_path(home, platform_name=platform_name, env=env)
    except (OSError, RuntimeError, ValueError):
        return None
    if _state["handler"] is not None and _state["path"] == path:
        return path
    shutdown_logging()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            return None
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8", delay=False
        )
    except (OSError, ValueError):
        return None
    handler.setFormatter(_UtcFormatter())
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    _state["handler"] = handler
    _state["path"] = path
    log_event("start", entry=entry, version=__version__)
    return path


def shutdown_logging() -> None:
    handler = _state["handler"]
    if handler is not None:
        logging.getLogger(LOGGER_NAME).removeHandler(handler)
        try:
            handler.close()
        except OSError:
            pass
    _state["handler"] = None
    _state["path"] = None


def _clean(value: Any) -> str:
    text = str(value).replace("\n", " ").replace("\r", " ")
    return text[:80]


def log_event(event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Write one event line. Only allow-listed keys are accepted, so free text cannot slip in."""
    if _state["handler"] is None:
        return
    parts = [event]
    for key, value in fields.items():
        if key in _SAFE_KEYS and value is not None:
            parts.append(f"{key}={_clean(value)}")
    try:
        logging.getLogger(LOGGER_NAME).log(level, " ".join(parts))
    except Exception:  # noqa: BLE001 - logging must never break a command
        pass


def _one_of(value: Any, allowed: frozenset[str]) -> str:
    return value if isinstance(value, str) and value in allowed else "other"


def log_helper(
    helper: str,
    sub: str,
    *,
    exit: int | None = None,  # noqa: A002 - the name of the logged field
    signal: int | None = None,
    status: str,
    ms: int,
) -> None:
    """Log one call to a native helper. Names and status come from closed sets; the rest are numbers."""
    try:
        status = _one_of(status, HELPER_STATUSES)
        log_event(
            "helper",
            level=logging.INFO if status == "ok" else logging.WARNING,
            helper=_one_of(helper, HELPER_NAMES),
            sub=_one_of(sub, HELPER_SUBCOMMANDS),
            status=status,
            exit=None if exit is None else int(exit),
            signal=None if signal is None else int(signal),
            ms=int(ms),
        )
    except Exception:  # noqa: BLE001 - logging must never break a command
        pass


def log_helper_run(
    helper: str,
    sub: str,
    started: float,
    *,
    returncode: int | None = None,
    error: BaseException | None = None,
    status: str | None = None,
) -> None:
    """Log a finished call from its return code or launch error. `status` refines what they say.

    `started` is the `time.monotonic()` taken before the launch. A negative return code is the
    signal that ended the process.
    """
    if status is None:
        if isinstance(error, subprocess.TimeoutExpired):
            status = "timeout"
        elif error is not None:
            status = "spawn_failed" if isinstance(error, OSError) else "other"
        else:
            status = "ok" if returncode == 0 else "nonzero"
    ended_by_signal = returncode is not None and returncode < 0
    log_helper(
        helper,
        sub,
        exit=None if ended_by_signal else returncode,
        signal=-returncode if ended_by_signal else None,
        status=status,
        ms=int((time.monotonic() - started) * 1000),
    )


def logged_tool(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap an MCP tool function so each call logs its name, outcome and duration only."""
    name = getattr(fn, "__name__", "tool")

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.monotonic()
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            log_event(
                "tool", level=logging.ERROR, tool=name, ok=False, error=type(exc).__name__,
                ms=int((time.monotonic() - started) * 1000),
            )
            raise
        ok = result.get("ok") if isinstance(result, dict) and isinstance(result.get("ok"), bool) else True
        log_event("tool", tool=name, ok=ok, ms=int((time.monotonic() - started) * 1000))
        return result

    return wrapper


def instrument_server(server: Any) -> None:
    """Make every tool registered with ``server.tool()`` after this call log its calls."""
    original = server.tool

    @functools.wraps(original)  # keep the real signature: callers inspect it for `structured_output`
    def tool(*args: Any, **kwargs: Any) -> Callable[[Callable[..., Any]], Any]:
        decorator = original(*args, **kwargs)

        def register(fn: Callable[..., Any]) -> Any:
            return decorator(logged_tool(fn))

        return register

    server.tool = tool
