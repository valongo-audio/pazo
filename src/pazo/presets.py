"""Prepared preset export and VST3 moduleinfo.json discovery for Pazo.

Shared by both `build_dawproject(..., sync_user_folders=True)` and
`init_live_session` / `pazo link init` (`PZ.LIVE.2`) so prepared native presets
and standard VST3 `.vstpreset` files always reflect the exact built state
(with Kit Key tuning, arrangement, and author stamping already applied).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .builders import (
    CasalBuildOptions,
    RezaBuildOptions,
    TradoBuildOptions,
    apply_casal_arrangement,
    apply_trado_arrangement,
    build_casal_vstpreset,
    build_reza_vstpreset,
    build_surge_vstpreset,
    build_trado_vstpreset,
    build_vital_vstpreset,
)
from .manifest import SessionManifest, load_manifest
from .paths import (
    casal_songs_dir,
    reza_kits_dir,
    surge_pazo_bank_dir,
    trado_songs_dir,
    vital_pazo_bank_dir,
    vst3_search_dirs,
    vst3_user_presets_dir,
)
from .state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_VST3_ID,
    pack_surge_fxp,
    unpack_surge_vstpreset_full,
)

# Canonical installed VST3 bundle filenames and expected Audio Module Class IDs.
VST3_PLUGIN_BUNDLES: dict[str, tuple[str, str]] = {
    "trado": ("Trado.vst3", TRADO_VST3_ID),
    "casal": ("Casal.vst3", CASAL_VST3_ID),
    "reza": ("Reza.vst3", REZA_VST3_ID),
    "vital": ("Vital.vst3", VITAL_VST3_ID),
    "surge": ("Surge XT.vst3", SURGE_XT_VST3_ID),
}

_UNSAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Vst3ModuleInfo:
    """Verified `<Vendor>` and `<Plugin>` metadata read from a `.vst3` bundle's `moduleinfo.json`."""

    vendor: str
    plugin: str
    bundle_path: Path
    moduleinfo_path: Path
    class_id: str | None = None


@dataclass(frozen=True)
class PreparedPresetEntry:
    """One prepared preset exported for a manifest track/plugin."""

    track_name: str
    plugin: str  # "trado" | "reza" | "casal" | "vital" | "surge"
    preset_name: str
    native_path: Path | None = None
    vstpreset_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "track_name": self.track_name,
            "plugin": self.plugin,
            "preset_name": self.preset_name,
        }
        if self.native_path is not None:
            out["path"] = str(self.native_path)
        if self.vstpreset_path is not None:
            out["vstpreset_path"] = str(self.vstpreset_path)
        return out


@dataclass(frozen=True)
class PreparedPresetsResult:
    """Result returned by `prepare_session_presets`."""

    entries: tuple[PreparedPresetEntry, ...]
    written_files: tuple[Path, ...]
    warnings: tuple[str, ...]


def _strip_json_trailing_commas(text: str) -> str:
    """Remove JSON5/JUCE-style trailing commas before `}` or `]` outside quoted strings."""
    out: list[str] = []
    in_string = False
    escaped = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue

        out.append(ch)
        i += 1
    return "".join(out)


def _is_safe_path_segment(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    stripped = value.strip()
    if not stripped or stripped in (".", ".."):
        return False
    if any(sep in stripped for sep in ("/", "\\", "\x00")):
        return False
    return True


def read_vst3_moduleinfo(
    bundle_path: str | Path,
    *,
    class_id: str | None = None,
) -> Vst3ModuleInfo | None:
    """Read `<Vendor>` and `<Plugin>` strictly from a `.vst3` bundle's `moduleinfo.json`.

    Checks `Contents/Resources/moduleinfo.json` first, then `moduleinfo.json` at the bundle root.
    Returns `None` if absent, unreadable, invalid JSON, or missing valid Vendor/Name strings
    (never guesses vendor or plugin names).
    """
    bundle = Path(bundle_path).expanduser()
    candidates = (
        bundle / "Contents/Resources/moduleinfo.json",
        bundle / "moduleinfo.json",
    )
    mi_path: Path | None = None
    for cand in candidates:
        if cand.is_file():
            mi_path = cand
            break
    if mi_path is None:
        return None

    try:
        raw_text = mi_path.read_text(encoding="utf-8")
        data = json.loads(_strip_json_trailing_commas(raw_text))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(data, dict):
        return None

    factory_info = data.get("Factory Info")
    factory_vendor = factory_info.get("Vendor") if isinstance(factory_info, dict) else None
    top_name = data.get("Name")

    chosen_class: dict[str, Any] | None = None
    classes = data.get("Classes")
    if isinstance(classes, list):
        audio_classes = [
            c for c in classes if isinstance(c, dict) and c.get("Category") == "Audio Module Class"
        ]
        if class_id:
            want = class_id.strip().upper()
            for cls in audio_classes:
                cid = cls.get("CID")
                if isinstance(cid, str) and cid.strip().upper() == want:
                    chosen_class = cls
                    break
        if chosen_class is None and audio_classes:
            chosen_class = audio_classes[0]

    vendor_raw = (chosen_class.get("Vendor") if chosen_class else None) or factory_vendor
    plugin_raw = (chosen_class.get("Name") if chosen_class else None) or top_name
    resolved_cid = chosen_class.get("CID") if chosen_class and isinstance(chosen_class.get("CID"), str) else None

    if not _is_safe_path_segment(vendor_raw) or not _is_safe_path_segment(plugin_raw):
        return None

    return Vst3ModuleInfo(
        vendor=str(vendor_raw).strip(),
        plugin=str(plugin_raw).strip(),
        bundle_path=bundle,
        moduleinfo_path=mi_path,
        class_id=resolved_cid.strip() if resolved_cid else None,
    )


def find_vst3_moduleinfo(
    plugin_key: str,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    vst3_dirs: Sequence[Path] | None = None,
) -> Vst3ModuleInfo | None:
    """Locate an installed `.vst3` bundle for `plugin_key` and read its `moduleinfo.json`."""
    entry = VST3_PLUGIN_BUNDLES.get(plugin_key.strip().lower())
    if entry is None:
        return None
    bundle_name, expected_cid = entry
    search_dirs = (
        [Path(d).expanduser() for d in vst3_dirs]
        if vst3_dirs is not None
        else vst3_search_dirs(home=home, platform_name=platform_name, env=env)
    )
    for root in search_dirs:
        bundle = root / bundle_name
        if not bundle.exists():
            continue
        info = read_vst3_moduleinfo(bundle, class_id=expected_cid)
        if info is not None:
            return info
    return None


def _sanitize_filename_part(value: str, fallback: str) -> str:
    cleaned = _UNSAFE_FILENAME_RE.sub(" ", value)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" .")
    return cleaned or fallback


def prepared_preset_stem(title: str, track_name: str) -> str:
    """Return a filesystem-safe `<Title> · <Track>` preset stem."""
    safe_title = _sanitize_filename_part(title, "Session")
    safe_track = _sanitize_filename_part(track_name, "Track")
    return f"{safe_title} \u00b7 {safe_track}"


def _write_bytes(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _serialize_song_source(source: dict[str, Any] | Path) -> str:
    if isinstance(source, dict):
        return json.dumps(source, indent=2, ensure_ascii=False) + "\n"
    return Path(source).expanduser().read_text(encoding="utf-8")


def prepare_session_presets(
    manifest: SessionManifest | str | Path,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    vst3_dirs: Sequence[Path] | None = None,
    include_vstpresets: bool = False,
    include_reza_kit: bool = True,
    include_sequencer_songs: bool = True,
    include_sequencer_vstpresets: bool = True,
) -> PreparedPresetsResult:
    """Export built native presets (`Pazo/`) and, on request, standard VST3 `.vstpreset` files.

    Uses the exact built plugin state (with Kit Key tuning, arrangement, and author stamping
    applied). Overwrites cleanly on rebuild of the same session title. Never guesses
    `<Vendor>/<Plugin>` when a `.vst3` bundle lacks a readable `moduleinfo.json`; emits a
    non-fatal `vstpreset_skipped` warning instead.
    """
    spec = manifest if isinstance(manifest, SessionManifest) else load_manifest(manifest, validate_paths=True)
    resolved_home = (home or Path.home()).expanduser()
    path_kw = {"platform_name": platform_name, "env": env}

    vital_dir = vital_pazo_bank_dir(resolved_home, **path_kw)
    surge_dir = surge_pazo_bank_dir(resolved_home, **path_kw)
    reza_dir = reza_kits_dir(resolved_home, **path_kw) / "Pazo"
    trado_dir = trado_songs_dir(resolved_home, **path_kw) / "Pazo"
    casal_dir = casal_songs_dir(resolved_home, **path_kw) / "Pazo"
    vst3_root = vst3_user_presets_dir(resolved_home, **path_kw)

    moduleinfo_cache: dict[str, Vst3ModuleInfo | None] = {}
    skipped_vst3: dict[str, list[str]] = {}
    stem_counts: dict[tuple[str, str], int] = {}

    entries: list[PreparedPresetEntry] = []
    written: list[Path] = []
    warnings: list[str] = []

    def get_moduleinfo(plugin_key: str) -> Vst3ModuleInfo | None:
        if plugin_key not in moduleinfo_cache:
            moduleinfo_cache[plugin_key] = find_vst3_moduleinfo(
                plugin_key,
                home=resolved_home,
                platform_name=platform_name,
                env=env,
                vst3_dirs=vst3_dirs,
            )
        return moduleinfo_cache[plugin_key]

    def unique_stem(plugin_key: str, track_name: str) -> str:
        base = prepared_preset_stem(spec.title, track_name)
        key = (plugin_key, base.lower())
        count = stem_counts.get(key, 0) + 1
        stem_counts[key] = count
        return base if count == 1 else f"{base} ({count})"

    def maybe_write_vstpreset(
        plugin_key: str,
        track_name: str,
        stem: str,
        blob: bytes,
        *,
        enabled: bool,
    ) -> Path | None:
        if not enabled:
            return None
        info = get_moduleinfo(plugin_key)
        if info is None:
            skipped_vst3.setdefault(plugin_key, []).append(track_name)
            return None
        dst = vst3_root / info.vendor / info.plugin / "Pazo" / f"{stem}.vstpreset"
        try:
            _write_bytes(dst, blob)
        except OSError as exc:
            warnings.append(
                f"vstpreset_failed: could not write {dst} ({exc.strerror}); "
                f"skipped the standard .vstpreset copy for track {track_name}."
            )
            return None
        written.append(dst)
        return dst

    for track in spec.tracks:
        if track.trado is not None:
            stem = unique_stem("trado", track.name)
            trado_song_source: Any = (
                apply_trado_arrangement(track.trado.song, spec.arrangement)
                if spec.arrangement
                else track.trado.song
            )
            native_path: Path | None = None
            if include_sequencer_songs:
                native_path = _write_text(trado_dir / f"{stem}.tradosong", _serialize_song_source(trado_song_source))
                written.append(native_path)
            vst_path: Path | None = None
            if include_vstpresets and include_sequencer_vstpresets:
                _, trado_blob = build_trado_vstpreset(
                    trado_song_source,
                    kit_source=track.trado.kit,
                    options=TradoBuildOptions(
                        link_send=track.trado.link_send,
                        song_mode=track.trado.song_mode,
                        active=track.trado.active,
                        channel=track.trado.channel,
                        sync=track.trado.sync,
                    ),
                )
                vst_path = maybe_write_vstpreset("trado", track.name, stem, trado_blob, enabled=True)
            if native_path is not None or vst_path is not None:
                entries.append(
                    PreparedPresetEntry(
                        track_name=track.name,
                        plugin="trado",
                        preset_name=stem,
                        native_path=native_path,
                        vstpreset_path=vst_path,
                    )
                )

        if track.reza is not None:
            stem = unique_stem("reza", track.name)
            kit_key = track.reza.kit_key
            if kit_key is None and spec.key is not None:
                kit_key = spec.key.root
            reza_xml, reza_blob = build_reza_vstpreset(
                track.reza.kit,
                options=RezaBuildOptions(
                    kit_key=kit_key,
                    tune_scope=track.reza.tune_scope,
                    kit_name=track.reza.kit_name,
                    midi_channel=track.reza.midi_channel,
                ),
            )
            native_path = None
            if include_reza_kit:
                native_path = _write_text(reza_dir / f"{stem}.rezakit", reza_xml)
                written.append(native_path)
            vst_path = maybe_write_vstpreset(
                "reza", track.name, stem, reza_blob, enabled=include_vstpresets
            )
            if native_path is not None or vst_path is not None:
                entries.append(
                    PreparedPresetEntry(
                        track_name=track.name,
                        plugin="reza",
                        preset_name=stem,
                        native_path=native_path,
                        vstpreset_path=vst_path,
                    )
                )

        if track.casal is not None:
            stem = unique_stem("casal", track.name)
            casal_song_source: Any = (
                apply_casal_arrangement(track.casal.song, spec.arrangement)
                if spec.arrangement
                else track.casal.song
            )
            native_path = None
            if include_sequencer_songs:
                native_path = _write_text(
                    casal_dir / f"{stem}.casalsong",
                    _serialize_song_source(casal_song_source),
                )
                written.append(native_path)
            vst_path = None
            if include_vstpresets and include_sequencer_vstpresets:
                _, casal_blob = build_casal_vstpreset(
                    casal_song_source,
                    options=CasalBuildOptions(
                        track=track.casal.track,
                        role=track.role,
                        synth_profile=track.casal.synth_profile,
                        link=track.casal.link,
                        song_mode=track.casal.song_mode,
                        follow_trado=track.casal.follow_trado,
                        active=track.casal.active,
                        own_harmony=track.casal.own_harmony,
                    ),
                )
                vst_path = maybe_write_vstpreset("casal", track.name, stem, casal_blob, enabled=True)
            if native_path is not None or vst_path is not None:
                entries.append(
                    PreparedPresetEntry(
                        track_name=track.name,
                        plugin="casal",
                        preset_name=stem,
                        native_path=native_path,
                        vstpreset_path=vst_path,
                    )
                )

        if track.vital is not None:
            stem = unique_stem("vital", track.name)
            vital_data, vital_blob = build_vital_vstpreset(
                track.vital.preset,
                role=track.vital.role or (track.role if track.role != "other" else None),
                allow_factory_casal_author=True,
                stamp_author="Valongo Audio",
            )
            native_path = _write_text(
                vital_dir / f"{stem}.vital",
                json.dumps(vital_data, indent=2, ensure_ascii=False) + "\n",
            )
            written.append(native_path)
            vst_path = maybe_write_vstpreset(
                "vital", track.name, stem, vital_blob, enabled=include_vstpresets
            )
            entries.append(
                PreparedPresetEntry(
                    track_name=track.name,
                    plugin="vital",
                    preset_name=stem,
                    native_path=native_path,
                    vstpreset_path=vst_path,
                )
            )

        if track.surge is not None:
            stem = unique_stem("surge", track.name)
            _, surge_blob = build_surge_vstpreset(
                track.surge.preset,
                role=track.surge.role or (track.role if track.role != "other" else None),
                stamp_author="Valongo Audio",
            )
            surge_xml, surge_wts = unpack_surge_vstpreset_full(surge_blob)
            fxp_bytes = pack_surge_fxp(surge_xml, patch_name=stem, wavetables=surge_wts or None)
            native_path = _write_bytes(surge_dir / f"{stem}.fxp", fxp_bytes)
            written.append(native_path)
            vst_path = maybe_write_vstpreset(
                "surge", track.name, stem, surge_blob, enabled=include_vstpresets
            )
            entries.append(
                PreparedPresetEntry(
                    track_name=track.name,
                    plugin="surge",
                    preset_name=stem,
                    native_path=native_path,
                    vstpreset_path=vst_path,
                )
            )

    for plugin_key, tracks in skipped_vst3.items():
        bundle_name = VST3_PLUGIN_BUNDLES[plugin_key][0]
        track_list = ", ".join(tracks)
        warnings.append(
            f"vstpreset_skipped: {bundle_name} has no readable moduleinfo.json; "
            f"skipped standard .vstpreset export for track(s) {track_list} "
            "(never guessing <Vendor>/<Plugin>)."
        )

    return PreparedPresetsResult(
        entries=tuple(entries),
        written_files=tuple(written),
        warnings=tuple(warnings),
    )
