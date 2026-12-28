"""Standard VST3 folders per platform (used by the Arturia catalog and authoring)."""

from __future__ import annotations

import os
from pathlib import Path

from .paths import normalize_platform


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
        common = source.get("COMMONPROGRAMFILES", "").strip() or r"C:\Program Files\Common Files"
        local = source.get("LOCALAPPDATA", "").strip()
        dirs = [Path(common) / "VST3"]
        if local:
            dirs.append(Path(local) / "Programs/Common/VST3")
        return dirs
    return [h / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]
