"""Detect the installed Surge XT formats and select a compatible authoring revision."""

from __future__ import annotations

import json
import plistlib
import re
import subprocess
from pathlib import Path
from typing import Any

from .arturia_catalog import _read_windows_pe_version_info
from .paths import get_au_component_checks, get_plugin_checks, normalize_platform

LEGACY_SURGE_REVISION = 22
SURGE_134_NATIVE_REVISION = 24
SURGE_14_REVISION = 32


def supports_surge_14(version: str | None) -> bool:
    return bool(
        version
        and version.startswith("1.4.")
        and tuple(map(int, version.split("."))) >= (1, 4, 2)
    )


def _version(value: Any) -> str | None:
    match = re.match(r"^\s*(?:v)?(\d+)\.(\d+)\.(\d+)(?:\b|\.)", str(value))
    return ".".join(match.groups()) if match else None


def _package_version(path: Path) -> str | None:
    """Use package ownership on Linux when the actual bundle has no version metadata."""
    for candidate in (path, path.resolve()):
        try:
            owner = (
                subprocess.run(
                    ["dpkg-query", "-S", str(candidate)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                    check=True,
                )
                .stdout.splitlines()[0]
                .split(": ", 1)[0]
            )
            version = subprocess.run(
                ["dpkg-query", "-W", "-f=${Version}", owner],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            ).stdout
            if owner.startswith("surge-xt") and (parsed := _version(version)):
                return parsed
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
        try:
            info = subprocess.run(
                ["rpm", "-qf", "--qf", "%{NAME} %{VERSION}", str(candidate)],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            ).stdout.split()
            if len(info) == 2 and info[0].startswith("surge-xt"):
                return _version(info[1])
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def read_surge_version(path: Path, *, platform_name: str | None = None) -> str | None:
    """Read version metadata without instantiating the synth or inspecting presets."""
    plat = normalize_platform(platform_name)
    try:
        with (path / "Contents/Info.plist").open("rb") as file:
            info = plistlib.load(file)
        if version := _version(
            info.get("CFBundleShortVersionString") or info.get("CFBundleVersion")
        ):
            return version
    except (OSError, ValueError, plistlib.InvalidFileException, AttributeError):
        pass
    for module_info in (
        path / "Contents/Resources/moduleinfo.json",
        path / "moduleinfo.json",
    ):
        try:
            info = json.loads(module_info.read_text(encoding="utf-8-sig"))
            if version := _version(info.get("Version")):
                return version
        except (OSError, ValueError, AttributeError):
            pass
    if plat == "win32":
        binaries = (
            [path]
            if path.is_file()
            else sorted(path.glob("Contents/*-win/Surge XT.vst3"))
        )
        versions = set()
        for binary in binaries:
            if info := _read_windows_pe_version_info(binary):
                versions.add(_version(info[1]))
        return versions.pop() if len(versions) == 1 else None
    if plat == "linux":
        return _package_version(path)
    return None


def surge_installation(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Prefer the common capabilities of all discovered synth and render formats."""
    plat = normalize_platform(platform_name)
    checks = get_plugin_checks(
        home, platform_name=plat, env=env
    ) + get_au_component_checks(home, platform_name=plat)
    plugins = []
    for label, candidates in checks:
        if not label.startswith("Surge XT"):
            continue
        for path in candidates:
            if path.exists():
                plugins.append(
                    {
                        "format": label,
                        "path": str(path),
                        "version": read_surge_version(path, platform_name=plat),
                    }
                )
    versions = {plugin["version"] for plugin in plugins}
    # 1.4.0/1.4.1 and later feature releases have different streaming semantics.
    # Only use revision 32 for the verified 1.4.2 (or compatible 1.4 patch releases).
    modern = bool(versions) and all(supports_surge_14(version) for version in versions)
    if modern:
        reason = "All discovered Surge XT formats support the 1.4.2 preset format."
    elif not plugins:
        reason = "Surge XT was not detected; use the portable 1.3.4 authoring format."
    else:
        reason = "Legacy, unknown or mixed Surge XT versions; use the portable 1.3.4 authoring format."
    return {
        "plugins": plugins,
        "version": next(iter(versions)) if len(versions) == 1 else None,
        "patch_revision": SURGE_14_REVISION if modern else LEGACY_SURGE_REVISION,
        "authoring_profile": "1.4.2" if modern else "1.3.4",
        "reason": reason,
    }


def surge_target(target_version: str | None = None) -> dict[str, Any]:
    """Use detection by default; an explicit delivery target can request either format."""
    result = surge_installation()
    if target_version is not None:
        profiles = {"1.3.4": LEGACY_SURGE_REVISION, "1.4.2": SURGE_14_REVISION}
        if target_version not in profiles:
            raise ValueError(
                f"Unknown Surge XT target {target_version!r}; choose 1.3.4 or 1.4.2"
            )
        result.update(
            authoring_profile=target_version,
            patch_revision=profiles[target_version],
            reason=f"Explicit preset delivery target: Surge XT {target_version}.",
        )
    return result
