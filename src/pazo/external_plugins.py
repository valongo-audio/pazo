"""Resolve the musician's own VST3 instrument by name, from what is installed.

A track may name a third-party instrument (`"instrument": "Battery 4"`) to sit after
Trado. Pazo never ships or hardcodes third-party identifiers: the class ID is read at
build time from the machine, in this order:

1. REAPER's `reaper-vstplugins64.ini` (file name, hash and class ID of every scanned VST3);
2. each `.vst3` bundle's `Contents/Resources/moduleinfo.json` (class ID, name, vendor).

Pazo does not know the plugin's state format, so the plugin is referenced without a
state and loads with its own defaults. The musician picks the kit inside the plugin.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .manifest import SessionManifest
from .paths import normalize_platform

_INI_LINE_RE = re.compile(
    r"^\s*([^=\r\n]+?)\s*=\s*[^,\r\n]+,(\d+)\{([0-9A-Fa-f]{32})\}?(?:,(.*))?$"
)
_INSTRUMENT_FLAG = "!!!VSTi"
_TRAILING_IO_RE = re.compile(r"\s*\((?:\d+\s*out|\d+\s*->\s*\d+\s*ch|\d+\s*ch)\)\s*$", re.IGNORECASE)
_TRAILING_GROUP_RE = re.compile(r"\s*\(([^()]*)\)\s*$")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CID_RE = re.compile(r"^[0-9A-Fa-f]{32}$")


class ExternalPluginError(ValueError):
    """The named instrument could not be resolved on this machine."""


@dataclass(frozen=True)
class ExternalInstrument:
    """A resolved third-party VST3 instrument."""

    query: str
    name: str
    vendor: str
    class_id: str
    filename: str | None = None
    hash32: int | None = None
    reaper_label: str | None = None  # name text as REAPER scanned it, without the instrument flag

    @property
    def reaper_ready(self) -> bool:
        return self.filename is not None and self.hash32 is not None and self.reaper_label is not None


def _norm(text: str) -> str:
    return _NON_ALNUM_RE.sub("", text.lower())


def _split_label(label: str) -> tuple[str, str]:
    """`"Battery 4 (Native Instruments) (64 out)"` -> `("Battery 4", "Native Instruments")`."""
    text = label.strip()
    while True:
        stripped = _TRAILING_IO_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    vendor = ""
    m = _TRAILING_GROUP_RE.search(text)
    if m and m.start() > 0:
        vendor = m.group(1).strip()
        text = text[: m.start()].strip()
    return text, vendor


def default_vst3_dirs(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> list[Path]:
    """Standard VST3 folders for the platform."""
    h = (home or Path.home()).expanduser()
    source = env if env is not None else os.environ
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return [Path("/Library/Audio/Plug-Ins/VST3"), h / "Library/Audio/Plug-Ins/VST3"]
    if plat == "win32":
        common = source.get("COMMONPROGRAMFILES", r"C:\Program Files\Common Files")
        local = source.get("LOCALAPPDATA", "").strip()
        dirs = [Path(common) / "VST3"]
        if local:
            dirs.append(Path(local) / "Programs/Common/VST3")
        return dirs
    return [h / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]


def _scan_reaper_ini(ini_path: Path | None) -> list[ExternalInstrument]:
    if ini_path is None or not ini_path.is_file():
        return []
    try:
        text = ini_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    found: list[ExternalInstrument] = []
    for line in text.splitlines():
        m = _INI_LINE_RE.match(line)
        if not m or m.group(4) is None:
            continue
        label = m.group(4).strip()
        if _INSTRUMENT_FLAG not in label:
            continue  # an effect, not an instrument
        label = label.replace(_INSTRUMENT_FLAG, "").strip()
        name, vendor = _split_label(label)
        found.append(
            ExternalInstrument(
                query="",
                name=name,
                vendor=vendor,
                class_id=m.group(3).upper(),
                filename=m.group(1).strip(),
                hash32=int(m.group(2)),
                reaper_label=label,
            )
        )
    return found


def _load_moduleinfo(path: Path) -> dict | None:
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        pass
    # moduleinfo.json may carry // and /* */ comments.
    cleaned = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    cleaned = re.sub(r"(?m)^\s*//.*$", "", cleaned)
    try:
        return json.loads(cleaned)
    except ValueError:
        return None


def _scan_moduleinfo(dirs: list[Path]) -> list[ExternalInstrument]:
    found: list[ExternalInstrument] = []
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            bundles = sorted(p for p in d.iterdir() if p.suffix.lower() == ".vst3")
        except OSError:
            continue
        for bundle in bundles:
            info = _load_moduleinfo(bundle / "Contents/Resources/moduleinfo.json")
            if not isinstance(info, dict):
                continue
            vendor = ""
            fi = info.get("Factory Info")
            if isinstance(fi, dict) and isinstance(fi.get("Vendor"), str):
                vendor = fi["Vendor"].strip()
            for cls in info.get("Classes") or []:
                if not isinstance(cls, dict):
                    continue
                cid = cls.get("CID")
                if cls.get("Category") != "Audio Module Class" or not isinstance(cid, str):
                    continue
                if not _CID_RE.match(cid):
                    continue
                subs = cls.get("Sub Categories") or []
                if subs and "Instrument" not in subs:
                    continue
                name = cls.get("Name") if isinstance(cls.get("Name"), str) else bundle.stem
                found.append(
                    ExternalInstrument(
                        query="",
                        name=str(name).strip(),
                        vendor=vendor,
                        class_id=cid.upper(),
                        filename=bundle.name,
                    )
                )
    return found


def installed_instruments(
    *,
    reaper_ini_path: str | Path | None = None,
    vst3_dirs: list[Path] | None = None,
) -> list[ExternalInstrument]:
    """Every VST3 instrument found on this machine, REAPER's scan data merged into the bundle scan."""
    if reaper_ini_path is None:
        from .reaper import default_reaper_ini_path

        ini = default_reaper_ini_path()
    else:
        ini = Path(reaper_ini_path).expanduser()
    merged: dict[str, ExternalInstrument] = {}
    for inst in _scan_moduleinfo(vst3_dirs if vst3_dirs is not None else default_vst3_dirs()):
        merged[inst.class_id] = inst
    for inst in _scan_reaper_ini(ini):  # REAPER data wins: it carries hash and file name
        merged[inst.class_id] = inst
    return sorted(merged.values(), key=lambda i: (_norm(i.name), i.class_id))


def resolve_external_instrument(
    query: str,
    *,
    reaper_ini_path: str | Path | None = None,
    vst3_dirs: list[Path] | None = None,
) -> ExternalInstrument:
    """Find the installed VST3 instrument that `query` names, or raise `ExternalPluginError`."""
    q = _norm(query)
    if not q:
        raise ExternalPluginError("instrument name is empty")
    pool = installed_instruments(reaper_ini_path=reaper_ini_path, vst3_dirs=vst3_dirs)
    if not pool:
        raise ExternalPluginError(
            f"no VST3 instruments found to match {query!r} (open REAPER once so it scans your plugins, "
            "or install the plugin as VST3)"
        )

    def keys(inst: ExternalInstrument) -> set[str]:
        ks = {_norm(inst.name), _norm(f"{inst.name} {inst.vendor}")}
        if inst.filename:
            ks.add(_norm(Path(inst.filename).stem))
        ks.discard("")
        return ks

    exact = [i for i in pool if q in keys(i)]
    partial = [i for i in pool if any(q in k for k in keys(i))] if not exact else []
    hits = exact or partial

    by_cid: dict[str, ExternalInstrument] = {}
    for h in hits:
        by_cid.setdefault(h.class_id, h)
    unique = list(by_cid.values())
    if len(unique) == 1:
        h = unique[0]
        return ExternalInstrument(
            query=query,
            name=h.name,
            vendor=h.vendor,
            class_id=h.class_id,
            filename=h.filename,
            hash32=h.hash32,
            reaper_label=h.reaper_label,
        )
    if not unique:
        raise ExternalPluginError(f"no installed VST3 instrument matches {query!r}")
    names = ", ".join(sorted({f"{u.name} ({u.vendor})" if u.vendor else u.name for u in unique})[:8])
    raise ExternalPluginError(f"{query!r} matches several instruments ({names}); use the full name")


def resolve_track_instruments(
    manifest: SessionManifest,
    *,
    reaper_ini_path: str | Path | None = None,
    vst3_dirs: list[Path] | None = None,
    need_reaper_data: bool = False,
) -> tuple[dict[int, ExternalInstrument], list[str]]:
    """Resolve every track's `instrument`; unresolved ones become warnings and an empty MIDI track.

    `need_reaper_data` is for REAPER: a plugin REAPER has not scanned yet has no file name or
    hash to write, so it is reported instead of producing a broken FX entry.
    """
    resolved: dict[int, ExternalInstrument] = {}
    warnings: list[str] = []
    for idx, track in enumerate(manifest.tracks):
        if not track.instrument:
            continue
        try:
            inst = resolve_external_instrument(
                track.instrument, reaper_ini_path=reaper_ini_path, vst3_dirs=vst3_dirs
            )
        except ExternalPluginError as exc:
            warnings.append(
                f"{track.name}: instrument not added ({exc}); the track is MIDI only, load your own instrument on it"
            )
            continue
        if need_reaper_data and not inst.reaper_ready:
            warnings.append(
                f"{track.name}: {inst.name} is installed but REAPER has not scanned it yet; "
                "open REAPER once (Options > Preferences > Plug-ins > VST > Re-scan), then build again. "
                "The track is MIDI only for now"
            )
            continue
        resolved[idx] = inst
    return resolved, warnings
