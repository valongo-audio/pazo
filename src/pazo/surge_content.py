"""Opt-in cross-platform HTTPS installer for Surge XT Additional Content packs.

Downloads third-party community wavetable and patch packs referenced on the official
Surge XT Additional-Content wiki directly over HTTPS (without retired GitHub `svn`),
extracts them safely into the user's Surge XT data directory across macOS, Linux,
and Windows, and tracks managed packs in `.pazo-additional-content.json` for
idempotent re-runs and clean removal.

Zero third-party binaries or archives are shipped inside the Pazo repository or wheel.
"""

from __future__ import annotations

import importlib.util
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .paths import (
    normalize_platform,
    surge_additional_content_manifest_path,
    surge_user_data_dir,
    surge_user_presets_root,
    surge_user_wavetables_dir,
)

SURGE_ADDITIONAL_CONTENT_WIKI_URL = (
    "https://github.com/surge-synthesizer/surge-synthesizer.github.io/wiki/Additional-Content"
)
_RAW_BASE = (
    "https://github.com/surge-synthesizer/surge-extra-content/raw/main/Website/wiki/Additional%20Content"
)
ADDITIONAL_CONTENT_SUBDIR = "Additional Content"
MANIFEST_SCHEMA_VERSION = 1

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WAVETABLE_SUFFIXES = (".wt", ".wav")
_PATCH_SUFFIXES = (".fxp",)


@dataclass(frozen=True)
class SurgeContentPack:
    id: str
    name: str
    kind: str  # "wavetables" | "patches"
    archive_format: str  # "zip" | "7z"
    url: str
    folder_name: str
    description: str
    recommended: bool = False


SURGE_ADDITIONAL_CONTENT_PACKS: tuple[SurgeContentPack, ...] = (
    SurgeContentPack(
        id="akwf-wt-512",
        name="Adventure Kid Waveforms (.wt 512)",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/AKWF-WT-512.zip",
        folder_name="AKWF-WT-512",
        description="Compact 512-sample .wt banks built from open-source Adventure Kid single cycles",
        recommended=True,
    ),
    SurgeContentPack(
        id="akwf-wav-2048",
        name="Adventure Kid Waveforms (.wav 2048)",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/AKWF-WAV-2048.zip",
        folder_name="AKWF-WAV-2048",
        description="Full-resolution 2048-sample Adventure Kid wavetables",
        recommended=False,
    ),
    SurgeContentPack(
        id="akwf-64",
        name="Adventure Kid Single Cycles (64-sample lo-fi)",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/AKWF-64.zip",
        folder_name="AKWF-64",
        description="Lo-fi 64-sample power-of-2 Adventure Kid single cycles",
        recommended=False,
    ),
    SurgeContentPack(
        id="akwf-512",
        name="Adventure Kid Single Cycles (512-sample)",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/AKWF-512.zip",
        folder_name="AKWF-512",
        description="512-sample power-of-2 Adventure Kid single cycles",
        recommended=False,
    ),
    SurgeContentPack(
        id="akwf-1024",
        name="Adventure Kid Single Cycles (1024-sample)",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/AKWF-1024.zip",
        folder_name="AKWF-1024",
        description="1024-sample power-of-2 Adventure Kid single cycles",
        recommended=False,
    ),
    SurgeContentPack(
        id="basstables-vol1",
        name="AJ Young BassTables Vol. 1",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/BassTables%20Vol.%201.zip",
        folder_name="BassTables Vol. 1",
        description="Gritty and vocal-like wavetables by AJ Young (Vol. 1)",
        recommended=True,
    ),
    SurgeContentPack(
        id="basstables-vol2",
        name="AJ Young BassTables Vol. 2",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/BassTables%20Vol.%202.zip",
        folder_name="BassTables Vol. 2",
        description="Gritty and vocal-like wavetables by AJ Young (Vol. 2)",
        recommended=True,
    ),
    SurgeContentPack(
        id="emu-vsco-2048",
        name="Emu VSCO 2048 Wavetables",
        kind="wavetables",
        archive_format="zip",
        url=f"{_RAW_BASE}/Emu-VSCO-2048.zip",
        folder_name="Emu-VSCO-2048",
        description="High-resolution 2048-sample orchestral wavetables from open-source VSCO",
        recommended=True,
    ),
    SurgeContentPack(
        id="philippe-favre-2024",
        name="Philippe Favre Patches 2024",
        kind="patches",
        archive_format="zip",
        url=f"{_RAW_BASE}/Philippe%20Favre%20Patches%202024.zip",
        folder_name="Philippe Favre Patches 2024",
        description="Multi-category Surge XT patch bank by Philippe Favre",
        recommended=True,
    ),
    SurgeContentPack(
        id="psiome-album",
        name="Psiome Send Sound Album Patches",
        kind="patches",
        archive_format="7z",
        url=f"{_RAW_BASE}/Psiome-Album.7z",
        folder_name="Psiome-Album",
        description="Patch bank by Psiome Send Sound built around AJ Young BassTables (.7z archive)",
        recommended=True,
    ),
)

PACK_BY_ID: dict[str, SurgeContentPack] = {p.id: p for p in SURGE_ADDITIONAL_CONTENT_PACKS}


class UnsafeArchiveError(ValueError):
    """Raised when an archive contains path-traversal or symlink-escape entries."""


def list_additional_content_packs() -> list[dict[str, Any]]:
    """Return catalog metadata for all Surge XT Additional Content packs."""
    return [
        {
            "id": p.id,
            "name": p.name,
            "kind": p.kind,
            "archive_format": p.archive_format,
            "url": p.url,
            "folder_name": p.folder_name,
            "description": p.description,
            "recommended": p.recommended,
        }
        for p in SURGE_ADDITIONAL_CONTENT_PACKS
    ]


def resolve_pack_selection(packs: str | list[str] | None = "recommended") -> list[SurgeContentPack]:
    """Resolve 'recommended', 'all', or comma-separated pack IDs into ordered SurgeContentPack list."""
    if packs is None:
        return [p for p in SURGE_ADDITIONAL_CONTENT_PACKS if p.recommended]
    if isinstance(packs, str):
        tokens = [tok.strip().lower() for tok in packs.split(",") if tok.strip()]
    else:
        tokens = [str(tok).strip().lower() for tok in packs if str(tok).strip()]

    if not tokens or tokens == ["recommended"] or tokens == ["default"]:
        return [p for p in SURGE_ADDITIONAL_CONTENT_PACKS if p.recommended]
    if "all" in tokens:
        return list(SURGE_ADDITIONAL_CONTENT_PACKS)

    selected: list[SurgeContentPack] = []
    seen: set[str] = set()
    unknown: list[str] = []
    for tok in tokens:
        if tok in ("recommended", "default"):
            for p in SURGE_ADDITIONAL_CONTENT_PACKS:
                if p.recommended and p.id not in seen:
                    selected.append(p)
                    seen.add(p.id)
        elif tok in PACK_BY_ID:
            if tok not in seen:
                selected.append(PACK_BY_ID[tok])
                seen.add(tok)
        else:
            unknown.append(tok)

    if unknown:
        raise ValueError(
            f"Unknown Surge XT Additional Content pack(s): {unknown}; "
            f"choose 'recommended', 'all', or any of {list(PACK_BY_ID.keys())}"
        )
    return selected


def pack_target_dir(
    pack: SurgeContentPack,
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return destination directory inside Surge XT user data for a given pack."""
    if pack.kind == "wavetables":
        base = surge_user_wavetables_dir(home, platform_name=platform_name, env=env)
    else:
        base = surge_user_presets_root(home, platform_name=platform_name, env=env)
    return base / ADDITIONAL_CONTENT_SUBDIR / pack.folder_name


def _validate_archive_member_path(raw_name: str) -> Path | None:
    """Validate an archive entry path against zip-slip / traversal attacks.

    Returns a safe relative Path, or None for harmless OS junk (__MACOSX, .DS_Store, empty dirs).
    """
    normalized = raw_name.replace("\\", "/")
    if not normalized or normalized in (".", "./"):
        return None
    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise UnsafeArchiveError(f"Archive contains absolute or drive-prefixed path: {raw_name!r}")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts:
        return None
    if any(part == ".." for part in parts):
        raise UnsafeArchiveError(f"Archive contains path traversal segment '..': {raw_name!r}")
    if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
        return None
    clean = posixpath.normpath("/".join(parts))
    if clean.startswith("..") or clean.startswith("/"):
        raise UnsafeArchiveError(f"Archive member escapes destination root: {raw_name!r}")
    return Path(*clean.split("/"))


def safe_extract_zip(archive_path: Path, dest_dir: Path) -> int:
    """Extract a .zip archive into dest_dir with strict zip-slip and symlink protection.

    Returns the number of extracted regular files.
    """
    dest_resolved = dest_dir.resolve()
    extracted = 0
    with zipfile.ZipFile(archive_path, "r") as zf:
        # First pass: validate all entries before writing anything
        validated: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in zf.infolist():
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise UnsafeArchiveError(f"Zip archive contains disallowed symlink entry: {info.filename!r}")
            rel = _validate_archive_member_path(info.filename)
            if rel is None or info.is_dir():
                continue
            target = (dest_resolved / rel).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise UnsafeArchiveError(f"Zip entry escapes target directory: {info.filename!r}") from exc
            validated.append((info, target))

        dest_resolved.mkdir(parents=True, exist_ok=True)
        for info, target in validated:
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted += 1
    return extracted


def _sevenzip_install_hint(platform_name: str | None = None) -> str:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return "Install 7-Zip (`brew install sevenzip`) or `pip install py7zr` to extract .7z packs."
    if plat == "win32":
        return "Install 7-Zip (`winget install 7zip.7zip`) or `pip install py7zr` to extract .7z packs."
    return "Install 7-Zip (`sudo apt install 7zip` or `sudo dnf install p7zip-plugins`) or `pip install py7zr` to extract .7z packs."


def detect_7z_extractor(
    *,
    which: Callable[[str], str | None] = shutil.which,
    find_spec: Callable[[str], Any] = importlib.util.find_spec,
) -> tuple[str, str] | None:
    """Detect an available portable .7z extractor. Returns (kind, command_or_module) or None."""
    if find_spec("py7zr") is not None:
        return ("py7zr", "py7zr")
    for binary in ("7z", "7zz", "7za"):
        found = which(binary)
        if found:
            return ("7z", found)
    unar = which("unar")
    if unar:
        return ("unar", unar)
    bsdtar = which("bsdtar")
    if bsdtar:
        return ("bsdtar", bsdtar)
    return None


def _list_7z_cli_members(kind: str, cmd: str, archive_path: Path) -> list[str]:
    if kind == "7z":
        proc = subprocess.run(
            [cmd, "l", "-slt", str(archive_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"{cmd} failed listing {archive_path.name}: {proc.stderr.strip() or proc.stdout.strip()}")
        members: list[str] = []
        in_entries = False
        for line in proc.stdout.splitlines():
            if line.strip() == "----------":
                in_entries = True
                continue
            if in_entries and line.startswith("Path = "):
                members.append(line[len("Path = ") :].strip())
        return members
    if kind == "bsdtar":
        proc = subprocess.run(
            [cmd, "-tf", str(archive_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"{cmd} failed listing {archive_path.name}: {proc.stderr.strip() or proc.stdout.strip()}")
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return []


def _verify_extracted_tree_safe(dest_dir: Path) -> int:
    """Ensure no symlinks escape dest_dir and remove OS junk; return regular file count."""
    dest_resolved = dest_dir.resolve()
    count = 0
    for item in list(dest_resolved.rglob("*")):
        if item.is_symlink():
            item.unlink()
            raise UnsafeArchiveError(f"Extracted archive contained disallowed symlink: {item.name}")
        if item.name == ".DS_Store" and item.is_file():
            item.unlink()
            continue
        if item.is_dir() and item.name == "__MACOSX":
            shutil.rmtree(item, ignore_errors=True)
            continue
        if item.is_file():
            item.resolve().relative_to(dest_resolved)
            count += 1
    return count


def safe_extract_7z(
    archive_path: Path,
    dest_dir: Path,
    *,
    extractor: tuple[str, str] | None = None,
) -> int:
    """Extract a .7z archive safely into dest_dir using detected py7zr/7z/unar/bsdtar."""
    chosen = extractor if extractor is not None else detect_7z_extractor()
    if chosen is None:
        raise RuntimeError("No .7z extractor available")

    kind, cmd = chosen
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    if kind == "py7zr":
        import py7zr  # type: ignore[import-not-found]

        with py7zr.SevenZipFile(archive_path, mode="r") as archive:
            for member in archive.getnames():
                _validate_archive_member_path(member)
            archive.extractall(path=dest_resolved)
        return _verify_extracted_tree_safe(dest_resolved)

    if kind in ("7z", "bsdtar"):
        for member in _list_7z_cli_members(kind, cmd, archive_path):
            _validate_archive_member_path(member)

    if kind == "7z":
        proc = subprocess.run(
            [cmd, "x", "-y", f"-o{dest_resolved}", str(archive_path)],
            capture_output=True,
            text=True,
            check=False,
        )
    elif kind == "unar":
        proc = subprocess.run(
            [cmd, "-q", "-f", "-o", str(dest_resolved), "-no-directory", str(archive_path)],
            capture_output=True,
            text=True,
            check=False,
        )
    elif kind == "bsdtar":
        proc = subprocess.run(
            [cmd, "-xf", str(archive_path), "-C", str(dest_resolved)],
            capture_output=True,
            text=True,
            check=False,
        )
    else:
        raise RuntimeError(f"Unsupported .7z extractor kind: {kind!r}")

    if proc.returncode != 0:
        raise RuntimeError(f"{cmd} extraction failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return _verify_extracted_tree_safe(dest_resolved)


def _download_https(url: str, dest_path: Path, *, timeout: float = 60.0) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS download URL: {url!r}")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"pazo/{__version__} (+https://github.com/surge-synthesizer/surge-synthesizer.github.io/wiki/Additional-Content)",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out:
        shutil.copyfileobj(resp, out, length=65536)


def _load_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        return {"schema": MANIFEST_SCHEMA_VERSION, "packs": {}}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("packs"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema": MANIFEST_SCHEMA_VERSION, "packs": {}}


def _save_manifest(manifest_path: Path, data: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".pazo-ac-", suffix=".tmp", dir=str(manifest_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2) + "\n")
        os.replace(tmp_path, manifest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _count_files(directory: Path, suffixes: tuple[str, ...]) -> int:
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in suffixes)


def _count_any_files(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file())


def inspect_surge_additional_content(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Inspect installed Surge XT Additional Content packs and files (without network)."""
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    kw = {"platform_name": plat, "env": env}
    data_dir = surge_user_data_dir(resolved_home, **kw)
    wt_root = surge_user_wavetables_dir(resolved_home, **kw) / ADDITIONAL_CONTENT_SUBDIR
    patch_root = surge_user_presets_root(resolved_home, **kw) / ADDITIONAL_CONTENT_SUBDIR
    manifest_path = surge_additional_content_manifest_path(resolved_home, **kw)
    manifest = _load_manifest(manifest_path)

    installed_packs: list[str] = []
    for pack in SURGE_ADDITIONAL_CONTENT_PACKS:
        tdir = pack_target_dir(pack, resolved_home, **kw)
        if tdir.is_dir() and _count_any_files(tdir) > 0:
            installed_packs.append(pack.id)

    wt_files = _count_files(wt_root, _WAVETABLE_SUFFIXES)
    patch_files = _count_files(patch_root, _PATCH_SUFFIXES)
    total_files = wt_files + patch_files

    return {
        "installed": len(installed_packs) > 0 or total_files > 0,
        "installed_packs": installed_packs,
        "managed_packs": sorted(manifest.get("packs", {}).keys()),
        "wavetable_files": wt_files,
        "patch_files": patch_files,
        "total_files": total_files,
        "user_data_dir": str(data_dir),
        "wavetables_dir": str(wt_root),
        "patches_dir": str(patch_root),
        "manifest_path": str(manifest_path),
    }


def install_surge_additional_content(
    *,
    packs: str | list[str] | None = "recommended",
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    dry_run: bool = False,
    force: bool = False,
    uninstall: bool = False,
    downloader: Callable[[str, Path], None] | None = None,
    sevenzip_extractor: tuple[str, str] | None | str = "auto",
) -> dict[str, Any]:
    """Download and install (or uninstall) opt-in Surge XT Additional Content packs.

    Idempotent: already-installed packs are skipped unless `force=True`.
    Missing `.7z` extractor logs an OS-specific install hint and continues with `.zip` packs.
    """
    resolved_home = (home or Path.home()).expanduser().resolve()
    plat = normalize_platform(platform_name)
    kw = {"platform_name": plat, "env": env}
    manifest_path = surge_additional_content_manifest_path(resolved_home, **kw)
    manifest = _load_manifest(manifest_path)
    managed_packs: dict[str, Any] = dict(manifest.get("packs", {}))

    selected = resolve_pack_selection(packs)
    results: list[dict[str, Any]] = []

    if uninstall:
        for pack in selected:
            tdir = pack_target_dir(pack, resolved_home, **kw)
            is_managed = pack.id in managed_packs
            if not tdir.exists():
                managed_packs.pop(pack.id, None)
                continue
            if not is_managed:
                print(
                    f"  [SKIP        ] {'Surge Content':18s} {tdir} is not managed by Pazo (left untouched)"
                )
                results.append({"id": pack.id, "status": "skipped_unmanaged", "path": str(tdir)})
                continue
            if dry_run:
                print(f"  [WOULD REMOVE] {'Surge Content':18s} {pack.id} ({tdir})")
                results.append({"id": pack.id, "status": "would_remove", "path": str(tdir)})
            else:
                shutil.rmtree(tdir)
                managed_packs.pop(pack.id, None)
                # Remove empty 'Additional Content' parent cleanly
                if tdir.parent.is_dir() and not any(tdir.parent.iterdir()):
                    tdir.parent.rmdir()
                print(f"  [REMOVED     ] {'Surge Content':18s} {pack.id} ({tdir})")
                results.append({"id": pack.id, "status": "removed", "path": str(tdir)})

        if not dry_run:
            if managed_packs:
                _save_manifest(manifest_path, {"schema": MANIFEST_SCHEMA_VERSION, "packs": managed_packs})
            elif manifest_path.is_file():
                manifest_path.unlink()

        return {
            "ok": True,
            "platform": plat,
            "dry_run": dry_run,
            "uninstall": True,
            "results": results,
            "warnings": [],
            "errors": [],
        }

    resolved_7z: tuple[str, str] | None
    if sevenzip_extractor == "auto":
        resolved_7z = detect_7z_extractor()
    else:
        resolved_7z = sevenzip_extractor  # type: ignore[assignment]

    fetch = downloader or _download_https
    warnings: list[str] = []
    errors: list[str] = []
    manifest_dirty = False

    for pack in selected:
        tdir = pack_target_dir(pack, resolved_home, **kw)
        already_installed = (
            not force
            and pack.id in managed_packs
            and tdir.is_dir()
            and _count_any_files(tdir) > 0
        )
        if already_installed:
            print(f"  [OK          ] {'Surge Content':18s} {pack.id} ({tdir})")
            results.append({"id": pack.id, "status": "ok", "path": str(tdir)})
            continue

        if pack.archive_format == "7z" and resolved_7z is None:
            hint = _sevenzip_install_hint(plat)
            msg = f"Skipped {pack.id} (.7z): no .7z extractor found. {hint}"
            warnings.append(msg)
            print(f"  [WARN        ] {'Surge Content':18s} {msg}")
            results.append(
                {
                    "id": pack.id,
                    "status": "skipped_no_7z_extractor",
                    "path": str(tdir),
                    "hint": hint,
                }
            )
            continue

        if dry_run:
            action = "WOULD UPDATE" if tdir.exists() else "WOULD INSTALL"
            print(f"  [{action:12s}] {'Surge Content':18s} {pack.id} -> {tdir}")
            results.append({"id": pack.id, "status": "would_install", "path": str(tdir), "url": pack.url})
            continue

        try:
            with tempfile.TemporaryDirectory(prefix=f"pazo-surge-{pack.id}-") as tmp:
                tmp_path = Path(tmp)
                archive_file = tmp_path / f"{pack.id}.{pack.archive_format}"
                stage_dir = tmp_path / "stage"
                stage_dir.mkdir(parents=True, exist_ok=True)

                fetch(pack.url, archive_file)
                if pack.archive_format == "zip":
                    file_count = safe_extract_zip(archive_file, stage_dir)
                elif pack.archive_format == "7z":
                    file_count = safe_extract_7z(archive_file, stage_dir, extractor=resolved_7z)
                else:
                    raise ValueError(f"Unsupported archive format: {pack.archive_format!r}")

                if file_count == 0:
                    raise RuntimeError(f"Archive for {pack.id} contained no extractable files")

                tdir.parent.mkdir(parents=True, exist_ok=True)
                existed = tdir.exists()
                if existed:
                    shutil.rmtree(tdir)
                shutil.copytree(stage_dir, tdir)

                managed_packs[pack.id] = {
                    "id": pack.id,
                    "name": pack.name,
                    "kind": pack.kind,
                    "archive_format": pack.archive_format,
                    "url": pack.url,
                    "target_dir": str(tdir),
                    "file_count": file_count,
                }
                manifest_dirty = True
                label = "UPDATED" if existed else "INSTALLED"
                print(f"  [{label:12s}] {'Surge Content':18s} {pack.id} ({file_count} files -> {tdir})")
                results.append(
                    {
                        "id": pack.id,
                        "status": "installed",
                        "path": str(tdir),
                        "file_count": file_count,
                    }
                )
        except (UnsafeArchiveError, zipfile.BadZipFile, urllib.error.URLError, OSError, RuntimeError, ValueError) as exc:
            err = f"Failed to install {pack.id}: {exc}"
            errors.append(err)
            print(f"  [ERROR       ] {'Surge Content':18s} {err}")
            results.append({"id": pack.id, "status": "error", "path": str(tdir), "error": str(exc)})

    if manifest_dirty and not dry_run:
        _save_manifest(manifest_path, {"schema": MANIFEST_SCHEMA_VERSION, "packs": managed_packs})

    return {
        "ok": len(errors) == 0,
        "platform": plat,
        "dry_run": dry_run,
        "uninstall": False,
        "results": results,
        "warnings": warnings,
        "errors": errors,
        "rescan_hint": "In Surge XT, open Menu > Data Folders > Rescan All Data Folders to see new packs.",
    }
