"""Cross-platform path resolution for Pazo across macOS, Linux, and Windows."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def normalize_platform(platform_name: str | None = None) -> str:
    """Return canonical platform tag: 'darwin', 'win32', or 'linux'."""
    raw = (platform_name or sys.platform).lower()
    if raw.startswith("darwin") or raw == "macos":
        return "darwin"
    if raw.startswith("win"):
        return "win32"
    return "linux"


def _xdg_config_home(home: Path, env: dict[str, str] | None = None) -> Path:
    source = env if env is not None else os.environ
    xdg = source.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser()
    return home / ".config"


def _xdg_data_home(home: Path, env: dict[str, str] | None = None) -> Path:
    source = env if env is not None else os.environ
    xdg = source.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser()
    return home / ".local/share"


def _windows_roaming_appdata(home: Path, env: dict[str, str] | None = None) -> Path:
    source = env if env is not None else os.environ
    appdata = source.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata).expanduser()
    return home / "AppData/Roaming"


def _windows_local_appdata(home: Path, env: dict[str, str] | None = None) -> Path:
    source = env if env is not None else os.environ
    local = source.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local).expanduser()
    return home / "AppData/Local"


def claude_desktop_config_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return home / "Library/Application Support/Claude"
    if plat == "win32":
        return _windows_roaming_appdata(home, env) / "Claude"
    return _xdg_config_home(home, env) / "Claude"


def vscode_user_config_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return home / "Library/Application Support/Code/User"
    if plat == "win32":
        return _windows_roaming_appdata(home, env) / "Code/User"
    return _xdg_config_home(home, env) / "Code/User"


def opencode_config_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    plat = normalize_platform(platform_name)
    if plat == "win32":
        xdg_candidate = home / ".config/opencode"
        roaming_candidate = _windows_roaming_appdata(home, env) / "opencode"
        if xdg_candidate.is_dir() or not roaming_candidate.is_dir():
            return xdg_candidate
        return roaming_candidate
    return _xdg_config_home(home, env) / "opencode"


def vital_user_presets_root(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return home / "Music/Vital/User/Presets"
    if plat == "win32":
        docs = home / "Documents/Vital/User/Presets"
        music = home / "Music/Vital/User/Presets"
        if music.exists() and not docs.exists():
            return music
        return docs
    # Linux: Vital uses ~/.local/share/vital/User/Presets by default
    xdg_vital = _xdg_data_home(home, env) / "vital/User/Presets"
    music = home / "Music/Vital/User/Presets"
    if music.exists() and not xdg_vital.exists():
        return music
    return xdg_vital


def surge_user_data_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return user Surge XT data directory across macOS, Windows, and Linux."""
    plat = normalize_platform(platform_name)
    if plat in ("darwin", "win32"):
        return home / "Documents/Surge XT"
    xdg_surge = _xdg_data_home(home, env) / "surge-xt"
    docs = home / "Documents/Surge XT"
    if docs.exists() and not xdg_surge.exists():
        return docs
    return xdg_surge


def surge_user_presets_root(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return user Surge XT Patches directory across macOS, Windows, and Linux."""
    plat = normalize_platform(platform_name)
    if plat in ("darwin", "win32"):
        return home / "Documents/Surge XT/Patches"
    xdg_surge = _xdg_data_home(home, env) / "surge-xt/patches"
    docs = home / "Documents/Surge XT/Patches"
    if docs.exists() and not xdg_surge.exists():
        return docs
    return xdg_surge


def surge_user_wavetables_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return user Surge XT Wavetables directory across macOS, Windows, and Linux."""
    plat = normalize_platform(platform_name)
    if plat in ("darwin", "win32"):
        return home / "Documents/Surge XT/Wavetables"
    xdg_wt = _xdg_data_home(home, env) / "surge-xt/wavetables"
    docs_wt = home / "Documents/Surge XT/Wavetables"
    if docs_wt.exists() and not xdg_wt.exists():
        return docs_wt
    return xdg_wt


def surge_user_skins_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return user Surge XT Skins directory across macOS, Windows, and Linux."""
    plat = normalize_platform(platform_name)
    if plat in ("darwin", "win32"):
        return home / "Documents/Surge XT/Skins"
    xdg_skins = _xdg_data_home(home, env) / "surge-xt/skins"
    docs_skins = home / "Documents/Surge XT/Skins"
    if docs_skins.exists() and not xdg_skins.exists():
        return docs_skins
    return xdg_skins


def surge_additional_content_manifest_path(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return surge_user_data_dir(resolved_home, platform_name=platform_name, env=env) / ".pazo-additional-content.json"


def surge_pazo_skin_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return surge_user_skins_dir(resolved_home, platform_name=platform_name, env=env) / "Pazo.surge-skin"


def pazo_workspace_dir() -> Path:
    """The folder Pazo writes to: ~/Music/Pazo, or `PAZO_WORKSPACE_DIR`."""
    override = os.environ.get("PAZO_WORKSPACE_DIR")
    return (Path(override).expanduser() if override else Path.home() / "Music/Pazo").resolve()


def valongo_app_support_dir(
    home: Path,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return home / "Library/Application Support/Valongo Audio"
    if plat == "win32":
        return _windows_roaming_appdata(home, env) / "Valongo Audio"
    return _xdg_data_home(home, env) / "Valongo Audio"


def trado_styles_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Trado/Styles"


def trado_songs_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Trado/Songs"


def trado_kits_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Trado/Kits"


def trado_logs_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Trado/Logs"


def pazo_logs_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Pazo/Logs"


def casal_songs_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Casal/Songs"


def casal_styles_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Casal/Styles"


# Where each installer puts the factory data for the whole computer. Linux has a second place, the per-user one
# that the tar.gz installer uses: `<app support>/Factory`, apart from the user's own songs, styles and presets.
_MACOS_SYSTEM_ROOT = Path("/Library/Application Support/Valongo Audio")
_LINUX_SYSTEM_ROOT = Path("/usr/local/share/valongo-audio")


def valongo_system_dir(*, platform_name: str | None = None, env: dict[str, str] | None = None) -> Path:
    """The computer-wide Valongo Audio folder: helpers in `bin`, factory data next to it."""
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return _MACOS_SYSTEM_ROOT
    if plat == "win32":
        source = env if env is not None else os.environ
        program_data = source.get("PROGRAMDATA", "").strip() or "C:/ProgramData"
        return Path(program_data) / "Valongo Audio"
    return _LINUX_SYSTEM_ROOT


def _factory_data_dir(
    relative: str,
    *,
    home: Path | None,
    platform_name: str | None,
    env: dict[str, str] | None,
) -> Path:
    plat = normalize_platform(platform_name)
    system = valongo_system_dir(platform_name=plat, env=env) / relative
    if plat != "linux":
        return system
    resolved_home = (home or Path.home()).expanduser()
    user = valongo_app_support_dir(resolved_home, platform_name=plat, env=env) / "Factory" / relative
    if not user.is_dir() and system.is_dir():
        return system
    return user


def factory_styles_dir(
    product: str,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """The factory styles of `product` ("trado" or "casal") as the installers lay them out.

    `PAZO_FACTORY_DIR` overrides the folder that holds `Trado/Styles` and `Casal/Styles`. The folder may not exist.
    """
    relative = f"{product.title()}/Styles"
    override = (env if env is not None else os.environ).get("PAZO_FACTORY_DIR")
    if override:
        return Path(override).expanduser() / relative
    return _factory_data_dir(relative, home=home, platform_name=platform_name, env=env)


def reza_kits_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Reza/Kits"


def reza_voices_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "Reza/Voices"


def valongo_bin_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return valongo_app_support_dir(resolved_home, platform_name=platform_name, env=env) / "bin"


def vital_casal_bank_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return vital_user_presets_root(resolved_home, platform_name=platform_name, env=env) / "Casal"


def casal_packaged_vital_presets_dir(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Casal's factory Vital presets as the installers lay them out (`PAZO_CASAL_PRESETS_DIR` overrides).

    `pazo setup` copies them into the user's Vital "Casal" bank (`vital_casal_bank_dir`). The folder may not exist.
    """
    override = (env if env is not None else os.environ).get("PAZO_CASAL_PRESETS_DIR")
    if override:
        return Path(override).expanduser()
    return _factory_data_dir("Casal/Presets/Vital", home=home, platform_name=platform_name, env=env)


def casal_packaged_surge_presets_dir(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Find Casal's installer-provided Surge XT presets (`PAZO_CASAL_SURGE_PRESETS_DIR` overrides)."""
    override = (env if env is not None else os.environ).get("PAZO_CASAL_SURGE_PRESETS_DIR")
    if override:
        return Path(override).expanduser()
    return _factory_data_dir("Casal/Presets/Surge XT", home=home, platform_name=platform_name, env=env)


def vital_pazo_bank_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return vital_user_presets_root(resolved_home, platform_name=platform_name, env=env) / "Pazo"


def surge_casal_bank_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return surge_user_presets_root(resolved_home, platform_name=platform_name, env=env) / "Casal"


def surge_pazo_bank_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    resolved_home = (home or Path.home()).expanduser()
    return surge_user_presets_root(resolved_home, platform_name=platform_name, env=env) / "Pazo"


def vst3_user_presets_dir(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return standard VST3 user preset root across macOS, Windows, and Linux."""
    plat = normalize_platform(platform_name)
    source = env if env is not None else os.environ
    if home is None and plat == "win32":
        userprofile = source.get("USERPROFILE", "").strip()
        resolved_home = Path(userprofile).expanduser() if userprofile else Path.home().expanduser()
    else:
        resolved_home = (home or Path.home()).expanduser()
    if plat == "darwin":
        return resolved_home / "Library/Audio/Presets"
    if plat == "win32":
        return resolved_home / "Documents/VST3 Presets"
    return resolved_home / ".vst3/presets"


def vst3_search_dirs(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> list[Path]:
    """Return platform-appropriate installed VST3 bundle directories in priority order."""
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    source = env if env is not None else os.environ
    if plat == "darwin":
        return [
            resolved_home / "Library/Audio/Plug-Ins/VST3",
            Path("/Library/Audio/Plug-Ins/VST3"),
        ]
    if plat == "win32":
        common_pf = Path(source.get("COMMONPROGRAMFILES", "C:/Program Files/Common Files"))
        local_common = _windows_local_appdata(resolved_home, source) / "Programs/Common"
        return [common_pf / "VST3", local_common / "VST3"]
    return [
        resolved_home / ".vst3",
        Path("/usr/lib/vst3"),
        Path("/usr/local/lib/vst3"),
    ]


def get_au_component_checks(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
) -> list[tuple[str, list[Path]]]:
    """Return macOS AudioUnit (.component) candidate paths (empty on non-macOS)."""
    plat = normalize_platform(platform_name)
    if plat != "darwin":
        return []
    resolved_home = (home or Path.home()).expanduser()
    au_roots = [
        resolved_home / "Library/Audio/Plug-Ins/Components",
        Path("/Library/Audio/Plug-Ins/Components"),
    ]
    return [
        ("Trado AU", [r / "Trado MIDI.component" for r in au_roots]),
        ("Reza AU", [r / "Reza.component" for r in au_roots]),
        ("Vital AU", [r / "Vital.component" for r in au_roots]),
        ("Surge XT AU", [r / "Surge XT.component" for r in au_roots]),
    ]


def installed_product_paths(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Path]:
    """Return all standard installed product content, preset bank, and bin directories."""
    resolved_home = (home or Path.home()).expanduser()
    kw = {"platform_name": platform_name, "env": env}
    return {
        "valongo_root": valongo_app_support_dir(resolved_home, **kw),
        "trado_styles": trado_styles_dir(resolved_home, **kw),
        "trado_songs": trado_songs_dir(resolved_home, **kw),
        "casal_songs": casal_songs_dir(resolved_home, **kw),
        "casal_styles": casal_styles_dir(resolved_home, **kw),
        "reza_kits": reza_kits_dir(resolved_home, **kw),
        "reza_voices": reza_voices_dir(resolved_home, **kw),
        "valongo_bin": valongo_bin_dir(resolved_home, **kw),
        "vital_user_presets": vital_user_presets_root(resolved_home, **kw),
        "vital_casal_bank": vital_casal_bank_dir(resolved_home, **kw),
        "vital_pazo_bank": vital_pazo_bank_dir(resolved_home, **kw),
        "surge_user_data": surge_user_data_dir(resolved_home, **kw),
        "surge_user_presets": surge_user_presets_root(resolved_home, **kw),
        "surge_user_wavetables": surge_user_wavetables_dir(resolved_home, **kw),
        "surge_casal_bank": surge_casal_bank_dir(resolved_home, **kw),
        "surge_pazo_bank": surge_pazo_bank_dir(resolved_home, **kw),
        "surge_user_skins": surge_user_skins_dir(resolved_home, **kw),
        "surge_pazo_skin": surge_pazo_skin_dir(resolved_home, **kw),
        "vst3_user_presets": vst3_user_presets_dir(resolved_home, **kw),
    }


def get_plugin_checks(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> list[tuple[str, list[Path]]]:
    """Return platform-appropriate VST3 and CLAP candidates for Valongo Audio, Vital, and Surge XT."""
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    source = env if env is not None else os.environ

    vst3_roots = vst3_search_dirs(resolved_home, platform_name=plat, env=source)
    if plat == "darwin":
        clap_roots = [
            resolved_home / "Library/Audio/Plug-Ins/CLAP",
            Path("/Library/Audio/Plug-Ins/CLAP"),
        ]
    elif plat == "win32":
        common_pf = Path(source.get("COMMONPROGRAMFILES", "C:/Program Files/Common Files"))
        local_common = _windows_local_appdata(resolved_home, source) / "Programs/Common"
        clap_roots = [common_pf / "CLAP", local_common / "CLAP"]
    else:
        clap_roots = [
            resolved_home / ".clap",
            Path("/usr/lib/clap"),
            Path("/usr/local/lib/clap"),
        ]

    return [
        ("Trado VST3", [r / "Trado.vst3" for r in vst3_roots]),
        ("Casal VST3", [r / "Casal.vst3" for r in vst3_roots]),
        ("Reza VST3", [r / "Reza.vst3" for r in vst3_roots]),
        ("Vital CLAP", [r / "Vital.clap" for r in clap_roots]),
        ("Vital VST3", [r / "Vital.vst3" for r in vst3_roots]),
        ("Surge XT CLAP", [r / "Surge XT.clap" for r in clap_roots]),
        ("Surge XT VST3", [r / "Surge XT.vst3" for r in vst3_roots]),
    ]


def refuse_to_replace(path: Path, overwrite: bool, *, arg: str = "output_path") -> None:
    """Raise before writing over a file the caller did not say may be replaced."""
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"{path} already exists, so nothing was written. Use another {arg}, or overwrite=true if it may be replaced."
        )
