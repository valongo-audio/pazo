"""Read the installed Arturia preset index without modifying the vendor library."""

from __future__ import annotations

import plistlib
import sqlite3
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


def arturia_preset_root(platform_name: str | None = None) -> Path | None:
    if normalize_platform(platform_name) == "darwin":
        return Path("/Library/Arturia/Presets")
    return None


def arturia_vst3_bundles(dirs: list[Path]) -> dict[str, dict[str, str]]:
    """Find real Arturia bundles by the vendor's bundle identifier (macOS)."""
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
        return ArturiaCatalog([], [], None, "Arturia catalog discovery is currently supported on macOS.")
    database = root / "db.db3"
    if not database.is_file():
        return ArturiaCatalog([], [], database, "Arturia preset index is not installed.")
    bundles = arturia_vst3_bundles(vst3_dirs if vst3_dirs is not None else default_vst3_dirs(home, platform_name=platform_name))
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
                    continue
                if not parts or ".." in parts or parts[0] not in bundles:
                    continue
                product = parts[0]
                bundle = bundles[product]
                instrument = instruments.setdefault(product, {
                    **bundle, "authoring_supported": AUTHORING_VERSIONS.get(product) == bundle["version"],
                    "preset_count": 0, "license_status": "unchecked",
                })
                if hidden or not path.is_file():
                    continue
                origin = "factory" if len(parts) > 1 and parts[1] == "Factory" else "user"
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
