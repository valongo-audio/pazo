"""Environment, prerequisite, and format-version diagnostics for Pazo."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from . import __version__
from .au_render import check_au_availability
from .builders.casal_state import CASAL_STATE_VERSION
from .builders.reza_state import REZA_STATE_VERSION, REZA_VOICE_VERSION
from .builders.trado_state import (
    TRADO_SONG_SCHEMA_VERSION,
    TRADO_STATE_VERSION,
    TRADO_STYLE_SCHEMA_VERSION,
)
from .link import (
    helper_build_version,
    pazo_link_binary,
    pazo_live_dir,
    pazo_midi_binary,
    pazo_reza_binary,
    probe_native_helper,
)
from .paths import (
    casal_songs_dir,
    casal_styles_dir,
    factory_styles_dir,
    get_au_component_checks,
    get_plugin_checks,
    normalize_platform,
    reza_kits_dir,
    reza_voices_dir,
    surge_casal_bank_dir,
    surge_pazo_bank_dir,
    surge_pazo_skin_dir,
    surge_user_presets_root,
    trado_styles_dir,
    trado_songs_dir,
    vital_casal_bank_dir,
    vital_pazo_bank_dir,
    vital_user_presets_root,
    vst3_user_presets_dir,
)
from .surge_content import inspect_surge_additional_content

PAZO_CASAL_SONG_VERSION = 1
PAZO_VITAL_CONTRACT_VERSION = 1


def _count_files(directory: Path, suffixes: tuple[str, ...]) -> int:
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in suffixes)


def _trado_format_report() -> dict[str, Any]:
    return {
        "status": "ok",
        "pazo_writes": {
            "state_xml_version": TRADO_STATE_VERSION,
            "song_schema": TRADO_SONG_SCHEMA_VERSION,
            "style_schema": TRADO_STYLE_SCHEMA_VERSION,
        },
    }


def _helpers_skew_entry(
    home: Path | None, *, platform_name: str | None = None, env: dict[str, str] | None = None
) -> dict[str, Any] | None:
    """A warning entry when `pazo-link` and `pazo-midi` come from different builds (they ship together)."""
    link_bin = pazo_link_binary(home=home, platform_name=platform_name, env=env)
    midi_bin = pazo_midi_binary(home=home, platform_name=platform_name, env=env)
    if not (link_bin.is_file() and midi_bin.is_file()):
        return None
    link_version, midi_version = helper_build_version(link_bin), helper_build_version(midi_bin)
    if not (link_version and midi_version) or link_version == midi_version:
        return None
    return {
        "id": "helpers_version_skew", "name": "pazo-link / pazo-midi build",
        "path": str(link_bin.parent), "status": "warning", "optional": True,
        "enables": "Matching live editing (pazo-link) and native validation (pazo-midi)",
        "reason": f"pazo-link is {link_version} but pazo-midi is {midi_version}.",
        "how_to_fix": "Reinstall Trado/Casal from one installer so both helpers come from the same build.",
    }


def run_trado_doctor(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Inspect only Trado and the optional helpers for its local workflows."""
    kw = {"platform_name": platform_name, "env": env}
    name, candidates = get_plugin_checks(home, **kw)[0]
    installed = next((p for p in candidates if p.exists()), None)
    if installed is None:
        au_candidates = dict(get_au_component_checks(home, platform_name=platform_name)).get("Trado AU", ())
        installed = next((p for p in au_candidates if p.exists()), None)
        if installed is not None:
            name = "Trado AU"
    plugins = [{"name": name, "installed": installed is not None, "path": str(installed or candidates[0])}]
    prerequisites = [
        {"id": "trado_plugin", "name": name, "status": "ok" if installed else "missing",
         "path": plugins[0]["path"], "optional": False},
    ]
    for key, label, directory, suffixes in (
        ("trado_songs", "Trado Songs", trado_songs_dir(home, **kw), (".tradosong", ".song", ".json")),
        ("trado_styles", "Trado Drummer Styles", trado_styles_dir(home, **kw), (".style", ".json")),
        ("trado_factory_styles", "Trado Factory Styles", factory_styles_dir("trado", **kw), (".style", ".json")),
    ):
        if directory is None:
            continue
        count = _count_files(directory, suffixes)
        prerequisites.append({"id": key, "name": label, "path": str(directory),
                              "status": "ok" if count else "missing", "item_count": count, "optional": True})
    for key, label, binary in (
        ("pazo_link", "Live Link bridge", pazo_link_binary(home=home, **kw)),
        ("pazo_midi", "Native song validation", pazo_midi_binary(home=home, **kw)),
    ):
        prerequisites.append({"id": key, "name": label, "path": str(binary),
                              "status": "ok" if binary.is_file() and os.access(binary, os.X_OK) else "missing",
                              "optional": True})
    skew = _helpers_skew_entry(home, **kw)
    if skew:
        prerequisites.append(skew)
    return {
        "profile": "trado",
        "version": __version__,
        "plugins": plugins,
        "prerequisites": prerequisites,
        "missing_plugins": int(installed is None),
        "format_compatibility": {"checks": {"trado": _trado_format_report()}, "warnings": []},
    }


def check_format_compatibility(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Report the built-in format versions Pazo writes for each product."""
    del home, platform_name, env
    checks: dict[str, dict[str, Any]] = {
        "reza": {
            "status": "ok",
            "pazo_writes": {"kit_xml_version": REZA_STATE_VERSION, "voice_xml_version": REZA_VOICE_VERSION},
        },
        "trado": _trado_format_report(),
        "casal": {
            "status": "ok",
            "pazo_writes": {
                "state_xml_version": CASAL_STATE_VERSION,
                "song_version": PAZO_CASAL_SONG_VERSION,
            },
        },
        "vital_contract": {
            "status": "ok",
            "pazo_writes": {"contract_version": PAZO_VITAL_CONTRACT_VERSION},
        },
    }
    return {
        "ok": True,
        "warnings": [],
        "checks": checks,
    }


def _check_audio_validation_availability(
    home: Path,
    *,
    platform_name: str | None = None,
    installed_au: dict[str, Path | None],
) -> dict[str, Any]:
    """Report per-asset-type offline audio validation availability and exact reason when unavailable."""
    plat = normalize_platform(platform_name)
    swiftc_path = shutil.which("swiftc") if plat == "darwin" else None
    per_type: dict[str, dict[str, Any]] = {}

    for kind, au_label, ext_label, install_hint in (
        ("vital", "Vital AU", ".vital", "Install Vital (AudioUnit)"),
        ("surge", "Surge XT AU", ".fxp", "Install Surge XT (AudioUnit)"),
        ("reza", "Reza AU", ".rezakit / .rezavoice", "Install Reza (AudioUnit)"),
    ):
        au_path = installed_au.get(au_label)
        if plat != "darwin":
            per_type[kind] = {
                "available": False,
                "status": "unavailable",
                "extensions": ext_label,
                "plugin_path": "",
                "reason": f"Offline AU audio validation is macOS-only (current platform: {plat}).",
            }
        elif swiftc_path is None:
            per_type[kind] = {
                "available": False,
                "status": "unavailable",
                "extensions": ext_label,
                "plugin_path": str(au_path) if au_path else "",
                "reason": "Xcode Command Line Tools (`swiftc`) not found. Run `xcode-select --install`.",
            }
        elif au_path is None:
            per_type[kind] = {
                "available": False,
                "status": "unavailable",
                "extensions": ext_label,
                "plugin_path": "",
                "reason": f"{au_label} component not installed. {install_hint}.",
            }
        else:
            per_type[kind] = {
                "available": True,
                "status": "available",
                "extensions": ext_label,
                "plugin_path": str(au_path),
                "reason": "Ready (macOS AudioUnit offline host).",
            }

    return {
        "engine": "macos_au",
        "platform": plat,
        "compiler_ready": swiftc_path is not None,
        "by_type": per_type,
    }


def _check_bundle_capabilities(
    home: Path,
    *,
    platform_name: str,
    env: dict[str, str] | None,
) -> list[dict[str, Any]]:
    """Prerequisite entries for the offline render helpers (SPEC §11.1)."""
    entries: list[dict[str, Any]] = []
    for capability, name, resolve, enables, how_to_fix in (
        (
            "midi_export",
            "pazo-midi MIDI Export",
            pazo_midi_binary,
            "MIDI export of Trado/Casal tracks (pazo bundle, MorningDAW scenes layout)",
            "Install Trado/Casal with MIDI export support (`pazo-midi` in Valongo Audio/bin, or set PAZO_MIDI_BIN).",
        ),
        (
            "reza_render",
            "pazo-reza Drum Render",
            pazo_reza_binary,
            "Offline drum stems in pazo bundle",
            "Install Reza with offline render support (`pazo-reza` in Valongo Audio/bin, or set PAZO_REZA_BIN).",
        ),
    ):
        binary = resolve(home=home, platform_name=platform_name, env=env)
        available, reason = probe_native_helper(binary)
        if capability == "reza_render" and not available:
            # On macOS the Reza Audio Unit renders the drum stems when `pazo-reza`
            # is absent (SPEC §11.1), so the missing helper is not a gap to fix.
            au_ready, au_reason = check_au_availability(
                "reza", home=home, platform_name=platform_name
            )
            if au_ready:
                available = True
                reason = f"Not needed on macOS: the Reza Audio Unit renders drum stems offline. {au_reason}"
                how_to_fix = ""
        entries.append(
            {
                "id": capability,
                "name": name,
                "status": "ok" if available else "missing",
                "optional": True,
                "path": str(binary),
                "enables": enables,
                "reason": reason,
                "how_to_fix": how_to_fix,
            }
        )

    synths = {
        kind: check_au_availability(kind, home=home, platform_name=platform_name)
        for kind in ("vital", "surge")
    }
    entries.append(
        {
            "id": "synth_au_render",
            "name": "Synth AU Offline Render",
            "status": "ok" if any(ok for ok, _ in synths.values()) else "missing",
            "optional": True,
            "path": "",
            "enables": "Offline Vital / Surge XT stems in pazo bundle",
            "reason": " ".join(f"{kind}: {reason}" for kind, (_, reason) in synths.items()),
            "how_to_fix": "On macOS, install Vital or Surge XT (AudioUnit) and Xcode Command Line Tools (`xcode-select --install`).",
        }
    )
    return entries


def run_doctor(
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run full prerequisite, format-compatibility, synth, audio-validation, and live-bridge checks.
    """
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    kw = {"platform_name": plat, "env": env}

    installed_au = {
        label: next((p for p in candidates if p.exists()), None)
        for label, candidates in get_au_component_checks(resolved_home, platform_name=plat)
    }
    plugins: list[dict[str, Any]] = []
    installed_plugin_paths: dict[str, Path | None] = {}
    missing_core_plugins = 0
    for label, candidates in get_plugin_checks(resolved_home, **kw):
        found = next((p for p in candidates if p.exists()), None)
        installed_plugin_paths[label] = found
        if label == "Trado VST3" and found is None and (trado_au := installed_au.get("Trado AU")):
            label, found = "Trado AU", trado_au
        is_optional = label.startswith(("Surge XT", "Reza"))
        if found is None and not is_optional:
            missing_core_plugins += 1
        plugins.append(
            {
                "name": label,
                "installed": found is not None,
                "optional": is_optional,
                "path": str(found) if found is not None else str(candidates[0]),
            }
        )

    available_synths: list[str] = []
    if installed_plugin_paths.get("Vital CLAP") or installed_plugin_paths.get("Vital VST3"):
        available_synths.append("vital")
    if installed_plugin_paths.get("Surge XT CLAP") or installed_plugin_paths.get("Surge XT VST3"):
        available_synths.append("surge")

    tstyles = trado_styles_dir(resolved_home, **kw)
    cstyles = casal_styles_dir(resolved_home, **kw)
    tsongs = trado_songs_dir(resolved_home, **kw)
    csongs = casal_songs_dir(resolved_home, **kw)
    rkits = reza_kits_dir(resolved_home, **kw)
    rvoices = reza_voices_dir(resolved_home, **kw)
    vital_root = vital_user_presets_root(resolved_home, **kw)
    vital_casal = vital_casal_bank_dir(resolved_home, **kw)
    vital_pazo = vital_pazo_bank_dir(resolved_home, **kw)
    surge_root = surge_user_presets_root(resolved_home, **kw)
    surge_casal = surge_casal_bank_dir(resolved_home, **kw)
    surge_pazo = surge_pazo_bank_dir(resolved_home, **kw)
    surge_skin = surge_pazo_skin_dir(resolved_home, **kw)
    surge_skin_installed = (surge_skin / "skin.xml").is_file()
    surge_extra = inspect_surge_additional_content(home=resolved_home, **kw)
    link_bin = pazo_link_binary(home=resolved_home, **kw)
    live_dir = pazo_live_dir(home=resolved_home, **kw)
    reza_pazo = rkits / "Pazo"
    vst3_presets_root = vst3_user_presets_dir(resolved_home, **kw)

    prerequisites: list[dict[str, Any]] = [
        {
            "id": "trado_plugin",
            "name": plugins[0]["name"],
            "status": "ok" if plugins[0]["installed"] else "missing",
            "optional": True,
            "path": plugins[0]["path"],
            "enables": "Editable drum grooves and Song Mode (VST3 for .dawproject, AU MIDI FX for Logic Pro)",
            "how_to_fix": "Install Trado VST3 or Trado MIDI (AU MIDI FX on macOS).",
        },
        {
            "id": "casal_plugin",
            "name": "Casal VST3",
            "status": "ok" if installed_plugin_paths.get("Casal VST3") else "missing",
            "optional": False,
            "path": str(installed_plugin_paths.get("Casal VST3") or plugins[1]["path"]),
            "enables": "Polyrhythmic harmonic, bass, chord, arp, melody, and pad tracks",
            "how_to_fix": "Install Casal (VST3).",
        },
        {
            "id": "reza_plugin",
            "name": "Reza VST3",
            "status": "ok" if installed_plugin_paths.get("Reza VST3") else "missing",
            "optional": True,
            "path": str(installed_plugin_paths.get("Reza VST3") or plugins[2]["path"]),
            "enables": "Synthesized 16-voice drum kits with harmonic Kit Key tuning",
            "how_to_fix": "Install Reza (VST3).",
        },
        {
            "id": "vital_plugin",
            "name": "Vital (CLAP / VST3)",
            "status": "ok" if "vital" in available_synths else "missing",
            "optional": True,
            "path": str(installed_plugin_paths.get("Vital CLAP") or installed_plugin_paths.get("Vital VST3") or plugins[3]["path"]),
            "enables": "Vital synth tracks (casal_vital / vital) and custom .vital presets",
            "how_to_fix": "Install Vital (CLAP and VST3).",
        },
        {
            "id": "surge_plugin",
            "name": "Surge XT (CLAP / VST3)",
            "status": "ok" if "surge" in available_synths else "missing",
            "optional": True,
            "path": str(installed_plugin_paths.get("Surge XT CLAP") or installed_plugin_paths.get("Surge XT VST3") or plugins[5]["path"]),
            "enables": "Surge XT synth tracks (casal_surge / surge) and custom .fxp presets",
            "how_to_fix": "Install Surge XT (CLAP and VST3).",
        },
        {
            "id": "trado_styles",
            "name": "Trado Drummer Styles",
            "status": "ok" if _count_files(tstyles, (".json", ".style")) > 0 else "missing",
            "optional": True,
            "path": str(tstyles),
            "item_count": _count_files(tstyles, (".json", ".style")),
            "enables": "Reusing the user's own Drummer styles in list_catalog",
            "how_to_fix": "Nothing to fix: styles appear here when they are saved (save_style).",
        },
        {
            "id": "casal_styles",
            "name": "Casal Styles",
            "status": "ok" if _count_files(cstyles, (".json", ".style")) > 0 else "missing",
            "optional": True,
            "path": str(cstyles),
            "item_count": _count_files(cstyles, (".json", ".style")),
            "enables": "Reusing the user's own Casal styles in list_catalog",
            "how_to_fix": "Nothing to fix: styles appear here when they are saved (save_style, or Save part as style in Casal).",
        },
        {
            "id": "trado_songs",
            "name": "Trado Songs",
            "status": "ok" if _count_files(tsongs, (".tradosong", ".song", ".json")) > 0 else "missing",
            "optional": True,
            "path": str(tsongs),
            "item_count": _count_files(tsongs, (".tradosong", ".song", ".json")),
            "enables": "Reusing installed Trado drum songs in list_catalog",
            "how_to_fix": "Install Trado factory/user songs into Trado/Songs (otherwise Pazo composes drums from scratch).",
        },
        {
            "id": "casal_songs",
            "name": "Casal Songs",
            "status": "ok" if _count_files(csongs, (".casalsong", ".json")) > 0 else "missing",
            "optional": True,
            "path": str(csongs),
            "item_count": _count_files(csongs, (".casalsong", ".json")),
            "enables": "Reusing installed Casal songs in list_catalog",
            "how_to_fix": "Install Casal so Casal/Songs is populated (otherwise Pazo composes songs from scratch).",
        },
        {
            "id": "reza_kits",
            "name": "Reza Kits",
            "status": "ok" if _count_files(rkits, (".rezakit",)) > 0 else "missing",
            "optional": True,
            "path": str(rkits),
            "item_count": _count_files(rkits, (".rezakit",)),
            "enables": "Reusing installed Reza drum kits in list_catalog",
            "how_to_fix": "Install Reza factory/user kits into Reza/Kits (otherwise Pazo synthesizes kits from scratch).",
        },
        {
            "id": "reza_voices",
            "name": "Reza Voices",
            "status": "ok" if _count_files(rvoices, (".rezavoice",)) > 0 else "missing",
            "optional": True,
            "path": str(rvoices),
            "item_count": _count_files(rvoices, (".rezavoice",)),
            "enables": "Reusing installed single-voice Reza presets in list_catalog",
            "how_to_fix": "Install or save .rezavoice presets in Reza/Voices.",
        },
        {
            "id": "vital_casal_bank",
            "name": "Vital Casal Bank",
            "status": "ok" if _count_files(vital_casal, (".vital",)) > 0 else "missing",
            "optional": True,
            "path": str(vital_casal),
            "item_count": _count_files(vital_casal, (".vital",)),
            "enables": "Reusing Casal's validated factory Vital presets in sessions",
            "how_to_fix": "Run the Casal Vital preset bank installer.",
        },
        {
            "id": "vital_user_presets",
            "name": "Vital User Presets Folder",
            "status": "ok" if vital_root.is_dir() else "missing",
            "optional": True,
            "path": str(vital_root),
            "item_count": _count_files(vital_root, (".vital",)),
            "enables": "Default standalone destination for authored Vital presets",
            "how_to_fix": "Install Vital and launch it once (or run `pazo setup`).",
        },
        {
            "id": "surge_user_presets",
            "name": "Surge XT User Patches Folder",
            "status": "ok" if surge_root.is_dir() else "missing",
            "optional": True,
            "path": str(surge_root),
            "item_count": _count_files(surge_root, (".fxp",)),
            "enables": "Default standalone destination and catalog browsing for Surge XT user patches",
            "how_to_fix": "Install Surge XT and launch it once.",
        },
        {
            "id": "surge_pazo_skin",
            "name": "Surge XT Pazo Skin",
            "status": "ok" if surge_skin_installed else "missing",
            "optional": True,
            "path": str(surge_skin),
            "enables": "Pazo Modular Deck Surge XT skin (color-coded sections, Hero Macros, Inter OFL typography)",
            "how_to_fix": "Run `pazo setup` or `pazo install-skin` (or `./install.sh` / `.\\install.ps1`) to install Pazo.surge-skin.",
        },
        {
            "id": "surge_additional_content",
            "name": "Surge XT Additional Content",
            "status": "ok" if surge_extra["installed"] else "missing",
            "optional": True,
            "path": surge_extra["user_data_dir"],
            "item_count": surge_extra["total_files"],
            "installed_packs": surge_extra["installed_packs"],
            "enables": "Optional community wavetable and patch packs in Surge XT and list_catalog(category='surge_wavetables')",
            "how_to_fix": "Optional: run `pazo install-surge-content` or `pazo setup --surge-extra-content` (Pazo works without it using built-in synthesized .wt wavetables).",
        },
        {
            "id": "pazo_link",
            "name": "pazo-link Live Bridge",
            "status": "ok" if link_bin.is_file() else "missing",
            "optional": True,
            "path": str(link_bin),
            "enables": "Path 2 Universal Live Template bootstrap (init_live_session / pazo link init) and live Pull/Push editing over Link",
            "how_to_fix": "Install Trado/Casal with live bridge support (`pazo-link` in Valongo Audio/bin).",
        },
    ]

    prerequisites += _check_bundle_capabilities(resolved_home, platform_name=plat, env=env)
    for product in ("trado", "casal"):
        directory = factory_styles_dir(product, **kw)
        if directory is None:
            continue
        count = _count_files(directory, (".json", ".style"))
        prerequisites.append({
            "id": f"{product}_factory_styles",
            "name": f"{product.title()} Factory Styles",
            "status": "ok" if count else "missing",
            "optional": True,
            "path": str(directory),
            "item_count": count,
            "enables": f"Reusing {product.title()}'s factory styles in list_catalog",
            "how_to_fix": "Reinstall Trado & Casal with an installer that lays out the factory styles.",
        })
    skew = _helpers_skew_entry(resolved_home, platform_name=plat, env=env)
    if skew:
        prerequisites.append(skew)

    format_compat = check_format_compatibility(resolved_home, **kw)
    audio_validation = _check_audio_validation_availability(
        resolved_home, platform_name=plat, installed_au=installed_au
    )
    casal_installed = bool(installed_plugin_paths.get("Casal VST3"))
    trado_installed = bool(installed_plugin_paths.get("Trado VST3"))
    has_synth = len(available_synths) > 0
    path1_ready = casal_installed and has_synth
    path1_full_suite = path1_ready and trado_installed
    path2_ready = link_bin.is_file() and casal_installed and has_synth

    prepared_preset_folders = {
        "vital_pazo": {
            "path": str(vital_pazo),
            "exists": vital_pazo.is_dir(),
            "item_count": _count_files(vital_pazo, (".vital",)),
        },
        "surge_pazo": {
            "path": str(surge_pazo),
            "exists": surge_pazo.is_dir(),
            "item_count": _count_files(surge_pazo, (".fxp",)),
        },
        "reza_pazo": {
            "path": str(reza_pazo),
            "exists": reza_pazo.is_dir(),
            "item_count": _count_files(reza_pazo, (".rezakit",)),
        },
        "vst3_user_presets": {
            "path": str(vst3_presets_root),
            "exists": vst3_presets_root.is_dir(),
        },
    }

    from .arturia_catalog import read_arturia_catalog

    arturia = read_arturia_catalog(home=resolved_home, platform_name=plat)
    report: dict[str, Any] = {
        "version": __version__,
        "arturia": {
            "instruments": arturia.instruments, "preset_count": len(arturia.presets),
            "database": str(arturia.database) if arturia.database else None,
            "warning": arturia.warning,
        },
        "ok": missing_core_plugins == 0 and format_compat["ok"],
        "missing_plugins": missing_core_plugins,
        "available_synths": available_synths,
        "plugins": plugins,
        "prerequisites": prerequisites,
        "format_compatibility": format_compat,
        "vital_banks": {
            "user_root": {"path": str(vital_root), "exists": vital_root.is_dir()},
            "casal": {"path": str(vital_casal), "exists": vital_casal.is_dir()},
            "pazo": {"path": str(vital_pazo), "exists": vital_pazo.is_dir()},
        },
        "surge_banks": {
            "user_root": {"path": str(surge_root), "exists": surge_root.is_dir()},
            "casal": {"path": str(surge_casal), "exists": surge_casal.is_dir()},
            "pazo": {"path": str(surge_pazo), "exists": surge_pazo.is_dir()},
        },
        "surge_skin": {
            "path": str(surge_skin),
            "installed": surge_skin_installed,
        },
        "surge_additional_content": surge_extra,
        "audio_validation": audio_validation,
        "live_bridge": {
            "status": "ok" if link_bin.is_file() else "missing",
            "pazo_link_path": str(link_bin),
            "pazo_link_installed": link_bin.is_file(),
            "live_dir": str(live_dir),
            "prepared_preset_folders": prepared_preset_folders,
            "enables": "Path 2 Universal Live Template bootstrap (init_live_session / pazo link init) and live Pull/Push editing over Link",
            "how_to_fix": "Install Trado/Casal with live bridge support (`pazo-link` in Valongo Audio/bin).",
        },
        "delivery_paths": {
            "path1_bitwig": {
                "name": "Path 1 · 1-Click Direct (Bitwig .dawproject + REAPER .rpp + MorningDAW .mdproject)",
                "status": "ok" if path1_ready else "missing",
                "ready": path1_ready,
                "full_suite_ready": path1_full_suite,
                "modular_ready": path1_ready,
                "supported": ["bitwig (.dawproject)", "reaper (.rpp)", "morningdaw (.mdproject)"],
                "planned": [],
                "how_to_fix": (
                    "Ready for Bitwig Studio .dawproject, REAPER .rpp, and MorningDAW .mdproject export."
                    if path1_ready
                    else "Install Casal VST3 and at least one synth (Vital or Surge XT)."
                ),
            },
            "path2_live_template": {
                "name": "Path 2 · Universal Live Template (6-track pazo-link)",
                "status": "ok" if path2_ready else "missing",
                "ready": path2_ready,
                "pazo_link_installed": link_bin.is_file(),
                "pazo_link_path": str(link_bin),
                "live_dir": str(live_dir),
                "template_guide": "skills/pazo/references/TEMPLATE-GUIDE.md",
                "prepared_preset_folders": prepared_preset_folders,
                "how_to_fix": (
                    "Open your 6-track DAW template (Drums, Bass, Chords, Arp, Lead, Pad) and run init_live_session / pazo link init."
                    if path2_ready
                    else "Install Casal VST3, Vital or Surge XT, and pazo-link in Valongo Audio/bin (plus `pazo setup` for Pazo/ preset folders)."
                ),
            },
        },
    }
    return report
