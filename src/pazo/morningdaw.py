"""Pure-Python MorningDAW (.mdproject v4) project writer and validator for Pazo.

Empirically verified against MorningDAW 1.8.7 (macOS) and `vst3-scan-cache.txt`:
- `.mdproject` is plain UTF-8 JSON (`{"format": "mdproject", "version": 4, ...}`).
- Every VST3 plugin (`clap_id = "vst3:<32-HEX-CID>"`) encodes its `clap_state` as:
      base64(b"RDV3" + uint32_le(len(comp_chunk)) + comp_chunk + uint32_le(0))
  where `comp_chunk` is byte-identical to `unpack_vst3_preset_raw(build_*_vstpreset(...))[1]`.
- `Trado` and `Casal` sit in `track_dsp[i]` with `kind: 6`, `on: 1`, and `inst_side: 1`
  (pre-instrument MIDI side on the same track), while `Reza`, `Vital`, and `Surge XT`
  sit in `instruments[]` (`kind: 7`) + `track_instrument_dev[i]` (`kind: 11`, `on: 1`).
- Track and marker colors use ImGui 32-bit ABGR (`0xFF000000 | (b << 16) | (g << 8) | r`).
"""

from __future__ import annotations

import base64
import json
import math
import re
import struct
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
from .build_report import report_fields
from .bundle import BundleError, MidiStage, render_session_midi, ticks_per_bar
from .dawproject import BuildResult, _collect_section_markers, _collect_sections, _load_song_parts
from .manifest import (
    SessionManifest,
    TrackSpec,
    inspect_manifest_warnings,
    load_manifest,
)
from .morningdaw_cells import (
    NOTE_KEYS,
    NOTE_OFFSET,
    NUDGE_PER_ROW,
    Note,
    notes_to_cells,
    slice_notes,
)
from .external_plugins import ExternalInstrument, resolve_track_instruments
from .presets import prepare_session_presets
from .smf import CHASED_CONTROLLERS, CONTROL_CHANGE, PITCH_BEND, notes_from_events, read_smf
from .state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_VST3_ID,
    unpack_vst3_preset_raw,
)

MORNINGDAW_FORMAT = "mdproject"
MORNINGDAW_VERSION = 4
MORNINGDAW_SAVED_WITH = "1.8.7"
MORNINGDAW_RDV3_MAGIC = b"RDV3"
MORNINGDAW_LPB = 4
MORNINGDAW_PATTERN_ROWS = 64
MORNINGDAW_DEFAULT_BARS = 32
MORNINGDAW_PARAM_SLOTS = 128
MORNINGDAW_LAYOUTS = ("linear", "scenes")
_CLIP_PPQ = 960  # ticks per beat used to encode `midi_clips` as cells

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_VST3_CLAP_ID_RE = re.compile(r"^vst3:([0-9A-Fa-f]{32})$")

_EXPECTED_COMP_PREFIXES: dict[str, tuple[bytes, ...]] = {
    TRADO_VST3_ID: (b"<TRADO", b"<?xml"),
    REZA_VST3_ID: (b"<REZA", b"<?xml"),
    CASAL_VST3_ID: (b"VC2!",),
    VITAL_VST3_ID: (b"VstW",),
    SURGE_XT_VST3_ID: (b"sub3",),
}
_ALL_VALID_COMP_PREFIXES: tuple[bytes, ...] = (b"<TRADO", b"<REZA", b"VC2!", b"VstW", b"sub3")


class MorningDawValidationError(ValueError):
    """Raised when a generated or inspected MorningDAW .mdproject fails integrity checks."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid MorningDAW .mdproject ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


class MorningDawBuildError(RuntimeError):
    """A scenes build that cannot produce complete scenes (SPEC §10.9.3)."""

    def __init__(self, code: str, message: str, exit_code: int = 1) -> None:
        self.code = code
        self.exit_code = exit_code
        super().__init__(message)


@dataclass(frozen=True)
class MorningDawPluginSpec:
    """Verified MorningDAW VST3 plugin descriptor."""

    key: str
    clap_id: str
    plugin_name: str
    plugin_vendor: str
    is_instrument: bool


DEFAULT_MORNINGDAW_PLUGINS: dict[str, MorningDawPluginSpec] = {
    "trado": MorningDawPluginSpec(
        key="trado",
        clap_id=f"vst3:{TRADO_VST3_ID}",
        plugin_name="Trado",
        plugin_vendor="Valongo Audio",
        is_instrument=False,
    ),
    "reza": MorningDawPluginSpec(
        key="reza",
        clap_id=f"vst3:{REZA_VST3_ID}",
        plugin_name="Reza",
        plugin_vendor="Valongo Audio",
        is_instrument=True,
    ),
    "casal": MorningDawPluginSpec(
        key="casal",
        clap_id=f"vst3:{CASAL_VST3_ID}",
        plugin_name="Casal",
        plugin_vendor="Valongo Audio",
        is_instrument=False,
    ),
    "vital": MorningDawPluginSpec(
        key="vital",
        clap_id=f"vst3:{VITAL_VST3_ID}",
        plugin_name="Vital",
        plugin_vendor="Vital Audio",
        is_instrument=True,
    ),
    "surge": MorningDawPluginSpec(
        key="surge",
        clap_id=f"vst3:{SURGE_XT_VST3_ID}",
        plugin_name="Surge XT",
        plugin_vendor="Surge Synth Team",
        is_instrument=True,
    ),
}


def pack_morningdaw_rdv3_state(comp_chunk: bytes, ctrl_chunk: bytes = b"") -> str:
    """Pack a VST3 `Comp` chunk (and optional controller chunk) into MorningDAW's base64 `RDV3` state."""
    if not isinstance(comp_chunk, (bytes, bytearray)):
        raise TypeError("comp_chunk must be bytes")
    if not isinstance(ctrl_chunk, (bytes, bytearray)):
        raise TypeError("ctrl_chunk must be bytes")
    comp_bytes = bytes(comp_chunk)
    ctrl_bytes = bytes(ctrl_chunk)
    raw = (
        MORNINGDAW_RDV3_MAGIC
        + struct.pack("<I", len(comp_bytes))
        + comp_bytes
        + struct.pack("<I", len(ctrl_bytes))
        + ctrl_bytes
    )
    return base64.b64encode(raw).decode("ascii")


def unpack_morningdaw_rdv3_state(state_b64: str) -> tuple[bytes, bytes]:
    """Unpack a MorningDAW base64 `RDV3` VST3 `clap_state` into `(comp_chunk, ctrl_chunk)`."""
    if not isinstance(state_b64, str) or not state_b64.strip():
        raise ValueError("clap_state must be a non-empty base64 string")
    try:
        raw = base64.b64decode("".join(state_b64.split()), validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"clap_state is not valid base64: {exc}") from exc

    if len(raw) < 12:
        raise ValueError(f"RDV3 state too short ({len(raw)} bytes)")
    if raw[:4] != MORNINGDAW_RDV3_MAGIC:
        raise ValueError(f"Invalid RDV3 magic {raw[:4]!r} (expected {MORNINGDAW_RDV3_MAGIC!r})")

    (comp_len,) = struct.unpack_from("<I", raw, 4)
    ctrl_len_off = 8 + comp_len
    if ctrl_len_off + 4 > len(raw):
        raise ValueError(
            f"RDV3 comp_chunk length {comp_len} exceeds payload size ({len(raw)} bytes)"
        )
    comp_chunk = raw[8:ctrl_len_off]
    (ctrl_len,) = struct.unpack_from("<I", raw, ctrl_len_off)
    expected_total = ctrl_len_off + 4 + ctrl_len
    if expected_total != len(raw):
        raise ValueError(
            f"RDV3 total length mismatch: header declares {expected_total} bytes, got {len(raw)}"
        )
    ctrl_chunk = raw[ctrl_len_off + 4 : expected_total]
    return comp_chunk, ctrl_chunk


def _slugify(title: str) -> str:
    slug = _SLUG_RE.sub("-", title.strip().lower()).strip("-")
    return slug or "session"


def _morningdaw_pan(normalized_pan: float) -> float:
    return max(-1.0, min(1.0, (float(normalized_pan) - 0.5) * 2.0))


def _hex_to_abgr(hex_color: str) -> int:
    s = hex_color.strip()
    if len(s) == 7 and s.startswith("#"):
        try:
            r = int(s[1:3], 16)
            g = int(s[3:5], 16)
            b = int(s[5:7], 16)
            return 0xFF000000 | (b << 16) | (g << 8) | r
        except ValueError:
            pass
    return 0


def _morningdaw_scale_name(scale: str) -> str:
    low = scale.strip().lower()
    if not low or "natural minor" in low or low in ("minor", "aeolian", "min"):
        return "Minor"
    if low in ("major", "ionian", "maj"):
        return "Major"
    if "harmonic" in low and "minor" in low:
        return "Harmonic Minor"
    if "melodic" in low and "minor" in low:
        return "Melodic Minor"
    for mode in ("Dorian", "Phrygian", "Lydian", "Mixolydian", "Locrian"):
        if mode.lower() in low:
            return mode
    if "minor" in low:
        return "Minor"
    if "major" in low:
        return "Major"
    return "Minor"


def _default_opm_stub() -> dict[str, Any]:
    return {
        "alg": 4,
        "fb": 5,
        "rl": 3,
        "ams": 0,
        "pms": 0,
        "lfo": 0,
        "amd": 0,
        "pmd": 0,
        "lfo_wave": 0,
        "slot": 15,
        "ops": [
            {"dt": 0, "mul": 1, "tl": 0, "ks": 0, "ar": 31, "dr": 0, "sr": 0, "rr": 7, "sl": 0, "dt2": 0, "am": 0}
            for _ in range(4)
        ],
    }


def _default_ssg_stub() -> dict[str, Any]:
    return {
        "tone": 1,
        "noise": 0,
        "vol": 12,
        "env": 0,
        "np": 8,
        "al": 0,
        "dd": 0,
        "sr": 0,
        "rr": 0,
        "env_on": 0,
        "env_track": 1,
        "env_semi": 0,
        "env_period": 2048,
        "detune": 0,
        "vib_depth": 0,
        "vib_rate": 50,
        "vib_delay": 0,
    }


def _default_midi_stub() -> dict[str, Any]:
    return {
        "ch": 0,
        "msb": 0,
        "lsb": 0,
        "prg": 0,
        "vol": 100,
        "pan": 64,
        "fam": 0,
        "expression": 127,
        "reverb": 40,
        "chorus": 0,
        "cutoff": 64,
        "reso": 0,
    }


def _default_nes_stub() -> dict[str, Any]:
    return {
        "type": 1,
        "seq_index": [-1, -1, -1, -1, -1],
        "seq_enable": [0, 0, 0, 0, 0],
        "dpcm": [],
        "vrc7_patch": 1,
        "vrc7_custom": "0000000000000000",
        "fds_wave": "0" * 128,
        "fds_mod": "0" * 64,
        "fds_mod_speed_hi": 0,
        "fds_mod_speed_lo": 0,
        "fds_mod_depth": 0,
        "fds_mod_delay": 0,
        "n163_wave_pos": 0,
        "n163_wave_len": 32,
        "n163_vol": 15,
    }


def _total_arrangement_beats(manifest: SessionManifest) -> float:
    beats_per_bar = manifest.time_signature.numerator * (4.0 / manifest.time_signature.denominator)
    if manifest.arrangement:
        total_bars = sum(sec.bars for sec in manifest.arrangement)
        if total_bars > 0:
            return total_bars * beats_per_bar

    for track in manifest.tracks:
        song_path: Path | None = None
        if track.trado is not None and track.trado.song_mode and track.trado.song.is_file():
            song_path = track.trado.song
        elif track.casal is not None and track.casal.song_mode and track.casal.song.is_file():
            song_path = track.casal.song
        if song_path is None:
            continue
        parts = _load_song_parts(song_path)
        if not parts:
            continue
        bars_list = [p.get("bars") for p in parts]
        if all(isinstance(b, int) and not isinstance(b, bool) and b > 0 for b in bars_list):
            return sum(bars_list) * beats_per_bar

    return MORNINGDAW_DEFAULT_BARS * beats_per_bar


def _build_track_devices(
    track: TrackSpec,
    manifest: SessionManifest,
    external: ExternalInstrument | None = None,
) -> tuple[list[tuple[MorningDawPluginSpec, bytes]], tuple[MorningDawPluginSpec, bytes | None] | None]:
    """Build `(pre_instrument_sequencers, instrument)` comp chunks for a single track.

    The musician's own instrument (`external`) has no comp chunk (`None`): it loads with its defaults.
    """
    sequencers: list[tuple[MorningDawPluginSpec, bytes]] = []
    instrument: tuple[MorningDawPluginSpec, bytes | None] | None = None

    if external is not None:
        instrument = (
            MorningDawPluginSpec(
                key="external",
                clap_id=f"vst3:{external.class_id}",
                plugin_name=external.name,
                plugin_vendor=external.vendor,
                is_instrument=True,
            ),
            None,
        )

    if track.trado is not None:
        trado_song_source: Any = (
            apply_trado_arrangement(track.trado.song, manifest.arrangement)
            if manifest.arrangement
            else track.trado.song
        )
        _, blob = build_trado_vstpreset(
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
        _, comp = unpack_vst3_preset_raw(blob)
        sequencers.append((DEFAULT_MORNINGDAW_PLUGINS["trado"], comp))

    if track.casal is not None:
        casal_song_source: Any = (
            apply_casal_arrangement(track.casal.song, manifest.arrangement)
            if manifest.arrangement
            else track.casal.song
        )
        _, blob = build_casal_vstpreset(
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
        _, comp = unpack_vst3_preset_raw(blob)
        sequencers.append((DEFAULT_MORNINGDAW_PLUGINS["casal"], comp))

    if track.reza is not None:
        kit_key = track.reza.kit_key
        if kit_key is None and manifest.key is not None:
            kit_key = manifest.key.root
        _, blob = build_reza_vstpreset(
            track.reza.kit,
            options=RezaBuildOptions(
                kit_key=kit_key,
                tune_scope=track.reza.tune_scope,
                kit_name=track.reza.kit_name,
                midi_channel=track.reza.midi_channel,
            ),
        )
        _, comp = unpack_vst3_preset_raw(blob)
        instrument = (DEFAULT_MORNINGDAW_PLUGINS["reza"], comp)
    elif track.vital is not None:
        _, blob = build_vital_vstpreset(
            track.vital.preset,
            role=track.vital.role or (track.role if track.role != "other" else None),
            allow_factory_casal_author=True,
            stamp_author="Valongo Audio",
        )
        _, comp = unpack_vst3_preset_raw(blob)
        instrument = (DEFAULT_MORNINGDAW_PLUGINS["vital"], comp)
    elif track.surge is not None:
        _, blob = build_surge_vstpreset(
            track.surge.preset,
            role=track.surge.role or (track.role if track.role != "other" else None),
            stamp_author="Valongo Audio",
        )
        _, comp = unpack_vst3_preset_raw(blob)
        instrument = (DEFAULT_MORNINGDAW_PLUGINS["surge"], comp)

    return sequencers, instrument


def _render_mdproject_dict(
    manifest: SessionManifest,
    external: dict[int, ExternalInstrument] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Serialize a `SessionManifest` into a MorningDAW v4 `.mdproject` JSON dict."""
    num_tracks = len(manifest.tracks)
    total_beats = _total_arrangement_beats(manifest)
    total_rows = max(MORNINGDAW_PATTERN_ROWS, int(math.ceil(total_beats * MORNINGDAW_LPB)))
    num_patterns = max(1, int(math.ceil(total_rows / MORNINGDAW_PATTERN_ROWS)))

    section_markers = _collect_section_markers(manifest)
    markers = [
        {
            "start": float(m_beats * MORNINGDAW_LPB),
            "name": m_name,
            "color": _hex_to_abgr(m_color),
        }
        for m_name, m_beats, m_color in section_markers
    ]

    track_ids = list(range(1, num_tracks + 1))
    track_kinds = [7] * num_tracks
    track_inst: list[int] = []
    track_instrument_empty: list[bool] = []
    track_mix: list[dict[str, Any]] = []
    track_dsp: list[list[dict[str, Any]]] = []
    track_instrument_dev: list[dict[str, Any]] = []
    instruments: list[dict[str, Any]] = []
    plugin_state_labels: list[str] = []

    next_dev_id = 1
    per_track_built = [
        _build_track_devices(track, manifest, (external or {}).get(i))
        for i, track in enumerate(manifest.tracks)
    ]

    # Allocate DSP device IDs first, then instrument device IDs (matching MorningDAW's layout).
    for track, (sequencers, _) in zip(manifest.tracks, per_track_built):
        dsp_list: list[dict[str, Any]] = []
        for spec, comp_chunk in sequencers:
            dsp_list.append(
                {
                    "kind": 6,
                    "id": next_dev_id,
                    "on": 1,
                    "name": spec.plugin_name,
                    "params": [0.0] * MORNINGDAW_PARAM_SLOTS,
                    "mix_v": 1,
                    "clap_id": spec.clap_id,
                    "plugin_name": spec.plugin_name,
                    "plugin_vendor": spec.plugin_vendor,
                    "clap_state": pack_morningdaw_rdv3_state(comp_chunk),
                    "inst_side": 1,
                }
            )
            next_dev_id += 1
            plugin_state_labels.append(f"{track.name}:{spec.key}")
        track_dsp.append(dsp_list)

    for track, (_, instrument) in zip(manifest.tracks, per_track_built):
        track_mix.append(
            {
                "gain": float(track.volume),
                "pan": _morningdaw_pan(track.pan),
                "note_cols": 1,
                "color": _hex_to_abgr(track.color),
                "background_blend": 0.0,
                "mute": 1 if track.mute else 0,
                "solo": 1 if track.solo else 0,
                "audio_in_track": -1,
                "audio_out_track": -1,
                "audio_in_pre": False,
                "audio_out_pre": False,
                "sends": [],
                "arm": 0,
                "in": 0,
                "in_stereo": 1,
                "monitor": 1,
                "rec_source": 1,
                "name": track.name,
            }
        )

        if instrument is not None:
            spec, comp_chunk = instrument
            instrument_entry = (
                {
                    "name": spec.plugin_name,
                    "kind": 7,
                    "opm": _default_opm_stub(),
                    "ssg": _default_ssg_stub(),
                    "midi": _default_midi_stub(),
                    "adpcm_level": 6,
                    "adpcm_pan": 3,
                    "nes": _default_nes_stub(),
                    "clap_id": spec.clap_id,
                    "plugin_name": spec.plugin_name,
                    "plugin_vendor": spec.plugin_vendor,
                    "clap_state": pack_morningdaw_rdv3_state(comp_chunk or b""),
                    "effects": [],
                }
            )
            if comp_chunk is None:
                del instrument_entry["clap_state"]  # the musician's own plugin: no Pazo state
            instruments.append(instrument_entry)
            track_inst.append(len(instruments))
            track_instrument_empty.append(False)
            track_instrument_dev.append(
                {
                    "kind": 11,
                    "id": next_dev_id,
                    "on": 1,
                    "name": spec.plugin_name,
                    "params": [0.0] * MORNINGDAW_PARAM_SLOTS,
                    "mix_v": 1,
                    "clap_id": spec.clap_id,
                    "plugin_name": spec.plugin_name,
                    "plugin_vendor": spec.plugin_vendor,
                }
            )
            next_dev_id += 1
            plugin_state_labels.append(f"{track.name}:{spec.key}")
        else:
            track_inst.append(0)
            track_instrument_empty.append(True)
            track_instrument_dev.append(
                {
                    "kind": 11,
                    "id": next_dev_id,
                    "on": 1,
                    "name": "Instrument",
                    "params": [0.0] * MORNINGDAW_PARAM_SLOTS,
                    "mix_v": 1,
                }
            )
            next_dev_id += 1

    tempo_val: int | float = (
        int(manifest.tempo) if float(manifest.tempo).is_integer() else float(manifest.tempo)
    )
    key_pc = manifest.key.pitch_class if manifest.key is not None else 0
    scale_name = _morningdaw_scale_name(manifest.key.scale) if manifest.key is not None else "Minor"

    song: dict[str, Any] = {
        "title": manifest.title,
        "author": manifest.author or "Valongo Audio",
        "notes": manifest.comment or "",
        "target": "studio",
        "bpm": tempo_val,
        "lpb": MORNINGDAW_LPB,
        "key": key_pc,
        "scale": scale_name,
        "it_timing": False,
        "it_speed": 6,
        "it_tempo": 125,
        "rows": MORNINGDAW_PATTERN_ROWS,
        "tracks": num_tracks,
        "mdx_timer": 0,
        "mdx_timer_b": 200,
        "mdx_clocks_per_row": 12,
        "mdx_play_rows": 0,
        "mdx_play_clocks": 0,
        "mdx_loop_start": 0,
        "mdx_loop_end": 0,
        "mdx_loop_jumps": 0,
        "mdx_fade_clocks": 0,
        "mdx_fade_mute_clocks": 0,
        "mdx_fade_speed": 0,
        "mdx_loop_expanded": 0,
        "mix_gain": float(manifest.master.volume),
        "pcm_bus_gain": 1.0,
        "track_kinds": track_kinds,
        "track_inst": track_inst,
        "track_instrument_empty": track_instrument_empty,
        "markers": markers,
        "playhead": 0,
        "video": {
            "fps": 24.0,
            "offset": 0.0,
            "streamer_seconds": 2.0,
            "make_way": False,
            "proximity": 60.0,
            "delay": 0.35,
            "cooldown": 1.5,
            "assets": [],
            "clips": [],
            "cues": [],
        },
        "arr_automation": [],
        "arr_clips": [],
        "order": list(range(num_patterns)),
        "studio_patterns": [],
        "track_ids": track_ids,
        "pattern_lanes": [False] * num_tracks,
        "track_heights": [68.0] * num_tracks,
        "lane_height": 68.0,
        "master_height": 50.0,
        "arr_zoom": 0.15,
        "arr_scroll_row": 0.0,
        "piano_zoom_x": 1.5,
        "piano_zoom_y": 24.0,
        "master_track": 1024,
        "track_docks": 1,
        "next_studio_pattern_id": 1,
        "next_track_id": num_tracks + 1,
        "next_audio_uid": 1,
        "patterns": [{"rows": MORNINGDAW_PATTERN_ROWS, "cells": []} for _ in range(num_patterns)],
        "instruments": instruments,
        "track_mix": track_mix,
        "track_dsp": track_dsp,
        "track_instrument_dev": track_instrument_dev,
    }

    doc: dict[str, Any] = {
        "format": MORNINGDAW_FORMAT,
        "version": MORNINGDAW_VERSION,
        "active_song": 0,
        "songs": [song],
        "saved_with": MORNINGDAW_SAVED_WITH,
    }
    return doc, plugin_state_labels


def _scene_names(names: list[str]) -> list[str]:
    """Suffix repeated section names with ` 2`, ` 3`, ..."""
    used: set[str] = set()
    result = []
    for name in names:
        candidate, n = name, 1
        while candidate in used:
            n += 1
            candidate = f"{name} {n}"
        used.add(candidate)
        result.append(candidate)
    return result


def _add_scenes(
    doc: dict[str, Any],
    manifest: SessionManifest,
    sections: list[tuple[str, int]],
    midi: MidiStage,
) -> list[str]:
    """Turn a `linear` document into the `scenes` layout, in place. Returns warnings."""
    song = doc["songs"][0]
    signature = manifest.time_signature
    warnings = list(midi.warnings)

    # Per track: (notes, ticks per bar, ticks per row) at that file's own PPQ.
    sources: dict[int, tuple[list[Note], int, float]] = {}
    for track in midi.tracks:
        if track.path is None:
            continue
        smf = read_smf(track.path)
        events = smf.events()
        end_tick = max((t.end_tick for t in smf.tracks), default=0)
        sources[track.index - 1] = (
            [Note(n.start, n.length, n.note, n.vel) for n in notes_from_events(events, end_tick)],
            ticks_per_bar(manifest, smf.ppq),
            smf.ppq / MORNINGDAW_LPB,
        )
        if any(
            e.kind == PITCH_BEND or (e.kind == CONTROL_CHANGE and e.data1 in CHASED_CONTROLLERS)
            for e in events
        ):
            warnings.append(
                f"cc_dropped: track '{track.name}': CC 1/74/64 and pitch bend are not written to scene clips."
            )

    stage: list[dict[str, Any]] = []
    dropped = [0] * len(manifest.tracks)
    start_bar = 0
    for name, (_, bars) in zip(_scene_names([s[0] for s in sections]), sections):
        rows = math.ceil(bars * signature.numerator * 16 / signature.denominator)
        cells: list[dict[str, Any]] = []
        clips: list[dict[str, Any]] = []
        for col, (notes, bar_ticks, row_ticks) in sorted(sources.items()):
            window = slice_notes(notes, start_bar * bar_ticks, (start_bar + bars) * bar_ticks)
            if not window:
                continue
            track_cells, lost = notes_to_cells(window, col, song["track_inst"][col], row_ticks)
            dropped[col] += lost
            cells += track_cells
            clips.append(
                {
                    "track_id": song["track_ids"][col],
                    "rows": rows,
                    "name": f"{manifest.tracks[col].name} · {name}",
                }
            )
        if not clips:
            warnings.append(f"silent_section: scene '{name}' has no notes.")
        stage.append({"name": name, "pattern": len(song["patterns"]), "clips": clips})
        song["patterns"].append({"rows": rows, "cells": cells})
        start_bar += bars

    for col, count in enumerate(dropped):
        if count:
            warnings.append(
                f"columns_full: track '{manifest.tracks[col].name}': {count} note(s) over 16 at once were dropped."
            )

    song["stage"] = stage
    for dsp_list in song["track_dsp"]:
        for device in dsp_list:
            device["on"] = 0  # Trado/Casal bypassed: the clips play their notes
    return warnings


def _add_timeline_clips(doc: dict[str, Any], manifest: SessionManifest) -> list[str]:
    """Write `midi_clips` as timeline cells gated by `arr_clips` (linear layout, SPEC 10.9.6)."""
    song = doc["songs"][0]
    pattern_rows = song["rows"]
    row_ticks = _CLIP_PPQ / MORNINGDAW_LPB
    warnings: list[str] = []
    placed: list[dict[str, Any]] = []
    last_row = 0

    for col, track in enumerate(manifest.tracks):
        if not track.midi_clips:
            continue
        notes: list[Note] = []
        for clip in track.midi_clips:
            start_row = math.floor(clip.time * MORNINGDAW_LPB)
            end_row = max(start_row + 1, math.ceil((clip.time + clip.duration) * MORNINGDAW_LPB))
            song["arr_clips"].append(
                {"t": col, "start": start_row, "len": end_row - start_row, "name": clip.name}
            )
            last_row = max(last_row, end_row)
            clip_end = (clip.time + clip.duration) * _CLIP_PPQ
            for note in clip.notes:
                start = (clip.time + note.time) * _CLIP_PPQ
                if start >= clip_end:
                    continue
                length = min(note.duration * _CLIP_PPQ, clip_end - start)
                velocity = max(1, min(127, round(note.velocity * 127)))
                notes.append(Note(start, length, note.key, velocity))
        # One pass over the whole track keeps a held note in its column across patterns.
        cells, lost = notes_to_cells(notes, col, song["track_inst"][col], row_ticks)
        if lost:
            warnings.append(
                f"columns_full: track '{track.name}': {lost} note(s) over 16 at once were dropped."
            )
        placed += cells
        last_row = max([last_row] + [c["r"] + 1 for c in cells])

    while len(song["patterns"]) * pattern_rows < last_row:
        song["order"].append(len(song["patterns"]))
        song["patterns"].append({"rows": pattern_rows, "cells": []})
    for cell in placed:
        index, cell["r"] = divmod(cell["r"], pattern_rows)
        song["patterns"][index]["cells"].append(cell)
    return warnings


def _validate_timeline(song: dict[str, Any], errors: list[str]) -> None:
    """Check `arr_clips` and the cells of the timeline (`order`) patterns (SPEC 10.9.6)."""
    arr_clips = song.get("arr_clips", [])
    if not isinstance(arr_clips, list):
        errors.append("songs[0].arr_clips must be a list")
        return
    patterns, order, track_ids, track_inst = (
        value if isinstance(value, list) else []
        for value in (song.get(k) for k in ("patterns", "order", "track_ids", "track_inst"))
    )
    gated: set[int] = set()
    for idx, clip in enumerate(arr_clips):
        label = f"songs[0].arr_clips[{idx}]"
        if not isinstance(clip, dict):
            errors.append(f"{label} must be a JSON object")
            continue
        t, start, length = clip.get("t"), clip.get("start"), clip.get("len")
        if not _is_int(t) or not (0 <= t < len(track_ids)):
            errors.append(f"{label}: 't'={t!r} out of range for {len(track_ids)} tracks")
            continue
        if not _is_int(start) or start < 0 or not _is_int(length) or length <= 0:
            errors.append(f"{label}: needs integer 'start' >= 0 and 'len' > 0 (got {start!r}, {length!r})")
            continue
        gated.add(track_ids[t])

    for index in dict.fromkeys(i for i in order if _is_int(i) and 0 <= i < len(patterns)):
        pattern = patterns[index]
        if not isinstance(pattern, dict) or not _is_int(pattern.get("rows")):
            continue
        cells = pattern.get("cells", [])
        if not isinstance(cells, list):
            errors.append(f"patterns[{index}].cells must be a list")
            continue
        rows = {track_id: pattern["rows"] for track_id in gated}
        for cell_idx, cell in enumerate(cells):
            _validate_scene_cell(
                f"patterns[{index}].cells[{cell_idx}]",
                cell,
                rows,
                track_ids,
                track_inst,
                errors,
                missing="has no arr_clips entry",
            )


def _validate_clap_state_entry(
    label: str,
    clap_id: Any,
    clap_state: Any,
    errors: list[str],
) -> None:
    if not isinstance(clap_id, str) or not clap_id.strip():
        errors.append(f"{label}: missing non-empty 'clap_id'")
        return
    if clap_state is None:
        m0 = _VST3_CLAP_ID_RE.match(clap_id.strip())
        if m0 and m0.group(1).upper() not in _EXPECTED_COMP_PREFIXES:
            return  # the musician's own instrument: referenced without a state
    if not isinstance(clap_state, str) or not clap_state.strip():
        errors.append(f"{label}: missing non-empty 'clap_state'")
        return

    m = _VST3_CLAP_ID_RE.match(clap_id.strip())
    if m:
        class_id = m.group(1).upper()
        try:
            comp_chunk, _ctrl_chunk = unpack_morningdaw_rdv3_state(clap_state)
        except ValueError as exc:
            errors.append(f"{label}: {exc}")
            return
        expected_prefixes = _EXPECTED_COMP_PREFIXES.get(class_id, _ALL_VALID_COMP_PREFIXES)
        if not any(comp_chunk.startswith(pfx) for pfx in expected_prefixes):
            errors.append(
                f"{label}: invalid inner comp_chunk header {comp_chunk[:16]!r} for vst3:{class_id}"
            )
    else:
        try:
            decoded = base64.b64decode("".join(clap_state.split()), validate=True)
            if not decoded:
                errors.append(f"{label}: decoded CLAP state is empty")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: invalid base64 clap_state: {exc}")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_scene_cell(
    label: str,
    cell: Any,
    clip_rows: dict[int, int],
    track_ids: list[Any],
    track_inst: list[Any],
    errors: list[str],
    missing: str = "has no clip in this scene",
) -> None:
    if not isinstance(cell, dict):
        errors.append(f"{label} must be a JSON object")
        return

    t = cell.get("t")
    if not _is_int(t) or not (0 <= t < min(len(track_ids), len(track_inst))):
        errors.append(f"{label}: 't'={t!r} out of range for {len(track_ids)} tracks")
        return
    rows = clip_rows.get(track_ids[t])
    if rows is None:
        errors.append(f"{label}: track_id {track_ids[t]!r} {missing}")
        return

    if cell.get("inst") != track_inst[t]:
        errors.append(f"{label}: 'inst'={cell.get('inst')!r} does not match track_inst[{t}]={track_inst[t]!r}")
    r = cell.get("r")
    if not _is_int(r) or not (0 <= r < rows):
        errors.append(f"{label}: 'r'={r!r} outside the clip's {rows} rows")

    for key in NOTE_KEYS:
        if key in cell:
            value = cell[key]
            if not _is_int(value) or not (NOTE_OFFSET <= value <= 127 + NOTE_OFFSET):
                errors.append(f"{label}: {key!r}={value!r} outside 2..129")

    timing = cell.get("tm", [])
    if not isinstance(timing, list):
        errors.append(f"{label}: 'tm' must be a list")
        return
    for entry in timing:
        if not isinstance(entry, list) or len(entry) != 4 or not all(_is_int(v) for v in entry):
            errors.append(f"{label}: 'tm' entry {entry!r} must be [col, nudge, gate, vel]")
            continue
        col, nudge, gate, vel = entry
        if not (0 <= col < len(NOTE_KEYS)) or NOTE_KEYS[col] not in cell:
            errors.append(f"{label}: 'tm' col {col} names no note in the cell")
        if not (0 <= nudge < NUDGE_PER_ROW):
            errors.append(f"{label}: 'tm' nudge {nudge} outside 0..{NUDGE_PER_ROW - 1}")
        if gate < 1:
            errors.append(f"{label}: 'tm' gate {gate} must be at least 1")
        if not (1 <= vel <= 127):
            errors.append(f"{label}: 'tm' vel {vel} outside 1..127")


def _validate_stage(song: dict[str, Any], errors: list[str]) -> None:
    """Check the scenes (`stage`) and the cells of their patterns (SPEC §10.9.4)."""
    stage = song.get("stage")
    if stage is None:
        return
    if not isinstance(stage, list):
        errors.append("songs[0].stage must be a list")
        return

    patterns, order, track_ids, track_inst = (
        value if isinstance(value, list) else []
        for value in (song.get(k) for k in ("patterns", "order", "track_ids", "track_inst"))
    )
    used: set[int] = set()

    for s_idx, scene in enumerate(stage):
        label = f"stage[{s_idx}]"
        if not isinstance(scene, dict):
            errors.append(f"{label} must be a JSON object")
            continue

        pat_idx = scene.get("pattern")
        if not _is_int(pat_idx) or not (0 <= pat_idx < len(patterns)):
            errors.append(f"{label}.pattern={pat_idx!r} out of range for {len(patterns)} patterns")
            continue
        if pat_idx in used:
            errors.append(f"{label}.pattern={pat_idx} is already used by another scene")
        used.add(pat_idx)
        if pat_idx in order:
            errors.append(f"{label}.pattern={pat_idx} must not appear in 'order'")

        pattern = patterns[pat_idx]
        if not isinstance(pattern, dict) or not _is_int(pattern.get("rows")):
            errors.append(f"patterns[{pat_idx}] must be an object with integer 'rows'")
            continue
        clips = scene.get("clips")
        if not isinstance(clips, list):
            errors.append(f"{label}.clips must be a list")
            continue

        clip_rows: dict[int, int] = {}
        for c_idx, clip in enumerate(clips):
            clip_label = f"{label}.clips[{c_idx}]"
            if not isinstance(clip, dict):
                errors.append(f"{clip_label} must be a JSON object")
                continue
            track_id = clip.get("track_id")
            if not _is_int(track_id) or track_id not in track_ids:
                errors.append(f"{clip_label}.track_id={track_id!r} is not in 'track_ids'")
                continue
            if track_id in clip_rows:
                errors.append(f"{clip_label}.track_id={track_id} has two clips in this scene")
                continue
            rows = clip.get("rows")
            if not _is_int(rows) or not (0 < rows <= pattern["rows"]):
                errors.append(f"{clip_label}.rows={rows!r} outside 1..{pattern['rows']}")
                rows = pattern["rows"]
            clip_rows[track_id] = rows

        cells = pattern.get("cells")
        if not isinstance(cells, list):
            errors.append(f"patterns[{pat_idx}].cells must be a list")
            continue
        for cell_idx, cell in enumerate(cells):
            _validate_scene_cell(
                f"patterns[{pat_idx}].cells[{cell_idx}]",
                cell,
                clip_rows,
                track_ids,
                track_inst,
                errors,
            )


def validate_morningdaw_project(path: str | Path) -> list[str]:
    """Validate a MorningDAW `.mdproject` v4 JSON file for structure, arrays, and RDV3 states."""
    errors: list[str] = []
    p = Path(path).expanduser()
    if not p.is_file():
        return [f"MorningDAW project file not found: {p}"]

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"Failed to parse MorningDAW .mdproject JSON: {exc}"]

    if not isinstance(data, dict):
        return ["Root of .mdproject must be a JSON object"]

    if data.get("format") != MORNINGDAW_FORMAT:
        errors.append(f"Invalid format {data.get('format')!r} (expected {MORNINGDAW_FORMAT!r})")
    if data.get("version") != MORNINGDAW_VERSION:
        errors.append(f"Invalid version {data.get('version')!r} (expected {MORNINGDAW_VERSION})")

    songs = data.get("songs")
    if not isinstance(songs, list) or not songs:
        errors.append("Missing non-empty 'songs' array")
        return errors

    song = songs[0]
    if not isinstance(song, dict):
        errors.append("songs[0] must be a JSON object")
        return errors

    bpm = song.get("bpm")
    if not isinstance(bpm, (int, float)) or isinstance(bpm, bool) or bpm <= 0:
        errors.append(f"songs[0].bpm must be a positive number (got {bpm!r})")

    lpb = song.get("lpb")
    if not isinstance(lpb, int) or isinstance(lpb, bool) or lpb <= 0:
        errors.append(f"songs[0].lpb must be a positive integer (got {lpb!r})")

    num_tracks = song.get("tracks")
    if not isinstance(num_tracks, int) or isinstance(num_tracks, bool) or num_tracks < 1:
        errors.append(f"songs[0].tracks must be a positive integer (got {num_tracks!r})")
        return errors

    per_track_arrays = (
        "track_ids",
        "track_kinds",
        "track_inst",
        "track_instrument_empty",
        "track_mix",
        "track_dsp",
        "track_instrument_dev",
    )
    for arr_name in per_track_arrays:
        arr = song.get(arr_name)
        if not isinstance(arr, list) or len(arr) != num_tracks:
            actual = len(arr) if isinstance(arr, list) else type(arr).__name__
            errors.append(f"songs[0].{arr_name} must be a list of length {num_tracks} (got {actual})")

    patterns = song.get("patterns")
    order = song.get("order")
    if not isinstance(patterns, list) or not patterns:
        errors.append("songs[0].patterns must be a non-empty list")
    if not isinstance(order, list) or not order:
        errors.append("songs[0].order must be a non-empty list")
    elif isinstance(patterns, list):
        for idx, pat_idx in enumerate(order):
            if not isinstance(pat_idx, int) or not (0 <= pat_idx < len(patterns)):
                errors.append(f"songs[0].order[{idx}]={pat_idx!r} out of range for {len(patterns)} patterns")

    instruments = song.get("instruments")
    if not isinstance(instruments, list):
        errors.append("songs[0].instruments must be a list")
        instruments = []

    for i, inst in enumerate(instruments):
        if not isinstance(inst, dict):
            errors.append(f"instruments[{i}] must be a JSON object")
            continue
        if inst.get("kind") == 7:
            _validate_clap_state_entry(
                f"instruments[{i}] ({inst.get('name', '?')})",
                inst.get("clap_id"),
                inst.get("clap_state"),
                errors,
            )

    track_inst = song.get("track_inst")
    if isinstance(track_inst, list) and len(track_inst) == num_tracks:
        for t_idx, inst_1based in enumerate(track_inst):
            if not isinstance(inst_1based, int) or inst_1based < 0 or inst_1based > len(instruments):
                errors.append(
                    f"track_inst[{t_idx}]={inst_1based!r} out of range 0..{len(instruments)}"
                )

    _validate_stage(song, errors)
    _validate_timeline(song, errors)

    # With scenes the clips play the notes, so the sequencers must be bypassed.
    sequencer_on = 0 if song.get("stage") else 1

    track_dsp = song.get("track_dsp")
    if isinstance(track_dsp, list) and len(track_dsp) == num_tracks:
        for t_idx, dsp_list in enumerate(track_dsp):
            if not isinstance(dsp_list, list):
                errors.append(f"track_dsp[{t_idx}] must be a list")
                continue
            for d_idx, dev in enumerate(dsp_list):
                if not isinstance(dev, dict):
                    errors.append(f"track_dsp[{t_idx}][{d_idx}] must be a JSON object")
                    continue
                if dev.get("kind") == 6:
                    _validate_clap_state_entry(
                        f"track_dsp[{t_idx}][{d_idx}] ({dev.get('name', '?')})",
                        dev.get("clap_id"),
                        dev.get("clap_state"),
                        errors,
                    )
                    clap_id = str(dev.get("clap_id") or "")
                    if clap_id in (f"vst3:{TRADO_VST3_ID}", f"vst3:{CASAL_VST3_ID}"):
                        if dev.get("inst_side") != 1:
                            errors.append(
                                f"track_dsp[{t_idx}][{d_idx}] ({dev.get('name', '?')}): "
                                f"expected inst_side=1 for pre-instrument MIDI sequencer (got {dev.get('inst_side')!r})"
                            )
                        if dev.get("on") != sequencer_on:
                            state = "active" if sequencer_on else "bypassed (scenes)"
                            errors.append(
                                f"track_dsp[{t_idx}][{d_idx}] ({dev.get('name', '?')}): "
                                f"expected on={sequencer_on} for {state} sequencer (got {dev.get('on')!r})"
                            )

    return errors


def build_morningdaw_project(
    manifest_or_path: SessionManifest | str | Path,
    output_path: str | Path | None = None,
    *,
    sync_presets: bool = True,
    sync_vstpresets: bool = False,
    layout: str = "linear",
) -> BuildResult:
    """Compile a Pazo `SessionManifest` (or manifest path) into a validated MorningDAW `.mdproject`.

    `layout="scenes"` also writes `midi/` beside the project and one scene per section.
    """
    if layout not in MORNINGDAW_LAYOUTS:
        raise MorningDawBuildError("usage", f"Unknown layout {layout!r}; use linear or scenes.", 2)
    if isinstance(manifest_or_path, SessionManifest):
        spec = manifest_or_path
        manifest_dir = spec.base_dir or Path.cwd()
    else:
        mpath = Path(manifest_or_path).expanduser().resolve()
        spec = load_manifest(mpath, validate_paths=True)
        manifest_dir = mpath.parent

    if output_path is None:
        out = (manifest_dir / f"{_slugify(spec.title)}.mdproject").resolve()
    else:
        out = Path(output_path).expanduser().resolve()

    external, external_warnings = resolve_track_instruments(spec)
    doc, plugin_state_labels = _render_mdproject_dict(spec, external)
    # `linear` writes `midi_clips` on the timeline; `scenes` writes them through the bundle.
    scene_warnings: list[str] = _add_timeline_clips(doc, spec) if layout == "linear" else []
    if layout == "scenes":
        sections = _collect_sections(spec)
        if not sections:
            raise MorningDawBuildError(
                "no_sections",
                "The scenes layout needs an 'arrangement' or Song Mode parts with 'bars'.",
            )
        try:
            midi = render_session_midi(spec, out.parent, require_all=True, write_report=False)
        except BundleError as exc:
            raise MorningDawBuildError(exc.code, str(exc), exc.exit_code) from exc
        scene_warnings = _add_scenes(doc, spec, sections, midi)

    json_text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_suffix(out.suffix + ".tmp")
    tmp_out.write_text(json_text, encoding="utf-8")

    errors = validate_morningdaw_project(tmp_out)
    if errors:
        tmp_out.unlink(missing_ok=True)
        raise MorningDawValidationError(errors)

    tmp_out.replace(out)

    synced: tuple[Path, ...] = ()
    sync_warnings: tuple[str, ...] = ()
    if sync_presets or sync_vstpresets:
        prepared = prepare_session_presets(spec, include_vstpresets=sync_vstpresets)
        synced = prepared.written_files
        sync_warnings = prepared.warnings

    warnings = (
        tuple(inspect_manifest_warnings(spec))
        + tuple(scene_warnings)
        + tuple(external_warnings)
        + sync_warnings
    )

    return BuildResult(
        output_path=out,
        daw="morningdaw",
        track_count=len(spec.tracks),
        plugin_states=tuple(plugin_state_labels),
        synced_files=synced,
        warnings=warnings,
        **report_fields(
            spec,
            f"MorningDAW project ({layout})",
            out,
            warnings,
            scenes=layout == "scenes",
            external={i: e.name for i, e in external.items()},
        ),
    )
