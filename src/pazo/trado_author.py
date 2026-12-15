"""Local authoring, validation, and map staging shared by Trado's MCP and CLI."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .builders.trado_state import (
    TradoValidationError,
    plan_trado_recipe,
    validate_trado_song,
    validate_trado_style,
)
from .live_validate import validate_trado_live
from .native_check import check_song_natively, native_song_findings, native_style_findings
from .paths import get_plugin_checks, valongo_app_support_dir, trado_kits_dir
from .trado_note_map import build_trado_note_map, validate_trado_note_map

TRADO_ASSET_SUFFIXES = frozenset({".tradosong", ".song", ".style", ".json", ".xml"})
MAX_TRADO_FILE_BYTES = 4 * 1024 * 1024


def read_trado_text(path: Path) -> str:
    with path.open("rb") as file:
        data = file.read(MAX_TRADO_FILE_BYTES + 1)
    if len(data) > MAX_TRADO_FILE_BYTES:
        raise ValueError(f"{path.name} exceeds {MAX_TRADO_FILE_BYTES} bytes.")
    return data.decode("utf-8")


def check_trado_output(path: Path) -> None:
    """Keep authoring out of Trado's installation and application-data directories."""
    protected = [valongo_app_support_dir(Path.home()) / "Trado"]
    protected.extend(get_plugin_checks()[0][1])
    target = path.resolve()
    if any(target.is_relative_to(folder.resolve()) for folder in protected):
        raise ValueError("Choose an output outside the Trado installation and application-data directories.")


@contextmanager
def _staged_trado_file(path: Path, text: str) -> Iterator[Path]:
    content = text.encode("utf-8")
    if len(content) > MAX_TRADO_FILE_BYTES:
        raise ValueError(f"Output exceeds {MAX_TRADO_FILE_BYTES} bytes.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        staged.write_bytes(content)
        yield staged


def _publish_trado_file(path: Path, text: str) -> None:
    # Publish a complete file exclusively, including when another writer races us.
    with _staged_trado_file(path, text) as staged:
        try:
            os.link(staged, path)
        except FileExistsError as exc:
            raise ValueError(f"File already exists: {path}. Choose a distinct output path.") from exc


def write_trado_note_map(
    path: Path, mapping: dict[str, Any], instance_channel: int | None = None,
) -> dict[str, Any]:
    if path.suffix.lower() != ".xml":
        raise ValueError("A Trado note map requires an .xml output path.")
    xml, coverage = build_trado_note_map(mapping, instance_channel)
    _publish_trado_file(path, xml)
    return coverage


def _read_trado_map_xml(path: Path) -> str:
    if path.suffix.lower() != ".xml":
        raise ValueError("A Trado note map requires an .xml path.")
    if not path.is_file():
        raise ValueError(f"Trado note map is missing or is not a regular file: {path}")
    return read_trado_text(path)


def read_trado_note_map(path: Path, instance_channel: int | None = None) -> dict[str, Any]:
    return validate_trado_note_map(_read_trado_map_xml(path), instance_channel)


def _check_trado_kits_directory(folder: Path, home: Path) -> None:
    if not folder.is_absolute() or ".." in folder.parts:
        raise ValueError(f"Trado's user-map folder requires an absolute path without '..': {folder}")
    under_home = folder.is_relative_to(home)
    for parent in reversed((folder, *folder.parents)):
        if under_home and not parent.is_relative_to(home):
            continue
        if parent.is_symlink() or parent.is_junction():
            raise ValueError(f"Trado's user-map folder cannot use a symlink or junction: {parent}")


def _staged_map_matches(path: Path, content: bytes) -> bool | None:
    """Return None for a missing destination and compare bytes for a regular file."""
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"Trado map destination must be a regular file, without symlinks: {path}")
    with path.open("rb") as file:
        return file.read(len(content) + 1) == content


def stage_trado_note_map(
    source: Path, *, overwrite: bool = False, instance_channel: int | None = None,
) -> dict[str, str]:
    """Validate the bytes to be copied and stage them for selection in Trado."""
    xml = _read_trado_map_xml(source)
    validate_trado_note_map(xml, instance_channel)
    name = source.stem
    # Trado looks up menu selections by sanitizing the filename stem on load.
    if (len(name) > 48 or name != name.strip() or name.startswith(".")
            or any(char in '/\\:*?"<>|' or ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ValueError("Use a Trado-compatible .xml filename with a safe stem of up to 48 characters.")

    home = Path.home().resolve()
    folder = trado_kits_dir(home)
    _check_trado_kits_directory(folder, home)
    destination = folder / f"{name}.xml"
    content = xml.encode("utf-8")
    result = {
        "destination": str(destination),
        "menu_action": f"Note map → Your note maps → {name}",
        "status": "already_staged",
    }
    collision = (f"A different file already exists at {destination}. "
                 "Confirm replacement with overwrite=true (MCP) or --overwrite (CLI).")
    matches = _staged_map_matches(destination, content)
    if matches is True:
        return result
    if matches is False and overwrite is not True:
        raise ValueError(collision)

    with _staged_trado_file(destination, xml) as staged:
        _check_trado_kits_directory(folder, home)
        if matches is False and _staged_map_matches(destination, content) is False:
            staged.replace(destination)
        else:
            # Exclusive publication also guards a destination created during this invocation.
            try:
                os.link(staged, destination)
            except FileExistsError as exc:
                if _staged_map_matches(destination, content) is True:
                    return result
                raise ValueError(collision) from exc
    return {**result, "status": "staged"}


def inspect_trado_asset(text: str, suffix: str) -> tuple[str, list[str]]:
    """Recognize Trado content before dispatching to any product validator."""
    if suffix == ".xml":
        if ET.fromstring(text).tag == "TRADOKIT":
            try:
                validate_trado_note_map(text)
            except TradoValidationError as exc:
                return "trado-note-map", exc.errors
            return "trado-note-map", []
    elif suffix in TRADO_ASSET_SUFFIXES:
        data = json.loads(text)
        if isinstance(data, dict) and "format" not in data:
            if data.get("type") == "style" and suffix in {".style", ".json"}:
                return "trado-style", validate_trado_style(data)
            if data.get("type") == "song" and suffix in {".song", ".tradosong", ".json"}:
                return "trado-song", validate_trado_song(data)
    return "unknown", ["Select a Trado song, style or TRADOKIT note map."]


def validate_trado_asset(path: Path) -> tuple[str, list[str], list[str]]:
    suffix = path.suffix.lower()
    if suffix not in TRADO_ASSET_SUFFIXES or path.name.lower().endswith(".pazo.json"):
        return "unknown", ["Select a Trado song, style or TRADOKIT note map."], []
    try:
        kind, errors = inspect_trado_asset(read_trado_text(path), suffix)
    except (OSError, ValueError, ET.ParseError) as exc:
        return "unknown", [str(exc)], []
    if kind == "trado-song" and not errors:
        errors, warnings = native_song_findings(path, kind, trado_profile=True)
        return kind, errors, warnings
    if kind == "trado-style" and not errors:
        errors, warnings = native_style_findings(path, kind)
        return kind, errors, warnings
    return kind, errors, []


def write_trado_song(
    path: Path, song: dict[str, Any], map_path: Path, instance_channel: int | None = None,
) -> dict[str, Any]:
    """Write assistant-authored schema-1 JSON after checking the selected map's coverage."""
    if path.suffix.lower() != ".tradosong":
        raise ValueError("A new Trado song requires a .tradosong output path.")
    check_trado_output(path)
    errors = validate_trado_song(song) or validate_trado_live(song)
    if errors:
        raise TradoValidationError(errors)
    coverage = read_trado_note_map(map_path, instance_channel)
    roles = {role: row for row in coverage["rows"] for role in row["roles"]}
    styles = {style["id"]: style for style in song.get("styles", [])}
    used: dict[str, dict[str, Any]] = {}

    def check_instrument(instrument: str, where: str) -> None:
        if instrument.startswith("name:"):
            matches = [
                row for row in coverage["rows"]
                if row["name"].lower() == instrument[5:].lower()
            ]
        else:
            matches = [roles[instrument]] if instrument in roles else []
        if len(matches) != 1:
            problem = "no verified route" if not matches else "ambiguous row name"
            errors.append(f"{where}: {instrument!r} has {problem} in the selected map.")
        else:
            used[instrument] = matches[0]

    for setting in song.get("instruments", []):
        check_instrument(setting["instrument"], "Song instrument settings")
    for index, part in enumerate(song["parts"], 1):
        where = f"Part {index}"
        for key in ("name", "bars", "groove"):
            if key not in part or (key == "name" and not part[key].strip()):
                errors.append(f"{where}: provide an explicit {key}.")
        for instrument in part.get("locks", []):
            check_instrument(instrument, where)
        for row in part.get("rows", []):
            check_instrument(row["instrument"], where)
        if "recipe" in part:
            try:
                plan = plan_trado_recipe(styles[part["recipe"]["style"]], part)
            except (TypeError, ValueError, OverflowError) as exc:
                errors.append(f"{where}: could not plan the embedded style: {exc}")
                continue
            if not plan:
                errors.append(f"{where}: the embedded style recipe produces no hits at these settings.")
            for role in plan:
                check_instrument(role, f"{where} recipe")

    if errors:
        raise TradoValidationError(errors)
    text = json.dumps(song, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with _staged_trado_file(path, text) as staged:
        native = check_song_natively(staged, "trado", kit=map_path)
        if native.status == "rejected":
            raise TradoValidationError([f"Trado rejects this song when loading it: {native.message}"])
        try:
            os.link(staged, path)
        except FileExistsError as exc:
            raise ValueError(f"File already exists: {path}. Choose a distinct output path.") from exc
    return {
        "map_path": str(map_path),
        "used_instruments": used,
        "unmapped_roles": coverage["unmapped_roles"],
    }
