"""Read the installed Arturia preset index without modifying the vendor library."""

from __future__ import annotations

import os
import plistlib
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .external_plugins import default_vst3_dirs
from .paths import normalize_platform

# Exact versions on which authoring is verified. Other versions remain catalog-only.
AUTHORING_VERSIONS = {
    "Mini V4": "4.0.4.6366",
    "Jun-6 V": "1.6.6.6366",
    "Prophet-5 V": "1.3.5.6366",
    "Jup-8 V4": "4.6.4.6366",
    "OP-Xa V": "1.7.4.6366",
    "CS-80 V4": "4.3.4.6366",
    "KORG MS-20 V": "1.3.4.6366",
    "Acid V": "1.1.5.6367",
    "SEM V3": "3.0.1.6366",
    "MiniFreak V": "5.1.2.6282",
    "Solina V2": "2.13.4.6366",
    "MiniBrute V": "1.0.6.6366",
    "Memory V": "1.0.0.8646",
    "Synthx V": "1.0.7.6366",
    "Jup-8000 V": "1.0.1.6366",
    "SQ80 V": "1.6.5.6366",
    "Prophet-VS V": "1.3.4.6366",
    "CZ V": "1.9.4.6366",
    "DX7 V": "1.13.4.6366",
    "Matrix-12 V2": "2.13.4.6366",
}


@dataclass(frozen=True)
class ArturiaCatalog:
    instruments: list[dict[str, Any]]
    presets: list[dict[str, Any]]
    database: Path | None
    warning: str | None = None


def arturia_preset_root(platform_name: str | None = None, env: dict[str, str] | None = None) -> Path | None:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return Path("/Library/Arturia/Presets")
    if plat == "win32":
        source = env if env is not None else os.environ
        root = Path(source.get("PROGRAMDATA", "").strip() or r"C:\ProgramData") / "Arturia/Presets"
        if not (root / "db.db3").is_file():
            return _registry_preset_root() or root
        return root
    return None


def _registry_preset_root() -> Path | None:
    """`Presets` beside the *Resources* folder an Arturia installer recorded, for a moved library (read-only)."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Arturia") as vendor:
            for index in range(winreg.QueryInfoKey(vendor)[0]):
                try:
                    with winreg.OpenKey(vendor, winreg.EnumKey(vendor, index)) as product:
                        installdir = str(winreg.QueryValueEx(product, "installdir")[0]).strip()
                except OSError:
                    continue
                if not installdir or not Path(installdir).is_absolute():
                    continue
                root = Path(installdir).parent / "Presets"
                if (root / "db.db3").is_file():
                    return root
    except OSError:
        return None
    return None


def _read_windows_pe_version_info(binary: Path) -> tuple[str, str] | None:
    """`(CompanyName, four-part file version)` from a PE version resource, without loading the DLL.

    Arturia truncates `ProductVersion` to `Major.Minor`, so it is never read.
    """
    if sys.platform != "win32":
        return None
    import ctypes as C
    from ctypes import wintypes

    api = C.WinDLL("version")
    api.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, C.c_void_p]
    api.GetFileVersionInfoSizeW.restype = C.c_uint32
    api.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, C.c_uint32, C.c_uint32, C.c_void_p]
    api.GetFileVersionInfoW.restype = C.c_int32
    api.VerQueryValueW.argtypes = [C.c_void_p, wintypes.LPCWSTR, C.POINTER(C.c_void_p), C.POINTER(C.c_uint32)]
    api.VerQueryValueW.restype = C.c_int32

    size = api.GetFileVersionInfoSizeW(str(binary), None)
    if not size:
        return None
    block = C.create_string_buffer(size)
    if not api.GetFileVersionInfoW(str(binary), 0, size, block):
        return None

    def query(key: str) -> tuple[int, int] | None:
        value, length = C.c_void_p(), C.c_uint32()
        if not api.VerQueryValueW(block, key, C.byref(value), C.byref(length)) or not length.value:
            return None
        return value.value, length.value

    tables = []
    found = query(r"\VarFileInfo\Translation")
    if found:
        words = (C.c_uint16 * (found[1] // 2)).from_address(found[0])
        tables = [f"{words[i]:04x}{words[i + 1]:04x}" for i in range(0, len(words) - 1, 2)]
    tables += ["040904b0", "040904e4", "000004b0"]

    def string(name: str) -> str:
        for table in tables:
            found = query(f"\\StringFileInfo\\{table}\\{name}")
            if found:
                return C.wstring_at(found[0]).strip()
        return ""

    version = ""
    fixed = query("\\")
    if fixed and fixed[1] >= 16:
        signature, _struc, high, low = (C.c_uint32 * 4).from_address(fixed[0])
        if signature == 0xFEEF04BD and (high or low):
            version = f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"
    return string("CompanyName"), version or string("FileVersion")


def _windows_vst3_bundles(dirs: list[Path]) -> dict[str, dict[str, str]]:
    """Arturia plug-ins on Windows: flat DLLs or bundles, told apart by the PE company name."""
    found: dict[str, dict[str, str]] = {}
    for directory in dirs:
        # Installed straight into VST3\; some users group them in VST3\Arturia\.
        for folder in (directory, directory / "Arturia"):
            for entry in sorted(folder.glob("*.vst3")):
                binary = entry if entry.is_file() else entry / "Contents/x86_64-win" / entry.name
                try:
                    info = _read_windows_pe_version_info(binary) if binary.is_file() else None
                except (OSError, ValueError):
                    continue
                if not info or not info[0].casefold().startswith("arturia"):
                    continue
                found.setdefault(entry.stem, {"name": entry.stem, "path": str(entry), "version": info[1]})
    return found


def arturia_vst3_bundles(dirs: list[Path], *, platform_name: str | None = None) -> dict[str, dict[str, str]]:
    """Find real Arturia plug-ins by vendor: bundle identifier (macOS) or PE company name (Windows)."""
    if normalize_platform(platform_name) == "win32":
        return _windows_vst3_bundles(dirs)
    found = {}
    for directory in dirs:
        for bundle in sorted(directory.glob("*.vst3")):
            try:
                info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
                identifier = info.get("CFBundleIdentifier", "")
                if not identifier.lower().startswith("com.arturia."):
                    continue
                executable = info["CFBundleExecutable"]
                if not (bundle / "Contents/MacOS" / executable).is_file():
                    continue
                found.setdefault(bundle.stem, {
                    "name": bundle.stem,
                    "path": str(bundle),
                    "version": str(info.get("CFBundleShortVersionString", "")),
                })
            except (OSError, ValueError, TypeError, KeyError, AttributeError, plistlib.InvalidFileException):
                continue
    return found


_PRESET_QUERY = """
SELECT p.key_id, p.name, p.file_path, p.instrument_version, p.favorite,
       p.rating, p.hide_in_browser,
       t.name, st.name, b.name,
       chars.names AS characteristics
FROM Preset_Id p JOIN Instruments i ON i.key_id = p.instrument_key
LEFT JOIN Types_V2 t ON t.key_id = p.type_v2
LEFT JOIN Subtypes_V2 st ON st.key_id = p.subtype_v2
LEFT JOIN Packs b ON b.key_id = p.pack
LEFT JOIN (SELECT pc.preset_key, group_concat(c.name, '|') AS names
           FROM Preset_Characteristics pc JOIN Characteristics c ON c.key_id = pc.characteristic_key
           GROUP BY pc.preset_key) chars ON chars.preset_key = p.key_id
WHERE i.category_id BETWEEN 1 AND 8
ORDER BY p.name COLLATE NOCASE, p.key_id
"""


def read_arturia_catalog(
    *, home: Path | None = None, platform_name: str | None = None,
    preset_root: Path | None = None, vst3_dirs: list[Path] | None = None,
) -> ArturiaCatalog:
    """List indexed, visible presets whose files and owning VST3 are installed.

    The index associates legacy product names with the actual on-disk product
    folder. Match that folder to the vendor bundle, never a fuzzy product name.
    """
    root = preset_root if preset_root is not None else arturia_preset_root(platform_name)
    if root is None:
        return ArturiaCatalog([], [], None, "Arturia catalog discovery is currently supported on macOS and Windows.")
    database = root / "db.db3"
    if not database.is_file():
        return ArturiaCatalog([], [], database, "Arturia preset index is not installed.")
    windows = normalize_platform(platform_name) == "win32"
    bundles = arturia_vst3_bundles(
        vst3_dirs if vst3_dirs is not None else default_vst3_dirs(home, platform_name=platform_name),
        platform_name=platform_name,
    )
    # Windows paths are case-insensitive: the index may not spell a product folder like its plug-in.
    folded = {name.casefold(): name for name in bundles}
    instruments: dict[str, dict[str, Any]] = {}
    presets = []
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA query_only=ON")
            for row in db.execute(_PRESET_QUERY):
                key, name, filename, version, favorite, rating, hidden, role, subtype, pack, chars = row
                path = Path(filename)
                try:
                    parts = path.relative_to(root).parts
                except ValueError:
                    if not windows:
                        continue
                    try:
                        parts = path.relative_to(root.resolve()).parts
                    except ValueError:
                        continue
                if not parts or ".." in parts:
                    continue
                product = folded.get(parts[0].casefold()) if windows else parts[0]
                if product not in bundles:
                    continue
                bundle = bundles[product]
                instrument = instruments.setdefault(product, {
                    **bundle, "authoring_supported": AUTHORING_VERSIONS.get(product) == bundle["version"],
                    "preset_count": 0, "license_status": "unchecked",
                })
                if hidden or not path.is_file():
                    continue
                folder = parts[1] if len(parts) > 1 else ""
                origin = "factory" if (folder.casefold() == "factory" if windows else folder == "Factory") else "user"
                presets.append({
                    "id": key, "name": name, "instrument": product, "type": role or "",
                    "subtype": subtype or "", "pack": pack or "", "origin": origin,
                    "favorite": bool(favorite), "rating": rating, "instrument_version": version,
                    "characteristics": sorted(set(chars.split("|"))) if chars else [],
                    "path": str(path),
                })
                instrument["preset_count"] += 1
    except (sqlite3.Error, OSError, TypeError, ValueError) as exc:
        return ArturiaCatalog([], [], database, f"Cannot read Arturia preset index: {exc}")
    return ArturiaCatalog(sorted(instruments.values(), key=lambda i: i["name"].casefold()), presets, database)
