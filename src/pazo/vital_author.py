"""Original pure-Python Vital (.vital) preset authoring, editing, and inspection.

Synthesizes 100 % original Vital 1.x/1.6.4 presets from mathematical or author-defined
wavetables with zero third-party preset or wavetable dependencies. The sound is entirely
the author's choice: roles only set how the instrument plays (polyphony, legato,
velocity) and the validator only checks integration (builders/vital_state.py).
"""

from __future__ import annotations

import base64
import copy
import difflib
import json
import math
import random
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .builders.vital_params import VITAL_PARAM_NAMES
from .paths import refuse_to_replace
from .vital_parameter_catalog import PUBLIC_PARAMETER_FACTS
from .builders.vital_state import (
    BRAND_RE,
    MACRO_SLOTS,
    OSC_DESTINATIONS,
    VitalValidationError,
    extract_active_modulations,
    infer_vital_role,
    is_named_macro,
    normalize_vital_role,
    validate_vital_preset,
    vital_preset_warnings,
)

WAVETABLE_SAMPLES = 2048
MAX_MOD_SLOTS = 64
VITAL_VOLUME_ZERO_DB_OFFSET = 80.0
VITAL_VOLUME_MAX = 7760.0

ROLE_STYLE_LABELS: dict[str, str] = {
    "bass": "Bass",
    "chords": "Keys",
    "arpeggio": "Sequence",
    "melody": "Lead",
    "pad": "Pad",
}

VITAL_UI_STANDARD: dict[str, Any] = {
    "principle": (
        "Every parameter is open. Pick the sound source, routing, filters, envelopes, LFOs and FX "
        "that fit the brief; nothing below prescribes a timbre."
    ),
    "macros": {
        "macro1..macro4": "None to four, for what a user would want to turn: route macro_control_N and name it in macro_names. They rest at 0 unless you set macro_control_N",
    },
    "midi": {
        "mod_wheel": "CC 1, the first lane of Casal's vital profile: any destination",
        "slide": "CC 74, the second lane of Casal's vital profile: any destination",
        "velocity": "Any destination, besides velocity_track (level)",
        "pitch_bend_range": "2 by default; with another value, give the Casal track the same range",
    },
    "oscillators": {
        "sources": "osc_1..osc_3 (any wavetable: built-in names or custom frames) plus sample_on (looped white noise)",
        "warp": "osc_N_distortion_type: 0 None, 1 Sync, 2 Formant, 3 Quantize, 4 Bend, 5 Squeeze, 6 Pulse, "
        "7/8 FM <- other osc, 9 FM <- sample, 10/11 RM <- other osc, 12 RM <- sample",
        "spectral_morph": "osc_N_spectral_morph_type: 0 None, 1 Vocode, 2 Formant Scale, 3 Harmonic Stretch, "
        "4 Inharmonic Stretch, 5 Smear, 6 Random Amplitudes, 7 Low Pass, 8 High Pass, 9 Phase Disperse, "
        "10 Shepard Tone, 11 Spectral Time Skew",
        "stack": "osc_N_stack_style: 0 Unison, 1-2 Center Drop, 3-4 Octave, 5-6 Power Chord, 7 Major, 8 Minor, "
        "9 Harmonics, 10 Odd Harmonics",
        "destinations": ", ".join(f"{i}={name}" for i, name in enumerate(OSC_DESTINATIONS)),
    },
    "filters": {
        "filter_1/filter_2": "Optional. Models 0 Analog, 1 Dirty, 2 Ladder, 3 Digital, 4 Diode, 5 Formant, "
        "6 Comb, 7 Phaser; filter_N_blend 0 LP .. 1 BP .. 2 HP",
    },
    "envelopes": {"env_1": "Hard-wired to amplitude", "env_2..env_6": "Free modulation sources"},
    "lfos": {"lfo_1..lfo_8, random_1..random_4": "Free modulation sources (shape, sync, rate and target are yours). LFOs 1-3 start as a sine and 4-8 as a triangle; lfo_shapes={'lfo_1': 'sine'|'triangle'|'square'|'saw_up'|'saw_down' | {'steps': [levels 0..1]} | {'points': [[x, y], ...], 'curves': [...], 'smooth': bool}}"},
}


# ---------------------------------------------------------------------------
# Display-unit <-> Vital raw parameter conversions
# ---------------------------------------------------------------------------


def hz_to_semitones(hz: float) -> float:
    """Convert frequency in Hz to Vital MIDI semitones (8.0..136.0)."""
    clamped = max(12.0, min(22000.0, float(hz)))
    return max(8.0, min(136.0, 69.0 + 12.0 * math.log2(clamped / 440.0)))


def semitones_to_hz(semitones: float) -> float:
    """Convert Vital MIDI semitones to frequency in Hz."""
    return 440.0 * (2.0 ** ((float(semitones) - 69.0) / 12.0))


def seconds_to_env_raw(seconds: float) -> float:
    """Convert envelope time in seconds to Vital's fourth-root scale."""
    clamped = max(0.0, min(32.0, float(seconds)))
    return clamped ** 0.25


def env_raw_to_seconds(raw: float) -> float:
    """Convert Vital fourth-root envelope time to seconds."""
    return max(0.0, float(raw)) ** 4


def seconds_to_log2(seconds: float, *, lo: float = -10.0, hi: float = 6.0) -> float:
    """Convert duration in seconds to Vital log2(seconds) (portamento/reverb decay)."""
    sec = float(seconds)
    if sec <= 0.0:
        return lo
    return max(lo, min(hi, math.log2(sec)))


def log2_to_seconds(raw: float) -> float:
    """Convert Vital log2(seconds) to seconds."""
    return 2.0 ** float(raw)


def hz_to_log2(hz: float, *, lo: float = -7.0, hi: float = 9.0) -> float:
    """Convert LFO frequency in Hz to Vital log2(Hz)."""
    clamped = max(2.0 ** lo, float(hz))
    return max(lo, min(hi, math.log2(clamped)))


def log2_to_hz(raw: float) -> float:
    """Convert Vital log2(Hz) to Hz."""
    return 2.0 ** float(raw)


def db_to_vital_volume(db: float) -> float:
    """Convert master gain in dB (-80..+8 dB) to Vital internal volume ((db + 80)^2)."""
    val = float(db)
    if val <= -VITAL_VOLUME_ZERO_DB_OFFSET:
        return 0.0
    return max(0.0, min(VITAL_VOLUME_MAX, (val + VITAL_VOLUME_ZERO_DB_OFFSET) ** 2))


def vital_volume_to_db(raw: float) -> float:
    """Convert Vital internal volume to dB (sqrt(raw) - 80; 6400 = 0 dB, 5476 = -6 dB)."""
    val = max(0.0, float(raw))
    return math.sqrt(val) - VITAL_VOLUME_ZERO_DB_OFFSET


def pct_to_unit(pct: float) -> float:
    """Convert percentage (0..100) to normalized 0..1."""
    return max(0.0, min(1.0, float(pct) / 100.0))


def unit_to_pct(raw: float) -> float:
    """Convert normalized 0..1 to percentage (0..100)."""
    return float(raw) * 100.0


@dataclass(frozen=True)
class ParamSpec:
    key: str
    unit: str  # "hz", "env_s", "log2_s", "log2_hz", "volume_db", "pct", "db", "st", "raw", "bool", "int"
    min_raw: float
    max_raw: float
    desc: str


# Curated key musical parameters with display-unit metadata; all other Vital keys pass through raw.
KEY_PARAMS: tuple[ParamSpec, ...] = (
    ParamSpec("volume", "volume_db", 0.0, VITAL_VOLUME_MAX, "Master output level"),
    ParamSpec("polyphony", "int", 1.0, 32.0, "Max voice polyphony"),
    ParamSpec("pitch_bend_range", "int", 0.0, 48.0, "Pitch bend range in semitones; the Casal track needs the same one"),
    ParamSpec("legato", "bool", 0.0, 1.0, "Mono legato mode"),
    ParamSpec("portamento_force", "int", 0.0, 1.0, "0=Legato only, 1=Always glide"),
    ParamSpec("portamento_time", "log2_s", -10.0, 2.0, "Glide time (-10=off)"),
    ParamSpec("velocity_track", "pct", 0.0, 1.0, "VCA velocity sensitivity"),
    ParamSpec("oversampling", "int", 0.0, 3.0, "0=1x, 1=2x, 2=4x, 3=8x; multiplies the CPU cost"),
    ParamSpec("sample_on", "bool", 0.0, 1.0, "Sample/noise oscillator enable"),
    # Oscillators 1-3
    ParamSpec("osc_1_on", "bool", 0.0, 1.0, "Osc 1 enable"),
    ParamSpec("osc_1_level", "pct", 0.0, 1.0, "Osc 1 output level"),
    ParamSpec("osc_1_transpose", "st", -48.0, 48.0, "Osc 1 transpose in semitones"),
    ParamSpec("osc_1_tune", "raw", -1.0, 1.0, "Osc 1 fine tune in semitones"),
    ParamSpec("osc_1_unison_voices", "int", 1.0, 16.0, "Osc 1 unison voices"),
    ParamSpec("osc_1_unison_detune", "raw", 0.0, 10.0, "Osc 1 unison detune"),
    ParamSpec("osc_1_stereo_spread", "pct", 0.0, 1.0, "Osc 1 stereo spread"),
    ParamSpec("osc_1_wave_frame", "raw", 0.0, 256.0, "Osc 1 wavetable position"),
    ParamSpec("osc_1_destination", "int", 0.0, 13.0, "Osc 1 routing (0=F1, 1=F2, 2=F1+2, 3=Effects, 4=Direct Out, 5..13=single FX)"),
    ParamSpec("osc_1_distortion_type", "int", 0.0, 12.0, "Osc 1 warp (1=Sync, 2=Formant, 3=Quantize, 4=Bend, 5=Squeeze, 6=Pulse, 7/8=FM, 10/11=RM)"),
    ParamSpec("osc_1_distortion_amount", "pct", 0.0, 1.0, "Osc 1 warp amount"),
    ParamSpec("osc_1_spectral_morph_type", "int", 0.0, 11.0, "Osc 1 spectral morph type"),
    ParamSpec("osc_1_spectral_morph_amount", "pct", 0.0, 1.0, "Osc 1 spectral morph amount"),
    ParamSpec("osc_1_stack_style", "int", 0.0, 10.0, "Osc 1 unison stack style"),
    ParamSpec("osc_2_on", "bool", 0.0, 1.0, "Osc 2 enable"),
    ParamSpec("osc_2_level", "pct", 0.0, 1.0, "Osc 2 output level"),
    ParamSpec("osc_2_transpose", "st", -48.0, 48.0, "Osc 2 transpose in semitones"),
    ParamSpec("osc_2_tune", "raw", -1.0, 1.0, "Osc 2 fine tune in semitones"),
    ParamSpec("osc_2_unison_voices", "int", 1.0, 16.0, "Osc 2 unison voices"),
    ParamSpec("osc_2_unison_detune", "raw", 0.0, 10.0, "Osc 2 unison detune"),
    ParamSpec("osc_2_stereo_spread", "pct", 0.0, 1.0, "Osc 2 stereo spread"),
    ParamSpec("osc_2_wave_frame", "raw", 0.0, 256.0, "Osc 2 wavetable position"),
    ParamSpec("osc_2_destination", "int", 0.0, 13.0, "Osc 2 routing (0=F1, 1=F2, 2=F1+2, 3=Effects, 4=Direct Out, 5..13=single FX)"),
    ParamSpec("osc_2_distortion_type", "int", 0.0, 12.0, "Osc 2 warp (1=Sync, 2=Formant, 3=Quantize, 4=Bend, 5=Squeeze, 6=Pulse, 7/8=FM, 10/11=RM)"),
    ParamSpec("osc_2_distortion_amount", "pct", 0.0, 1.0, "Osc 2 warp amount"),
    ParamSpec("osc_2_spectral_morph_type", "int", 0.0, 11.0, "Osc 2 spectral morph type"),
    ParamSpec("osc_2_spectral_morph_amount", "pct", 0.0, 1.0, "Osc 2 spectral morph amount"),
    ParamSpec("osc_2_stack_style", "int", 0.0, 10.0, "Osc 2 unison stack style"),
    ParamSpec("osc_3_on", "bool", 0.0, 1.0, "Osc 3 enable"),
    ParamSpec("osc_3_level", "pct", 0.0, 1.0, "Osc 3 output level"),
    ParamSpec("osc_3_transpose", "st", -48.0, 48.0, "Osc 3 transpose in semitones"),
    ParamSpec("osc_3_unison_voices", "int", 1.0, 16.0, "Osc 3 unison voices"),
    ParamSpec("osc_3_wave_frame", "raw", 0.0, 256.0, "Osc 3 wavetable position"),
    ParamSpec("osc_3_destination", "int", 0.0, 13.0, "Osc 3 routing (0=F1, 1=F2, 2=F1+2, 3=Effects, 4=Direct Out, 5..13=single FX)"),
    ParamSpec("osc_3_distortion_type", "int", 0.0, 12.0, "Osc 3 warp (1=Sync, 2=Formant, 3=Quantize, 4=Bend, 5=Squeeze, 6=Pulse, 7/8=FM, 10/11=RM)"),
    ParamSpec("osc_3_distortion_amount", "pct", 0.0, 1.0, "Osc 3 warp amount"),
    ParamSpec("osc_3_spectral_morph_type", "int", 0.0, 11.0, "Osc 3 spectral morph type"),
    ParamSpec("osc_3_spectral_morph_amount", "pct", 0.0, 1.0, "Osc 3 spectral morph amount"),
    ParamSpec("osc_3_stack_style", "int", 0.0, 10.0, "Osc 3 unison stack style"),
    # Filters 1-2
    ParamSpec("filter_1_on", "bool", 0.0, 1.0, "Filter 1 enable"),
    ParamSpec("filter_1_model", "int", 0.0, 7.0, "0=Analog, 1=Dirty, 2=Ladder, 3=Digital, 4=Diode, 5=Formant, 6=Comb, 7=Phaser"),
    ParamSpec("filter_1_style", "int", 0.0, 5.0, "Analog, Dirty, Ladder, Digital: 0=12dB, 1=24dB, 2=Notch Blend, 3=Notch Spread, 4=B/P/N; other models have their own styles"),
    ParamSpec("filter_1_blend", "raw", 0.0, 2.0, "Filter 1 LP/BP/HP blend (0=LP, 1=BP, 2=HP)"),
    ParamSpec("filter_1_cutoff", "hz", 8.0, 136.0, "Filter 1 cutoff frequency"),
    ParamSpec("filter_1_resonance", "pct", 0.0, 1.0, "Filter 1 resonance"),
    ParamSpec("filter_1_drive", "db", 0.0, 20.0, "Filter 1 drive (dB)"),
    ParamSpec("filter_1_keytrack", "raw", -1.0, 1.0, "Filter 1 keytracking"),
    ParamSpec("filter_1_mix", "pct", 0.0, 1.0, "Filter 1 wet/dry mix"),
    ParamSpec("filter_2_on", "bool", 0.0, 1.0, "Filter 2 enable"),
    ParamSpec("filter_2_model", "int", 0.0, 7.0, "Same models as filter_1_model"),
    ParamSpec("filter_2_cutoff", "hz", 8.0, 136.0, "Filter 2 cutoff frequency"),
    ParamSpec("filter_2_resonance", "pct", 0.0, 1.0, "Filter 2 resonance"),
    ParamSpec("filter_2_blend", "raw", 0.0, 2.0, "Filter 2 LP/BP/HP blend (2=HP)"),
    # Envelopes 1-2 & LFO 1
    ParamSpec("env_1_attack", "env_s", 0.0, 4.0, "Amp env attack"),
    ParamSpec("env_1_decay", "env_s", 0.0, 4.0, "Amp env decay"),
    ParamSpec("env_1_sustain", "pct", 0.0, 1.0, "Amp env sustain"),
    ParamSpec("env_1_release", "env_s", 0.0, 4.0, "Amp env release"),
    ParamSpec("env_2_attack", "env_s", 0.0, 4.0, "Mod env attack"),
    ParamSpec("env_2_decay", "env_s", 0.0, 4.0, "Mod env decay"),
    ParamSpec("env_2_sustain", "pct", 0.0, 1.0, "Mod env sustain"),
    ParamSpec("env_2_release", "env_s", 0.0, 4.0, "Mod env release"),
    ParamSpec("lfo_1_frequency", "log2_hz", -7.0, 9.0, "LFO 1 rate (Hz when unsynced)"),
    ParamSpec("lfo_1_sync", "int", 0.0, 4.0, "0=Seconds/Hz, 1=Tempo, 2=Dotted, 3=Triplet, 4=Keytrack"),
    # FX (Chorus, Delay, Reverb, Distortion, EQ, Compressor)
    ParamSpec("chorus_on", "bool", 0.0, 1.0, "Chorus enable"),
    ParamSpec("chorus_dry_wet", "pct", 0.0, 1.0, "Chorus mix"),
    ParamSpec("chorus_cutoff", "hz", 8.0, 136.0, "Chorus filter cutoff"),
    ParamSpec("delay_on", "bool", 0.0, 1.0, "Delay enable"),
    ParamSpec("delay_dry_wet", "pct", 0.0, 1.0, "Delay mix"),
    ParamSpec("delay_feedback", "pct", -1.0, 1.0, "Delay feedback"),
    ParamSpec("delay_filter_cutoff", "hz", 8.0, 136.0, "Delay filter cutoff"),
    ParamSpec("reverb_on", "bool", 0.0, 1.0, "Reverb enable"),
    ParamSpec("reverb_dry_wet", "pct", 0.0, 1.0, "Reverb mix"),
    ParamSpec("reverb_decay_time", "log2_s", -6.0, 6.0, "Reverb decay time"),
    ParamSpec("reverb_size", "pct", 0.0, 1.0, "Reverb room size"),
    ParamSpec("reverb_pre_low_cutoff", "hz", 8.0, 136.0, "Reverb pre-highpass cutoff"),
    ParamSpec("reverb_pre_high_cutoff", "hz", 8.0, 136.0, "Reverb pre-lowpass cutoff"),
    ParamSpec("distortion_on", "bool", 0.0, 1.0, "Distortion enable"),
    ParamSpec("distortion_type", "int", 0.0, 5.0, "0=Soft Clip, 1=Hard Clip, 2=Linear Fold, 3=Sine Fold, 4=Bit Crush, 5=Down Sample"),
    ParamSpec("distortion_drive", "db", -30.0, 30.0, "Distortion drive (dB)"),
    ParamSpec("distortion_mix", "pct", 0.0, 1.0, "Distortion mix"),
    ParamSpec("eq_on", "bool", 0.0, 1.0, "EQ enable"),
    ParamSpec("eq_low_mode", "int", 0.0, 1.0, "0=Shelf, 1=High-pass"),
    ParamSpec("eq_low_cutoff", "hz", 8.0, 136.0, "EQ low band cutoff"),
    ParamSpec("eq_low_gain", "db", -15.0, 15.0, "EQ low band gain (dB)"),
    ParamSpec("eq_high_cutoff", "hz", 8.0, 136.0, "EQ high band cutoff"),
    ParamSpec("eq_high_gain", "db", -15.0, 15.0, "EQ high band gain (dB)"),
    ParamSpec("compressor_on", "bool", 0.0, 1.0, "Compressor enable"),
    ParamSpec("compressor_mix", "pct", 0.0, 1.0, "Compressor mix"),
)

KEY_PARAM_MAP: dict[str, ParamSpec] = {spec.key: spec for spec in KEY_PARAMS}


_TEMPO_NOTES = ("Freeze", "32/1", "16/1", "8/1", "4/1", "2/1", "1/1", "1/2", "1/4", "1/8", "1/16", "1/32", "1/64")


def _known_setting(name: str, asked: str) -> str:
    """Return `name` if Vital has it; Vital drops unknown settings silently, so say so here."""
    if name in VITAL_PARAM_NAMES:
        return name
    base, _, suffix = asked.rpartition("_")
    if suffix in ("hz", "ms", "s", "pct", "db") and base in VITAL_PARAM_NAMES:
        raise ValueError(f"{base!r} has no _{suffix} form; pass its raw value as {base!r}")
    close = difflib.get_close_matches(name, VITAL_PARAM_NAMES, n=3)
    raise ValueError(f"Vital has no setting {asked!r}" + (f"; did you mean {', '.join(close)}?" if close else ""))


def _resolve_param_input(key: str, value: Any) -> tuple[str, float]:
    """Convert either a display-unit key (e.g. filter_1_cutoff_hz) or raw Vital key to (raw_key, float)."""
    if isinstance(value, bool):
        fval = 1.0 if value else 0.0
    elif isinstance(value, (int, float)) and math.isfinite(float(value)):
        fval = float(value)
    else:
        msg = f"Parameter '{key}' requires a finite numeric value, got {value!r}"
        spec = KEY_PARAM_MAP.get(key)
        if spec is not None:
            msg += f" (raw range {spec.min_raw}..{spec.max_raw}, unit {spec.unit})"
        if key.endswith("_tempo"):
            notes = ", ".join(f"{i}={n}" for i, n in enumerate(_TEMPO_NOTES))
            msg += f"; tempo parameters take the index of the note value: {notes}"
        raise ValueError(msg)

    # Display-unit suffixes mapped to raw Vital keys
    for suffix, unit in (
        ("_hz", "hz"),
        ("_ms", "ms"),
        ("_s", "s"),
        ("_pct", "pct"),
        ("_db", "db"),
    ):
        if key.endswith(suffix):
            base = key[: -len(suffix)]
            spec = KEY_PARAM_MAP.get(base)
            if spec is not None:
                if unit == "hz" and spec.unit == "hz":
                    return base, round(hz_to_semitones(fval), 4)
                if unit == "hz" and spec.unit == "log2_hz":
                    return base, round(hz_to_log2(fval), 4)
                if unit == "ms" and spec.unit == "env_s":
                    return base, round(seconds_to_env_raw(fval / 1000.0), 5)
                if unit == "s" and spec.unit == "env_s":
                    return base, round(seconds_to_env_raw(fval), 5)
                if unit == "ms" and spec.unit == "log2_s":
                    return base, round(seconds_to_log2(fval / 1000.0), 4)
                if unit == "s" and spec.unit == "log2_s":
                    return base, round(seconds_to_log2(fval), 4)
                if unit == "pct" and spec.unit == "pct":
                    return base, round(pct_to_unit(fval), 4)
                if unit == "db" and spec.unit == "volume_db":
                    return base, round(db_to_vital_volume(fval), 2)
                if unit == "db" and spec.unit == "db":
                    return base, max(spec.min_raw, min(spec.max_raw, fval))
            # Support generic cutoff/rate/env/dry_wet keys not explicitly in KEY_PARAM_MAP
            if unit == "hz" and base.endswith("_frequency"):
                return _known_setting(base, key), round(hz_to_log2(fval), 4)
            if unit == "hz" and base.endswith("_cutoff"):
                return _known_setting(base, key), round(hz_to_semitones(fval), 4)
            if unit in ("ms", "s") and base.startswith("env_") and base.endswith(("_attack", "_decay", "_release", "_delay", "_hold")):
                sec = fval / 1000.0 if unit == "ms" else fval
                return _known_setting(base, key), round(seconds_to_env_raw(sec), 5)
            if unit == "pct" and base.endswith(("_dry_wet", "_mix", "_level", "_resonance", "_sustain", "_spread")):
                return _known_setting(base, key), round(pct_to_unit(fval), 4)

    return _known_setting(key, key), fval


def _format_display_value(spec: ParamSpec, raw: float) -> str:
    if spec.unit == "hz":
        hz = semitones_to_hz(raw)
        return f"{hz:.0f} Hz" if hz >= 100.0 else f"{hz:.1f} Hz"
    if spec.unit == "env_s":
        sec = env_raw_to_seconds(raw)
        return f"{sec * 1000.0:.1f} ms" if sec < 1.0 else f"{sec:.2f} s"
    if spec.unit == "log2_s":
        if spec.key == "portamento_time" and raw <= -9.9:
            return "off"
        sec = log2_to_seconds(raw)
        return f"{sec * 1000.0:.0f} ms" if sec < 1.0 else f"{sec:.2f} s"
    if spec.unit == "log2_hz":
        return f"{log2_to_hz(raw):.2f} Hz"
    if spec.unit == "volume_db":
        return f"{vital_volume_to_db(raw):+.1f} dB (raw {raw:.0f})"
    if spec.unit == "pct":
        return f"{unit_to_pct(raw):.0f}%"
    if spec.unit == "db":
        return f"{raw:+.1f} dB"
    if spec.unit == "st":
        return f"{raw:+.0f} st"
    if spec.unit == "bool":
        return "on" if raw >= 0.5 else "off"
    if spec.unit == "int":
        return str(int(round(raw)))
    return f"{raw:.3g}"


# ---------------------------------------------------------------------------
# Pure-math wavetable synthesis (zero third-party wave_data)
# ---------------------------------------------------------------------------


def _normalize_frame(samples: list[float]) -> str:
    mean = sum(samples) / len(samples)
    centered = [x - mean for x in samples]
    peak = max((abs(x) for x in centered), default=1.0)
    scale = (1.0 / peak) if peak > 1e-9 else 1.0
    packed = struct.pack(f"<{len(centered)}f", *(x * scale for x in centered))
    return base64.b64encode(packed).decode("ascii")


def _additive_frame(harmonics: list[tuple[int, float]], *, phase_offset: float = 0.0) -> str:
    """Synthesize a band-limited 2048-sample single-cycle waveform from (k, amp) pairs."""
    two_pi = 2.0 * math.pi
    max_k = max((k for k, _ in harmonics), default=1)
    samples = [0.0] * WAVETABLE_SAMPLES
    for k, amp in harmonics:
        # Lanczos sigma factor suppresses Gibbs ringing on high harmonics
        sigma = math.sin(math.pi * k / (max_k + 1)) / (math.pi * k / (max_k + 1)) if max_k > 4 else 1.0
        w = amp * sigma
        for i in range(WAVETABLE_SAMPLES):
            samples[i] += w * math.sin(two_pi * k * i / WAVETABLE_SAMPLES + phase_offset)
    return _normalize_frame(samples)


def _pulse_frame(duty: float, max_harmonics: int = 28) -> str:
    """Synthesize a band-limited pulse wave with given duty cycle (0.05..0.95)."""
    d = max(0.05, min(0.95, duty))
    harmonics = [(k, math.sin(math.pi * k * d) / k) for k in range(1, max_harmonics + 1)]
    return _additive_frame(harmonics)


def _formant_frame(centers: tuple[float, float], bw: float = 2.2) -> str:
    harmonics = []
    for k in range(1, 29):
        amp = sum(math.exp(-0.5 * ((k - c) / bw) ** 2) for c in centers) / (k ** 0.45)
        harmonics.append((k, amp))
    return _additive_frame(harmonics)


def _samples_frame(samples: list[float]) -> str:
    """Resample an arbitrary single-cycle shape (>= 8 points) to 2048 samples, then normalize."""
    n = len(samples)
    out = []
    for i in range(WAVETABLE_SAMPLES):
        pos = i * n / WAVETABLE_SAMPLES
        j = int(pos)
        frac = pos - j
        out.append(samples[j % n] * (1.0 - frac) + samples[(j + 1) % n] * frac)
    return _normalize_frame(out)


def _shape_frame(fn: Any) -> str:
    """Sample a periodic function of phase (0..1) into a frame."""
    return _normalize_frame([fn(i / WAVETABLE_SAMPLES) for i in range(WAVETABLE_SAMPLES)])


def _saw_harmonics(n: int, tilt: float = 1.0) -> list[tuple[int, float]]:
    return [(k, ((-1) ** (k + 1)) / (k ** tilt)) for k in range(1, n + 1)]


def _spread_positions(count: int) -> list[int]:
    return [round(i * 256 / (count - 1)) for i in range(count)] if count > 1 else [0]


def _build_wavetable_keyframes(wave_name: str) -> tuple[str, list[dict[str, Any]]]:
    key = wave_name.strip().lower().replace("-", "_").replace(" ", "_")
    two_pi = 2.0 * math.pi
    if key == "sine":
        frames = [(0, _additive_frame([(1, 1.0)]))]
        label = "Pure Sine"
    elif key == "sub":
        frames = [(0, _additive_frame([(1, 1.0), (2, 0.18), (3, 0.05)]))]
        label = "Warm Sub"
    elif key == "triangle":
        harmonics = [(k, ((-1) ** ((k - 1) // 2)) / (k * k)) for k in range(1, 25, 2)]
        frames = [(0, _additive_frame(harmonics))]
        label = "Clean Triangle"
    elif key == "saw":
        frames = [(0, _additive_frame(_saw_harmonics(32)))]
        label = "Analog Saw"
    elif key == "warm_saw":
        frames = [(0, _additive_frame(_saw_harmonics(19, 1.25)))]
        label = "Warm Saw"
    elif key == "supersaw_bright":
        frames = [(0, _additive_frame(_saw_harmonics(35, 0.85)))]
        label = "Bright Saw"
    elif key == "square":
        harmonics = [(k, 1.0 / k) for k in range(1, 31, 2)]
        frames = [(0, _additive_frame(harmonics))]
        label = "Analog Square"
    elif key == "pulse":
        frames = [(0, _pulse_frame(0.22)), (256, _pulse_frame(0.50))]
        label = "Pulse Morph"
    elif key == "saw_pulse":
        frames = [(0, _additive_frame(_saw_harmonics(23, 1.15))), (256, _pulse_frame(0.32))]
        label = "Saw-Pulse Morph"
    elif key == "organ":
        frames = [
            (0, _additive_frame([(1, 1.0), (2, 0.55), (3, 0.32), (4, 0.25), (6, 0.12)])),
            (256, _additive_frame([(1, 0.9), (2, 0.7), (3, 0.5), (4, 0.4), (6, 0.25), (8, 0.18)])),
        ]
        label = "Harmonic Organ"
    elif key == "bell":
        frames = [
            (0, _additive_frame([(1, 1.0), (2, 0.35), (4, 0.15)])),
            (256, _additive_frame([(1, 0.85), (2, 0.45), (3, 0.35), (5, 0.28), (7, 0.22), (9, 0.15)])),
        ]
        label = "Glass Bell"
    elif key == "vocal":
        frames = [(0, _formant_frame((2.0, 5.5))), (256, _formant_frame((4.5, 11.0)))]
        label = "Formant Morph"
    elif key == "pwm":
        duties = (0.5, 0.38, 0.26, 0.15, 0.06)
        frames = list(zip(_spread_positions(len(duties)), (_pulse_frame(d) for d in duties)))
        label = "Pulse Width Sweep"
    elif key == "harmonic_sweep":
        counts = (1, 2, 4, 8, 16, 32)
        frames = list(zip(_spread_positions(len(counts)), (_additive_frame(_saw_harmonics(n)) for n in counts)))
        label = "Harmonic Sweep"
    elif key == "formant_sweep":
        vowels = ((6.0, 9.0), (4.0, 17.0), (2.0, 20.0), (4.0, 7.0), (2.5, 6.0))
        frames = list(zip(_spread_positions(len(vowels)), (_formant_frame(v, 1.6) for v in vowels)))
        label = "Vowel Sweep"
    elif key == "fold":
        gains = (1.0, 2.0, 3.5, 5.0, 7.0)
        frames = list(
            zip(_spread_positions(len(gains)), (_shape_frame(lambda t, g=g: math.sin(g * math.sin(two_pi * t))) for g in gains))
        )
        label = "Sine Fold"
    elif key == "sync_sweep":
        ratios = (1.0, 1.5, 2.0, 3.0, 4.0)
        frames = list(
            zip(_spread_positions(len(ratios)), (_shape_frame(lambda t, r=r: 2.0 * ((t * r) % 1.0) - 1.0) for r in ratios))
        )
        label = "Sync Sweep"
    elif key == "stepped":
        steps = (32, 12, 6, 4, 3)
        frames = list(
            zip(
                _spread_positions(len(steps)),
                (_shape_frame(lambda t, q=q: round(math.sin(two_pi * t) * q) / q) for q in steps),
            )
        )
        label = "Stepped Sine"
    elif key == "noise":
        state = 0x2545F491
        values = []
        for _ in range(WAVETABLE_SAMPLES):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            values.append(state / 0x3FFFFFFF - 1.0)
        frames = [(0, _normalize_frame(values))]
        label = "Noise Cycle"
    else:
        raise ValueError(
            f"Unknown wavetable {wave_name!r}; choose from {sorted(WAVETABLE_NAMES)} or pass a custom spec "
            "({'name': ..., 'frames': [{'position': 0, 'harmonics': [[1, 1.0], [3, 0.3]]}, ...]})"
        )

    return label, [{"position": pos, "wave_data": data} for pos, data in frames]


def _custom_frame(frame: dict[str, Any]) -> str:
    """Build one keyframe from an author-defined description."""
    kinds = [k for k in ("harmonics", "pulse", "formants", "samples", "shape") if k in frame]
    if len(kinds) != 1:
        raise ValueError(
            f"Each custom frame needs exactly one of harmonics, pulse, formants, samples, shape; got {sorted(frame)}"
        )
    kind = kinds[0]
    val = frame[kind]
    if kind == "harmonics":
        if not isinstance(val, list) or not val:
            raise ValueError("'harmonics' must be a non-empty list of [harmonic_number, amplitude(, phase)]")
        parts: list[tuple[int, float, float]] = []
        for h in val:
            if not isinstance(h, (list, tuple)) or len(h) not in (2, 3):
                raise ValueError(f"Invalid harmonic entry {h!r}; use [k, amp] or [k, amp, phase_radians]")
            k = int(h[0])
            if not 1 <= k <= 512:
                raise ValueError(f"Harmonic number must be 1..512, got {k}")
            parts.append((k, float(h[1]), float(h[2]) if len(h) == 3 else 0.0))
        two_pi = 2.0 * math.pi
        samples = [0.0] * WAVETABLE_SAMPLES
        for k, amp, ph in parts:
            for i in range(WAVETABLE_SAMPLES):
                samples[i] += amp * math.sin(two_pi * k * i / WAVETABLE_SAMPLES + ph)
        return _normalize_frame(samples)
    if kind == "pulse":
        return _pulse_frame(float(val), max_harmonics=int(frame.get("max_harmonics", 28)))
    if kind == "formants":
        if not isinstance(val, (list, tuple)) or not val:
            raise ValueError("'formants' must be a list of formant centres in harmonic numbers, e.g. [3, 9]")
        return _formant_frame(tuple(float(c) for c in val), float(frame.get("bandwidth", 2.2)))
    if kind == "samples":
        if not isinstance(val, list) or len(val) < 8 or len(val) > 8192:
            raise ValueError("'samples' must list 8..8192 numbers describing one cycle")
        return _samples_frame([float(x) for x in val])
    # shape: reuse the first frame of a built-in table
    _, kfs = _build_wavetable_keyframes(str(val))
    return kfs[0]["wave_data"]


def _custom_wavetable_keyframes(spec: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    frames = spec.get("frames")
    if not isinstance(frames, list) or not 1 <= len(frames) <= 64:
        raise ValueError("Custom wavetable needs 'frames': a list of 1..64 frame dicts")
    label = str(spec.get("name") or "Custom Table").strip()
    if BRAND_RE.search(label):
        raise ValueError("Third-party synth/brand names are prohibited in wavetable names")
    default_positions = _spread_positions(len(frames))
    keyframes: list[dict[str, Any]] = []
    seen: set[int] = set()
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError(f"Custom frame {idx} must be a dict")
        pos = int(frame.get("position", default_positions[idx]))
        if not 0 <= pos <= 256 or pos in seen:
            raise ValueError(f"Custom frame positions must be unique integers in 0..256 (got {pos})")
        seen.add(pos)
        keyframes.append({"position": pos, "wave_data": _custom_frame(frame)})
    keyframes.sort(key=lambda kf: kf["position"])
    return label, keyframes


WAVETABLE_NAMES: tuple[str, ...] = (
    "saw",
    "warm_saw",
    "supersaw_bright",
    "square",
    "pulse",
    "saw_pulse",
    "triangle",
    "sine",
    "sub",
    "organ",
    "bell",
    "vocal",
    "pwm",
    "harmonic_sweep",
    "formant_sweep",
    "fold",
    "sync_sweep",
    "stepped",
    "noise",
)


def make_wavetable_object(wave: str | dict[str, Any]) -> dict[str, Any]:
    """Create a complete Vital wavetable JSON object from a built-in name or a custom frame spec."""
    if isinstance(wave, dict):
        label, keyframes = _custom_wavetable_keyframes(wave)
    else:
        label, keyframes = _build_wavetable_keyframes(str(wave))
    return {
        "author": "Valongo Audio",
        "full_normalize": True,
        "groups": [
            {
                "components": [
                    {
                        "interpolation": 1,
                        "interpolation_style": 1,
                        "keyframes": keyframes,
                        "type": "Wave Source",
                    }
                ]
            }
        ],
        "name": label,
        "remove_all_dc": True,
        "version": "1.0.7",
    }


LfoShape = str | dict[str, Any]

# Corners as (x, y) with y = 1 at the top, the way a shape reads on screen.
_LFO_SHAPES: dict[str, list[tuple[float, float]]] = {
    "sine": [(0, 0), (0.5, 1), (1, 0)],
    "triangle": [(0, 0), (0.5, 1), (1, 0)],
    "square": [(0, 1), (0.5, 1), (0.5, 0), (1, 0)],
    "saw_up": [(0, 0), (1, 1)],
    "saw_down": [(0, 1), (1, 0)],
}
_LFO_MAX_POINTS = 100


def make_lfo_object(shape: LfoShape) -> dict[str, Any]:
    """Vital LFO from a name, `{"steps": [...]}` (held levels) or `{"points": [[x, y], ...]}`; levels are 0..1."""
    spec = {"name": shape} if isinstance(shape, str) else dict(shape)
    given = [k for k in ("steps", "points") if k in spec]
    if len(given) > 1:
        raise ValueError("An LFO shape takes either 'steps' or 'points', not both")
    smooth = bool(spec.get("smooth", False))
    if not given:
        key = str(spec.get("name", "")).strip().lower()
        if key not in _LFO_SHAPES:
            raise ValueError(f"Unknown LFO shape {key!r}; use {', '.join(_LFO_SHAPES)}, or 'steps' or 'points'")
        points, label, smooth = _LFO_SHAPES[key], key.replace("_", " ").title(), key == "sine"
    elif given == ["steps"]:
        levels = [float(v) for v in spec["steps"]]
        if not 1 <= len(levels) <= _LFO_MAX_POINTS // 2:
            raise ValueError(f"LFO 'steps' takes 1 to {_LFO_MAX_POINTS // 2} levels")
        points = [(x / len(levels), v) for i, v in enumerate(levels) for x in (i, i + 1)]
        label = str(spec.get("name") or "Steps")
    else:
        points = [(float(x), float(y)) for x, y in spec["points"]]
        label = str(spec.get("name") or "Custom")
        xs = [x for x, _ in points]
        if not 2 <= len(points) <= _LFO_MAX_POINTS or xs != sorted(xs) or xs[0] != 0.0 or xs[-1] != 1.0:
            raise ValueError(f"LFO 'points' takes 2 to {_LFO_MAX_POINTS} [x, y] pairs with x going from 0 to 1")
    if any(not 0.0 <= y <= 1.0 for _, y in points):
        raise ValueError("LFO levels go from 0 (bottom) to 1 (top)")
    if BRAND_RE.search(label):
        raise ValueError("Third-party synth/brand names are prohibited in LFO names")
    curves = [float(c) for c in spec.get("curves", [])]
    if len(curves) > len(points):
        raise ValueError("LFO 'curves' takes at most one value per point")
    return {
        "name": label,
        "num_points": len(points),
        "points": [c for x, y in points for c in (float(x), 1.0 - float(y))],  # Vital stores y = 0 at the top
        "powers": curves + [0.0] * (len(points) - len(curves)),
        "smooth": smooth,
    }


def _apply_lfo_shapes(settings: dict[str, Any], lfo_shapes: dict[str, LfoShape]) -> None:
    lfos = settings.setdefault("lfos", _default_lfos())
    for key, shape in lfo_shapes.items():
        num = str(key).strip().lower().removeprefix("lfo").lstrip("_")
        if num not in tuple("12345678"):
            raise ValueError(f"Invalid LFO {key!r}; use lfo_1..lfo_8")
        lfos[int(num) - 1] = make_lfo_object(shape)


def _default_lfos() -> list[dict[str, Any]]:
    """Return 8 neutral Vital LFO shapes (sine on 1-3, triangle on 4-8); roles are the author's."""
    return [make_lfo_object("sine" if i < 3 else "triangle") for i in range(8)]


def _default_sample() -> dict[str, Any]:
    """One second of looped white noise, the sound of Vital's own sample source until a sample is loaded."""
    rng = random.Random(0)
    raw_pcm = struct.pack("<44100h", *(int(rng.uniform(-0.9, 0.9) * 32767) for _ in range(44100)))
    return {
        "length": 44100,
        "name": "White Noise",
        "sample_rate": 44100,
        "samples": base64.b64encode(raw_pcm).decode("ascii"),
    }


def _base_vital_settings() -> dict[str, Any]:
    """Clean neutral Vital 1.x defaults so every generated preset is 100 % self-contained."""
    base: dict[str, Any] = {
        "beats_per_minute": 2.0,
        "bypass": 0.0,
        "mpe_enabled": 0.0,
        "pitch_bend_range": 2.0,
        "oversampling": 0.0,
        "voice_amplitude": 1.0,
        "voice_priority": 4.0,
        "stereo_routing": 1.0,
        "portamento_scale": 1.0,
        "portamento_slope": 0.0,
        "macro_control_1": 0.0,
        "macro_control_2": 0.0,
        "macro_control_3": 0.0,
        "macro_control_4": 0.0,
        "sample_on": 0.0,
        "sample_destination": 3.0,
        "sample_level": 0.70710678,
        "sample_loop": 1.0,
        # Filters (off: the author decides whether this sound wants one)
        "filter_1_on": 0.0,
        "filter_1_model": 0.0,
        "filter_1_style": 1.0,
        "filter_1_cutoff": 60.0,
        "filter_1_resonance": 0.12,
        "filter_1_drive": 0.0,
        "filter_1_blend": 0.0,
        "filter_1_blend_transpose": 42.0,
        "filter_1_keytrack": 0.0,
        "filter_1_mix": 1.0,
        "filter_2_on": 0.0,
        "filter_2_model": 0.0,
        "filter_2_style": 0.0,
        "filter_2_cutoff": 60.0,
        "filter_2_resonance": 0.25,
        "filter_2_drive": 0.0,
        "filter_2_blend": 0.0,
        "filter_2_blend_transpose": 42.0,
        "filter_2_mix": 1.0,
        "filter_fx_on": 0.0,
        "filter_fx_cutoff": 60.0,
        "filter_fx_resonance": 0.25,
        "filter_fx_blend_transpose": 42.0,
        "filter_fx_mix": 1.0,
        # FX defaults
        "chorus_on": 0.0,
        "chorus_dry_wet": 0.0,
        "chorus_cutoff": 92.0,
        "chorus_delay_1": -8.5,
        "chorus_delay_2": -7.0,
        "chorus_feedback": 0.12,
        "chorus_frequency": -1.8,
        "chorus_mod_depth": 0.3,
        "chorus_spread": 0.4,
        "chorus_sync": 0.0,
        "chorus_tempo": 4.0,
        "chorus_voices": 4.0,
        "delay_on": 0.0,
        "delay_dry_wet": 0.0,
        "delay_feedback": 0.35,
        "delay_filter_cutoff": 64.0,
        "delay_filter_spread": 1.0,
        "delay_frequency": 2.0,
        "delay_aux_frequency": 2.0,
        "delay_sync": 1.0,
        "delay_tempo": 9.0,
        "delay_aux_sync": 1.0,
        "delay_aux_tempo": 9.0,
        "delay_style": 0.0,
        "reverb_on": 0.0,
        "reverb_dry_wet": 0.0,
        "reverb_decay_time": 0.6,
        "reverb_size": 0.5,
        "reverb_pre_low_cutoff": 54.0,
        "reverb_pre_high_cutoff": 102.0,
        "reverb_high_shelf_cutoff": 86.0,
        "reverb_high_shelf_gain": -2.0,
        "reverb_low_shelf_cutoff": 30.0,
        "reverb_low_shelf_gain": 0.0,
        "reverb_chorus_amount": 0.15,
        "reverb_chorus_frequency": -2.0,
        "distortion_on": 0.0,
        "distortion_type": 0.0,
        "distortion_drive": 0.0,
        "distortion_mix": 0.0,
        "distortion_filter_cutoff": 80.0,
        "distortion_filter_resonance": 0.5,
        "eq_on": 0.0,
        "eq_low_mode": 0.0,
        "eq_low_cutoff": 44.0,
        "eq_low_gain": 0.0,
        "eq_low_resonance": 0.3163,
        "eq_band_mode": 0.0,
        "eq_band_cutoff": 64.0,
        "eq_band_gain": 0.0,
        "eq_band_resonance": 0.5,
        "eq_high_mode": 0.0,
        "eq_high_cutoff": 92.0,
        "eq_high_gain": 0.0,
        "eq_high_resonance": 0.3163,
        "compressor_on": 0.0,
        "compressor_mix": 0.5,
        "compressor_attack": 0.5,
        "compressor_release": 0.5,
        "flanger_on": 0.0,
        "phaser_on": 0.0,
    }
    for i in (1, 2, 3):
        base.update(
            {
                f"osc_{i}_on": 0.0,
                f"osc_{i}_level": 0.7,
                f"osc_{i}_pan": 0.0,
                f"osc_{i}_transpose": 0.0,
                f"osc_{i}_tune": 0.0,
                f"osc_{i}_midi_track": 1.0,
                f"osc_{i}_destination": 0.0,
                f"osc_{i}_phase": 0.5,
                f"osc_{i}_random_phase": 0.25,
                f"osc_{i}_unison_voices": 1.0,
                f"osc_{i}_unison_detune": 1.6,
                f"osc_{i}_unison_blend": 0.8,
                f"osc_{i}_detune_power": 1.5,
                f"osc_{i}_detune_range": 2.0,
                f"osc_{i}_stereo_spread": 0.0,
                f"osc_{i}_wave_frame": 0.0,
                f"osc_{i}_distortion_amount": 0.5,
                f"osc_{i}_distortion_phase": 0.5,
                f"osc_{i}_spectral_morph_amount": 0.5,
                f"osc_{i}_spectral_unison": 1.0,
                f"osc_{i}_view_2d": 1.0,
            }
        )
    for i in range(1, 7):
        base.update(
            {
                f"env_{i}_delay": 0.0,
                f"env_{i}_attack": 0.15,
                f"env_{i}_attack_power": 0.0,
                f"env_{i}_hold": 0.0,
                f"env_{i}_decay": 1.0,
                f"env_{i}_decay_power": -2.0,
                f"env_{i}_sustain": 1.0,
                f"env_{i}_release": 0.55,
                f"env_{i}_release_power": -2.0,
            }
        )
    for i in range(1, 9):
        base.update(
            {
                f"lfo_{i}_frequency": 1.0,
                f"lfo_{i}_sync": 1.0,
                f"lfo_{i}_tempo": 7.0,
                f"lfo_{i}_smooth_mode": 1.0,
                f"lfo_{i}_smooth_time": -7.5,
                f"lfo_{i}_keytrack_transpose": -12.0,
            }
        )
    return base


def _default_tuning() -> dict[str, Any]:
    return {
        "default": True,
        "mapping_name": "",
        "reference_midi_note": 0.0,
        "scale": [float(i) for i in range(13)],
        "scale_start_midi_note": 60,
        "tuning_name": "",
    }


# ---------------------------------------------------------------------------
# Role defaults: how the instrument plays (voices, legato, velocity), never the mix. Overridable.
# ---------------------------------------------------------------------------

ROLE_DEFAULTS: dict[str, dict[str, Any]] = {
    "bass": {"volume": 6400.0, "polyphony": 1.0, "legato": 1.0, "velocity_track": 0.3},
    "melody": {"volume": 6400.0, "polyphony": 1.0, "legato": 1.0, "velocity_track": 0.3},
    "arpeggio": {"volume": 6400.0, "polyphony": 8.0, "legato": 0.0, "velocity_track": 0.3, "portamento_time": -10.0},
    "chords": {"volume": 6400.0, "polyphony": 16.0, "legato": 0.0, "velocity_track": 0.35, "portamento_time": -10.0},
    "pad": {"volume": 6400.0, "polyphony": 16.0, "legato": 0.0, "velocity_track": 0.25, "portamento_time": -10.0},
}


# ---------------------------------------------------------------------------
# Guardrails & modulation slot management
# ---------------------------------------------------------------------------


def assert_allowed_vital_path(path: Path) -> None:
    """Block reading/editing third-party Vital presets under ~/Music/Vital/Presets/."""
    resolved = path.expanduser().resolve()
    forbidden = (Path.home() / "Music" / "Vital" / "Presets").resolve()
    if resolved == forbidden or forbidden in resolved.parents:
        raise ValueError(
            f"Refusing to access third-party Vital presets directory ({forbidden}). "
            "Synthesize presets from scratch in ~/Music/Pazo/<slug>/presets/ or ~/Music/Vital/User/Presets/Pazo/."
        )


_VITAL_MOD_SOURCE_ALIASES = {
    "macro1": "macro_control_1",
    "macro_1": "macro_control_1",
    "macro2": "macro_control_2",
    "macro_2": "macro_control_2",
    "macro3": "macro_control_3",
    "macro_3": "macro_control_3",
    "macro4": "macro_control_4",
    "macro_4": "macro_control_4",
}


VITAL_MOD_SOURCES = (
    *(f"env_{i}" for i in range(1, 7)),
    *(f"lfo_{i}" for i in range(1, 9)),
    *(f"random_{i}" for i in range(1, 5)),
    *(f"macro_control_{i}" for i in range(1, 5)),
    *("velocity", "mod_wheel", "slide", "aftertouch", "lift", "pitch_wheel"),
    *("note", "note_in_octave", "random", "stereo"),
)


def _normalize_vital_mod_source(src: str) -> str:
    key = src.strip()
    return _VITAL_MOD_SOURCE_ALIASES.get(key.lower(), key)


def _resolve_mod_amount(entry: dict[str, Any]) -> float:
    if "amount" in entry:
        return float(entry["amount"])
    if "depth" in entry:
        return float(entry["depth"])
    raise ValueError(f"Modulation entry requires 'amount' (or 'depth'): {entry!r}")


def _set_modulation_slot(settings: dict[str, Any], slot: int, entry: dict[str, Any]) -> None:
    mods = settings["modulations"]
    src = _normalize_vital_mod_source(str(entry["source"]))
    mods[slot - 1] = {"source": src, "destination": str(entry["destination"])}
    settings[f"modulation_{slot}_amount"] = _resolve_mod_amount(entry)
    settings[f"modulation_{slot}_power"] = float(entry.get("power", 0.0))
    settings[f"modulation_{slot}_bipolar"] = 1.0 if entry.get("bipolar", False) else 0.0
    settings[f"modulation_{slot}_bypass"] = 1.0 if entry.get("bypass", False) else 0.0
    settings[f"modulation_{slot}_stereo"] = 1.0 if entry.get("stereo", False) else 0.0


def _clear_modulation_slot(settings: dict[str, Any], slot: int) -> None:
    settings["modulations"][slot - 1] = {"destination": "", "source": ""}
    settings[f"modulation_{slot}_amount"] = 0.0
    settings[f"modulation_{slot}_power"] = 0.0
    settings[f"modulation_{slot}_bipolar"] = 0.0
    settings[f"modulation_{slot}_bypass"] = 0.0
    settings[f"modulation_{slot}_stereo"] = 0.0


def _apply_modulations(
    settings: dict[str, Any],
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
) -> None:
    mods = settings.setdefault("modulations", [{"destination": "", "source": ""} for _ in range(MAX_MOD_SLOTS)])
    while len(mods) < MAX_MOD_SLOTS:
        mods.append({"destination": "", "source": ""})

    if remove_modulations:
        for rem in remove_modulations:
            src = _normalize_vital_mod_source(str(rem.get("source", "")))
            dst = str(rem.get("destination", "")).strip()
            for idx, cur in enumerate(mods):
                if cur.get("source") == src and (not dst or cur.get("destination") == dst):
                    _clear_modulation_slot(settings, idx + 1)

    if modulations:
        for entry in modulations:
            src = _normalize_vital_mod_source(str(entry.get("source", "")))
            dst = str(entry.get("destination", "")).strip()
            if not src or not dst:
                raise ValueError(f"Modulation entry requires non-empty 'source' and 'destination': {entry!r}")
            if src not in VITAL_MOD_SOURCES:
                raise ValueError(f"Unknown Vital modulation source {src!r}; use one of {', '.join(VITAL_MOD_SOURCES)}")
            _known_setting(dst, dst)
            _resolve_mod_amount(entry)

            existing_slot = next(
                (i + 1 for i, cur in enumerate(mods) if cur.get("source") == src and cur.get("destination") == dst),
                None,
            )
            if existing_slot is not None:
                _set_modulation_slot(settings, existing_slot, entry)
                continue

            free_slot = next(
                (i + 1 for i, cur in enumerate(mods) if not cur.get("source") and not cur.get("destination")),
                None,
            )
            if free_slot is None:
                raise ValueError(f"No free modulation slots left (max {MAX_MOD_SLOTS})")
            _set_modulation_slot(settings, free_slot, entry)


WavetableArg = dict[str, str | dict[str, Any]] | list[str | dict[str, Any] | None]
_WT_KEY_TO_IDX = {"1": 0, "osc_1": 0, "osc1": 0, "2": 1, "osc_2": 1, "osc2": 1, "3": 2, "osc_3": 2, "osc3": 2}


def _apply_wavetables(settings: dict[str, Any], wavetables: WavetableArg) -> set[int]:
    """Install wavetables per oscillator slot; return the set of 1-based slots that were set."""
    wts = settings.setdefault("wavetables", [make_wavetable_object("sine") for _ in range(3)])
    while len(wts) < 3:
        wts.append(make_wavetable_object("sine"))

    chosen: set[int] = set()
    if isinstance(wavetables, list):
        items = [(idx, wave) for idx, wave in enumerate(wavetables[:3]) if wave]
    elif isinstance(wavetables, dict):
        items = []
        for k, wave in wavetables.items():
            idx = _WT_KEY_TO_IDX.get(str(k).strip().lower())
            if idx is None:
                raise ValueError(f"Invalid wavetable target {k!r}; use osc_1, osc_2, or osc_3")
            items.append((idx, wave))
    else:
        raise ValueError("wavetables must be a dict {osc_N: name|spec} or a list of up to 3 names/specs")
    for idx, wave in items:
        wts[idx] = make_wavetable_object(wave if isinstance(wave, dict) else str(wave))
        chosen.add(idx + 1)
    return chosen


_UNNAMED_MACROS = {key: f"MACRO {i}" for i, (key, _) in enumerate(MACRO_SLOTS, 1)}  # as Vital writes them


def _macro_comment(macros: list[tuple[int, Any]]) -> str:
    return ", ".join(f"M{i}={label}" for i, label in macros if is_named_macro(label))


def _apply_macro_names(data: dict[str, Any], macro_names: dict[str, str] | list[str] | None) -> None:
    if not macro_names:
        return
    if isinstance(macro_names, list):
        pairs = [(f"macro{i + 1}", name) for i, name in enumerate(macro_names[:4])]
    else:
        pairs = []
        for k, name in macro_names.items():
            key = str(k).strip().lower().replace("_", "")
            key = key if key.startswith("macro") else f"macro{key}"
            if key not in {m for m, _ in MACRO_SLOTS}:
                raise ValueError(f"Invalid macro key {k!r}; use macro1..macro4")
            pairs.append((key, name))
    for key, name in pairs:
        label = " ".join(str(name).split())
        if BRAND_RE.search(label):
            raise ValueError("Third-party synth/brand names are prohibited in macro names")
        data[key] = label or _UNNAMED_MACROS[key]


# ---------------------------------------------------------------------------
# Public authoring API
# ---------------------------------------------------------------------------


def build_vital_preset_dict(
    preset_name: str,
    role: str,
    *,
    comments: str = "",
    preset_style: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetableArg | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
    lfo_shapes: dict[str, LfoShape] | None = None,
) -> dict[str, Any]:
    """Synthesize a .vital JSON dict from a neutral, silent base plus the author's sound design.

    Roles only set how the instrument plays. The author must enable at least one source and choose a
    wavetable for every enabled oscillator.
    """
    resolved_role = normalize_vital_role(role)
    if resolved_role is None or resolved_role not in ROLE_DEFAULTS:
        raise ValueError(f"Unknown Vital role {role!r}; choose from {sorted(ROLE_DEFAULTS)}")

    if not preset_name or not preset_name.strip():
        raise ValueError("preset_name must be a non-empty string")
    if BRAND_RE.search(preset_name) or (comments and BRAND_RE.search(comments)):
        raise ValueError("Third-party synth/brand names are prohibited in preset metadata")

    settings: dict[str, Any] = _base_vital_settings()
    settings["lfos"] = _default_lfos()
    settings["modulations"] = [{"destination": "", "source": ""} for _ in range(MAX_MOD_SLOTS)]
    settings["sample"] = _default_sample()
    settings["wavetables"] = [make_wavetable_object("sine") for _ in range(3)]
    for slot in range(1, MAX_MOD_SLOTS + 1):
        settings[f"modulation_{slot}_amount"] = 0.0
        settings[f"modulation_{slot}_power"] = 0.0
        settings[f"modulation_{slot}_bipolar"] = 0.0
        settings[f"modulation_{slot}_bypass"] = 0.0
        settings[f"modulation_{slot}_stereo"] = 0.0

    settings.update(ROLE_DEFAULTS[resolved_role])

    chosen = _apply_wavetables(settings, wavetables) if wavetables else set()
    if lfo_shapes:
        _apply_lfo_shapes(settings, lfo_shapes)
    if params:
        for k, v in params.items():
            raw_k, raw_v = _resolve_param_input(k, v)
            settings[raw_k] = raw_v
    if modulations or remove_modulations:
        _apply_modulations(settings, modulations=modulations, remove_modulations=remove_modulations)

    unchosen = [n for n in (1, 2, 3) if float(settings.get(f"osc_{n}_on", 0.0)) >= 0.5 and n not in chosen]
    if unchosen:
        raise ValueError(
            "Choose a wavetable for every enabled oscillator ("
            + ", ".join(f"osc_{n}" for n in unchosen)
            + "): pass wavetables={'osc_N': <built-in name or custom {'name','frames'} spec>}"
        )

    # Integration invariants
    settings["mpe_enabled"] = 0.0

    data: dict[str, Any] = {
        "author": "Valongo Audio",
        "comments": "",
        "preset_name": preset_name.strip(),
        "preset_style": (preset_style or ROLE_STYLE_LABELS[resolved_role]).strip(),
        "settings": settings,
        "synth_version": "1.0.7",
        "tuning": _default_tuning(),
    }
    data.update(_UNNAMED_MACROS)
    _apply_macro_names(data, macro_names)

    macro_doc = _macro_comment([(i, data[key]) for i, (key, _) in enumerate(MACRO_SLOTS, 1)])
    data["comments"] = (
        " ".join(comments.split())
        if comments and comments.strip()
        else f"Original Pazo {resolved_role} patch." + (f" Macros: {macro_doc}." if macro_doc else "")
    )

    errors = validate_vital_preset(data, role=resolved_role, allow_factory_casal_author=False)
    if errors:
        raise VitalValidationError(errors)
    return data


def create_vital_preset(
    output_path: str | Path,
    preset_name: str,
    role: str,
    *,
    comments: str = "",
    preset_style: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetableArg | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
    lfo_shapes: dict[str, LfoShape] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create a brand-new contract-validated .vital preset file on disk."""
    out = Path(output_path).expanduser()
    assert_allowed_vital_path(out)
    if out.suffix.lower() != ".vital":
        raise ValueError(f"Output path must end with '.vital', got {out}")
    if BRAND_RE.search(out.name):
        raise ValueError(f"Third-party brand name prohibited in filename {out.name!r}")
    refuse_to_replace(out, overwrite)

    data = build_vital_preset_dict(
        preset_name=preset_name,
        role=role,
        comments=comments,
        preset_style=preset_style,
        params=params,
        wavetables=wavetables,
        modulations=modulations,
        remove_modulations=remove_modulations,
        macro_names=macro_names,
        lfo_shapes=lfo_shapes,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    summary = describe_vital_preset_dict(data, role=role)
    return {
        "ok": True,
        "path": str(out),
        "preset_name": data["preset_name"],
        "role": normalize_vital_role(role),
        "author": data["author"],
        "contract_errors": [],
        "warnings": summary.pop("warnings"),
        "summary": summary,
    }


def edit_vital_preset(
    preset_path: str | Path,
    *,
    role: str | None = None,
    output_path: str | Path | None = None,
    preset_name: str | None = None,
    comments: str | None = None,
    preset_style: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetableArg | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, str]] | None = None,
    macro_names: dict[str, str] | list[str] | None = None,
    lfo_shapes: dict[str, LfoShape] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Edit an existing Pazo/user .vital preset, enforcing author='Valongo Audio' and the contract."""
    src = Path(preset_path).expanduser()
    assert_allowed_vital_path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Vital preset not found: {src}")

    dst = Path(output_path).expanduser() if output_path is not None else src
    assert_allowed_vital_path(dst)
    if dst.suffix.lower() != ".vital":
        raise ValueError(f"Output path must end with '.vital', got {dst}")
    if BRAND_RE.search(dst.name):
        raise ValueError(f"Third-party brand name prohibited in filename {dst.name!r}")
    if dst.resolve() != src.resolve():
        refuse_to_replace(dst, overwrite)

    data = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("settings"), dict):
        raise ValueError(f"Invalid Vital JSON structure in {src}")

    settings = data["settings"]
    if wavetables:
        _apply_wavetables(settings, wavetables)
    if lfo_shapes:
        _apply_lfo_shapes(settings, lfo_shapes)
    if params:
        for k, v in params.items():
            raw_k, raw_v = _resolve_param_input(k, v)
            settings[raw_k] = raw_v
    if modulations or remove_modulations:
        _apply_modulations(settings, modulations=modulations, remove_modulations=remove_modulations)

    if preset_name is not None:
        data["preset_name"] = preset_name.strip()
    if comments is not None:
        data["comments"] = " ".join(comments.split())
    if preset_style is not None:
        data["preset_style"] = preset_style.strip()

    # Always stamp author; macro names stay the author's
    data["author"] = "Valongo Audio"
    _apply_macro_names(data, macro_names)
    settings["mpe_enabled"] = 0.0

    resolved_role = normalize_vital_role(role) if role else infer_vital_role(data, dst)
    errors = validate_vital_preset(data, role=resolved_role, preset_path=dst, allow_factory_casal_author=False)
    if errors:
        raise VitalValidationError(errors)

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    summary = describe_vital_preset_dict(data, role=resolved_role)
    return {
        "ok": True,
        "path": str(dst),
        "preset_name": data["preset_name"],
        "role": resolved_role,
        "author": data["author"],
        "contract_errors": [],
        "warnings": summary.pop("warnings"),
        "summary": summary,
    }


def describe_vital_preset_dict(data: dict[str, Any], *, role: str | None = None, preset_path: Path | None = None) -> dict[str, Any]:
    """Return a concise musical summary (raw + human display units, modulations, contract check)."""
    settings = data.get("settings", {}) if isinstance(data, dict) else {}
    resolved_role = normalize_vital_role(role) if role else infer_vital_role(data, preset_path)
    errors = validate_vital_preset(data, role=resolved_role, preset_path=preset_path, allow_factory_casal_author=True)

    wts = settings.get("wavetables", [])
    oscs = []
    for i in (1, 2, 3):
        if float(settings.get(f"osc_{i}_on", 0.0)) >= 0.5:
            wt_name = wts[i - 1].get("name", f"WT {i}") if isinstance(wts, list) and len(wts) >= i else f"WT {i}"
            oscs.append(
                {
                    "osc": i,
                    "wavetable": wt_name,
                    "level_pct": round(unit_to_pct(float(settings.get(f"osc_{i}_level", 0.0))), 1),
                    "transpose": int(round(float(settings.get(f"osc_{i}_transpose", 0.0)))),
                    "unison": int(round(float(settings.get(f"osc_{i}_unison_voices", 1.0)))),
                    "destination": int(round(float(settings.get(f"osc_{i}_destination", 0.0)))),
                    "warp": int(round(float(settings.get(f"osc_{i}_distortion_type", 0.0)))),
                    "spectral_morph": int(round(float(settings.get(f"osc_{i}_spectral_morph_type", 0.0)))),
                }
            )

    key_display: dict[str, str] = {}
    for spec in KEY_PARAMS:
        if spec.key in settings and isinstance(settings[spec.key], (int, float)):
            key_display[spec.key] = _format_display_value(spec, float(settings[spec.key]))

    return {
        "preset_name": data.get("preset_name", ""),
        "author": data.get("author", ""),
        "preset_style": data.get("preset_style", ""),
        "role": resolved_role,
        "comments": data.get("comments", ""),
        "macros": {k: data[k] for k, _ in MACRO_SLOTS if is_named_macro(data.get(k))},
        "active_oscillators": oscs,
        "key_parameters": key_display,
        "modulations": extract_active_modulations(settings),
        "warnings": vital_preset_warnings(data, role=resolved_role, preset_path=preset_path),
        "contract_valid": not errors,
        "contract_errors": errors,
    }


def describe_vital_preset(preset_path: str | Path, *, role: str | None = None) -> dict[str, Any]:
    """Read and describe an allowed .vital preset file (blocking third-party Vital presets)."""
    path = Path(preset_path).expanduser()
    assert_allowed_vital_path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Vital preset not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    summary = describe_vital_preset_dict(data, role=role, preset_path=path)
    return {"ok": True, "path": str(path), **summary}


def _discover_vital_parameter(key: str) -> dict[str, Any]:
    family, _, rest = key.partition("_")
    instance, _, control = rest.partition("_")
    template = f"{family}.{control}" if instance.isdigit() or instance == "fx" else key
    facts = PUBLIC_PARAMETER_FACTS.get(key) or PUBLIC_PARAMETER_FACTS.get(template)
    spec = KEY_PARAM_MAP.get(key)
    if facts is None:
        return {"key": key, "unit": spec.unit if spec else None,
                "min_raw": spec.min_raw if spec else None, "max_raw": spec.max_raw if spec else None,
                "desc": spec.desc if spec else key.replace("_", " "),
                "source": "pazo" if spec else "installed_name_only"}
    label, lo, hi, default, display_unit, curve, scale, reciprocal = facts
    return {
        "key": key, "label": label, "min_raw": lo, "max_raw": hi, "default_raw": default,
        "unit": spec.unit if spec else "raw", "display_unit": display_unit,
        "display_curve": curve, "display_scale": scale, "display_reciprocal": reciprocal,
        "desc": spec.desc if spec else label,
        "source": "public_vital_source",
    }


def list_vital_parameters(*, prefix: str = "", search: str = "") -> dict[str, Any]:
    """Return curated key parameters, display-unit suffixes, available wavetables, role specs, and UI standard."""
    parameter_rows = [
        {"key": spec.key, "unit": spec.unit, "min_raw": spec.min_raw, "max_raw": spec.max_raw, "desc": spec.desc}
        for spec in KEY_PARAMS
        if spec.key.startswith(prefix) and search.casefold() in f"{spec.key} {spec.desc}".casefold()
    ]
    if prefix or search:
        candidates = [_discover_vital_parameter(key) for key in sorted(VITAL_PARAM_NAMES) if key.startswith(prefix)]
        rows = [row for row in candidates if search.casefold() in f"{row['key']} {row['desc']} {row.get('label', '')}".casefold()]
        return {"ok": True, "parameters": rows,
                "note": "Names match Vital 1.6.4; public-source bounds/defaults may vary by version. Null values are unverified."}
    return {
        "ok": True,
        "wavetables": list(WAVETABLE_NAMES),
        "parameter_lookup": "Use prefix or search to query all installed-profile names, including public-source ranges where known.",
        "custom_wavetable_spec": {
            "shape": "{'name': str, 'frames': [frame, ...]} with 1..64 frames; positions 0..256 (default evenly spread)",
            "frame_kinds": {
                "harmonics": "[[k, amp], [k, amp, phase_radians], ...] additive partials (k = 1..512)",
                "pulse": "duty cycle 0.05..0.95 (optional max_harmonics)",
                "formants": "formant centres in harmonic numbers, e.g. [3, 9] (optional bandwidth)",
                "samples": "8..8192 numbers describing one cycle (resampled to 2048)",
                "shape": "a built-in wavetable name (its first frame)",
            },
            "motion": "Multi-frame tables morph with osc_N_wave_frame; modulate it to make the timbre move",
        },
        "display_unit_suffixes": {
            "_hz": "Frequency in Hz -> Vital semitones (filters/EQ/FX cutoffs) or log2(Hz) (LFO rate)",
            "_ms": "Duration in ms -> fourth-root seconds (envelopes) or log2(s) (portamento/reverb decay)",
            "_s": "Duration in seconds -> fourth-root seconds (envelopes) or log2(s) (portamento/reverb decay)",
            "_pct": "Percentage 0..100 -> normalized 0..1 (levels, mixes, resonance, sustain, spread)",
            "_db": "Master volume in dB (volume_db -> 0..7760) or drive/gain in dB",
        },
        "roles": sorted(ROLE_DEFAULTS),
        "role_defaults": ROLE_DEFAULTS,
        "ui_standard": VITAL_UI_STANDARD,
        "parameters": parameter_rows,
    }
