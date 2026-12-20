"""Resolve the musician's own VST3 instrument by name, from what is installed.

A track may name a third-party instrument (`"instrument": "Battery 4"`) to sit after
Trado. Pazo never ships or hardcodes third-party identifiers: the class ID is read at
build time from the machine, in this order:

1. REAPER's `reaper-vstplugins64.ini` (file name, hash and class ID of every scanned VST3);
2. each `.vst3` bundle's `Contents/Resources/moduleinfo.json` (class ID, name, vendor);
3. on macOS, a cached isolated VST3 factory inspection for Arturia bundles lacking
   `moduleinfo.json`.

Pazo does not know arbitrary plugins' state formats, so an unstated plugin loads with
its own defaults unless an `instrument.state` `.vstpreset` is provided.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from .manifest import SessionManifest
from .paths import normalize_platform, valongo_app_support_dir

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
    state_preset: bytes | None = field(default=None, compare=False, repr=False)  # saved .vstpreset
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
        pass
    # Some vendors (e.g. JUCE-based plugins) also leave trailing commas; drop those outside strings.
    cleaned = re.sub(r',(\s*[}\]])', r'\1', cleaned)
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


def _arturia_factory_cache_path() -> Path:
    override = os.environ.get("PAZO_ARTURIA_CACHE_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return valongo_app_support_dir(Path.home()) / "Pazo/arturia_vst3_cache.json"


def _load_arturia_factory_cache(path: Path) -> dict[str, dict]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(raw, dict) and raw.get("schema") == 1 and isinstance(raw.get("bundles"), dict):
        return raw["bundles"]
    return {}


def _save_arturia_factory_cache(path: Path, bundles: dict[str, dict]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"schema": 1, "bundles": bundles}, sort_keys=True, separators=(",", ":"))
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as handle:
            tmp = Path(handle.name)
            handle.write(payload)
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError:
        return


def _arturia_bundle_signature(bundle: Path) -> dict[str, object] | None:
    """Signature for a macOS Arturia VST3 bundle that lacks moduleinfo.json."""
    if (bundle / "Contents/Resources/moduleinfo.json").is_file():
        return None
    try:
        info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
        identifier = str(info.get("CFBundleIdentifier", ""))
        if not identifier.lower().startswith("com.arturia."):
            return None
        executable = info.get("CFBundleExecutable")
        if not isinstance(executable, str) or not executable:
            return None
        exe_path = bundle / "Contents/MacOS" / executable
        if not exe_path.is_file():
            return None
        st = exe_path.stat()
        return {
            "version": str(info.get("CFBundleShortVersionString", "")),
            "mtime_ns": int(st.st_mtime_ns),
            "size": int(st.st_size),
        }
    except (OSError, ValueError, TypeError, AttributeError, plistlib.InvalidFileException):
        return None


def _signature_matches(entry: dict, sig: dict[str, object]) -> bool:
    return (
        isinstance(entry, dict)
        and entry.get("version") == sig["version"]
        and entry.get("mtime_ns") == sig["mtime_ns"]
        and entry.get("size") == sig["size"]
        and isinstance(entry.get("classes"), list)
    )


def _cached_entry_to_instruments(bundle: Path, entry: dict) -> list[ExternalInstrument]:
    found: list[ExternalInstrument] = []
    for cls in entry.get("classes") or []:
        if not isinstance(cls, dict) or not cls.get("is_instrument"):
            continue
        cid = cls.get("class_id")
        if not isinstance(cid, str) or not _CID_RE.match(cid):
            continue
        name = cls.get("name") if isinstance(cls.get("name"), str) and cls.get("name").strip() else bundle.stem
        vendor = cls.get("vendor") if isinstance(cls.get("vendor"), str) else ""
        found.append(
            ExternalInstrument(
                query="",
                name=name.strip(),
                vendor=vendor.strip(),
                class_id=cid.upper(),
                filename=bundle.name,
            )
        )
    return found


def _inspect_arturia_bundle(bundle: Path) -> list[dict] | None:
    try:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("_arturia_vst3.py")), "--inspect", str(bundle)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        return None
    classes = payload.get("classes") if isinstance(payload, dict) else None
    return classes if isinstance(classes, list) else None


def _scan_cached_arturia_factories(dirs: list[Path]) -> list[ExternalInstrument]:
    if normalize_platform() != "darwin":
        return []
    cache_path = _arturia_factory_cache_path()
    cache = _load_arturia_factory_cache(cache_path)
    if not cache:
        return []
    found: list[ExternalInstrument] = []
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            bundles = sorted(p for p in d.iterdir() if p.suffix.lower() == ".vst3")
        except OSError:
            continue
        for bundle in bundles:
            key = str(bundle.resolve())
            entry = cache.get(key)
            if not isinstance(entry, dict):
                continue
            sig = _arturia_bundle_signature(bundle)
            if sig is None or not _signature_matches(entry, sig):
                continue
            found.extend(_cached_entry_to_instruments(bundle, entry))
    return found


def _probe_arturia_candidates(
    query_norm: str,
    dirs: list[Path],
    already_known_filenames: set[str],
) -> list[ExternalInstrument]:
    """Inspect only matching macOS Arturia VST3 bundles missing moduleinfo.json and cache the result."""
    if normalize_platform() != "darwin":
        return []
    candidates: list[tuple[Path, dict[str, object], set[str]]] = []
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            bundles = sorted(p for p in d.iterdir() if p.suffix.lower() == ".vst3")
        except OSError:
            continue
        for bundle in bundles:
            if bundle.name.casefold() in already_known_filenames:
                continue
            sig = _arturia_bundle_signature(bundle)
            if sig is None:
                continue
            ks = {_norm(bundle.stem), _norm(f"{bundle.stem} Arturia")}
            ks.discard("")
            candidates.append((bundle, sig, ks))
    if not candidates:
        return []
    exact = [item for item in candidates if query_norm in item[2]]
    selected = exact or [item for item in candidates if any(query_norm in k for k in item[2])]
    if not selected:
        return []
    cache_path = _arturia_factory_cache_path()
    cache = _load_arturia_factory_cache(cache_path)
    dirty = False
    found: list[ExternalInstrument] = []
    for bundle, sig, _ in selected:
        key = str(bundle.resolve())
        entry = cache.get(key)
        if not (isinstance(entry, dict) and _signature_matches(entry, sig)):
            classes = _inspect_arturia_bundle(bundle)
            if classes is None:
                continue
            entry = {**sig, "classes": classes}
            cache[key] = entry
            dirty = True
        found.extend(_cached_entry_to_instruments(bundle, entry))
    if dirty:
        _save_arturia_factory_cache(cache_path, cache)
    return found


def _real_bundle_name(key: str | None, dirs: list[Path]) -> str | None:
    """The on-disk bundle name for REAPER's scan key ("MY_DRUM_CORE.vst3" -> "MY DRUM CORE.vst3")."""
    if not key:
        return None
    for d in dirs:
        try:
            if (d / key).exists():
                return key
            for p in d.iterdir():
                if p.suffix.lower() == ".vst3" and p.name.replace(" ", "_") == key:
                    return p.name
        except OSError:
            continue
    return None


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
    dirs = vst3_dirs if vst3_dirs is not None else default_vst3_dirs()
    merged: dict[str, ExternalInstrument] = {}
    for inst in _scan_cached_arturia_factories(dirs):
        merged[inst.class_id] = inst
    for inst in _scan_moduleinfo(dirs):
        merged[inst.class_id] = inst
    for inst in _scan_reaper_ini(ini):  # REAPER data wins: it carries hash and label
        bundle = merged.get(inst.class_id)
        real = _real_bundle_name(inst.filename, dirs)
        if real:
            inst = replace(inst, filename=real)
        elif bundle is not None and bundle.filename:
            # REAPER's scan file stores a sanitised key ("MY_DRUM_CORE.vst3"); a project must name the
            # real bundle ("MY DRUM CORE.vst3") or REAPER reports the effect as unavailable.
            inst = replace(inst, filename=bundle.filename)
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
    dirs = vst3_dirs if vst3_dirs is not None else default_vst3_dirs()
    pool = installed_instruments(reaper_ini_path=reaper_ini_path, vst3_dirs=dirs)

    def keys(inst: ExternalInstrument) -> set[str]:
        ks = {_norm(inst.name), _norm(f"{inst.name} {inst.vendor}")}
        if inst.filename:
            ks.add(_norm(Path(inst.filename).stem))
        ks.discard("")
        return ks

    known_filenames = {i.filename.casefold() for i in pool if i.filename}
    if not any(q in keys(i) for i in pool):
        discovered = _probe_arturia_candidates(q, dirs, known_filenames)
        if discovered:
            merged = {i.class_id: i for i in pool}
            for inst in discovered:
                merged.setdefault(inst.class_id, inst)
            pool = sorted(merged.values(), key=lambda i: (_norm(i.name), i.class_id))

    if not pool:
        raise ExternalPluginError(
            f"no VST3 instruments found to match {query!r} (open REAPER once so it scans your plugins, "
            "or install the plugin as VST3)"
        )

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


def load_instrument_state(path: str | Path, class_id: str) -> bytes:
    """A `.vstpreset` for `class_id`, from a `.vstpreset` file or from a `.dawproject` saved by a DAW."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ExternalPluginError(f"instrument state file not found: {p}")
    cid = class_id.upper()
    if p.suffix.lower() == ".dawproject":
        import zipfile
        import xml.etree.ElementTree as ET

        try:
            with zipfile.ZipFile(p) as z:
                root = ET.fromstring(z.read("project.xml"))
                for dev in root.iter("Vst3Plugin"):
                    if dev.attrib.get("deviceID", "").upper() != cid:
                        continue
                    st = dev.find("State")
                    if st is not None and st.attrib.get("path"):
                        return _checked_preset(z.read(st.attrib["path"]), cid, p)
        except (OSError, KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
            raise ExternalPluginError(f"cannot read {p.name}: {exc}") from exc
        raise ExternalPluginError(f"{p.name} holds no saved state for class ID {cid}")
    try:
        return _checked_preset(p.read_bytes(), cid, p)
    except OSError as exc:
        raise ExternalPluginError(f"cannot read {p.name}: {exc}") from exc


def _checked_preset(blob: bytes, cid: str, source: Path) -> bytes:
    if blob[:4] != b"VST3" or blob[8:40].decode("ascii", errors="replace").upper() != cid:
        raise ExternalPluginError(f"{source.name} is not a .vstpreset for class ID {cid}")
    return blob


EXPERIMENTAL_NOTE = (
    "instrument is experimental and may not load in every DAW; the recommended way to add a "
    "third-party instrument is the DAW's own MCP (or Pazo live editing)"
)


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
    if any(t.instrument for t in manifest.tracks):
        warnings.append(EXPERIMENTAL_NOTE)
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
        if track.instrument_state:
            try:
                inst = replace(inst, state_preset=load_instrument_state(track.instrument_state, inst.class_id))
            except ExternalPluginError as exc:
                warnings.append(f"{track.name}: instrument state ignored ({exc})")
        resolved[idx] = inst
    return resolved, warnings
