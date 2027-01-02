"""Original pure-Python Surge XT (.fxp / <patch> XML) preset authoring, editing, and inspection.

Synthesizes 100 % original Surge XT presets from scratch (revision 22 or 32)
with zero third-party preset dependencies. The sound is entirely the author's choice:
the base patch plays a neutral Scene A with no filter, roles set voice mode, polyphony, velocity and initial filter routing, and the validator
rejects only what cannot work (builders/surge_state.py).
FX rack conventions: S1 = Reverb 2 send, S2 = Delay send (both at 0 until the author
raises a send); every other slot is free.
"""

from __future__ import annotations

import base64
import difflib
import functools
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from .builders.surge_state import (
    MOD_SOURCE_AMP_EG,
    MOD_SOURCE_FILTER_EG,
    MOD_SOURCE_KEYTRACK,
    MOD_SOURCE_MACRO_1,
    MOD_SOURCE_MACRO_2,
    MOD_SOURCE_MACRO_3,
    MOD_SOURCE_MACRO_4,
    MOD_SOURCE_MACRO_5,
    MOD_SOURCE_MACRO_6,
    MOD_SOURCE_MACRO_7,
    MOD_SOURCE_MACRO_8,
    MOD_SOURCE_MODWHEEL,
    MOD_SOURCE_PITCHBEND,
    MOD_SOURCE_SCENE_LFO_1,
    MOD_SOURCE_TIMBRE,
    MOD_SOURCE_VELOCITY,
    MOD_SOURCE_VOICE_LFO_1,
    MOD_SOURCE_VOICE_LFO_2,
    MOD_SOURCE_VOICE_LFO_3,
    SURGE_ROLES,
    VOICE_ONLY_MOD_SOURCES,
    SurgeValidationError,
    extract_surge_modulations,
    infer_surge_role,
    is_surge_scene_param,
    load_surge_fxp_parts,
    load_surge_fxp_payload,
    normalize_surge_role,
    playing_scenes,
    surge_preset_warnings,
    validate_surge_patch,
)
from .builders.vital_state import BRAND_RE, is_named_macro
from .paths import refuse_to_replace
from .state_packers import (
    SURGE_WT_MAX_SIZE,
    SURGE_WT_MAX_TABLES,
    inspect_surge_wt,
    pack_surge_fxp,
    pack_surge_wt,
)
from .surge_fx_catalog import effect_parameters
from .surge_fx_data import build_convolution_blocks
from .surge_version import LEGACY_SURGE_REVISION, SURGE_14_REVISION, surge_target

SURGE_PATCH_REVISION = str(LEGACY_SURGE_REVISION)
SURGE_DEFAULT_WT_FRAME_SIZE = 2048
SURGE_WAVETABLE_OSC_TYPES = frozenset({2, 7})  # wavetable (2), window (7)

SURGE_WAVETABLE_NAMES: tuple[str, ...] = (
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

ROLE_CATEGORY_LABELS: dict[str, str] = {
    "bass": "Pazo/Bass",
    "chords": "Pazo/Chords",
    "arpeggio": "Pazo/Arpeggio",
    "melody": "Pazo/Melody",
    "pad": "Pazo/Pad",
}

# Verified Surge XT 1.3.4 enum tables
OSC_TYPES: dict[str, int] = {
    "classic": 0,
    "sine": 1,
    "wavetable": 2,
    "sh_noise": 3,
    "audio_in": 4,
    "fm3": 5,
    "fm2": 6,
    "window": 7,
    "modern": 8,
    "string": 9,
    "twist": 10,
    "alias": 11,
}
OSC_TYPE_NAMES: dict[int, str] = {v: k for k, v in OSC_TYPES.items()}


class OscControl(NamedTuple):
    """One of the seven controls of an oscillator type, as Surge XT 1.3.4 defines it."""

    name: str
    lo: float
    hi: float
    unit: str = "raw"  # "raw", "int" or "hz" (semitones from 440 Hz)
    options: str = ""


_UNISON = (OscControl("Unison Detune", 0, 1), OscControl("Unison Voices", 1, 16, "int"))
_LOW_CUT = OscControl("Low Cut", -60, 70, "hz", "off until set")
_HIGH_CUT = OscControl("High Cut", -60, 70, "hz", "off until set")

OSC_TYPE_PARAMS: dict[int, tuple[OscControl, ...]] = {
    OSC_TYPES["classic"]: (
        OscControl("Shape", -1, 1, options="-1 pulse, 0 saw, 1 dual saw"),
        OscControl("Width 1", 0, 1),
        OscControl("Width 2", 0, 1),
        OscControl("Sub Mix", 0, 1),
        OscControl("Sync", 0, 60, options="semitones"),
        *_UNISON,
    ),
    OSC_TYPES["sine"]: (
        OscControl("Shape", 0, 27, "int", "0 is a pure sine"),
        OscControl("Feedback", -1, 1),
        OscControl("FM Behavior", 0, 1, "int"),
        _LOW_CUT,
        _HIGH_CUT,
        *_UNISON,
    ),
    OSC_TYPES["wavetable"]: (
        OscControl("Morph", 0, 1, options="across frames"),
        OscControl("Skew Vertical", -1, 1),
        OscControl("Saturate", 0, 1),
        OscControl("Formant", 0, 60, options="semitones"),
        OscControl("Skew Horizontal", -1, 1),
        *_UNISON,
    ),
    OSC_TYPES["window"]: (
        OscControl("Morph", 0, 1, options="across frames"),
        OscControl("Formant", -60, 60, options="semitones"),
        OscControl("Window", 0, 8, "int", "Triangle, Cosine, Blend 1, Blend 2, Blend 3, Ramp, Sine, Square, Saw"),
        _LOW_CUT,
        _HIGH_CUT,
        *_UNISON,
    ),
    OSC_TYPES["modern"]: (
        OscControl("Sawtooth", -1, 1),
        OscControl("Pulse", -1, 1),
        OscControl("Triangle", -1, 1),
        OscControl("Width", 0, 1),
        OscControl("Sync", 0, 60, options="semitones"),
        *_UNISON,
    ),
    OSC_TYPES["sh_noise"]: (
        OscControl("Correlation", -1, 1),
        OscControl("Width", 0, 1),
        _LOW_CUT,
        _HIGH_CUT,
        OscControl("Sync", 0, 60, options="semitones"),
        *_UNISON,
    ),
    OSC_TYPES["fm2"]: (
        OscControl("M1 Amount", 0, 1),
        OscControl("M1 Ratio", 1, 32, "int"),
        OscControl("M2 Amount", 0, 1),
        OscControl("M2 Ratio", 1, 32, "int"),
        OscControl("M1/2 Offset", -10, 10, options="Hz"),
        OscControl("M1/2 Phase", 0, 1),
        OscControl("Feedback", -1, 1),
    ),
    OSC_TYPES["fm3"]: (
        OscControl("M1 Amount", 0, 1),
        OscControl("M1 Ratio", 0, 32),
        OscControl("M2 Amount", 0, 1),
        OscControl("M2 Ratio", 0, 32),
        OscControl("M3 Amount", 0, 1),
        OscControl("M3 Frequency", -60, 70, "hz"),
        OscControl("Feedback", -1, 1),
    ),
    OSC_TYPES["string"]: (
        OscControl(
            "Exciter", 0, 14, "int",
            "burst: 0 noise, 1 pink noise, 2 sine, 3 triangle, 4 ramp, 5 square, 6 sweep; "
            "constant: 7 noise, 8 pink noise, 9 sine, 10 triangle, 11 ramp, 12 square, 13 sweep, 14 audio in",
        ),
        OscControl("Exciter Level", 0, 1),
        OscControl("String 1 Decay", 0, 1),
        OscControl("String 2 Decay", 0, 1),
        OscControl("String 2 Detune", -1, 1),
        OscControl("String Balance", -1, 1),
        OscControl("Stiffness", -1, 1),
    ),
    OSC_TYPES["twist"]: (
        OscControl(
            "Engine", 0, 15, "int",
            "0 Waveforms, 1 Waveshaper, 2 2-Operator FM, 3 Formant/PD, 4 Harmonic, 5 Wavetable, 6 Chords, "
            "7 Vowels/Speech, 8 Granular Cloud, 9 Filtered Noise, 10 Particle Noise, 11 Inharmonic String, "
            "12 Modal Resonator, 13 Analog Kick, 14 Analog Snare, 15 Analog Hi-Hat",
        ),
        OscControl("Harmonics", -1, 1),
        OscControl("Timbre", -1, 1),
        OscControl("Morph", -1, 1),
        OscControl("Aux Mix", -1, 1),
        OscControl("LPG Response", 0, 1, options="off until set"),
        OscControl("LPG Decay", 0, 1),
    ),
    OSC_TYPES["alias"]: (
        OscControl(
            "Shape", 0, 17, "int",
            "0 Sine, 1 Ramp, 2 Pulse, 3 Noise, 4-8 memory data, 9 Audio In, 10-16 TX 2-8, 17 Additive",
        ),
        OscControl("Wrap", 0, 1),
        OscControl("Mask", 0, 1),
        OscControl("Threshold", 0, 1),
        OscControl("Bitcrush", 1, 8, options="bits"),
        *_UNISON,
    ),
}


def _osc_controls(type_id: int, revision: int) -> tuple[OscControl, ...]:
    controls = OSC_TYPE_PARAMS.get(type_id, ())
    if revision >= SURGE_14_REVISION and type_id == OSC_TYPES["sine"]:
        return (OscControl("Shape", 0, 31, "int", "0 is a pure sine; 28..31 are the legacy TX waveforms"), *controls[1:])
    return controls

FILTER_TYPES: dict[str, int] = {
    "off": 0,
    "lp12": 1,
    "lp24": 2,
    "legacy_ladder": 3,
    "hp12": 4,
    "hp24": 5,
    "bp12": 6,
    "notch12": 7,
    "comb_pos": 8,
    "sample_hold": 9,
    "vintage_ladder": 10,
    "obxd12": 11,
    "obxd24": 12,
    "k35_lp": 13,
    "k35_hp": 14,
    "diode": 15,
    "lp_warp": 16,
    "hp_warp": 17,
    "bp24": 23,
    "comb_neg": 25,
    "tripole": 33,
}
FILTER_TYPE_NAMES: dict[int, str] = {v: k for k, v in FILTER_TYPES.items()}
FILTER_TYPES_14 = {
    "fast_svf": 34,
    "xpander": 35,
    "cascade_svf_lp": 36,
    "cascade_svf_hp": 37,
    "cascade_svf_bp": 38,
    "cascade_svf_notch": 39,
    "cascade_svf_peak": 40,
    "cascade_svf_allpass": 41,
}
FILTER_TYPE_NAMES.update({v: k for k, v in FILTER_TYPES_14.items()})

FILTER_SUBTYPES_14 = {
    "fast_svf": ["LP", "HP", "BP", "Notch", "Peak", "Allpass", "Bell", "Low Shelf", "High Shelf"],
    "xpander": ["LP1", "LP2", "LP3", "LP4", "HP1", "HP2", "HP3", "BP2", "BP4", "N2",
                "PH3", "HP2+LP1", "HP3+LP1", "N2+LP1", "PH3+LP1"],
    "vintage_ladder": ["Type 1", "Type 1 Compensated", "Type 2", "Type 2 Compensated", "Type 3", "Type 3 Compensated"],
    "obxd24": ["6 dB", "12 dB", "18 dB", "24 dB", "24 dB (Legacy)"],
}

WAVESHAPER_TYPES: dict[str, int] = {
    "off": 0,
    "soft": 1,
    "hard": 2,
    "asym": 3,
    "sine": 4,
    "digital": 5,
    "fold": 14,
    "double_fold": 15,
    "west_coast": 16,
    "fuzz": 24,
    "medium": 40,
    "ojd": 41,
}
WAVESHAPER_TYPE_NAMES: dict[int, str] = {v: k for k, v in WAVESHAPER_TYPES.items()}

PLAY_MODES: dict[str, int] = {
    "poly": 0,
    "mono": 1,
    "mono_st": 2,
    "mono_fp": 3,
    "mono_st_fp": 4,
    "latch": 5,
}
PLAY_MODE_NAMES: dict[int, str] = {v: k for k, v in PLAY_MODES.items()}

FX_TYPES: dict[str, int] = {
    "off": 0,
    "delay": 1,
    "reverb1": 2,
    "phaser": 3,
    "rotary": 4,
    "distortion": 5,
    "eq": 6,
    "freq_shift": 7,
    "conditioner": 8,
    "chorus": 9,
    "vocoder": 10,
    "reverb2": 11,
    "flanger": 12,
    "ring_mod": 13,
    "neuron": 15,
    "graphic_eq": 16,
    "resonator": 17,
    "chow": 18,
    "exciter": 19,
    "ensemble": 20,
    "combulator": 21,
    "nimbus": 22,
    "tape": 23,
    "waveshaper": 25,
    "mid_side": 26,
    "spring_reverb": 27,
    "bonsai": 28,
}
FX_TYPE_NAMES: dict[int, str] = {v: k for k, v in FX_TYPES.items()}
FX_TYPES_14 = {"floaty_delay": 30, "convolution": 31}
FX_TYPE_NAMES.update({v: k for k, v in FX_TYPES_14.items()})
FX_DEFAULTS_14 = {
    30: {f"p{i}": value for i, value in enumerate((-1.73697, 1.0, 0.5, 0.0, 0.5, 0.0, 0.0, 0.0, 0.0, -60.0, 0.3))},
    31: {"p0": 0.0, "p1": 1.0, "p2": 0.0, "p3": {"value": 0.0, "deactivated": 1},
         "p4": {"value": 0.0, "deactivated": 1}, "p5": 0.0, "p6": {"value": -60.0, "deactivated": 1},
         "p7": {"value": 70.0, "deactivated": 1}, "p8": 0.3},
}


def _filter_types(revision: int) -> dict[str, int]:
    return FILTER_TYPES | FILTER_TYPES_14 if revision >= SURGE_14_REVISION else FILTER_TYPES


def _fx_types(revision: int) -> dict[str, int]:
    return FX_TYPES | FX_TYPES_14 if revision >= SURGE_14_REVISION else FX_TYPES

# Standardized FX rack slot conventions (1-indexed Surge XT XML slot tags)
FX_SLOT_ALIASES: dict[str, int] = {
    "a1": 1,
    "drive": 1,
    "a2": 2,
    "mod": 2,
    "chorus": 2,
    "b1": 3,
    "b2": 4,
    "s1": 5,
    "send1": 5,
    "reverb": 5,
    "s2": 6,
    "send2": 6,
    "delay": 6,
    "g1": 7,
    "global1": 7,
    "eq": 7,
    "g2": 8,
    "global2": 8,
    "limiter": 8,
    "conditioner": 8,
    "a3": 9,
    "a4": 10,
    "b3": 11,
    "b4": 12,
    "s3": 13,
    "send3": 13,
    "s4": 14,
    "send4": 14,
    "g3": 15,
    "global3": 15,
    "g4": 16,
    "global4": 16,
}

FX_SLOT_LABELS: dict[int, str] = {
    1: "A1 (Scene A insert)",
    2: "A2 (Scene A insert)",
    3: "B1 (Scene B insert)",
    4: "B2 (Scene B insert)",
    5: "Send 1",
    6: "Send 2",
    7: "Global 1",
    8: "Global 2",
    9: "A3 (Scene A insert)",
    10: "A4 (Scene A insert)",
    11: "B3 (Scene B insert)",
    12: "B4 (Scene B insert)",
    13: "Send 3",
    14: "Send 4",
    15: "Global 3",
    16: "Global 4",
}

MOD_SOURCE_ALIASES: dict[str, int] = {
    "velocity": MOD_SOURCE_VELOCITY,
    "vel": MOD_SOURCE_VELOCITY,
    "keytrack": MOD_SOURCE_KEYTRACK,
    "pitch_bend": MOD_SOURCE_PITCHBEND,
    "pitchbend": MOD_SOURCE_PITCHBEND,
    "mod_wheel": MOD_SOURCE_MODWHEEL,
    "modwheel": MOD_SOURCE_MODWHEEL,
    "cc1": MOD_SOURCE_MODWHEEL,
    "macro1": MOD_SOURCE_MACRO_1,
    "macro_1": MOD_SOURCE_MACRO_1,
    "macro_control_1": MOD_SOURCE_MACRO_1,
    "brightness": MOD_SOURCE_MACRO_1,
    "macro2": MOD_SOURCE_MACRO_2,
    "macro_2": MOD_SOURCE_MACRO_2,
    "macro_control_2": MOD_SOURCE_MACRO_2,
    "movement": MOD_SOURCE_MACRO_2,
    "macro3": MOD_SOURCE_MACRO_3,
    "macro_3": MOD_SOURCE_MACRO_3,
    "macro_control_3": MOD_SOURCE_MACRO_3,
    "space": MOD_SOURCE_MACRO_3,
    "macro4": MOD_SOURCE_MACRO_4,
    "macro_4": MOD_SOURCE_MACRO_4,
    "macro_control_4": MOD_SOURCE_MACRO_4,
    "grit": MOD_SOURCE_MACRO_4,
    "macro5": MOD_SOURCE_MACRO_5,
    "macro_5": MOD_SOURCE_MACRO_5,
    "macro_control_5": MOD_SOURCE_MACRO_5,
    "macro6": MOD_SOURCE_MACRO_6,
    "macro_6": MOD_SOURCE_MACRO_6,
    "macro_control_6": MOD_SOURCE_MACRO_6,
    "macro7": MOD_SOURCE_MACRO_7,
    "macro_7": MOD_SOURCE_MACRO_7,
    "macro_control_7": MOD_SOURCE_MACRO_7,
    "macro8": MOD_SOURCE_MACRO_8,
    "macro_8": MOD_SOURCE_MACRO_8,
    "macro_control_8": MOD_SOURCE_MACRO_8,
    "amp_eg": MOD_SOURCE_AMP_EG,
    "ampeg": MOD_SOURCE_AMP_EG,
    "filter_eg": MOD_SOURCE_FILTER_EG,
    "filtereg": MOD_SOURCE_FILTER_EG,
    "lfo1": MOD_SOURCE_VOICE_LFO_1,
    "lfo_1": MOD_SOURCE_VOICE_LFO_1,
    "lfo2": MOD_SOURCE_VOICE_LFO_2,
    "lfo_2": MOD_SOURCE_VOICE_LFO_2,
    "lfo3": MOD_SOURCE_VOICE_LFO_3,
    "lfo_3": MOD_SOURCE_VOICE_LFO_3,
    "slfo1": MOD_SOURCE_SCENE_LFO_1,
    "scene_lfo_1": MOD_SOURCE_SCENE_LFO_1,
    "timbre": MOD_SOURCE_TIMBRE,
    # With MPE off Timbre ignores CC 74; Pazo maps CC 74 to Macro 3.
    "slide": MOD_SOURCE_MACRO_3,
    "cc74": MOD_SOURCE_MACRO_3,
}
MOD_SOURCE_NAMES: dict[int, str] = {
    MOD_SOURCE_VELOCITY: "velocity",
    MOD_SOURCE_KEYTRACK: "keytrack",
    MOD_SOURCE_PITCHBEND: "pitch_bend",
    MOD_SOURCE_MODWHEEL: "mod_wheel",
    MOD_SOURCE_MACRO_1: "macro1",
    MOD_SOURCE_MACRO_2: "macro2",
    MOD_SOURCE_MACRO_3: "macro3",
    MOD_SOURCE_MACRO_4: "macro4",
    MOD_SOURCE_MACRO_5: "macro5",
    MOD_SOURCE_MACRO_6: "macro6",
    MOD_SOURCE_MACRO_7: "macro7",
    MOD_SOURCE_MACRO_8: "macro8",
    MOD_SOURCE_AMP_EG: "amp_eg",
    MOD_SOURCE_FILTER_EG: "filter_eg",
    MOD_SOURCE_VOICE_LFO_1: "lfo1",
    MOD_SOURCE_VOICE_LFO_2: "lfo2",
    MOD_SOURCE_VOICE_LFO_3: "lfo3",
    MOD_SOURCE_SCENE_LFO_1: "slfo1",
    MOD_SOURCE_TIMBRE: "timbre",
}
for _index in range(6):
    MOD_SOURCE_ALIASES[f"lfo{_index + 1}"] = MOD_SOURCE_VOICE_LFO_1 + _index
    MOD_SOURCE_ALIASES[f"slfo{_index + 1}"] = MOD_SOURCE_SCENE_LFO_1 + _index
    MOD_SOURCE_NAMES[MOD_SOURCE_VOICE_LFO_1 + _index] = f"lfo{_index + 1}"
    MOD_SOURCE_NAMES[MOD_SOURCE_SCENE_LFO_1 + _index] = f"slfo{_index + 1}"


# ---------------------------------------------------------------------------
# Display-unit <-> Surge XT raw XML parameter conversions (verified vs 1.3.4)
# ---------------------------------------------------------------------------


def hz_to_surge_pitch(hz: float) -> float:
    """Convert Hz to Surge XT filter cutoff semitones relative to 440 Hz (-60..+70)."""
    clamped = max(13.75, min(25088.0, float(hz)))
    return max(-60.0, min(70.0, 12.0 * math.log2(clamped / 440.0)))


def surge_pitch_to_hz(semitones: float) -> float:
    """Convert Surge XT filter cutoff semitones (0 = 440 Hz) to Hz."""
    return 440.0 * (2.0 ** (float(semitones) / 12.0))


def seconds_to_surge_log2(seconds: float, *, lo: float = -8.0, hi: float = 5.0) -> float:
    """Convert duration in seconds to Surge XT log2(seconds) (-8..+5)."""
    sec = float(seconds)
    if sec <= 0.0:
        return lo
    return max(lo, min(hi, math.log2(sec)))


def surge_log2_to_seconds(raw: float) -> float:
    return 2.0 ** float(raw)


def hz_to_surge_lfo_rate(hz: float, *, lo: float = -7.0, hi: float = 9.0) -> float:
    """Convert LFO rate in Hz to Surge XT log2(Hz)."""
    clamped = max(2.0 ** lo, float(hz))
    return max(lo, min(hi, math.log2(clamped)))


def surge_lfo_rate_to_hz(raw: float) -> float:
    return 2.0 ** float(raw)


def db_to_surge_amp(db: float) -> float:
    """Convert dB (-inf..+6 dB) to Surge XT cubic amplitude (gain = raw^3)."""
    val = float(db)
    if val <= -96.0:
        return 0.0
    return max(0.0, min(1.259921, 10.0 ** (val / 60.0)))


def surge_amp_to_db(raw: float) -> float:
    val = max(0.0, float(raw))
    if val <= 1e-6:
        return -96.0
    return 60.0 * math.log10(val)


def pct_to_unit(pct: float) -> float:
    return max(0.0, min(1.0, float(pct) / 100.0))


def unit_to_pct(raw: float) -> float:
    return float(raw) * 100.0


@dataclass(frozen=True)
class SurgeParamSpec:
    alias: str
    xml_tag: str
    val_type: int  # 0=int, 2=float
    unit: str  # "hz", "log2_s", "log2_hz", "db", "amp", "pct", "raw", "int", "bool", "osc_type", "filter_type", "ws_type", "playmode"
    min_raw: float
    max_raw: float
    desc: str


KEY_SURGE_PARAMS: tuple[SurgeParamSpec, ...] = (
    SurgeParamSpec("volume", "volume", 2, "db", -48.0, 6.0, "Global master volume (dB; global params accept only global/macro mod sources, use scene_volume for velocity/EG/LFO)"),
    SurgeParamSpec("polylimit", "polylimit", 0, "int", 1.0, 64.0, "Voice polyphony limit"),
    SurgeParamSpec("scene_mode", "scenemode", 0, "int", 0.0, 3.0, "Which scenes play: 0=Single (Scene A), 1=Key Split at split_key, 2=Dual (A and B layered), 3=Channel Split. Scene B takes every scene control with b_ in front: b_osc1_type, b_filter1_cutoff_hz"),
    SurgeParamSpec("split_key", "splitkey", 0, "int", 0.0, 127.0, "First MIDI note of Scene B in Key Split"),
    SurgeParamSpec("playmode", "a_polymode", 0, "playmode", 0.0, 5.0, "Scene A play mode (poly/mono/mono_st/mono_fp/mono_st_fp)"),
    SurgeParamSpec("portamento", "a_portamento", 2, "log2_s", -8.0, 2.0, "Scene A portamento time (-8=off)"),
    SurgeParamSpec("scene_volume", "a_volume", 2, "amp", 0.0, 1.0, "Scene A volume (cubic amp)"),
    SurgeParamSpec("width", "a_pan2", 2, "raw", -1.0, 1.0, "Scene A stereo width (0=mono, 1=full)"),
    SurgeParamSpec("vca_velsense", "a_vca_velsense", 2, "db", -48.0, 48.0, "Velocity -> VCA sensitivity (dB)"),
    SurgeParamSpec("drift", "a_drift", 2, "pct", 0.0, 1.0, "Analog oscillator pitch drift"),
    SurgeParamSpec("lowcut", "a_lowcut", 2, "hz", -72.0, 70.0, "Scene A pre-FX highpass cutoff"),
    SurgeParamSpec("send1", "a_send_fx_1", 2, "amp", 0.0, 1.0, "Send 1 level (slot s1: Reverb 2 until you load another effect)"),
    SurgeParamSpec("send2", "a_send_fx_2", 2, "amp", 0.0, 1.0, "Send 2 level (slot s2: Delay until you load another effect)"),
    SurgeParamSpec("send3", "a_send_fx_3", 2, "amp", 0.0, 1.0, "Send 3 level (slot s3, empty until you load an effect)"),
    SurgeParamSpec("send4", "a_send_fx_4", 2, "amp", 0.0, 1.0, "Send 4 level (slot s4, empty until you load an effect)"),
    # Oscillators 1-3
    SurgeParamSpec("osc1_type", "a_osc1_type", 0, "osc_type", 0.0, 11.0, "Osc 1 algorithm (classic/sine/fm2/fm3/modern/string/twist/...)"),
    SurgeParamSpec("osc1_octave", "a_osc1_octave", 0, "int", -3.0, 3.0, "Osc 1 octave offset"),
    SurgeParamSpec("osc1_pitch", "a_osc1_pitch", 2, "raw", -12.0, 12.0, "Osc 1 semitone/fine pitch"),
    SurgeParamSpec("osc1_level", "a_level_o1", 2, "amp", 0.0, 1.0, "Osc 1 mixer level"),
    SurgeParamSpec("osc1_mute", "a_mute_o1", 0, "bool", 0.0, 1.0, "Osc 1 mute (0=on, 1=muted)"),
    SurgeParamSpec("osc1_param0", "a_osc1_param0", 2, "raw", -1.0, 1.0, "Osc 1 control 0: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_param1", "a_osc1_param1", 2, "raw", -1.0, 1.0, "Osc 1 control 1: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_param2", "a_osc1_param2", 2, "raw", -1.0, 1.0, "Osc 1 control 2: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_param3", "a_osc1_param3", 2, "raw", -60.0, 70.0, "Osc 1 control 3: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_param4", "a_osc1_param4", 2, "raw", -60.0, 70.0, "Osc 1 control 4: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_param5", "a_osc1_param5", 2, "raw", 0.0, 1.0, "Osc 1 control 5: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc1_unison", "a_osc1_param6", 0, "int", 1.0, 16.0, "Osc 1 unison voices (types with unison only, see oscillator_params)"),
    SurgeParamSpec("osc2_type", "a_osc2_type", 0, "osc_type", 0.0, 11.0, "Osc 2 algorithm"),
    SurgeParamSpec("osc2_octave", "a_osc2_octave", 0, "int", -3.0, 3.0, "Osc 2 octave offset"),
    SurgeParamSpec("osc2_pitch", "a_osc2_pitch", 2, "raw", -12.0, 12.0, "Osc 2 semitone/fine pitch"),
    SurgeParamSpec("osc2_level", "a_level_o2", 2, "amp", 0.0, 1.0, "Osc 2 mixer level"),
    SurgeParamSpec("osc2_mute", "a_mute_o2", 0, "bool", 0.0, 1.0, "Osc 2 mute (0=on, 1=muted)"),
    SurgeParamSpec("osc2_param0", "a_osc2_param0", 2, "raw", -1.0, 1.0, "Osc 2 control 0: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_param1", "a_osc2_param1", 2, "raw", -1.0, 1.0, "Osc 2 control 1: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_param2", "a_osc2_param2", 2, "raw", -1.0, 1.0, "Osc 2 control 2: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_param3", "a_osc2_param3", 2, "raw", -60.0, 70.0, "Osc 2 control 3: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_param4", "a_osc2_param4", 2, "raw", -60.0, 70.0, "Osc 2 control 4: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_param5", "a_osc2_param5", 2, "raw", 0.0, 1.0, "Osc 2 control 5: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc2_unison", "a_osc2_param6", 0, "int", 1.0, 16.0, "Osc 2 unison voices (types with unison only, see oscillator_params)"),
    SurgeParamSpec("osc3_type", "a_osc3_type", 0, "osc_type", 0.0, 11.0, "Osc 3 algorithm"),
    SurgeParamSpec("osc3_octave", "a_osc3_octave", 0, "int", -3.0, 3.0, "Osc 3 octave offset"),
    SurgeParamSpec("osc3_level", "a_level_o3", 2, "amp", 0.0, 1.0, "Osc 3 mixer level"),
    SurgeParamSpec("osc3_mute", "a_mute_o3", 0, "bool", 0.0, 1.0, "Osc 3 mute (0=on, 1=muted)"),
    SurgeParamSpec("osc3_pitch", "a_osc3_pitch", 2, "raw", -12.0, 12.0, "Osc 3 semitone/fine pitch"),
    SurgeParamSpec("osc3_param0", "a_osc3_param0", 2, "raw", -1.0, 1.0, "Osc 3 control 0: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_param1", "a_osc3_param1", 2, "raw", -1.0, 1.0, "Osc 3 control 1: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_param2", "a_osc3_param2", 2, "raw", -1.0, 1.0, "Osc 3 control 2: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_param3", "a_osc3_param3", 2, "raw", -60.0, 70.0, "Osc 3 control 3: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_param4", "a_osc3_param4", 2, "raw", -60.0, 70.0, "Osc 3 control 4: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_param5", "a_osc3_param5", 2, "raw", 0.0, 1.0, "Osc 3 control 5: depends on the type, see oscillator_params"),
    SurgeParamSpec("osc3_unison", "a_osc3_param6", 0, "int", 1.0, 16.0, "Osc 3 unison voices (types with unison only, see oscillator_params)"),
    # Filters & Waveshaper
    SurgeParamSpec("filter1_type", "a_filter1_type", 0, "filter_type", 0.0, 33.0, "Filter 1 model (vintage_ladder/obxd12/obxd24/k35_lp/diode/lp24/...)"),
    SurgeParamSpec("filter1_subtype", "a_filter1_subtype", 0, "int", 0.0, 11.0, "Filter 1 subtype"),
    SurgeParamSpec("filter1_cutoff", "a_filter1_cutoff", 2, "hz", -60.0, 70.0, "Filter 1 cutoff frequency"),
    SurgeParamSpec("filter1_resonance", "a_filter1_resonance", 2, "pct", 0.0, 1.0, "Filter 1 resonance"),
    SurgeParamSpec("filter1_envmod", "a_filter1_envmod", 2, "raw", -96.0, 96.0, "Filter EG -> Filter 1 cutoff depth (semitones)"),
    SurgeParamSpec("filter1_keytrack", "a_filter1_keytrack", 2, "raw", -1.0, 1.0, "Filter 1 keytracking"),
    SurgeParamSpec("filter2_type", "a_filter2_type", 0, "filter_type", 0.0, 33.0, "Filter 2 model"),
    SurgeParamSpec("filter2_cutoff", "a_filter2_cutoff", 2, "hz", -60.0, 70.0, "Filter 2 cutoff frequency"),
    SurgeParamSpec("filter2_resonance", "a_filter2_resonance", 2, "pct", 0.0, 1.0, "Filter 2 resonance"),
    SurgeParamSpec("waveshaper_type", "a_ws_type", 0, "ws_type", 0.0, 42.0, "Waveshaper model (off/soft/hard/asym/fold/ojd/fuzz)"),
    SurgeParamSpec("waveshaper_drive", "a_ws_drive", 2, "db", -24.0, 48.0, "Waveshaper drive (dB)"),
    # Envelopes & LFOs (fixed slot roles)
    SurgeParamSpec("amp_attack", "a_env1_attack", 2, "log2_s", -8.0, 5.0, "Amp EG attack"),
    SurgeParamSpec("amp_decay", "a_env1_decay", 2, "log2_s", -8.0, 5.0, "Amp EG decay"),
    SurgeParamSpec("amp_sustain", "a_env1_sustain", 2, "pct", 0.0, 1.0, "Amp EG sustain"),
    SurgeParamSpec("amp_release", "a_env1_release", 2, "log2_s", -8.0, 5.0, "Amp EG release"),
    SurgeParamSpec("filter_attack", "a_env2_attack", 2, "log2_s", -8.0, 5.0, "Filter EG attack"),
    SurgeParamSpec("filter_decay", "a_env2_decay", 2, "log2_s", -8.0, 5.0, "Filter EG decay"),
    SurgeParamSpec("filter_sustain", "a_env2_sustain", 2, "pct", 0.0, 1.0, "Filter EG sustain"),
    SurgeParamSpec("filter_release", "a_env2_release", 2, "log2_s", -8.0, 5.0, "Filter EG release"),
    SurgeParamSpec("lfo1_rate", "a_lfo0_rate", 2, "log2_hz", -7.0, 9.0, "Voice LFO 1 rate"),
    SurgeParamSpec("lfo1_amp", "a_lfo0_magnitude", 2, "pct", 0.0, 1.0, "Voice LFO 1 amplitude"),
    SurgeParamSpec("lfo2_rate", "a_lfo1_rate", 2, "log2_hz", -7.0, 9.0, "Voice LFO 2 rate"),
    SurgeParamSpec("lfo2_amp", "a_lfo1_magnitude", 2, "pct", 0.0, 1.0, "Voice LFO 2 amplitude"),
    SurgeParamSpec("lfo3_rate", "a_lfo2_rate", 2, "log2_hz", -7.0, 9.0, "Voice LFO 3 rate"),
    SurgeParamSpec("lfo3_amp", "a_lfo2_magnitude", 2, "pct", 0.0, 1.0, "Voice LFO 3 amplitude"),
    # Mixer extras, FM and filter routing
    SurgeParamSpec("noise_level", "a_level_noise", 2, "amp", 0.0, 1.0, "Noise generator level"),
    SurgeParamSpec("noise_mute", "a_mute_noise", 0, "bool", 0.0, 1.0, "Noise mute (0=on, 1=muted)"),
    SurgeParamSpec("noise_color", "a_noisecol", 2, "raw", -1.0, 1.0, "Noise colour (-1 dark .. 1 bright)"),
    SurgeParamSpec("ring12_level", "a_level_ring12", 2, "amp", 0.0, 1.0, "Ring mod 1x2 level"),
    SurgeParamSpec("ring12_mute", "a_mute_ring12", 0, "bool", 0.0, 1.0, "Ring mod 1x2 mute (0=on)"),
    SurgeParamSpec("ring23_level", "a_level_ring23", 2, "amp", 0.0, 1.0, "Ring mod 2x3 level"),
    SurgeParamSpec("ring23_mute", "a_mute_ring23", 0, "bool", 0.0, 1.0, "Ring mod 2x3 mute (0=on)"),
    SurgeParamSpec("fm_routing", "a_fm_switch", 0, "int", 0.0, 3.0, "Scene FM routing (0=off, 1=2>1, 2=3>2>1, 3=2>1<3)"),
    SurgeParamSpec("fm_depth", "a_fm_depth", 2, "raw", -48.0, 16.0, "Scene FM depth"),
    SurgeParamSpec("filter_config", "a_fb_config", 0, "int", 0.0, 7.0, "Filter routing (0=Serial 1, 1=Serial 2, 2=Serial 3, 3=Dual 1, 4=Dual 2, 5=Stereo, 6=Ring, 7=Wide). Only Stereo and Wide preserve stereo through the filter block."),
    SurgeParamSpec("feedback", "a_feedback", 2, "raw", -1.0, 1.0, "Filter block feedback"),
    SurgeParamSpec("filter2_subtype", "a_filter2_subtype", 0, "int", 0.0, 11.0, "Filter 2 subtype"),
    SurgeParamSpec("filter2_envmod", "a_filter2_envmod", 2, "raw", -96.0, 96.0, "Filter EG -> Filter 2 cutoff depth (semitones)"),
    SurgeParamSpec("filter2_keytrack", "a_filter2_keytrack", 2, "raw", -1.0, 1.0, "Filter 2 keytracking"),
)

_SPEC_BY_ALIAS: dict[str, SurgeParamSpec] = {s.alias: s for s in KEY_SURGE_PARAMS}
_SPEC_BY_XML: dict[str, SurgeParamSpec] = {s.xml_tag: s for s in KEY_SURGE_PARAMS}


def assert_allowed_surge_path(path: Path) -> None:
    """Block reading or overwriting factory/third-party Surge XT preset libraries."""
    resolved = str(path.expanduser().resolve()).replace("\\", "/").lower()
    blocked_fragments = (
        "/application support/surge xt/patches_factory/",
        "/application support/surge xt/patches_3rdparty/",
        "/surge-xt/patches_factory/",
        "/surge-xt/patches_3rdparty/",
        "/surge xt/patches_factory/",
        "/surge xt/patches_3rdparty/",
    )
    for frag in blocked_fragments:
        if frag in resolved:
            raise PermissionError(
                f"Access to factory/third-party Surge XT presets is prohibited ({path}); "
                "author original patches in ~/Music/Pazo/<slug>/presets/ or ~/Documents/Surge XT/Patches/Pazo/."
            )


def _fmt_float(val: float) -> str:
    return f"{float(val):.14f}"


def _serialize_patch(root: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + ET.tostring(root, encoding="unicode")


def _resolve_enum(raw_val: Any, table: dict[str, int], kind: str) -> int:
    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        return int(round(float(raw_val)))
    key = str(raw_val).strip().lower().replace("-", "_").replace(" ", "_")
    if key in table:
        return table[key]
    raise ValueError(f"Unknown Surge XT {kind} {raw_val!r}; choose from {sorted(table)}")


def _resolve_mod_source(src: str | int) -> int:
    if isinstance(src, int) and not isinstance(src, bool):
        return src
    key = str(src).strip().lower().replace("-", "_").replace(" ", "_")
    if key.isdigit():
        return int(key)
    if key in MOD_SOURCE_ALIASES:
        return MOD_SOURCE_ALIASES[key]
    raise ValueError(f"Unknown Surge XT modulation source {src!r}")


def _scene_b_twin(key: str) -> str | None:
    """Scene A name of a Scene B control: `b_osc1_type` and `b_filter1_cutoff_hz` read as their Scene A twins."""
    if not key.startswith("b_"):
        return None
    for twin in (f"a_{key[2:]}", key[2:]):
        for name in (twin, re.sub(r"_(?:hz|ms|s|pct|db)$", "", twin)):
            spec = _SPEC_BY_ALIAS.get(name) or _SPEC_BY_XML.get(name)
            if spec is not None and spec.xml_tag.startswith("a_"):
                return twin
    return None


def _resolve_param_destination(dest: str) -> str:
    key = dest.strip()
    if twin := _scene_b_twin(key):
        return f"b_{_resolve_param_destination(twin)[2:]}"
    m = re.fullmatch(r"osc([123])_param6", key)
    if m:
        return f"a_osc{m.group(1)}_param6"
    if key in _SPEC_BY_ALIAS:
        return _SPEC_BY_ALIAS[key].xml_tag
    return key


_OSC_PARAM_KEY = re.compile(r"(?:(?P<scene>[ab])_)?osc(?P<osc>[123])_(?:param(?P<idx>[0-6])|(?P<unison>unison))(?P<suffix>_hz|_pct)?")


def _osc_param_key(key: str) -> re.Match[str] | None:
    """Match an oscillator control (`osc1_param3`, `osc1_unison`, `a_osc1_param3`), whose meaning depends on the type."""
    return _OSC_PARAM_KEY.fullmatch(key.strip())


def _apply_osc_params(params_el: ET.Element, osc_params: dict[str, Any], *, revision: int = LEGACY_SURGE_REVISION) -> None:
    """Write oscillator controls with the name, kind and range of each oscillator's final type."""
    for key, val in osc_params.items():
        m = _osc_param_key(key)
        assert m is not None
        osc = f"{m.group('scene') or 'a'}_osc{m.group('osc')}"
        type_el = params_el.find(f"{osc}_type")
        type_id = int(round(float(type_el.get("value", "0")))) if type_el is not None else 0
        type_name = OSC_TYPE_NAMES.get(type_id, str(type_id))
        controls = _osc_controls(type_id, revision)
        idx = 6 if m.group("unison") else int(m.group("idx"))
        if m.group("unison") and (len(controls) < 7 or controls[6].name != "Unison Voices"):
            raise ValueError(f"{key}: Surge XT's {type_name!r} oscillator has no unison")
        if idx >= len(controls):
            raise ValueError(f"{key}: Surge XT's {type_name!r} oscillator has no control {idx}")
        control = controls[idx]
        attributes = {}
        if isinstance(val, dict):
            if revision < SURGE_14_REVISION:
                raise ValueError(f"{key}: oscillator options require a Surge XT 1.4.2 preset")
            allowed = set()
            if type_name == "wavetable" and idx == 0:
                allowed = {"legacy_mode"}
            elif type_name == "modern" and idx in (0, 1, 2):
                allowed = {"enabled"} | ({"sub_octaves", "third_wave"} if idx == 2 else set())
            if "value" not in val or set(val) - {"value"} - allowed:
                raise ValueError(f"{key}: expected value and supported options {sorted(allowed)}")
            if "legacy_mode" in val:
                attributes["deform_type"] = "0" if val["legacy_mode"] else "1"
            if "enabled" in val:
                attributes["deactivated"] = "0" if val["enabled"] else "1"
            if "sub_octaves" in val or "third_wave" in val:
                current = params_el.find(f"{osc}_param{idx}")
                flags = int(current.get("deform_type", "0")) if current is not None else 0
                if "sub_octaves" in val:
                    octaves = val["sub_octaves"]
                    if octaves not in (0, 1, 2):
                        raise ValueError(f"{key}: sub_octaves must be 0, 1 or 2")
                    flags = (flags & ~(1024 | 4096)) | (1024 if octaves else 0) | (4096 if octaves == 2 else 0)
                if "third_wave" in val:
                    wave = val["third_wave"]
                    if wave not in ("triangle", "square", "sine"):
                        raise ValueError(f"{key}: third_wave must be triangle, square or sine")
                    flags = (flags & ~15) | ("triangle", "square", "sine").index(wave)
                attributes["deform_type"] = str(flags)
            val = val["value"]
        num = float(val)
        if m.group("suffix") == "_hz":
            if control.unit != "hz":
                raise ValueError(f"{key}: {control.name!r} of {type_name!r} is not a frequency")
            num = hz_to_surge_pitch(num)
        elif m.group("suffix") == "_pct":
            num /= 100.0
        num = max(control.lo, min(control.hi, num))
        is_int = control.unit == "int"
        el = _set_param(params_el, f"{osc}_param{idx}", 0 if is_int else 2, str(int(round(num))) if is_int else _fmt_float(num))
        if "deactivated" in el.attrib and not (revision >= SURGE_14_REVISION and type_name == "modern" and idx < 3):
            el.set("deactivated", "0")
        el.attrib.update(attributes)


@functools.lru_cache(maxsize=1)
def _surge_tags() -> frozenset[str]:
    """Every parameter tag of a Surge XT 1.3.4 patch."""
    params = _base_surge_patch_root(preset_name="", category="", comment="", macro_labels=["-"] * 8).find("parameters")
    assert params is not None
    fx = {f"fx{slot}_p{idx}" for slot in range(1, 17) for idx in range(12)}
    return frozenset(el.tag for el in params) | fx


def _require_surge_tag(tag: str) -> None:
    """Surge XT drops unknown tags silently, so say so here."""
    if tag in _surge_tags():
        return
    close = difflib.get_close_matches(tag, [*_SPEC_BY_ALIAS, *_surge_tags()], n=3)
    raise ValueError(f"Surge XT has no parameter {tag!r}" + (f"; did you mean {', '.join(close)}?" if close else ""))


def _resolve_param_input(key: str, val: Any, *, revision: int = LEGACY_SURGE_REVISION) -> tuple[str, int, str]:
    """Resolve friendly alias / display-unit suffix or raw Surge XT XML parameter.

    Returns (xml_tag, val_type, formatted_value_str).
    """
    k = key.strip()
    if twin := _scene_b_twin(k):
        tag, val_type, text = _resolve_param_input(twin, val, revision=revision)
        return f"b_{tag[2:]}", val_type, text
    suffix_unit: str | None = None
    base = k
    for suf, u in (
        ("_hz", "hz"),
        ("_ms", "ms"),
        ("_s", "s"),
        ("_pct", "pct"),
        ("_db", "db"),
    ):
        if k.endswith(suf) and len(k) > len(suf):
            cand = k[: -len(suf)]
            if cand in _SPEC_BY_ALIAS or cand in _SPEC_BY_XML:
                base = cand
                suffix_unit = u
                break

    spec = _SPEC_BY_ALIAS.get(base) or _SPEC_BY_XML.get(base)
    if spec is None:
        _require_surge_tag(k)
        if re.fullmatch(r"[ab]_filter[12]_type", k):
            return k, 0, str(_versioned_enum(val, _filter_types(revision), "filter type", 41 if revision >= SURGE_14_REVISION else 33))
        if re.fullmatch(r"fx\d+_type", k):
            return k, 0, str(_versioned_enum(val, _fx_types(revision), "FX type", 31 if revision >= SURGE_14_REVISION else 29))
        if re.fullmatch(r"[ab]_filter[12]_subtype", k) and revision < SURGE_14_REVISION and int(val) > 11:
            raise ValueError(f"{k}: subtype above 11 requires a Surge XT 1.4.2 preset")
        # Raw Surge XT XML tag pass-through
        if isinstance(val, bool):
            return k, 0, "1" if val else "0"
        if isinstance(val, int):
            return k, 0, str(val)
        return k, 2, _fmt_float(float(val))

    if spec.unit == "osc_type":
        iv = _resolve_enum(val, OSC_TYPES, "oscillator type")
        return spec.xml_tag, 0, str(iv)
    if spec.unit == "filter_type":
        iv = _versioned_enum(val, _filter_types(revision), "filter type", 41 if revision >= SURGE_14_REVISION else 33)
        return spec.xml_tag, 0, str(iv)
    if spec.unit == "ws_type":
        iv = _resolve_enum(val, WAVESHAPER_TYPES, "waveshaper type")
        return spec.xml_tag, 0, str(iv)
    if spec.unit == "playmode":
        iv = _resolve_enum(val, PLAY_MODES, "play mode")
        return spec.xml_tag, 0, str(iv)
    if spec.unit == "bool":
        iv = 1 if (val is True or float(val) >= 0.5) else 0
        return spec.xml_tag, 0, str(iv)
    if spec.unit == "int":
        is_subtype = spec.alias in {"filter1_subtype", "filter2_subtype"}
        if is_subtype and revision < SURGE_14_REVISION and float(val) > 11:
            raise ValueError(f"{key}: subtype above 11 requires a Surge XT 1.4.2 preset")
        max_raw = 14 if revision >= SURGE_14_REVISION and is_subtype else spec.max_raw
        iv = int(round(max(spec.min_raw, min(max_raw, float(val)))))
        return spec.xml_tag, 0, str(iv)

    num = float(val)
    if suffix_unit == "hz":
        if spec.unit == "log2_hz":
            raw = hz_to_surge_lfo_rate(num, lo=spec.min_raw, hi=spec.max_raw)
        else:
            raw = hz_to_surge_pitch(num)
    elif suffix_unit == "ms":
        raw = seconds_to_surge_log2(num / 1000.0, lo=spec.min_raw, hi=spec.max_raw)
    elif suffix_unit == "s":
        raw = seconds_to_surge_log2(num, lo=spec.min_raw, hi=spec.max_raw)
    elif suffix_unit == "pct":
        raw = pct_to_unit(num)
    elif suffix_unit == "db":
        if spec.unit == "amp":
            raw = db_to_surge_amp(num)
        else:
            raw = max(spec.min_raw, min(spec.max_raw, num))
    else:
        raw = max(spec.min_raw, min(spec.max_raw, num))

    return spec.xml_tag, spec.val_type, _fmt_float(raw)


def _expand_bend_range(params: dict[str, Any] | None) -> dict[str, Any]:
    """`pitch_bend_range` sets both directions of both scenes; the raw tags still set one."""
    expanded = dict(params or {})
    if "pitch_bend_range" in expanded:
        value = expanded.pop("pitch_bend_range")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 0 <= value <= 24:
            raise ValueError(f"pitch_bend_range takes whole semitones from 0 to 24, got {value!r}")
        expanded = {f"{scene}_pbrange_{way}": int(value) for scene in "ab" for way in ("up", "dn")} | expanded
    return expanded


def _versioned_enum(value: Any, choices: dict[str, int], kind: str, maximum: int) -> int:
    resolved = _resolve_enum(value, choices, kind)
    if not 0 <= resolved <= maximum:
        raise ValueError(f"Surge XT {kind} {value!r} is unavailable for this preset revision; choose from {sorted(choices)}")
    return resolved


# ---------------------------------------------------------------------------
# Clean from-scratch Surge XT <patch revision="22"> XML builder
# ---------------------------------------------------------------------------


def _add_param(
    params: ET.Element,
    tag: str,
    val_type: int,
    value: float | int,
    **extra: str,
) -> ET.Element:
    attrib = {
        "type": str(val_type),
        "value": str(int(value)) if val_type == 0 else _fmt_float(float(value)),
    }
    attrib.update(extra)
    return ET.SubElement(params, tag, attrib)


def _populate_scene_defaults(params: ET.Element, prefix: str) -> None:
    """Emit clean, complete Surge XT scene parameters for Scene A ('a') or Scene B ('b')."""
    _add_param(params, f"{prefix}_octave", 0, 0)
    _add_param(params, f"{prefix}_pitch", 2, 0.0, extend_range="0")
    _add_param(
        params,
        f"{prefix}_portamento",
        2,
        -8.0,
        porta_const_rate="0",
        porta_gliss="0",
        porta_retrigger="0",
        porta_curve="0",
    )

    for osc in (1, 2, 3):
        _add_param(params, f"{prefix}_osc{osc}_type", 0, 0)
        _add_param(params, f"{prefix}_osc{osc}_octave", 0, 0)
        _add_param(params, f"{prefix}_osc{osc}_pitch", 2, 0.0, extend_range="0")
        _add_param(params, f"{prefix}_osc{osc}_param0", 2, 0.0)
        _add_param(params, f"{prefix}_osc{osc}_param1", 2, 0.5, extend_range="1")
        _add_param(params, f"{prefix}_osc{osc}_param2", 2, 0.5)
        _add_param(params, f"{prefix}_osc{osc}_param3", 2, 0.0)
        _add_param(params, f"{prefix}_osc{osc}_param4", 2, 0.0)
        _add_param(params, f"{prefix}_osc{osc}_param5", 2, 0.1, extend_range="0")
        _add_param(params, f"{prefix}_osc{osc}_param6", 0, 1)
        _add_param(params, f"{prefix}_osc{osc}_keytrack", 0, 1)
        _add_param(params, f"{prefix}_osc{osc}_retrigger", 0, 0)

    _add_param(params, f"{prefix}_polymode", 0, 0)
    _add_param(params, f"{prefix}_fm_switch", 0, 0)
    _add_param(params, f"{prefix}_fm_depth", 2, -24.0)
    _add_param(params, f"{prefix}_drift", 2, 0.0, extend_range="1")
    _add_param(params, f"{prefix}_noisecol", 2, 0.0, deform_type="0")
    _add_param(params, f"{prefix}_ktrkroot", 0, 60)
    _add_param(params, f"{prefix}_volume", 2, 0.890899, deactivated="0")
    _add_param(params, f"{prefix}_pan", 2, 0.0)
    _add_param(params, f"{prefix}_pan2", 2, 1.0)
    for s in (1, 2, 3, 4):
        _add_param(params, f"{prefix}_send_fx_{s}", 2, 0.0)

    for idx in (1, 2, 3):
        _add_param(params, f"{prefix}_level_o{idx}", 2, 1.0)
        _add_param(params, f"{prefix}_mute_o{idx}", 0, 0 if idx == 1 else 1)
        _add_param(params, f"{prefix}_solo_o{idx}", 0, 0)
        _add_param(params, f"{prefix}_route_o{idx}", 0, 1)

    for rn in ("ring12", "ring23"):
        _add_param(params, f"{prefix}_level_{rn}", 2, 1.0, deform_type="0")
        _add_param(params, f"{prefix}_mute_{rn}", 0, 1)
        _add_param(params, f"{prefix}_solo_{rn}", 0, 0)
        _add_param(params, f"{prefix}_route_{rn}", 0, 1)

    _add_param(params, f"{prefix}_level_noise", 2, 1.0)
    _add_param(params, f"{prefix}_mute_noise", 0, 1)
    _add_param(params, f"{prefix}_solo_noise", 0, 0)
    _add_param(params, f"{prefix}_route_noise", 0, 1)
    _add_param(params, f"{prefix}_level_pfg", 2, 0.0)
    _add_param(params, f"{prefix}_pbrange_up", 0, 2, extend_range="0")
    _add_param(params, f"{prefix}_pbrange_dn", 0, 2, extend_range="0")
    _add_param(params, f"{prefix}_vca_level", 2, 0.0)
    _add_param(params, f"{prefix}_vca_velsense", 2, -10.0)
    _add_param(params, f"{prefix}_feedback", 2, 0.0, extend_range="0", deform_type="0")
    _add_param(params, f"{prefix}_fb_config", 0, 0)  # Serial 1
    _add_param(params, f"{prefix}_f_balance", 2, 0.0)
    _add_param(params, f"{prefix}_lowcut", 2, -72.0, deactivated="0", deform_type="0")
    _add_param(params, f"{prefix}_ws_type", 0, 0, deactivated="0")
    _add_param(params, f"{prefix}_ws_drive", 2, 0.0, extend_range="0")

    _add_param(params, f"{prefix}_filter1_type", 0, 0, deactivated="0")
    _add_param(params, f"{prefix}_filter1_subtype", 0, 0)
    _add_param(params, f"{prefix}_filter1_cutoff", 2, 12.0, extend_range="0")
    _add_param(params, f"{prefix}_filter1_resonance", 2, 0.15)
    _add_param(params, f"{prefix}_filter1_envmod", 2, 18.0)
    _add_param(params, f"{prefix}_filter1_keytrack", 2, 0.35)

    _add_param(params, f"{prefix}_filter2_type", 0, 0, deactivated="0")
    _add_param(params, f"{prefix}_filter2_subtype", 0, 0)
    _add_param(params, f"{prefix}_filter2_cutoff", 2, 3.0, extend_range="0")
    _add_param(params, f"{prefix}_f2_cf_is_offset", 0, 0)
    _add_param(params, f"{prefix}_filter2_resonance", 2, 0.0)
    _add_param(params, f"{prefix}_f2_link_resonance", 0, 0)
    _add_param(params, f"{prefix}_filter2_envmod", 2, 0.0)
    _add_param(params, f"{prefix}_filter2_keytrack", 2, 0.0)

    for env in (1, 2):
        _add_param(params, f"{prefix}_env{env}_attack", 2, -8.0)
        _add_param(params, f"{prefix}_env{env}_attack_shape", 0, 1)
        _add_param(params, f"{prefix}_env{env}_decay", 2, -2.0)
        _add_param(params, f"{prefix}_env{env}_decay_shape", 0, 1)
        _add_param(params, f"{prefix}_env{env}_sustain", 2, 1.0)
        if env == 1:
            _add_param(params, f"{prefix}_env{env}_release", 2, -4.0, deform_type="0")
        else:
            _add_param(params, f"{prefix}_env{env}_release", 2, -4.0)
        _add_param(params, f"{prefix}_env{env}_release_shape", 0, 2)
        _add_param(params, f"{prefix}_env{env}_mode", 0, 0)

    for lfo in range(12):
        _add_param(params, f"{prefix}_lfo{lfo}_shape", 0, 0)
        _add_param(params, f"{prefix}_lfo{lfo}_rate", 2, 0.0, deactivated="0")
        _add_param(params, f"{prefix}_lfo{lfo}_phase", 2, 0.0, extend_range="0")
        _add_param(params, f"{prefix}_lfo{lfo}_magnitude", 2, 1.0, extend_range="0")
        _add_param(params, f"{prefix}_lfo{lfo}_deform", 2, 0.0, deform_type="0")
        _add_param(params, f"{prefix}_lfo{lfo}_trigmode", 0, 1)
        _add_param(params, f"{prefix}_lfo{lfo}_unipolar", 0, 0)
        _add_param(params, f"{prefix}_lfo{lfo}_delay", 2, -8.0, deactivated="0")
        _add_param(params, f"{prefix}_lfo{lfo}_attack", 2, -8.0)
        _add_param(params, f"{prefix}_lfo{lfo}_hold", 2, -8.0)
        _add_param(params, f"{prefix}_lfo{lfo}_decay", 2, 0.0)
        _add_param(params, f"{prefix}_lfo{lfo}_sustain", 2, 1.0)
        _add_param(params, f"{prefix}_lfo{lfo}_release", 2, 5.0)


def _base_surge_patch_root(
    *,
    preset_name: str,
    category: str,
    comment: str,
    macro_labels: list[str],
    revision: int = LEGACY_SURGE_REVISION,
) -> ET.Element:
    root = ET.Element("patch", {"revision": str(revision)})
    if revision >= SURGE_14_REVISION:
        ET.SubElement(root, "serialization", {"absSize": "0"})
    ET.SubElement(
        root,
        "meta",
        {
            "name": preset_name,
            "category": category,
            "comment": comment,
            "author": "Valongo Audio",
            "license": "",
        },
    )

    params = ET.SubElement(root, "parameters")
    for s in (1, 2, 3, 4):
        _add_param(params, f"volume_FX{s}", 2, 1.0)
    _add_param(params, "volume", 2, -4.0)
    _add_param(params, "scene_active", 0, 0)
    _add_param(params, "scenemode", 0, 0)
    _add_param(params, "splitkey", 0, 60)
    _add_param(params, "fx_disable", 0, 0)
    _add_param(params, "polylimit", 0, 16)
    _add_param(params, "fx_bypass", 0, 0)
    _add_param(params, "character", 0, 1)  # 0=Warm, 1=Neutral, 2=Bright

    _populate_scene_defaults(params, "a")
    _populate_scene_defaults(params, "b")

    nonparam = ET.SubElement(root, "nonparamconfig")
    ET.SubElement(nonparam, "monoVoicePrority_0", {"v": "1"})
    ET.SubElement(nonparam, "monoVoicePrority_1", {"v": "1"})
    ET.SubElement(nonparam, "monoVoiceEnvelope_0", {"v": "0"})
    ET.SubElement(nonparam, "monoVoiceEnvelope_1", {"v": "0"})
    ET.SubElement(nonparam, "polyVoiceRepeatedKeyMode_0", {"v": "0"})
    ET.SubElement(nonparam, "polyVoiceRepeatedKeyMode_1", {"v": "0"})
    ET.SubElement(nonparam, "hardclipmodes", {"global": "1", "sc0": "1", "sc1": "1"})
    ET.SubElement(nonparam, "tuningApplicationMode", {"v": "1"})

    ET.SubElement(root, "extraoscdata")
    ET.SubElement(root, "stepsequences")
    ET.SubElement(root, "msegs")
    ET.SubElement(root, "formulae")
    ET.SubElement(root, "extralfo")

    cc = ET.SubElement(root, "customcontroller")
    for idx in range(8):
        lbl = macro_labels[idx] if idx < len(macro_labels) and macro_labels[idx] else "-"
        ET.SubElement(
            cc,
            "entry",
            {
                "i": str(idx),
                "bipolar": "0",
                "v": _fmt_float(0.0),
                "label": lbl,
            },
        )

    ET.SubElement(root, "lfobanklabels")

    ET.SubElement(root, "modwheel", {"s0": "0", "s1": "0"})
    ET.SubElement(root, "compatability")

    daw_extra = ET.SubElement(root, "dawExtraState", {"populated": "1"})
    ET.SubElement(daw_extra, "instanceZoomFactor", {"v": "-1"})
    editor = ET.SubElement(
        daw_extra,
        "editor",
        {
            "current_scene": "0",
            "current_fx": "0",
            "modsource": str(MOD_SOURCE_MACRO_1),
            "current_osc_0": "0",
            "modsource_editor_0": str(MOD_SOURCE_MACRO_1),
            "current_osc_1": "0",
            "modsource_editor_1": str(MOD_SOURCE_MACRO_1),
        },
    )
    ET.SubElement(editor, "overlays")
    ET.SubElement(daw_extra, "mpeEnabled", {"v": "0"})
    ET.SubElement(daw_extra, "mpePitchBendRange", {"v": "48"})
    ET.SubElement(daw_extra, "isDirty", {"v": "0"})
    # Zero-config Channel 1 CC 74 -> Macro 3 (Space) with MPE off
    cc_map = ET.SubElement(daw_extra, "customcontrol_map")
    for idx, cc_num in enumerate((41, 42, 74, 44, 45, 46, 47, 48)):
        ET.SubElement(cc_map, "c", {"p": str(idx), "v": str(cc_num)})
    cc_chan_map = ET.SubElement(daw_extra, "customcontrol_chan_map")
    for idx in range(8):
        ET.SubElement(cc_chan_map, "ch", {"p": str(idx), "v": "-1"})
    return root


def _set_param(params: ET.Element, tag: str, val_type: int, value_str: str, **extra: str) -> ET.Element:
    el = params.find(tag)
    if el is None:
        el = ET.SubElement(params, tag)
    el.set("type", str(val_type))
    el.set("value", value_str)
    for k, v in extra.items():
        el.set(k, v)
    return el


def _set_fx_slot(
    params: ET.Element,
    slot_num: int,
    fx_type: str | int,
    fx_params: dict[str, Any] | None = None,
    *,
    revision: int = LEGACY_SURGE_REVISION,
) -> None:
    """Configure one of Surge XT's 16 FX rack slots cleanly (1-indexed)."""
    if not (1 <= slot_num <= 16):
        raise ValueError(f"FX slot index must be 1..16, got {slot_num}")
    type_id = _versioned_enum(fx_type, _fx_types(revision), "FX type", 31 if revision >= SURGE_14_REVISION else 29)
    type_el = params.find(f"fx{slot_num}_type")
    previous_type = int(type_el.get("value", "0")) if type_el is not None else 0
    _set_param(params, f"fx{slot_num}_type", 0, str(type_id))
    if type_id == 0 or previous_type != type_id:
        for p_idx in range(12):
            old = params.find(f"fx{slot_num}_p{p_idx}")
            if old is not None:
                params.remove(old)
    if type_id == 0:
        return
    if previous_type != type_id and type_id in FX_DEFAULTS_14:
        fx_params = FX_DEFAULTS_14[type_id] | (fx_params or {})
    if fx_params:
        for p_key, p_val in fx_params.items():
            pk = p_key.strip().lower()
            if not re.fullmatch(r"p(?:[0-9]|1[01])", pk):
                raise ValueError(f"FX parameter key must be p0..p11, got {p_key!r}")
            extra: dict[str, str] = {}
            val_obj = p_val
            if isinstance(p_val, dict):
                val_obj = p_val.get("value", 0.0)
                for ek, ev in p_val.items():
                    if ek != "value":
                        extra[str(ek)] = str(ev)
            vtype = 0 if isinstance(val_obj, int) and not isinstance(val_obj, bool) else 2
            vstr = str(val_obj) if vtype == 0 else _fmt_float(float(val_obj))
            _set_param(params, f"fx{slot_num}_{pk}", vtype, vstr, **extra)


def _require_mod_keys(entry: Any, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if not isinstance(entry, dict) or k not in entry]
    if missing:
        raise ValueError(f"{where} entry needs keys {', '.join(keys)}; missing {', '.join(missing)} in {entry!r}")


def _apply_modulations(
    params: ET.Element,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    *,
    revision: int = LEGACY_SURGE_REVISION,
) -> None:
    if remove_modulations:
        for rem in remove_modulations:
            _require_mod_keys(rem, ("source", "destination"), "remove_modulations")
            src = _resolve_mod_source(rem["source"])
            dst = _resolve_param_destination(str(rem["destination"]))
            p_el = params.find(dst)
            if p_el is None:
                continue
            for mod in list(p_el.findall("modrouting")):
                if mod.get("source") == str(src) and ("source_index" not in rem or mod.get("source_index", "0") == str(rem["source_index"])):
                    p_el.remove(mod)

    if modulations:
        for entry in modulations:
            _require_mod_keys(entry, ("source", "destination"), "modulations")
            if "depth" in entry:
                raw_depth = entry["depth"]
            elif "amount" in entry:
                raw_depth = entry["amount"]
            else:
                raise SurgeValidationError([f"modulations entry needs keys source, destination, depth (or amount); missing depth in {entry!r}"])
            src = _resolve_mod_source(entry["source"])
            dst = _resolve_param_destination(str(entry["destination"]))
            _require_surge_tag(dst)
            if src in VOICE_ONLY_MOD_SOURCES and not is_surge_scene_param(dst):
                src_label = MOD_SOURCE_NAMES.get(src, str(src))
                hint = " Use 'scene_volume' ('a_volume') instead of global 'volume'." if dst == "volume" else ""
                raise SurgeValidationError(
                    [
                        f"Voice-only modulation source {src_label!r} (source={src}) cannot target global parameter {dst!r} "
                        f"(crashes Surge XT). Route voice sources to Scene A/B (a_*/b_*) parameters, "
                        f"or use a global/scene source (mod_wheel, macro1..8, slfo1).{hint}"
                    ]
                )
            depth = float(raw_depth)
            muted = "1" if entry.get("muted") else "0"
            source_index = int(entry.get("source_index", 0))
            max_outputs = 16 if revision >= SURGE_14_REVISION else 8
            if not 0 <= source_index < max_outputs:
                raise ValueError(f"Modulator output index must be 0..{max_outputs - 1} for this Surge XT preset")
            src_idx = str(source_index)
            p_el = params.find(dst)
            if p_el is None:
                p_el = _set_param(params, dst, 2, _fmt_float(0.0))
            existing = next(
                (m for m in p_el.findall("modrouting") if m.get("source") == str(src) and m.get("source_index", "0") == src_idx),
                None,
            )
            if abs(depth) <= 1e-6:
                if existing is not None:
                    p_el.remove(existing)
                continue
            if existing is None:
                existing = ET.SubElement(p_el, "modrouting")
            existing.set("source", str(src))
            existing.set("depth", f"{depth:.6f}")
            existing.set("muted", muted)
            existing.set("source_index", src_idx)


# ---------------------------------------------------------------------------
# Role defaults and send FX. Every value can be overridden.
# ---------------------------------------------------------------------------


def _standard_send_reverb(decay_s: float = 2.2, room_size: float = 0.55, lf_damp: float = 0.35, hf_damp: float = 0.45) -> dict[str, Any]:
    return {
        "p0": seconds_to_surge_log2(0.02),
        "p1": room_size,
        "p2": seconds_to_surge_log2(decay_s),
        "p3": 0.72,
        "p4": 0.45,
        "p5": 0.35,
        "p6": lf_damp,
        "p7": hf_damp,
        "p8": 0.0,
        "p9": 1.0,  # 100% wet on Send 1
    }


def _standard_send_delay(left_log2: float = -1.5, right_log2: float = -2.0, feedback: float = 0.32) -> dict[str, Any]:
    return {
        "p0": {"value": left_log2, "temposync": "1"},
        "p1": {"value": right_log2, "temposync": "1"},
        "p2": feedback,
        "p3": 0.25,
        "p4": hz_to_surge_pitch(220.0),
        "p5": hz_to_surge_pitch(3800.0),
        "p6": -1.0,
        "p7": 0.06,
        "p8": 0.0,
        "p10": 1.0,  # 100% wet on Send 2
        "p11": 0.0,
    }


def _send_fx() -> dict[int, tuple[str, dict[str, Any]]]:
    """Reverb and delay on the sends, silent until the author raises `send1` / `send2`."""
    return {
        5: ("reverb2", _standard_send_reverb()),
        6: ("delay", _standard_send_delay()),
    }


# Role defaults: voice behavior and filter topology. Every value is overridable.
ROLE_DEFAULTS: dict[str, dict[str, Any]] = {
    "bass": {"params": {"polylimit": 4, "playmode": "mono_st_fp", "vca_velsense_db": -10.0}, "fx": _send_fx()},
    "melody": {"params": {"polylimit": 4, "playmode": "mono_fp", "vca_velsense_db": -10.0}, "fx": _send_fx()},
    "arpeggio": {
        "params": {"filter_config": 7, "polylimit": 8, "playmode": "poly", "portamento": -8.0, "vca_velsense_db": -10.0},
        "fx": _send_fx(),
    },
    "chords": {
        "params": {"filter_config": 7, "polylimit": 16, "playmode": "poly", "portamento": -8.0, "vca_velsense_db": -10.0},
        "fx": _send_fx(),
    },
    "pad": {
        "params": {"filter_config": 7, "polylimit": 16, "playmode": "poly", "portamento": -8.0, "vca_velsense_db": -8.0},
        "fx": _send_fx(),
    },
}

MacroNames = dict[int | str, str] | list[str]
WavetableSpec = str | dict[str, Any]
WavetablesInput = dict[int | str, WavetableSpec | None] | list[WavetableSpec | None]


# ---------------------------------------------------------------------------
# Pure-math .wt wavetable synthesis (zero third-party wave data)
# ---------------------------------------------------------------------------


def _wt_normalize_frame(samples: list[float]) -> list[float]:
    mean = sum(samples) / len(samples)
    centered = [x - mean for x in samples]
    peak = max((abs(x) for x in centered), default=1.0)
    scale = (1.0 / peak) if peak > 1e-9 else 1.0
    return [x * scale for x in centered]


def _wt_additive_frame(
    harmonics: list[tuple[int, float]] | list[tuple[int, float, float]],
    *,
    frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE,
    lanczos: bool = True,
) -> list[float]:
    two_pi = 2.0 * math.pi
    max_k = max((int(h[0]) for h in harmonics), default=1)
    samples = [0.0] * frame_size
    for h in harmonics:
        k = int(h[0])
        amp = float(h[1])
        ph = float(h[2]) if len(h) == 3 else 0.0
        if lanczos and max_k > 4:
            sigma = math.sin(math.pi * k / (max_k + 1)) / (math.pi * k / (max_k + 1))
        else:
            sigma = 1.0
        w = amp * sigma
        for i in range(frame_size):
            samples[i] += w * math.sin(two_pi * k * i / frame_size + ph)
    return _wt_normalize_frame(samples)


def _wt_pulse_frame(duty: float, *, frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE, max_harmonics: int = 28) -> list[float]:
    d = max(0.05, min(0.95, float(duty)))
    harmonics = [(k, math.sin(math.pi * k * d) / k) for k in range(1, max_harmonics + 1)]
    return _wt_additive_frame(harmonics, frame_size=frame_size)


def _wt_formant_frame(
    centers: tuple[float, ...],
    *,
    bw: float = 2.2,
    frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE,
) -> list[float]:
    harmonics = []
    for k in range(1, 29):
        amp = sum(math.exp(-0.5 * ((k - c) / bw) ** 2) for c in centers) / (k ** 0.45)
        harmonics.append((k, amp))
    return _wt_additive_frame(harmonics, frame_size=frame_size)


def _wt_samples_frame(samples: list[float], *, frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE) -> list[float]:
    n = len(samples)
    out = []
    for i in range(frame_size):
        pos = i * n / frame_size
        j = int(pos)
        frac = pos - j
        out.append(samples[j % n] * (1.0 - frac) + samples[(j + 1) % n] * frac)
    return _wt_normalize_frame(out)


def _wt_shape_frame(fn: Any, *, frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE) -> list[float]:
    return _wt_normalize_frame([fn(i / frame_size) for i in range(frame_size)])


def _wt_saw_harmonics(n: int, tilt: float = 1.0) -> list[tuple[int, float]]:
    return [(k, ((-1) ** (k + 1)) / (k ** tilt)) for k in range(1, n + 1)]


def _wt_interpolate_frames(keyframes: list[list[float]], target_count: int) -> list[list[float]]:
    if len(keyframes) <= 1 or target_count <= len(keyframes):
        return keyframes
    out: list[list[float]] = []
    last = len(keyframes) - 1
    frame_size = len(keyframes[0])
    for idx in range(target_count):
        pos = idx * last / (target_count - 1)
        lo = int(pos)
        hi = min(last, lo + 1)
        frac = pos - lo
        if frac <= 1e-9 or lo == hi:
            out.append(list(keyframes[lo]))
        else:
            f0, f1 = keyframes[lo], keyframes[hi]
            out.append(_wt_normalize_frame([f0[i] * (1.0 - frac) + f1[i] * frac for i in range(frame_size)]))
    return out


def _build_surge_builtin_frames(
    wave_name: str,
    *,
    frame_size: int = SURGE_DEFAULT_WT_FRAME_SIZE,
) -> tuple[str, list[list[float]]]:
    key = wave_name.strip().lower().replace("-", "_").replace(" ", "_")
    two_pi = 2.0 * math.pi
    if key == "sine":
        return "Pure Sine", [_wt_additive_frame([(1, 1.0)], frame_size=frame_size)]
    if key == "sub":
        return "Warm Sub", [_wt_additive_frame([(1, 1.0), (2, 0.18), (3, 0.05)], frame_size=frame_size)]
    if key == "triangle":
        harmonics = [(k, ((-1) ** ((k - 1) // 2)) / (k * k)) for k in range(1, 25, 2)]
        return "Clean Triangle", [_wt_additive_frame(harmonics, frame_size=frame_size)]
    if key == "saw":
        return "Analog Saw", [_wt_additive_frame(_wt_saw_harmonics(32), frame_size=frame_size)]
    if key == "warm_saw":
        return "Warm Saw", [_wt_additive_frame(_wt_saw_harmonics(19, 1.25), frame_size=frame_size)]
    if key == "supersaw_bright":
        return "Bright Saw", [_wt_additive_frame(_wt_saw_harmonics(35, 0.85), frame_size=frame_size)]
    if key == "square":
        harmonics = [(k, 1.0 / k) for k in range(1, 31, 2)]
        return "Analog Square", [_wt_additive_frame(harmonics, frame_size=frame_size)]
    if key == "pulse":
        duties = [0.22 + (0.50 - 0.22) * i / 7.0 for i in range(8)]
        return "Pulse Morph", [_wt_pulse_frame(d, frame_size=frame_size) for d in duties]
    if key == "saw_pulse":
        kf = [
            _wt_additive_frame(_wt_saw_harmonics(23, 1.15), frame_size=frame_size),
            _wt_pulse_frame(0.32, frame_size=frame_size),
        ]
        return "Saw-Pulse Morph", _wt_interpolate_frames(kf, 8)
    if key == "organ":
        kf = [
            _wt_additive_frame([(1, 1.0), (2, 0.55), (3, 0.32), (4, 0.25), (6, 0.12)], frame_size=frame_size),
            _wt_additive_frame(
                [(1, 0.9), (2, 0.7), (3, 0.5), (4, 0.4), (6, 0.25), (8, 0.18)], frame_size=frame_size
            ),
        ]
        return "Harmonic Organ", _wt_interpolate_frames(kf, 8)
    if key == "bell":
        kf = [
            _wt_additive_frame([(1, 1.0), (2, 0.35), (4, 0.15)], frame_size=frame_size),
            _wt_additive_frame(
                [(1, 0.85), (2, 0.45), (3, 0.35), (5, 0.28), (7, 0.22), (9, 0.15)], frame_size=frame_size
            ),
        ]
        return "Glass Bell", _wt_interpolate_frames(kf, 8)
    if key == "vocal":
        kf = [
            _wt_formant_frame((2.0, 5.5), frame_size=frame_size),
            _wt_formant_frame((4.5, 11.0), frame_size=frame_size),
        ]
        return "Formant Morph", _wt_interpolate_frames(kf, 8)
    if key == "pwm":
        duties = (0.50, 0.42, 0.34, 0.26, 0.18, 0.12, 0.08, 0.06)
        return "Pulse Width Sweep", [_wt_pulse_frame(d, frame_size=frame_size) for d in duties]
    if key == "harmonic_sweep":
        counts = (1, 2, 3, 5, 8, 12, 20, 32)
        return "Harmonic Sweep", [_wt_additive_frame(_wt_saw_harmonics(n), frame_size=frame_size) for n in counts]
    if key == "formant_sweep":
        vowels = ((6.0, 9.0), (4.0, 17.0), (2.0, 20.0), (4.0, 7.0), (2.5, 6.0))
        return "Vowel Sweep", [_wt_formant_frame(v, bw=1.6, frame_size=frame_size) for v in vowels]
    if key == "fold":
        gains = (1.0, 1.8, 2.8, 3.8, 5.0, 6.0, 7.0)
        return (
            "Sine Fold",
            [_wt_shape_frame(lambda t, g=g: math.sin(g * math.sin(two_pi * t)), frame_size=frame_size) for g in gains],
        )
    if key == "sync_sweep":
        ratios = (1.0, 1.35, 1.75, 2.2, 2.8, 3.4, 4.0)
        return (
            "Sync Sweep",
            [
                _wt_shape_frame(lambda t, r=r: 2.0 * ((t * r) % 1.0) - 1.0, frame_size=frame_size)
                for r in ratios
            ],
        )
    if key == "stepped":
        steps = (32, 12, 6, 4, 3)
        return (
            "Stepped Sine",
            [
                _wt_shape_frame(lambda t, q=q: round(math.sin(two_pi * t) * q) / q, frame_size=frame_size)
                for q in steps
            ],
        )
    if key == "noise":
        state = 0x2545F491
        values = []
        for _ in range(frame_size):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            values.append(state / 0x3FFFFFFF - 1.0)
        return "Noise Cycle", [_wt_normalize_frame(values)]

    raise ValueError(
        f"Unknown Surge XT wavetable {wave_name!r}; choose from {sorted(SURGE_WAVETABLE_NAMES)} or pass a custom spec "
        "({'name': ..., 'frames': [{'harmonics': [[1, 1.0], [3, 0.3]]}, ...]})"
    )


def _build_surge_custom_frame(frame: dict[str, Any], *, frame_size: int) -> list[float]:
    kinds = [k for k in ("harmonics", "pulse", "formants", "samples", "shape") if k in frame]
    if len(kinds) != 1:
        raise ValueError(
            f"Each custom wavetable frame needs exactly one of harmonics, pulse, formants, samples, shape; got {sorted(frame)}"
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
        return _wt_additive_frame(parts, frame_size=frame_size, lanczos=False)
    if kind == "pulse":
        return _wt_pulse_frame(float(val), frame_size=frame_size, max_harmonics=int(frame.get("max_harmonics", 28)))
    if kind == "formants":
        if not isinstance(val, (list, tuple)) or not val:
            raise ValueError("'formants' must be a list of formant centres in harmonic numbers, e.g. [3, 9]")
        return _wt_formant_frame(
            tuple(float(c) for c in val),
            bw=float(frame.get("bandwidth", 2.2)),
            frame_size=frame_size,
        )
    if kind == "samples":
        if not isinstance(val, list) or len(val) < 8 or len(val) > 8192:
            raise ValueError("'samples' must list 8..8192 numbers describing one cycle")
        return _wt_samples_frame([float(x) for x in val], frame_size=frame_size)
    _, built_frames = _build_surge_builtin_frames(str(val), frame_size=frame_size)
    return built_frames[0]


def synthesize_surge_wavetable(spec: WavetableSpec) -> tuple[str, bytes]:
    """Synthesize an original Surge XT .wt ('vawt') wavetable from a built-in name or custom spec.

    Returns (display_name, wt_bytes).
    """
    if isinstance(spec, str):
        label, frames = _build_surge_builtin_frames(spec, frame_size=SURGE_DEFAULT_WT_FRAME_SIZE)
        return label, pack_surge_wt(frames, sample_format="float32")
    if not isinstance(spec, dict):
        raise ValueError(f"Wavetable spec must be a built-in name or custom dict, got {type(spec).__name__}")

    frame_size = int(spec.get("frame_size", SURGE_DEFAULT_WT_FRAME_SIZE))
    if not (64 <= frame_size <= SURGE_WT_MAX_SIZE and (frame_size & (frame_size - 1)) == 0):
        raise ValueError(f"frame_size must be a power of 2 in 64..{SURGE_WT_MAX_SIZE}, got {frame_size}")
    sample_format = str(spec.get("sample_format", "float32"))

    raw_frames = spec.get("frames")
    if not isinstance(raw_frames, list) or not (1 <= len(raw_frames) <= SURGE_WT_MAX_TABLES):
        raise ValueError(f"Custom wavetable needs 'frames': a list of 1..{SURGE_WT_MAX_TABLES} frame dicts")

    label = str(spec.get("name") or "Custom Table").strip()
    if not label:
        label = "Custom Table"
    if BRAND_RE.search(label):
        raise ValueError("Third-party synth/brand names are prohibited in wavetable names")

    indexed: list[tuple[int, int, list[float]]] = []
    for idx, frame in enumerate(raw_frames):
        if not isinstance(frame, dict):
            raise ValueError(f"Custom frame {idx} must be a dict")
        pos = int(frame.get("position", idx))
        indexed.append((pos, idx, _build_surge_custom_frame(frame, frame_size=frame_size)))
    indexed.sort(key=lambda item: (item[0], item[1]))
    frames = [item[2] for item in indexed]

    morph_frames = spec.get("morph_frames")
    if morph_frames is not None:
        mf = int(morph_frames)
        if not (2 <= mf <= SURGE_WT_MAX_TABLES):
            raise ValueError(f"morph_frames must be in 2..{SURGE_WT_MAX_TABLES}, got {mf}")
        frames = _wt_interpolate_frames(frames, mf)

    return label, pack_surge_wt(frames, sample_format=sample_format)


def write_surge_wt_file(output_path: str | Path, spec: WavetableSpec, *, overwrite: bool = True) -> dict[str, Any]:
    """Synthesize and write a standalone original Surge XT .wt file on disk."""
    out = Path(output_path).expanduser()
    assert_allowed_surge_path(out)
    if out.suffix.lower() != ".wt":
        raise ValueError(f"Output path must end with '.wt', got {out}")
    if BRAND_RE.search(out.name):
        raise ValueError(f"Third-party brand name prohibited in filename {out.name!r}")
    if out.exists() and not overwrite:
        raise FileExistsError(f"Wavetable file already exists and overwrite=False: {out}")

    label, blob = synthesize_surge_wavetable(spec)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    info = inspect_surge_wt(blob, require_vawt_magic=True)
    return {"ok": True, "path": str(out), "name": label, **info}


def _resolve_wt_slot_key(key: int | str) -> int:
    """Resolve '1'/'osc1'/1..'3'/'osc3'/3 or 'a_osc1'..'b_osc3' to sub3 slot index 0..5."""
    if isinstance(key, int) and not isinstance(key, bool):
        if 1 <= key <= 3:
            return key - 1
        raise ValueError(f"Oscillator wavetable key must be 1..3 (or 'a_osc1'..'b_osc3'), got {key!r}")
    raw = str(key).strip().lower().replace("-", "_").replace(" ", "_")
    if raw in ("1", "osc1", "osc_1", "a_osc1", "a_osc_1"):
        return 0
    if raw in ("2", "osc2", "osc_2", "a_osc2", "a_osc_2"):
        return 1
    if raw in ("3", "osc3", "osc_3", "a_osc3", "a_osc_3"):
        return 2
    if raw in ("b_osc1", "b_osc_1"):
        return 3
    if raw in ("b_osc2", "b_osc_2"):
        return 4
    if raw in ("b_osc3", "b_osc_3"):
        return 5
    raise ValueError(f"Unknown Surge XT oscillator wavetable slot {key!r}; use 1..3 or osc1..osc3")


def _normalize_wavetables_input(wavetables: WavetablesInput | None) -> dict[int, WavetableSpec | None]:
    if wavetables is None:
        return {}
    if isinstance(wavetables, list):
        if len(wavetables) > 3:
            raise ValueError(f"List form of wavetables supports at most 3 oscillators (Osc 1..3), got {len(wavetables)}")
        return {idx: spec for idx, spec in enumerate(wavetables)}
    if isinstance(wavetables, dict):
        return {_resolve_wt_slot_key(k): v for k, v in wavetables.items()}
    raise ValueError(f"wavetables must be a dict or list, got {type(wavetables).__name__}")


def _set_extra_osc_wt_name(root: ET.Element, slot: int, name: str | None) -> None:
    extra = root.find("extraoscdata")
    if extra is None:
        extra = ET.SubElement(root, "extraoscdata")
    sc = slot // 3
    osc = slot % 3
    tag = f"osc_extra_sc{sc}_osc{osc}"
    el = extra.find(tag)
    if name is None:
        if el is not None:
            for key in ("wavetable_display_name", "wavetable_script", "wavetable_script_nframes", "wavetable_script_res_base"):
                el.attrib.pop(key, None)
        return
    if el is None:
        el = ET.SubElement(extra, tag, {"scene": str(sc), "osc": str(osc), "extra_n": "0"})
    el.set("scene", str(sc))
    el.set("osc", str(osc))
    el.set("wavetable_display_name", name)
    if "extra_n" not in el.attrib:
        el.set("extra_n", "0")


def _lua_source(script: Any) -> str:
    if not isinstance(script, str) or not script.strip() or "\0" in script or script.startswith("\x1b"):
        raise ValueError("Surge Lua scripts must be non-empty plain text source")
    return base64.b64encode(script.encode("utf-8")).decode("ascii")


def _set_wavetable_script(root: ET.Element, slot: int, spec: WavetableSpec, blob: bytes, revision: int) -> None:
    """Keep optional source alongside already synthesized frames for the native WT editor."""
    extra = root.find(f"extraoscdata/osc_extra_sc{slot // 3}_osc{slot % 3}")
    if extra is None:
        return
    for key in ("wavetable_script", "wavetable_script_nframes", "wavetable_script_res_base"):
        extra.attrib.pop(key, None)
    if not isinstance(spec, dict) or "lua_script" not in spec:
        return
    if revision < SURGE_14_REVISION:
        raise ValueError("Wavetable Lua source requires a Surge XT 1.4.2 preset")
    info = inspect_surge_wt(blob)
    extra.set("wavetable_script", _lua_source(spec["lua_script"]))
    extra.set("wavetable_script_nframes", str(info["wave_count"]))
    extra.set("wavetable_script_res_base", str(int(info["wave_size"]).bit_length() - 1))


def _apply_formulae(root: ET.Element, formulae: dict[str, str] | None) -> None:
    if not formulae:
        return
    params = root.find("parameters")
    assert params is not None
    node = root.find("formulae")
    if node is None:
        node = ET.SubElement(root, "formulae")
    for key, script in formulae.items():
        match = re.fullmatch(r"(?:([ab])_)?(s?lfo)([1-6])", key)
        if match is None:
            raise ValueError(f"Invalid Formula slot {key!r}; use lfo1..6 or slfo1..6, optionally a_/b_ prefixed")
        prefix = match[1] or "a"
        index = int(match[3]) - 1 + (6 if match[2] == "slfo" else 0)
        if not isinstance(script, str) or not re.search(r"\bfunction\s+process\s*\(", script):
            raise ValueError(f"Formula {key}: provide Lua source defining function process(state)")
        scene = "0" if prefix == "a" else "1"
        existing = node.find(f"formula[@scene='{scene}'][@i='{index}']")
        if existing is None:
            existing = ET.SubElement(node, "formula", {"scene": scene, "i": str(index)})
        existing.set("formula", _lua_source(script))
        existing.set("interpreter", "1001")
        _set_param(params, f"{prefix}_lfo{index}_shape", 0, "9")


def _validate_filter_subtypes(params: ET.Element, revision: int, changed: set[str]) -> None:
    for prefix in ("a", "b"):
        for number in (1, 2):
            type_tag = f"{prefix}_filter{number}_type"
            subtype_tag = f"{prefix}_filter{number}_subtype"
            if not changed.intersection({type_tag, subtype_tag}):
                continue
            model = int(params.find(type_tag).get("value", "0"))
            subtype = int(params.find(subtype_tag).get("value", "0"))
            if model == 10:
                count = 6 if revision >= SURGE_14_REVISION else 4
            elif revision >= SURGE_14_REVISION and model in FILTER_TYPES_14.values():
                count = {34: 9, 35: 15, 36: 4, 37: 2, 38: 2, 39: 2, 40: 2, 41: 2}[model]
            else:
                continue
            if not 0 <= subtype < count:
                raise ValueError(f"{subtype_tag}: {FILTER_TYPE_NAMES[model]} supports subtype 0..{count - 1} in this preset revision")


def _extract_extra_osc_wt_names(root: ET.Element) -> dict[int, str]:
    extra = root.find("extraoscdata")
    if extra is None:
        return {}
    names: dict[int, str] = {}
    for child in extra:
        sc_raw = child.get("scene")
        osc_raw = child.get("osc")
        wt_name = (child.get("wavetable_display_name") or "").strip()
        if sc_raw is None or osc_raw is None or not wt_name:
            continue
        try:
            slot = int(sc_raw) * 3 + int(osc_raw)
        except ValueError:
            continue
        if 0 <= slot <= 5:
            names[slot] = wt_name
    return names


_OSC_TYPE_DEFAULTS: dict[int, tuple[tuple[int, float | int, dict[str, str]], ...]] = {
    OSC_TYPES["sine"]: (
        (0, 0, {}),
        (2, 0.0, {"extend_range": "1", "deform_type": "0"}),
        (0, 1, {}),
        (2, -60.0, {"deactivated": "1"}),
        (2, 70.0, {"deactivated": "1"}),
        (2, 0.1, {"extend_range": "0"}),
        (0, 1, {}),
    ),
    OSC_TYPES["wavetable"]: (
        (2, 0.0, {"extend_range": "1"}),
        (2, 0.0, {}),
        (2, 0.0, {}),
        (2, 0.0, {}),
        (2, 0.0, {}),
        (2, 0.1, {"extend_range": "0"}),
        (0, 1, {}),
    ),
    OSC_TYPES["sh_noise"]: (
        (2, 0.0, {}),
        (2, 0.5, {}),
        (0, 0, {}),
        (0, 0, {}),
        (2, 0.0, {}),
        (2, 0.1, {}),
        (0, 1, {}),
    ),
    OSC_TYPES["fm3"]: (
        (2, 0.0, {}),
        (2, 1.0, {"extend_range": "0"}),
        (2, 0.0, {}),
        (2, 1.0, {"extend_range": "0"}),
        (2, 0.0, {}),
        (2, 1.0, {}),
        (2, 0.0, {"extend_range": "0"}),
    ),
    OSC_TYPES["fm2"]: (
        (2, 0.0, {}),
        (0, 1, {"extend_range": "1"}),
        (2, 0.0, {}),
        (0, 1, {}),
        (2, 0.0, {"extend_range": "0"}),
        (2, 0.0, {}),
        (2, 0.0, {"extend_range": "1", "deform_type": "0"}),
    ),
    OSC_TYPES["window"]: (
        (2, 0.0, {"extend_range": "1"}),
        (2, 0.0, {}),
        (0, 0, {}),
        (2, 0.0, {"deactivated": "1"}),
        (2, 0.0, {"deactivated": "1"}),
        (2, 0.1, {"extend_range": "0"}),
        (0, 1, {}),
    ),
    OSC_TYPES["modern"]: (
        (2, 1.0, {}),
        (2, 0.0, {"extend_range": "1"}),
        (2, 0.0, {"deform_type": "0"}),
        (2, 0.5, {}),
        (2, 0.0, {}),
        (2, 0.1, {"extend_range": "0"}),
        (0, 1, {}),
    ),
    OSC_TYPES["string"]: (
        (0, 0, {}),
        (2, 1.0, {"deform_type": "34"}),
        (2, 0.95, {"extend_range": "0"}),
        (2, 0.95, {"extend_range": "0"}),
        (2, 0.0, {"extend_range": "0"}),
        (2, 0.0, {}),
        (2, 0.0, {"deform_type": "64"}),
    ),
    OSC_TYPES["twist"]: (
        (0, 0, {}),
        (2, 0.0, {}),
        (2, 0.0, {}),
        (2, 0.0, {}),
        (2, 0.0, {"extend_range": "0"}),
        (2, 0.0, {"deactivated": "1"}),
        (2, 0.0, {}),
    ),
    OSC_TYPES["alias"]: (
        (0, 1, {}),
        (2, 0.0, {}),
        (2, 0.0, {"deform_type": "0"}),
        (2, 0.0, {}),
        (2, 8.0, {}),
        (2, 0.1, {"extend_range": "0"}),
        (0, 1, {}),
    ),
}


def _apply_osc_type_defaults(params_el: ET.Element, prefix: str, osc_num: int, osc_type_id: int,
                             *, revision: int = LEGACY_SURGE_REVISION) -> None:
    """Reset inherited Classic osc defaults to clean per-algorithm Surge XT defaults."""
    specs = _OSC_TYPE_DEFAULTS.get(osc_type_id)
    if specs is None:
        return
    for idx, (vtype, val, extra) in enumerate(specs):
        tag = f"{prefix}_osc{osc_num}_param{idx}"
        vstr = str(val) if vtype == 0 else _fmt_float(float(val))
        el = _set_param(params_el, tag, vtype, vstr)
        for attr in ("extend_range", "deactivated", "deform_type"):
            el.attrib.pop(attr, None)
        for ek, ev in extra.items():
            el.set(ek, ev)
        if revision >= SURGE_14_REVISION and osc_type_id == OSC_TYPES["wavetable"] and idx == 0:
            el.set("deform_type", "1")  # corrected 1.4 Morph playback engine
        if revision >= SURGE_14_REVISION and osc_type_id == OSC_TYPES["modern"] and idx < 3:
            el.set("deactivated", "0")


def _macro_index(key: int | str) -> int:
    idx = int(str(key).lower().replace("macro", "").replace("_", "")) - 1
    if not 0 <= idx <= 7:
        raise ValueError(f"Invalid macro key {key!r}; use 1..8 or macro1..macro8")
    return idx


def _apply_macro_names(labels: list[str], macro_names: MacroNames | None) -> None:
    if not macro_names:
        return
    pairs = list(enumerate(macro_names[:8])) if isinstance(macro_names, list) else [
        (_macro_index(k), v) for k, v in macro_names.items()
    ]
    for idx, name in pairs:
        label = " ".join(str(name).split()) or "-"
        if BRAND_RE.search(label):
            raise ValueError("Third-party synth/brand names are prohibited in macro names")
        labels[idx] = label


def _resolve_fx_slot_key(slot_key: str | int) -> int:
    if isinstance(slot_key, int):
        return slot_key
    sk = str(slot_key).strip().lower()
    if sk.isdigit():
        return int(sk)
    if sk in FX_SLOT_ALIASES:
        return FX_SLOT_ALIASES[sk]
    raise ValueError(f"Unknown Surge XT FX slot {slot_key!r}; use a1..a4, b1..b4, s1..s4, g1..g4 or 1..16")


def _convolution_slots(root: ET.Element) -> set[int]:
    return {slot for slot in range(1, 17) if root.find(f"parameters/fx{slot}_type[@value='31']") is not None}


def _prepare_fx_payload(root: ET.Element, fx: dict[str | int, dict[str, Any]] | None, *,
                        previous_slots: set[int] | None = None, trailing: bytes = b"") -> bytes:
    """Require an original IR for newly inserted convolution and preserve native data on edit."""
    slots = _convolution_slots(root)
    impulses = {}
    for key, cfg in (fx or {}).items():
        if "ir" in cfg:
            slot = _resolve_fx_slot_key(key)
            if slot not in slots or not isinstance(cfg["ir"], dict):
                raise ValueError("An 'ir' object is only valid for a Convolution FX slot")
            if BRAND_RE.search(str(cfg["ir"].get("name", ""))):
                raise ValueError("Third-party synth/brand names are prohibited in IR names")
            impulses[slot] = cfg["ir"]
    if missing := slots - (previous_slots or set()) - impulses.keys():
        raise ValueError(f"Convolution needs an original 'ir' specification for FX slots {sorted(missing)}")
    if impulses:
        trailing = build_convolution_blocks(impulses, existing=trailing)
        serialization = root.find("serialization")
        if serialization is None:
            serialization = ET.SubElement(root, "serialization")
        serialization.set("absSize", str(len(trailing)))
    return trailing


def build_surge_patch_with_wavetables(
    preset_name: str,
    role: str,
    *,
    comments: str = "",
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetablesInput | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: MacroNames | None = None,
    revision: int = LEGACY_SURGE_REVISION,
    formulae: dict[str, str] | None = None,
) -> tuple[str, dict[int, bytes]]:
    """Synthesize Surge XT XML + embedded .wt chunks from scratch in the selected format.

    Roles set voice behavior and initial filter topology. The author must choose the type of every unmuted oscillator
    (or supply wavetables for it, which defaults its type to 'wavetable').
    """
    if revision not in (LEGACY_SURGE_REVISION, SURGE_14_REVISION):
        raise ValueError(f"Unsupported Surge XT authoring revision {revision}")
    resolved_role = normalize_surge_role(role)
    if resolved_role is None or resolved_role not in ROLE_DEFAULTS:
        raise ValueError(f"Unknown Surge XT role {role!r}; choose from {sorted(ROLE_DEFAULTS)}")

    if not preset_name or not preset_name.strip():
        raise ValueError("preset_name must be a non-empty string")
    if BRAND_RE.search(preset_name) or (comments and BRAND_RE.search(comments)):
        raise ValueError("Third-party synth/brand names are prohibited in preset metadata")

    defaults = ROLE_DEFAULTS[resolved_role]
    macro_labels = ["-"] * 8
    _apply_macro_names(macro_labels, macro_names)

    active_macro_doc = ", ".join(
        f"M{i + 1}={lbl}" for i, lbl in enumerate(macro_labels) if is_named_macro(lbl)
    )
    default_comment = f"Original Pazo {resolved_role} patch." + (f" Macros: {active_macro_doc}." if active_macro_doc else "")

    root = _base_surge_patch_root(
        preset_name=preset_name.strip(),
        category=(category or ROLE_CATEGORY_LABELS[resolved_role]).strip(),
        comment=comments.strip() if comments else default_comment,
        macro_labels=macro_labels,
        revision=revision,
    )
    params_el = root.find("parameters")
    assert params_el is not None

    for k, v in defaults["params"].items():
        tag, vtype, vstr = _resolve_param_input(k, v, revision=revision)
        _set_param(params_el, tag, vtype, vstr)
        if tag.startswith("a_"):  # Scene B, when it plays, plays like the role too
            _set_param(params_el, f"b_{tag[2:]}", vtype, vstr)
    for slot_num, (fx_type, fx_p) in defaults["fx"].items():
        _set_fx_slot(params_el, slot_num, fx_type, fx_p, revision=revision)

    # Pre-resolve user params to detect oscillator types before applying oscillator-specific defaults
    resolved_user_params: list[tuple[str, int, str]] = []
    explicit_osc_types: dict[tuple[str, int], int] = {}
    osc_params: dict[str, Any] = {}
    chosen_tags: set[str] = set()
    params = _expand_bend_range(params)
    if params:
        for k, v in params.items():
            if _osc_param_key(k):
                osc_params[k] = v
                continue
            tag, vtype, vstr = _resolve_param_input(k, v, revision=revision)
            resolved_user_params.append((tag, vtype, vstr))
            chosen_tags.add(tag)
            for pref in ("a", "b"):
                for osc_n in (1, 2, 3):
                    if tag == f"{pref}_osc{osc_n}_type":
                        explicit_osc_types[(pref, osc_n)] = int(vstr)

    # Synthesize requested embedded wavetables and resolve oscillator types
    wt_specs = _normalize_wavetables_input(wavetables)
    embedded_wavetables: dict[int, bytes] = {}
    wt_enabled_oscs: dict[tuple[str, int], int] = dict(explicit_osc_types)

    for slot, spec in wt_specs.items():
        if spec is None:
            continue
        pref = "a" if slot < 3 else "b"
        osc_n = (slot % 3) + 1
        existing_type = explicit_osc_types.get((pref, osc_n))
        if existing_type is not None and existing_type not in SURGE_WAVETABLE_OSC_TYPES:
            raise ValueError(
                f"Embedded wavetable for {pref}_osc{osc_n} requires osc type 'wavetable' or 'window', "
                f"got {OSC_TYPE_NAMES.get(existing_type, existing_type)!r}"
            )
        target_type = existing_type if existing_type is not None else OSC_TYPES["wavetable"]
        wt_enabled_oscs[(pref, osc_n)] = target_type
        _set_param(params_el, f"{pref}_osc{osc_n}_type", 0, str(target_type))
        chosen_tags.add(f"{pref}_osc{osc_n}_type")

        label, wt_blob = synthesize_surge_wavetable(spec)
        embedded_wavetables[slot] = wt_blob
        _set_extra_osc_wt_name(root, slot, label)
        _set_wavetable_script(root, slot, spec, wt_blob, revision)

    # Reset inherited Classic osc defaults to clean per-algorithm defaults before applying user params
    for (pref, osc_n), osc_type_id in wt_enabled_oscs.items():
        _apply_osc_type_defaults(params_el, pref, osc_n, osc_type_id, revision=revision)

    for tag, vtype, vstr in resolved_user_params:
        _set_param(params_el, tag, vtype, vstr)
    _apply_osc_params(params_el, osc_params, revision=revision)
    _validate_filter_subtypes(params_el, revision, chosen_tags)
    _apply_formulae(root, formulae)

    if fx:
        for slot_key, fx_cfg in fx.items():
            if not isinstance(fx_cfg, dict) or "type" not in fx_cfg:
                raise ValueError(f"FX slot {slot_key!r} must be a dict containing 'type' (and optional 'params')")
            _set_fx_slot(params_el, _resolve_fx_slot_key(slot_key), fx_cfg["type"], fx_cfg.get("params"), revision=revision)

    if modulations or remove_modulations:
        _apply_modulations(params_el, modulations=modulations, remove_modulations=remove_modulations, revision=revision)

    unchosen = [
        f"{'b_' if scene == 'b' else ''}osc{n}"
        for scene in playing_scenes(params_el)
        for n in (1, 2, 3)
        if params_el.find(f"{scene}_mute_o{n}").get("value") == "0" and f"{scene}_osc{n}_type" not in chosen_tags
    ]
    if unchosen:
        raise ValueError(
            "Choose the oscillator type for every unmuted oscillator ("
            + ", ".join(unchosen)
            + f"): pass params={{'oscN_type': one of {sorted(OSC_TYPES)}}} or supply wavetables={{N: ...}} or mute it (oscN_mute=1)"
        )

    errors = validate_surge_patch(root, role=resolved_role, wavetables=embedded_wavetables or None)
    if errors:
        raise SurgeValidationError(errors)

    xml_text = _serialize_patch(root)
    return xml_text, embedded_wavetables


def build_surge_patch_xml(
    preset_name: str,
    role: str,
    *,
    comments: str = "",
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetablesInput | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: MacroNames | None = None,
    revision: int = LEGACY_SURGE_REVISION,
    formulae: dict[str, str] | None = None,
) -> str:
    """Synthesize Surge XT XML from a neutral base in the selected format."""
    xml_text, _ = build_surge_patch_with_wavetables(
        preset_name=preset_name,
        role=role,
        comments=comments,
        category=category,
        params=params,
        wavetables=wavetables,
        fx=fx,
        modulations=modulations,
        remove_modulations=remove_modulations,
        macro_names=macro_names,
        revision=revision,
        formulae=formulae,
    )
    return xml_text


def describe_surge_patch_xml(
    xml_text: str,
    *,
    role: str | None = None,
    preset_path: Path | None = None,
    wavetables: dict[int, bytes] | None = None,
) -> dict[str, Any]:
    """Return a concise musical & UI-layout summary of a Surge XT patch."""
    root = ET.fromstring(xml_text)
    resolved_role = normalize_surge_role(role) if role else infer_surge_role(root, preset_path)
    errors = validate_surge_patch(root, role=resolved_role, preset_path=preset_path, wavetables=wavetables)

    meta = root.find("meta")
    params = root.find("parameters")
    cc = root.find("customcontroller")

    macros: dict[str, str] = {}
    if cc is not None:
        for entry in cc.findall("entry"):
            idx = int(entry.get("i", "0"))
            lbl = (entry.get("label") or "-").strip()
            if lbl and lbl != "-":
                macros[f"macro{idx + 1}"] = lbl

    wt_names = _extract_extra_osc_wt_names(root)
    wt_summary: dict[str, dict[str, Any]] = {}
    if wavetables:
        for slot in sorted(wavetables):
            blob = wavetables[slot]
            if not blob:
                continue
            slot_key = f"osc{slot + 1}" if slot < 3 else f"b_osc{slot - 2}"
            try:
                info = inspect_surge_wt(blob)
            except ValueError as exc:
                wt_summary[slot_key] = {"name": wt_names.get(slot, ""), "error": str(exc), "bytes": len(blob)}
            else:
                wt_summary[slot_key] = {
                    "name": wt_names.get(slot, "(Patch Wavetable)"),
                    "wave_size": info["wave_size"],
                    "wave_count": info["wave_count"],
                    "sample_format": info["sample_format"],
                    "bytes": info["bytes"],
                }

    active_oscs: list[dict[str, Any]] = []
    fx_rack: dict[str, str] = {}
    key_display: dict[str, str] = {}

    if params is not None:
        for scene, osc in ((s, n) for s in playing_scenes(params) for n in (1, 2, 3)):
            slot = osc - 1 + (3 if scene == "b" else 0)
            slot_key = f"b_osc{osc}" if scene == "b" else f"osc{osc}"
            mute_el = params.find(f"{scene}_mute_o{osc}")
            if mute_el is not None and int(round(float(mute_el.get("value", "1")))) == 0:
                t_el = params.find(f"{scene}_osc{osc}_type")
                o_el = params.find(f"{scene}_osc{osc}_octave")
                l_el = params.find(f"{scene}_level_o{osc}")
                u_el = params.find(f"{scene}_osc{osc}_param6")
                tid = int(round(float(t_el.get("value", "0")))) if t_el is not None else 0
                osc_entry: dict[str, Any] = {
                    "osc": osc,
                    "type": OSC_TYPE_NAMES.get(tid, str(tid)),
                    "octave": int(round(float(o_el.get("value", "0")))) if o_el is not None else 0,
                    "level_db": round(surge_amp_to_db(float(l_el.get("value", "1"))), 1) if l_el is not None else 0.0,
                }
                controls = OSC_TYPE_PARAMS.get(tid, ())
                if controls and controls[6].name == "Unison Voices":
                    osc_entry["unison"] = int(round(float(u_el.get("value", "1")))) if u_el is not None else 1
                if scene == "b":
                    osc_entry["scene"] = "b"
                if slot in wt_names or slot_key in wt_summary:
                    osc_entry["wavetable"] = wt_summary.get(slot_key, {}).get("name") or wt_names.get(slot, "")
                active_oscs.append(osc_entry)

        for slot in range(1, 17):
            ft = params.find(f"fx{slot}_type")
            if ft is not None:
                fid = int(round(float(ft.get("value", "0"))))
                if fid != 0:
                    slot_lbl = FX_SLOT_LABELS.get(slot, f"FX {slot}")
                    fx_rack[slot_lbl] = FX_TYPE_NAMES.get(fid, str(fid))

        for spec in KEY_SURGE_PARAMS:
            el = params.find(spec.xml_tag)
            if el is None or el.get("value") is None:
                continue
            val = float(el.get("value", "0"))
            if spec.unit == "hz":
                key_display[spec.alias] = f"{surge_pitch_to_hz(val):.1f} Hz"
            elif spec.unit == "log2_s":
                sec = surge_log2_to_seconds(val)
                key_display[spec.alias] = f"{sec * 1000:.1f} ms" if sec < 1.0 else f"{sec:.2f} s"
            elif spec.unit == "log2_hz":
                key_display[spec.alias] = f"{surge_lfo_rate_to_hz(val):.2f} Hz"
            elif spec.unit == "db":
                key_display[spec.alias] = f"{val:.1f} dB"
            elif spec.unit == "amp":
                key_display[spec.alias] = f"{surge_amp_to_db(val):.1f} dB"
            elif spec.unit == "pct":
                key_display[spec.alias] = f"{unit_to_pct(val):.1f}%"
            elif spec.unit == "osc_type":
                key_display[spec.alias] = OSC_TYPE_NAMES.get(int(round(val)), str(int(round(val))))
            elif spec.unit == "filter_type":
                key_display[spec.alias] = FILTER_TYPE_NAMES.get(int(round(val)), str(int(round(val))))
            elif spec.unit == "ws_type":
                key_display[spec.alias] = WAVESHAPER_TYPE_NAMES.get(int(round(val)), str(int(round(val))))
            elif spec.unit == "playmode":
                key_display[spec.alias] = PLAY_MODE_NAMES.get(int(round(val)), str(int(round(val))))
            elif spec.unit in ("int", "bool"):
                key_display[spec.alias] = str(int(round(val)))
            else:
                key_display[spec.alias] = f"{val:.2f}"

    mods = [
        {
            "source": MOD_SOURCE_NAMES.get(m["source"], str(m["source"])),
            "source_id": m["source"],
            "source_index": m["source_index"],
            "destination": m["destination"],
            "depth": round(float(m["depth"]), 4),
        }
        for m in extract_surge_modulations(root)
    ]

    return {
        "patch_revision": int(root.get("revision", str(LEGACY_SURGE_REVISION))),
        "preset_name": (meta.get("name") or "") if meta is not None else "",
        "author": (meta.get("author") or "") if meta is not None else "",
        "category": (meta.get("category") or "") if meta is not None else "",
        "role": resolved_role,
        "comments": (meta.get("comment") or "") if meta is not None else "",
        "macros": macros,
        "active_oscillators": active_oscs,
        "wavetables": wt_summary,
        "fx_rack": fx_rack,
        "key_parameters": key_display,
        "modulations": mods,
        "warnings": surge_preset_warnings(root, role=resolved_role, preset_path=preset_path),
        "formula_slots": [{"scene": entry.get("scene"), "lfo_index": int(entry.get("i", "0"))}
                          for entry in root.findall("formulae/formula")],
        "contract_valid": not errors,
        "contract_errors": errors,
    }


def create_surge_preset(
    output_path: str | Path,
    preset_name: str,
    role: str,
    *,
    comments: str = "",
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetablesInput | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: MacroNames | None = None,
    overwrite: bool = False,
    target_version: str | None = None,
    formulae: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Create a brand-new contract-validated Surge XT .fxp preset file on disk."""
    out = Path(output_path).expanduser()
    assert_allowed_surge_path(out)
    if out.suffix.lower() != ".fxp":
        raise ValueError(f"Output path must end with '.fxp', got {out}")
    if BRAND_RE.search(out.name):
        raise ValueError(f"Third-party brand name prohibited in filename {out.name!r}")
    refuse_to_replace(out, overwrite)

    target = surge_target(target_version)
    xml_text, embedded_wts = build_surge_patch_with_wavetables(
        preset_name=preset_name,
        role=role,
        comments=comments,
        category=category,
        params=params,
        wavetables=wavetables,
        fx=fx,
        modulations=modulations,
        remove_modulations=remove_modulations,
        macro_names=macro_names,
        revision=target["patch_revision"],
        formulae=formulae,
    )
    root = ET.fromstring(xml_text)
    trailing = _prepare_fx_payload(root, fx)
    if trailing:
        xml_text = _serialize_patch(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pack_surge_fxp(xml_text, patch_name=preset_name.strip(), wavetables=embedded_wts or None, trailing=trailing))
    summary = describe_surge_patch_xml(xml_text, role=role, preset_path=out, wavetables=embedded_wts or None)
    return {
        "ok": True,
        "path": str(out),
        "preset_name": preset_name.strip(),
        "role": normalize_surge_role(role),
        "author": "Valongo Audio",
        "contract_errors": [],
        "target_version": target["authoring_profile"],
        "patch_revision": target["patch_revision"],
        "warnings": summary.pop("warnings"),
        "summary": summary,
    }


def edit_surge_preset(
    preset_path: str | Path,
    *,
    role: str | None = None,
    output_path: str | Path | None = None,
    preset_name: str | None = None,
    comments: str | None = None,
    category: str | None = None,
    params: dict[str, Any] | None = None,
    wavetables: WavetablesInput | None = None,
    fx: dict[str | int, dict[str, Any]] | None = None,
    modulations: list[dict[str, Any]] | None = None,
    remove_modulations: list[dict[str, Any]] | None = None,
    macro_names: MacroNames | None = None,
    formulae: dict[str, str] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Edit an existing Pazo/user Surge XT .fxp preset, checking integration."""
    src = Path(preset_path).expanduser()
    assert_allowed_surge_path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Surge XT preset not found: {src}")

    dst = Path(output_path).expanduser() if output_path is not None else src
    assert_allowed_surge_path(dst)
    if dst.suffix.lower() != ".fxp":
        raise ValueError(f"Output path must end with '.fxp', got {dst}")
    if BRAND_RE.search(dst.name):
        raise ValueError(f"Third-party brand name prohibited in filename {dst.name!r}")
    if dst.resolve() != src.resolve():
        refuse_to_replace(dst, overwrite)

    xml_text, embedded_wts, trailing = load_surge_fxp_payload(src)
    embedded_wts = dict(embedded_wts)
    root = ET.fromstring(xml_text)
    revision = int(root.get("revision", str(LEGACY_SURGE_REVISION)))
    previous_convolution = _convolution_slots(root)
    params_el = root.find("parameters")
    if params_el is None:
        raise ValueError(f"Invalid Surge XT XML structure in {src} (missing <parameters>)")

    resolved_user_params: list[tuple[str, int, str]] = []
    explicit_osc_types: dict[tuple[str, int], int] = {}
    osc_params: dict[str, Any] = {}
    params = _expand_bend_range(params)
    if params:
        for k, v in params.items():
            if _osc_param_key(k):
                osc_params[k] = v
                continue
            tag, vtype, vstr = _resolve_param_input(k, v, revision=revision)
            resolved_user_params.append((tag, vtype, vstr))
            for pref in ("a", "b"):
                for osc_n in (1, 2, 3):
                    if tag == f"{pref}_osc{osc_n}_type":
                        explicit_osc_types[(pref, osc_n)] = int(vstr)

    if wavetables is not None:
        wt_specs = _normalize_wavetables_input(wavetables)
        for slot, spec in wt_specs.items():
            pref = "a" if slot < 3 else "b"
            osc_n = (slot % 3) + 1
            if spec is None:
                embedded_wts.pop(slot, None)
                _set_extra_osc_wt_name(root, slot, None)
                continue
            cur_el = params_el.find(f"{pref}_osc{osc_n}_type")
            cur_type = int(round(float(cur_el.get("value", "0")))) if cur_el is not None else 0
            requested_type = explicit_osc_types.get((pref, osc_n))
            if requested_type is not None and requested_type not in SURGE_WAVETABLE_OSC_TYPES:
                raise ValueError(
                    f"Embedded wavetable for {pref}_osc{osc_n} requires osc type 'wavetable' or 'window', "
                    f"got {OSC_TYPE_NAMES.get(requested_type, requested_type)!r}"
                )
            target_type = requested_type if requested_type is not None else (
                cur_type if cur_type in SURGE_WAVETABLE_OSC_TYPES else OSC_TYPES["wavetable"]
            )
            if cur_type not in SURGE_WAVETABLE_OSC_TYPES:
                _apply_osc_type_defaults(params_el, pref, osc_n, target_type, revision=revision)
            _set_param(params_el, f"{pref}_osc{osc_n}_type", 0, str(target_type))
            label, wt_blob = synthesize_surge_wavetable(spec)
            embedded_wts[slot] = wt_blob
            _set_extra_osc_wt_name(root, slot, label)
            _set_wavetable_script(root, slot, spec, wt_blob, revision)

    for (pref, osc_n), new_type in explicit_osc_types.items():
        slot = (0 if pref == "a" else 3) + (osc_n - 1)
        if new_type not in SURGE_WAVETABLE_OSC_TYPES and slot in embedded_wts:
            embedded_wts.pop(slot, None)
            _set_extra_osc_wt_name(root, slot, None)
        cur_el = params_el.find(f"{pref}_osc{osc_n}_type")
        cur_type = int(round(float(cur_el.get("value", "0")))) if cur_el is not None else 0
        if cur_type != new_type:
            _apply_osc_type_defaults(params_el, pref, osc_n, new_type, revision=revision)

    for tag, vtype, vstr in resolved_user_params:
        _set_param(params_el, tag, vtype, vstr)
    _apply_osc_params(params_el, osc_params, revision=revision)
    _validate_filter_subtypes(params_el, revision, {tag for tag, _, _ in resolved_user_params})
    _apply_formulae(root, formulae)

    if fx:
        for slot_key, fx_cfg in fx.items():
            _set_fx_slot(params_el, _resolve_fx_slot_key(slot_key), fx_cfg["type"], fx_cfg.get("params"), revision=revision)

    if modulations or remove_modulations:
        _apply_modulations(params_el, modulations=modulations, remove_modulations=remove_modulations, revision=revision)

    meta = root.find("meta")
    if meta is None:
        meta = ET.SubElement(root, "meta")
    if preset_name is not None:
        meta.set("name", preset_name.strip())
    if comments is not None:
        meta.set("comment", comments)
    if category is not None:
        meta.set("category", category.strip())
    meta.set("author", "Valongo Audio")

    # Macro names and resting values stay the author's
    cc = root.find("customcontroller")
    if cc is not None:
        by_idx = {int(e.get("i", "-1")): e for e in cc.findall("entry")}
        labels = [(by_idx[i].get("label") or "-") if i in by_idx else "-" for i in range(8)]
        _apply_macro_names(labels, macro_names)
        for idx, entry in by_idx.items():
            if 0 <= idx <= 7:
                entry.set("label", labels[idx])

    resolved_role = normalize_surge_role(role) if role else infer_surge_role(root, dst)
    errors = validate_surge_patch(root, role=resolved_role, preset_path=dst, wavetables=embedded_wts or None)
    if errors:
        raise SurgeValidationError(errors)

    trailing = _prepare_fx_payload(root, fx, previous_slots=previous_convolution, trailing=trailing)
    final_xml = _serialize_patch(root)
    final_name = (meta.get("name") or dst.stem).strip()
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(pack_surge_fxp(final_xml, patch_name=final_name, wavetables=embedded_wts or None, trailing=trailing))
    summary = describe_surge_patch_xml(final_xml, role=resolved_role, preset_path=dst, wavetables=embedded_wts or None)
    return {
        "ok": True,
        "path": str(dst),
        "preset_name": final_name,
        "role": resolved_role,
        "author": "Valongo Audio",
        "contract_errors": [],
        "patch_revision": revision,
        "warnings": summary.pop("warnings"),
        "summary": summary,
    }


def describe_surge_preset(preset_path: str | Path, *, role: str | None = None) -> dict[str, Any]:
    """Read and describe an allowed Surge XT .fxp preset file (including embedded wavetables)."""
    path = Path(preset_path).expanduser()
    assert_allowed_surge_path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Surge XT preset not found: {path}")
    xml_text, embedded_wts, _ = load_surge_fxp_parts(path)
    summary = describe_surge_patch_xml(
        xml_text,
        role=role,
        preset_path=path,
        wavetables=embedded_wts or None,
    )
    return {"ok": True, "path": str(path), **summary}


def list_surge_parameters(target_version: str | None = None, *, effect: str | None = None, search: str = "") -> dict[str, Any]:
    """Return curated Surge XT parameters, enums, wavetable specs, UI conventions, and display-unit helpers."""
    target = surge_target(target_version)
    revision = target["patch_revision"]
    modern = revision >= SURGE_14_REVISION
    if effect is not None:
        name = effect.strip().lower()
        if name not in _fx_types(revision):
            return {"ok": False, "error": f"Unknown effect {effect!r} for {target['authoring_profile']}",
                    "fx_types": sorted(_fx_types(revision))}
        return {"ok": True, "surge": target, "effect": name, "parameters": effect_parameters(name, revision)}
    parameter_rows = []
    for spec in KEY_SURGE_PARAMS:
        if search.casefold() not in f"{spec.alias} {spec.xml_tag} {spec.desc}".casefold():
            continue
        low, high = spec.min_raw, spec.max_raw
        if spec.unit == "filter_type":
            high = max(_filter_types(revision).values())
        elif spec.alias in {"filter1_subtype", "filter2_subtype"} and modern:
            high = 14
        elif _osc_param_key(spec.alias):
            # Algorithm-specific values are in oscillator_params, not the generic alias.
            low = high = None
        parameter_rows.append({"alias": spec.alias, "xml_tag": spec.xml_tag, "unit": spec.unit,
                               "min_raw": low, "max_raw": high, "desc": spec.desc})
    bend = {"alias": "pitch_bend_range", "xml_tag": "a_/b_pbrange_up, _dn", "unit": "int", "min_raw": 0, "max_raw": 24,
            "desc": "Pitch bend range in semitones, both ways and scenes (2 by default); the Casal track needs the same one"}
    if search.casefold() in f"{bend['alias']} {bend['desc']}".casefold():
        parameter_rows.append(bend)
    if search:
        return {"ok": True, "surge": target, "parameters": parameter_rows}
    return {
        "ok": True,
        "surge": target,
        "roles": list(SURGE_ROLES),
        "role_defaults": {r: h["params"] for r, h in ROLE_DEFAULTS.items()},
        "oscillator_types": sorted(OSC_TYPES.keys()),
        "built_in_wavetables": list(SURGE_WAVETABLE_NAMES),
        "custom_wavetable_spec": (
            "Pass wavetables={'1': 'formant_sweep'} or a custom dict "
            "{'name': '...', 'frame_size': 2048, 'sample_format': 'float32'|'int16'|'int15', "
            "'morph_frames': 16 (optional interpolation), 'frames': [{'harmonics': [[k, amp, phase?], ...]} "
            "| {'pulse': duty} | {'formants': [c1, c2], 'bandwidth': 2.2} | {'samples': [..]} | {'shape': builtin}]}. "
            "Embedded directly as vawt .wt chunks inside the .fxp (and preserved in .clap-preset); "
            "oscN_type defaults to 'wavetable' when omitted (or use explicit 'window')."
        ),
        "oscillator_params": {
            OSC_TYPE_NAMES[type_id]: {
                f"oscN_param{i}" if c.name != "Unison Voices" else "oscN_unison": (
                    f"{c.name} ({'integer ' if c.unit == 'int' else ''}{c.lo:g}..{c.hi:g}"
                    + (" semitones from 440 Hz, or pass _hz" if c.unit == "hz" else "")
                    + (f"; {c.options}" if c.options else "")
                    + ")"
                )
                for i, c in enumerate(controls)
            }
            for type_id in OSC_TYPE_PARAMS
            for controls in [_osc_controls(type_id, revision)]
        },
        "filter_types": sorted(_filter_types(revision)),
        "filter_subtypes": FILTER_SUBTYPES_14 if modern else {},
        "waveshaper_types": sorted(WAVESHAPER_TYPES.keys()),
        "play_modes": sorted(PLAY_MODES.keys()),
        "fx_types": sorted(_fx_types(revision)),
        "fx_parameters": {name: {key: value["name"] for key, value in effect_parameters(name, revision).items()}
                          for name in _fx_types(revision) if name != "off"},
        "fx_parameter_lookup": "Call list_surge_parameters(effect='delay') for raw names, bounds and units; use search to narrow other controls.",
        "convolution_ir_spec": ({"name": "Original name", "sample_rate": 48000, "decay_s": 0.6,
                                 "duration_s": 0.6, "seed": 0, "stereo": True,
                                 "alternatively": "left and optional right normalized sample arrays"} if modern else None),
        "oscillator_options": {
            "wavetable": {"oscN_param0": {"value": "0..1", "legacy_mode": "bool (default false)"}},
            "modern": {
                "oscN_param0/1": {"value": "-1..1", "enabled": "bool"},
                "oscN_param2": {"value": "-1..1", "enabled": "bool", "sub_octaves": "0, 1 or 2", "third_wave": "triangle, square or sine"},
            },
        } if modern else {},
        "formula_modulators": {"slots": "lfo1..6 (voice), slfo1..6 (scene); optionally a_/b_ prefixed",
                               "outputs": 16 if modern else 8,
                               "source_index": "zero-based modulation output index",
                               "formulae": "slot -> plain text Lua defining function process(state)"},
        "wavetable_lua_source": ("Optional lua_script in a custom wavetable spec with precomputed frames; "
                                 "Surge's native editor can regenerate it. Pazo does not execute Lua wavetable scripts." if modern else None),
        "ui_layout_standard": {
            "principle": (
                "Every parameter is open: oscillator algorithms, synthesized embedded .wt wavetables, "
                "FM routing, ring mod, noise, filters (optional), waveshaper, envelopes, LFOs and the "
                "FX rack are the author's choice."
            ),
            "macros": "None to eight, for what a user would want to turn: route macroN and name it in macro_names. They rest at 0",
            "midi": "mod_wheel answers CC 1 and macro3 CC 74, the two lanes of Casal's surge-xt profile: any destination. "
            "Macros 1, 2 and 4-8 answer CC 41, 42 and 44-48, for any other Casal lane. Velocity is free.",
            "fx_slots": FX_SLOT_LABELS,
        },
        "display_unit_suffixes": {
            "_hz": "Frequency in Hz -> Surge XT semitones rel 440 Hz (filters/lowcut) or log2(Hz) (LFO rate)",
            "_ms": "Duration in ms -> log2(seconds) (envelopes, portamento)",
            "_s": "Duration in seconds -> log2(seconds) (envelopes, portamento)",
            "_pct": "Percentage 0..100 -> normalized 0..1 (resonance, sustain, drift)",
            "_db": "Gain in dB -> direct dB (volume, vca_velsense, waveshaper_drive) or cubic amp (osc/send levels)",
        },
        "parameters": parameter_rows,
    }
