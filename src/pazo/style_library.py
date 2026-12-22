"""Installed Trado and Casal styles: the factory ones the installer lays out and the user's own.

The plug-ins embed their factory styles; the installer writes the same files to a system folder so
they can be read and reused. The user's styles live in each product's `Styles` folder, in any
sub-folder (one per genre by convention). `save_style` adds a file there for `save_to_library`.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .builders.casal_state import validate_casal_song
from .native_check import native_song_findings
from .library_files import publish_file
from .paths import casal_styles_dir, factory_styles_dir, trado_styles_dir
from .trado_author import validate_trado_asset

STYLE_PRODUCTS = ("trado", "casal")
_STYLE_SUFFIXES = (".json", ".style")
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MAX_SLUG = 64
_NEXT = {
    "trado": "It is listed when the user opens Trado's style browser. If that browser is already open, the user presses Reload.",
    "casal": "It is listed when the user opens Casal's style browser.",
}
_REPLACED_CASAL = " An instance that already had this style keeps its previous version."


@dataclass(frozen=True)
class StyleFile:
    path: Path
    id: str
    genre: str
    origin: str  # "factory" | "user" | "pazo"
    data: dict[str, Any]


def _user_styles_dir(product: str, home: Path | None) -> Path:
    return trado_styles_dir(home) if product == "trado" else casal_styles_dir(home)


def _scan(root: Path, *, factory: bool) -> list[StyleFile]:
    found: list[StyleFile] = []
    if not root.is_dir():
        return found
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).parts
        if not p.is_file() or p.suffix.lower() not in _STYLE_SUFFIXES or any(part.startswith(".") for part in rel):
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        genre = rel[0] if len(rel) > 1 else ""
        if factory:
            origin = "factory"
        else:
            origin = "pazo" if "pazo" in (part.lower() for part in rel[:-1]) else "user"
        found.append(StyleFile(p, str(data.get("id") or p.stem), genre, origin, data))
    return found


def installed_styles(product: str, home: Path | None = None) -> tuple[list[StyleFile], list[Path]]:
    """The user's styles, then the factory ones, and the folders they were looked for in."""
    user_dir = _user_styles_dir(product, home)
    factory_dir = factory_styles_dir(product)
    styles = _scan(user_dir, factory=False)
    folders = [user_dir]
    if factory_dir is not None:
        styles += _scan(factory_dir, factory=True)
        folders.append(factory_dir)
    return styles, folders


def _findings(product: str, style: dict[str, Any], folder: Path) -> tuple[list[str], list[str]]:
    """Errors and warnings of `style` as a standalone file, checked by the product's own loader when it can be."""
    if product == "trado":
        path = folder / "style.style"
        path.write_text(json.dumps(style), encoding="utf-8")
        kind, errors, warnings = validate_trado_asset(path)
        if kind != "trado-style" and not errors:
            errors = ['a Trado style needs "type": "style"']
        return errors, warnings
    # A Casal style has no `type` of its own: check it as the style a track plays.
    song = {
        "version": 1,
        "format": "casal-song",
        "name": "style check",
        "tracks": [{
            "name": "Check",
            "styles": [style],
            "patterns": [{"recipe": {"style": style["id"], "seed": 1, "x": 50, "y": 50}}],
        }],
        "parts": [{"bars": 4}],
    }
    errors = validate_casal_song(song)
    if errors:
        return errors, []
    path = folder / "style-check.casalsong"
    path.write_text(json.dumps(song), encoding="utf-8")
    return native_song_findings(path, "casal-song")


def is_casal_style(data: Any) -> bool:
    """A standalone Casal style: it has no `type` or `format` of its own, only its lanes or variants."""
    return (
        isinstance(data, dict) and "type" not in data and "format" not in data
        and ("lanes" in data or "variants" in data)
    )


def style_findings(product: str, style: dict[str, Any]) -> tuple[list[str], list[str]]:
    """`(errors, warnings)` of `style` as a standalone file."""
    if not isinstance(style.get("id"), str) or not style["id"]:
        return ["a style needs an 'id'"], []
    with tempfile.TemporaryDirectory(prefix="pazo-style-") as folder:
        return _findings(product, style, Path(folder))


def save_style(
    product: str, genre: str, style: dict[str, Any], *, overwrite: bool = False, home: Path | None = None
) -> dict[str, Any]:
    """Add `style` to the user's styles as `<genre>/<id>.style`.

    A factory id is never reused. A user style with the same id and other content is only replaced, where it
    is, with `overwrite`.
    """

    def refused(*errors: str, warnings: list[str] | None = None) -> dict[str, Any]:
        return {"ok": False, "errors": list(errors), "warnings": warnings or []}

    if product not in STYLE_PRODUCTS:
        return refused(f"product must be one of {STYLE_PRODUCTS}, got {product!r}.")
    if not isinstance(style, dict):
        return refused("style must be a JSON object.")
    for label, value in (("folder (the genre)", genre), ("style id", style.get("id"))):
        if not isinstance(value, str) or len(value) > _MAX_SLUG or not _SLUG.fullmatch(value):
            return refused(f"{label} must be lower-case words joined by single hyphens, got {value!r}.")

    style_id = style["id"]
    existing, _ = installed_styles(product, home)
    clashes = [s for s in existing if s.id == style_id]
    factory = next((s for s in clashes if s.origin == "factory"), None)
    if factory is not None:
        return refused(f"The id {style_id!r} is taken by a factory style ({factory.path}). Save it under a new id.")
    target = _user_styles_dir(product, home) / genre / f"{style_id}.style"
    if clashes:
        target = clashes[0].path
    elif target.exists():
        return refused(f"{target} already exists and holds another style. Use a new id.")

    errors, warnings = style_findings(product, style)
    if errors:
        return refused(*errors, warnings=warnings)

    factory_dir = factory_styles_dir(product)
    if factory_dir is None or not factory_dir.is_dir():
        warnings = [*warnings, "Factory styles are not installed as files here, so the id was not compared with theirs."]
    if clashes and clashes[0].data == style:
        status = "already_saved"
    else:
        content = (json.dumps(style, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            status = publish_file(target, content, overwrite=overwrite)
        except (OSError, ValueError) as exc:
            return refused(str(exc), warnings=warnings)

    return {
        "ok": True,
        "status": status,
        "path": str(target),
        "id": style_id,
        "warnings": warnings,
        "next": _NEXT[product] + (_REPLACED_CASAL if product == "casal" and status == "replaced" else ""),
    }
