"""Pure-Python state builder and validator for Casal (.casalsong -> <CASAL version="1"> XML -> .vstpreset).

Faithfully implements Casal's deterministic recipe generator (CasalGenerator.h, CasalTies.h,
CasalLaneIndex.h, CasalHarmony.h hash64) and v1 state XML serialization (CasalState.h)
so both explicit-lane and recipe-driven factory/custom .casalsong files open cleanly in Casal.
"""

from __future__ import annotations

import copy
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..state_packers import pack_casal_vstpreset

CASAL_STATE_VERSION = 1
CASAL_NUM_PATTERNS = 32
CASAL_NUM_LANES = 17
CASAL_MAX_STEPS = 32
CASAL_MAX_CHORDS = 64
CASAL_CC_OFF = 128

# Exact lane enum order matching casal/src/CasalPattern.h & CasalNames.h
LANE_KEYS: tuple[str, ...] = (
    "gate",
    "pitchA",
    "probAB",
    "pitchB",
    "hold",
    "slide",
    "length",
    "ratchet",
    "chance",
    "octave",
    "transpose",
    "velocity",
    "offset",
    "bend",
    "cc1",
    "cc2",
    "cc3",
)

LANE_GATE = 0
LANE_PITCH_A = 1
LANE_PROB_AB = 2
LANE_PITCH_B = 3
LANE_HOLD = 4
LANE_SLIDE = 5
LANE_LENGTH = 6
LANE_RATCHET = 7
LANE_CHANCE = 8
LANE_OCTAVE = 9
LANE_TRANSPOSE = 10
LANE_VELOCITY = 11
LANE_OFFSET = 12
LANE_BEND = 13
LANE_CC1 = 14
LANE_CC2 = 15
LANE_CC3 = 16

LANE_RATES = ("/4", "/2", "x1", "x2", "x4")
DIRECTIONS = ("forward", "reverse", "pingpong", "random")
RATES = ("1/4", "1/8", "1/16", "1/32", "1/8T", "1/16T")
STEPS_PER_BEAT = (1.0, 2.0, 4.0, 8.0, 3.0, 6.0)
ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SCALES = (
    "Major",
    "Natural minor",
    "Harmonic minor",
    "Melodic minor",
    "Dorian",
    "Phrygian",
    "Lydian",
    "Mixolydian",
    "Locrian",
    "Major pentatonic",
    "Minor pentatonic",
    "Blues",
    "Whole tone",
    "Chromatic",
    "Harmonic major",
    "Double harmonic major",
    "Hungarian minor",
    "Neapolitan minor",
    "Neapolitan major",
    "Phrygian dominant",
    "Dorian b2",
    "Dorian #4",
    "Lydian augmented",
    "Lydian dominant",
    "Mixolydian b6",
    "Locrian #2",
    "Altered",
    "Whole-half diminished",
    "Half-whole diminished",
    "Augmented",
    "Major blues",
    "Hirajoshi",
    "In-sen",
    "Iwato",
)
PITCH_MODES = ("scale", "chord")
HARMONIZE_MODES = ("diatonic", "fixedShape")
VOICE_MODES = ("mono", "chord")
ADVANCE_MODES = ("clock", "midi-notes", "reset-notes")
SLIDE_MODES = ("pitch-bend", "portamento")
FIGURE_KINDS = ("chords", "arpeggio", "bass", "melody", "pad")
STRUM_ORDERS = ("up", "down", "alternate", "random")
CASAL_MAX_STYLE_VARIANTS = 16
_TAG_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")
_RECIPE_KEYS = frozenset({"style", "seed", "x", "y"})
_STYLE_FORBIDDEN_KEYS = ("progressions", "scale", "figures")
_SUGGESTED_KEYS = frozenset({"swing", "humanize_velocity", "humanize_timing_ms", "register", "harmony"})

# Exact factory quality table order (rank, category, id) from casal/data/qualities/**/*.json.
# Index 0..21 for `shape`; cell value 0 = "auto", cell value (index + 1) for chordQuality.
FACTORY_QUALITIES: tuple[str, ...] = (
    "maj",
    "min",
    "dim",
    "aug",
    "sus2",
    "sus4",
    "power",
    "6",
    "m6",
    "7",
    "maj7",
    "m7",
    "mmaj7",
    "m7b5",
    "dim7",
    "7sus4",
    "add9",
    "madd9",
    "9",
    "maj9",
    "m9",
    "m11",
)

# Exact factory voicings (id -> indices) from casal/data/voicings/**/*.json
FACTORY_VOICINGS: dict[str, tuple[int, ...]] = {
    "triad": (0, 1, 2),
    "closed": (0, 1, 2, 3),
    "drop2": (-2, 0, 1, 3),
    "drop3": (-3, 0, 2, 3),
    "drop24": (-4, -2, 1, 3),
    "open": (0, 2, 4, 6),
    "root-fifth-octave": (0, 2, 3),
    "spread": (-3, 0, 2, 4, 5),
    "shell": (0, 3),
    "root-fifth": (0, 2),
    "bass-triad": (-3, 1, 2, 3),
    "rootless": (1, 2, 3),
    "rootless-ninth": (1, 2, 3, 4),
    "open-triad": (0, 2, 4),
    "open-fifth-seventh": (0, 2, 3, 5),
    "second-inversion": (2, 3, 4),
    "guitar-barre": (0, 2, 3, 4, 5, 6),
}

# Exact factory strums (id -> (order, offsetsMs, velocity)) from casal/data/strums/**/*.json
FACTORY_STRUMS: dict[str, tuple[str, tuple[int, ...], tuple[int, ...]]] = {
    "fast-down": ("down", (0, 8, 16, 24, 32, 40, 48, 56), (8, 5, 2, 0, 0, 0, 0, 0)),
    "fast-up": ("up", (0, 8, 16, 24, 32, 40, 48, 56), (-8, -4, 0, 2, 4, 6, 8, 8)),
    "slow-down": ("down", (0, 30, 60, 90, 120, 150, 180, 210), (10, 6, 3, 0, 0, 0, 0, 0)),
    "slow-up": ("up", (0, 30, 60, 90, 120, 150, 180, 210), (-6, -3, 0, 2, 4, 6, 8, 10)),
    "alternate": ("alternate", (0, 14, 28, 42, 56, 70, 84, 98), (6, 3, 0, 0, 0, 0, 0, 0)),
    "harp": ("up", (0, 55, 110, 165, 220, 250, 250, 250), (0, 0, 0, 0, 0, 0, 0, 0)),
    "human": ("random", (0, 6, 12, 18, 24, 30, 36, 42), (4, 2, 0, -2, -2, 0, 2, 4)),
    "rake-down": ("down", (0, 3, 6, 9, 12, 15, 18, 21), (10, 4, 0, 0, 0, 0, 0, 0)),
    "rake-up": ("up", (0, 3, 6, 9, 12, 15, 18, 21), (-6, -2, 0, 2, 4, 6, 8, 8)),
    "medium-down": ("down", (0, 16, 32, 48, 64, 80, 96, 112), (9, 5, 2, 0, 0, 0, 0, 0)),
    "medium-up": ("up", (0, 16, 32, 48, 64, 80, 96, 112), (-6, -3, 0, 2, 4, 6, 8, 8)),
    "ballad-down": ("down", (0, 45, 90, 135, 180, 225, 250, 250), (10, 6, 3, 0, 0, 0, 0, 0)),
    "alternate-fast": ("alternate", (0, 10, 20, 30, 40, 50, 60, 70), (8, 3, 0, 0, 0, 0, 0, 0)),
    "alternate-slow": ("alternate", (0, 28, 56, 84, 112, 140, 168, 196), (8, 4, 0, 0, 0, 0, 0, 0)),
    "piano-roll": ("up", (0, 12, 24, 36, 48, 60, 72, 84), (-4, -2, 0, 2, 3, 4, 5, 6)),
    "bass-first": ("up", (0, 40, 50, 60, 70, 80, 90, 100), (6, -2, -2, -2, 0, 0, 0, 0)),
    "flam": ("up", (0, 20, 20, 20, 20, 20, 20, 20), (4, 0, 0, 0, 0, 0, 0, 0)),
    "top-late": ("down", (40, 0, 0, 0, 0, 0, 0, 0), (6, 0, 0, 0, 0, 0, 0, 0)),
    "harp-down": ("down", (0, 55, 110, 165, 220, 250, 250, 250), (0, 0, 0, 0, 0, 0, 0, 0)),
    "harp-fast": ("up", (0, 25, 50, 75, 100, 125, 150, 175), (0, 0, 0, 0, 0, 0, 0, 0)),
    "harp-slow": ("up", (0, 80, 160, 240, 250, 250, 250, 250), (0, 0, 0, 0, 0, 0, 0, 0)),
    "human-tight": ("random", (0, 3, 6, 9, 12, 15, 18, 21), (2, 1, 0, -1, -1, 0, 1, 2)),
    "human-loose": ("random", (0, 12, 24, 36, 48, 60, 72, 84), (6, 3, 0, -3, -3, 0, 3, 6)),
    "crescendo-up": ("up", (0, 20, 40, 60, 80, 100, 120, 140), (-20, -14, -8, -2, 4, 10, 16, 20)),
    "fade-down": ("down", (0, 20, 40, 60, 80, 100, 120, 140), (18, 12, 6, 0, -6, -12, -18, -24)),
    "lofi-lazy": ("random", (0, 14, 30, 46, 64, 82, 100, 120), (6, 0, -4, -6, -4, -2, 0, 2)),
    "bloom": ("up", (0, 100, 200, 250, 250, 250, 250, 250), (-10, -6, -2, 2, 6, 10, 14, 18)),
    "cinematic-roll": ("up", (0, 35, 70, 105, 140, 175, 210, 245), (-16, -12, -8, -4, 0, 4, 8, 12)),
    "guitar-rake-down": ("up", (0, 3, 6, 9, 12, 15, 18, 21), (10, 4, 0, 0, 0, 0, 0, 0)),
    "guitar-fast-down": ("up", (0, 8, 16, 24, 32, 40, 48, 56), (8, 5, 2, 0, 0, 0, 0, 0)),
    "guitar-down-natural": ("up", (0, 12, 22, 30, 36, 40, 43, 45), (8, 5, 3, 1, 0, -1, -2, -2)),
    "guitar-up-light": ("down", (0, 7, 14, 21, 28, 35, 42, 49), (2, 0, -6, -14, -24, -34, -44, -50)),
    "rubato-roll": ("up", (0, 8, 20, 36, 58, 86, 120, 160), (-6, -4, -2, 0, 2, 4, 6, 8)),
    "scattered": ("random", (0, 30, 60, 90, 120, 150, 180, 210), (0, -4, 2, -6, 4, -2, -8, 0)),
}

# Exact factory passing chords (id -> (steps, semitones, degrees, quality, chance))
FACTORY_PASSING: dict[str, tuple[int, int | None, int | None, str, int]] = {
    "diatonic-below": (1, None, -1, "auto", 100),
    "diatonic-above": (1, None, 1, "auto", 100),
    "secondary-dominant": (1, 7, None, "7", 100),
    "tritone-sub": (1, 1, None, "7", 100),
    "chromatic-above": (1, 1, None, "same", 100),
    "chromatic-below": (1, -1, None, "same", 100),
    "dominant-pickup": (2, 7, None, "7", 50),
    "sus-before": (1, 0, None, "sus4", 100),
    "backdoor": (2, -2, None, "7", 60),
    "dim-approach": (1, -1, None, "dim7", 100),
    "minor-plagal": (2, 5, None, "min", 100),
    "sus2-before": (1, 0, None, "sus2", 100),
    "dominant-sus": (2, 7, None, "7sus4", 60),
}

# Built-in synth profile presets (matching casal/data/synths/{vital,surge-xt}.json)
SYNTH_PROFILES: dict[str, tuple[int, int]] = {
    # id -> (bendRange, slideMode)
    "vital": (2, 0),     # 2 semitones, pitch-bend
    "surge-xt": (2, 0),  # 2 semitones, pitch-bend
}

_MASK64 = 0xFFFFFFFFFFFFFFFF


class CasalValidationError(ValueError):
    """Raised when a .casalsong fails schema or musical validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid Casal song ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


@dataclass(frozen=True)
class CasalBuildOptions:
    track: str | None = None
    role: str | None = None
    synth_profile: str = "vital"
    link: bool = True
    song_mode: bool = True
    follow_trado: bool = True
    active: int | None = None
    own_harmony: bool | None = None
    song_path: str = ""
    song_factory: str = ""
    channel: int = 1


def _is_fixed_lane(lane: int) -> bool:
    return lane <= LANE_PITCH_B


def _can_rate_lane(lane: int) -> bool:
    return lane in (
        LANE_PITCH_A,
        LANE_PROB_AB,
        LANE_PITCH_B,
        LANE_OCTAVE,
        LANE_TRANSPOSE,
        LANE_VELOCITY,
        LANE_OFFSET,
        LANE_BEND,
        LANE_CC1,
        LANE_CC2,
        LANE_CC3,
    )


def _lane_min(lane: int) -> int:
    if lane == LANE_LENGTH:
        return 5
    if lane in (LANE_RATCHET, LANE_VELOCITY):
        return 1
    return 0


def _lane_max(lane: int) -> int:
    if lane in (LANE_GATE, LANE_HOLD, LANE_SLIDE):
        return 1
    if lane in (LANE_PROB_AB, LANE_CHANCE, LANE_LENGTH):
        return 100
    if lane == LANE_RATCHET:
        return 8
    if lane == LANE_OCTAVE:
        return 4
    if lane == LANE_TRANSPOSE:
        return 48
    if lane == LANE_OFFSET:
        return 126
    if lane == LANE_BEND:
        return 126
    if lane in (LANE_VELOCITY, LANE_CC1, LANE_CC2, LANE_CC3):
        return 127
    return 24


def _lane_neutral(lane: int) -> int:
    if lane == LANE_LENGTH:
        return 80
    if lane == LANE_RATCHET:
        return 1
    if lane == LANE_CHANCE:
        return 100
    if lane == LANE_OCTAVE:
        return 2
    if lane == LANE_TRANSPOSE:
        return 24
    if lane == LANE_OFFSET:
        return 63
    if lane == LANE_BEND:
        return 63
    if lane == LANE_VELOCITY:
        return 100
    return 0


def _hash64(step: int, lane: int, seed: int) -> int:
    """Exact 64-bit unsigned port of casal::hash64 in CasalHarmony.h."""
    x = (
        ((step & _MASK64) * 0x9E3779B97F4A7C15) & _MASK64
    ) ^ (
        (((lane + 1) & _MASK64) * 0xBF58476D1CE4E5B9) & _MASK64
    ) ^ (
        ((seed & _MASK64) * 0x94D049BB133111EB) & _MASK64
    )
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & _MASK64
    x = (x ^ (x >> 31)) & _MASK64
    return x


def _default_step_weight(rate: int, i: int) -> int:
    per_beat = max(1, int(round(STEPS_PER_BEAT[max(0, min(rate, len(STEPS_PER_BEAT) - 1))])))
    p = i % (per_beat * 4)
    if p == 0:
        return 100
    if p % per_beat == 0:
        return 90 if p == 2 * per_beat else 80
    if per_beat % 2 == 0 and p % (per_beat // 2) == 0:
        return 55
    return 30


def _lane_step_index(length: int, direction: int, rotation: int, rate_shift: int, k: int, lane: int, seed: int) -> int:
    length = max(length, 1)
    if rate_shift >= 0:
        scaled = k * (1 << rate_shift)
    else:
        div = 1 << (-rate_shift)
        scaled = k // div
    n = scaled + rotation
    if direction == 1:  # reverse
        return length - 1 - (n % length)
    if direction == 2:  # pingpong
        if length == 1:
            return 0
        period = 2 * length - 2
        m = n % period
        return m if m < length else period - m
    if direction == 3:  # random
        return int(_hash64(n, 60 + lane, seed) % length)
    return n % length


@dataclass
class _PatternState:
    root: int = 0
    mode: int = 1
    rate: int = 2  # 1/16
    swing: int = 50
    humanize_time: int = 0
    humanize_velocity: int = 0
    velocity: int = 100
    channel: int = 1
    seed: int = 1
    harmonize: int = 0
    shape: int = 0
    voice_mode: int = 0
    voicing: str = "triad"
    register_low: int = 48
    register_high: int = 72
    voice_leading: bool = True
    strum: str = "none"
    passing: str = "none"
    pitch_mode_a: int = 0
    pitch_mode_b: int = 0
    cc_numbers: list[int] = field(default_factory=lambda: [CASAL_CC_OFF, CASAL_CC_OFF, CASAL_CC_OFF])

    length: list[int] = field(default_factory=lambda: [16] * CASAL_NUM_LANES)
    lane_on: list[bool] = field(default_factory=lambda: [_is_fixed_lane(l) for l in range(CASAL_NUM_LANES)])
    locks: list[int] = field(default_factory=lambda: [0] * CASAL_NUM_LANES)
    direction: list[int] = field(default_factory=lambda: [0] * CASAL_NUM_LANES)
    rotation: list[int] = field(default_factory=lambda: [0] * CASAL_NUM_LANES)
    rate_shift: list[int] = field(default_factory=lambda: [0] * CASAL_NUM_LANES)
    steps: list[list[int]] = field(
        default_factory=lambda: [[_lane_neutral(l)] * CASAL_MAX_STEPS for l in range(CASAL_NUM_LANES)]
    )

    chord_length: int = 1
    steps_per_chord: int = 16
    chord_degree: list[int] = field(default_factory=lambda: [0] * CASAL_MAX_CHORDS)
    chord_quality: list[int] = field(default_factory=lambda: [0] * CASAL_MAX_CHORDS)
    chord_steps: list[int] = field(default_factory=lambda: [0] * CASAL_MAX_CHORDS)

    name: str = ""
    recipe_style: str = ""
    recipe_seed: int = 1
    recipe_x: int = 50
    recipe_y: int = 50
    bars: int = 0


def _tie_sets(s: _PatternState, lane: int, slides: bool) -> list[int]:
    """Exact port of casal::tieSets in CasalTies.h."""
    root = list(range(CASAL_MAX_STEPS))

    def find(i: int) -> int:
        while root[i] != i:
            i = root[i]
        return i

    def cell_of(l: int, k: int) -> int:
        return _lane_step_index(s.length[l], s.direction[l], s.rotation[l], s.rate_shift[l], k, l, s.seed)

    def val_at(l: int, k: int) -> int:
        return s.steps[l][cell_of(l, k)] if s.lane_on[l] else _lane_neutral(l)

    glides = slides and s.voice_mode == 0
    # Horizon 256 covers all LCMs up to 16x16 quickly; use 512 for larger polyrhythms
    horizon = 512 if any(s.length[l] > 16 for l in (LANE_GATE, LANE_HOLD, LANE_SLIDE, lane)) else 256
    for k in range(horizon):
        if val_at(LANE_GATE, k) != 0 and val_at(LANE_GATE, k + 1) != 0 and (
            val_at(LANE_HOLD, k) != 0 or (glides and val_at(LANE_SLIDE, k) != 0)
        ):
            a = find(cell_of(lane, k))
            b = find(cell_of(lane, k + 1))
            root[max(a, b)] = min(a, b)

    return [find(i) for i in range(CASAL_MAX_STEPS)]


def _keep_ties(s: _PatternState, lane: int) -> None:
    if lane not in (LANE_PITCH_A, LANE_PITCH_B, LANE_OCTAVE, LANE_TRANSPOSE, LANE_PROB_AB, LANE_CHANCE, LANE_RATCHET):
        return
    if not s.lane_on[lane]:
        return
    sets = _tie_sets(s, lane, False)
    length = s.length[lane]
    for st in range(length):
        if sets[st] != st:
            continue
        members = [i for i in range(length) if sets[i] == st]
        if len(members) < 2:
            continue
        source = st
        for i in reversed(members):
            if (s.locks[lane] & (1 << i)) != 0:
                source = i
        if lane == LANE_PROB_AB:
            value = 0
        elif lane == LANE_CHANCE:
            value = 100
        elif lane == LANE_RATCHET:
            value = 1
        else:
            value = s.steps[lane][source]
        for i in members:
            if (s.locks[lane] & (1 << i)) == 0:
                s.steps[lane][i] = value


class _BlockResolver:
    """Resolves inline voicing/strum/passing block objects to factory or custom library IDs."""

    def __init__(self, song: dict[str, Any]) -> None:
        self.quality_list: list[str] = list(FACTORY_QUALITIES)
        self.custom_qualities: list[dict[str, Any]] = []
        for q in song.get("qualities", []):
            if isinstance(q, dict) and isinstance(q.get("id"), str):
                if q["id"] not in self.quality_list:
                    self.quality_list.append(q["id"])
                self.custom_qualities.append(q)

        self.voicing_by_sig: dict[tuple[int, ...], str] = {v: k for k, v in FACTORY_VOICINGS.items()}
        self.voicing_ids: set[str] = set(FACTORY_VOICINGS.keys())
        self.custom_voicings: list[dict[str, Any]] = []

        self.strum_by_sig: dict[tuple[str, tuple[int, ...], tuple[int, ...]], str] = {
            v: k for k, v in FACTORY_STRUMS.items()
        }
        self.strum_ids: set[str] = set(FACTORY_STRUMS.keys())
        self.custom_strums: list[dict[str, Any]] = []

        self.passing_by_sig: dict[tuple[int, int | None, int | None, str, int], str] = {
            v: k for k, v in FACTORY_PASSING.items()
        }
        self.passing_ids: set[str] = set(FACTORY_PASSING.keys())
        self.custom_passing: list[dict[str, Any]] = []

    def quality_cell(self, qid: str) -> int:
        if qid == "auto":
            return 0
        if qid not in self.quality_list:
            raise CasalValidationError([f"Unknown chord quality {qid!r}"])
        return self.quality_list.index(qid) + 1

    def quality_shape_index(self, qid: str) -> int:
        if qid not in self.quality_list:
            raise CasalValidationError([f"Unknown chord shape quality {qid!r}"])
        return self.quality_list.index(qid)

    def resolve_voicing(self, val: Any) -> str:
        if isinstance(val, str):
            if val not in self.voicing_ids:
                raise CasalValidationError([f"Unknown voicing id {val!r}"])
            return val
        if isinstance(val, dict):
            indices = tuple(int(x) for x in val.get("indices", []))
            if indices in self.voicing_by_sig:
                return self.voicing_by_sig[indices]
            cid = f"custom-voicing-{len(self.custom_voicings) + 1}"
            entry = {"id": cid, "name": str(val.get("name", cid)), "indices": list(indices)}
            self.custom_voicings.append(entry)
            self.voicing_ids.add(cid)
            self.voicing_by_sig[indices] = cid
            return cid
        raise CasalValidationError([f"Invalid voicing value: {val!r}"])

    def resolve_strum(self, val: Any) -> str:
        if val is None or val == "none":
            return "none"
        if isinstance(val, str):
            if val not in self.strum_ids:
                raise CasalValidationError([f"Unknown strum id {val!r}"])
            return val
        if isinstance(val, dict):
            order = str(val.get("order", "up"))
            offsets = tuple(int(x) for x in val.get("offsetsMs", [0] * 8))
            vel = tuple(int(x) for x in val.get("velocity", [0] * 8))
            sig = (order, offsets, vel)
            if sig in self.strum_by_sig:
                return self.strum_by_sig[sig]
            cid = f"custom-strum-{len(self.custom_strums) + 1}"
            entry = {
                "id": cid,
                "name": str(val.get("name", cid)),
                "order": order,
                "offsetsMs": list(offsets),
                "velocity": list(vel),
            }
            self.custom_strums.append(entry)
            self.strum_ids.add(cid)
            self.strum_by_sig[sig] = cid
            return cid
        raise CasalValidationError([f"Invalid strum value: {val!r}"])

    def resolve_passing(self, val: Any) -> str:
        if val is None or val == "none":
            return "none"
        if isinstance(val, str):
            if val not in self.passing_ids:
                raise CasalValidationError([f"Unknown passing id {val!r}"])
            return val
        if isinstance(val, dict):
            steps = int(val.get("steps", 1))
            semis = int(val["semitones"]) if "semitones" in val else None
            degs = int(val["degrees"]) if "degrees" in val else None
            qual = str(val.get("quality", "auto"))
            chance = int(val.get("chance", 100))
            sig = (steps, semis, degs, qual, chance)
            if sig in self.passing_by_sig:
                return self.passing_by_sig[sig]
            cid = f"custom-passing-{len(self.custom_passing) + 1}"
            entry = copy.deepcopy(val)
            entry["id"] = cid
            if "name" not in entry:
                entry["name"] = cid
            self.custom_passing.append(entry)
            self.passing_ids.add(cid)
            self.passing_by_sig[sig] = cid
            return cid
        raise CasalValidationError([f"Invalid passing value: {val!r}"])


def _apply_style_recipe(
    s: _PatternState,
    style: dict[str, Any],
    seed: int,
    x: int,
    y: int,
    resolver: _BlockResolver,
) -> None:
    """Exact deterministic port of casal::generate() from CasalGenerator.h."""
    x = max(0, min(100, x))
    y = max(0, min(100, y))
    s.seed = seed

    if "rate" in style and style["rate"] in RATES:
        s.rate = RATES.index(style["rate"])

    variants = style.get("variants")
    if isinstance(variants, list) and variants:
        fig_idx = int(_hash64(0, 2, seed) % len(variants))
        fig = variants[fig_idx]
    else:
        fig = style

    # applyFigure()
    lanes_obj = fig.get("lanes", {})
    fig_set = [False] * CASAL_NUM_LANES
    fig_len = [16] * CASAL_NUM_LANES
    fig_steps = [[_lane_neutral(l)] * CASAL_MAX_STEPS for l in range(CASAL_NUM_LANES)]
    fig_has_weights = False
    fig_weights = [0] * CASAL_MAX_STEPS

    for l_idx, l_key in enumerate(LANE_KEYS):
        if l_key in lanes_obj:
            lane = lanes_obj[l_key]
            fig_set[l_idx] = True
            llen = int(lane["length"])
            fig_len[l_idx] = llen
            raw_steps = lane.get("steps", [])
            for i, v in enumerate(raw_steps[:CASAL_MAX_STEPS]):
                fig_steps[l_idx][i] = int(v)
            if l_idx == LANE_GATE and "weights" in lane:
                fig_has_weights = True
                for i, w in enumerate(lane["weights"][:CASAL_MAX_STEPS]):
                    fig_weights[i] = int(w)
            s.length[l_idx] = llen
            s.steps[l_idx] = list(fig_steps[l_idx])
            s.lane_on[l_idx] = True
            s.direction[l_idx] = DIRECTIONS.index(lane["direction"]) if "direction" in lane else 0
            s.rotation[l_idx] = int(lane.get("rotate", 0))
            s.rate_shift[l_idx] = (LANE_RATES.index(lane["rate"]) - 2) if "rate" in lane else 0
        else:
            s.length[l_idx] = 16
            s.steps[l_idx] = [_lane_neutral(l_idx)] * CASAL_MAX_STEPS
            s.lane_on[l_idx] = _is_fixed_lane(l_idx)
            s.direction[l_idx] = 0
            s.rotation[l_idx] = 0
            s.rate_shift[l_idx] = 0

    s.pitch_mode_a = PITCH_MODES.index(fig["pitchA"]) if "pitchA" in fig else 1  # default PitchChord
    s.pitch_mode_b = PITCH_MODES.index(fig["pitchB"]) if "pitchB" in fig else 0  # default PitchScale
    if "voice" in fig and fig["voice"] in VOICE_MODES:
        s.voice_mode = VOICE_MODES.index(fig["voice"])

    # Density X on Gate
    gate_len = s.length[LANE_GATE]
    weight = [
        fig_weights[i] if fig_has_weights else _default_step_weight(s.rate, i)
        for i in range(gate_len)
    ]
    gate_ties = _tie_sets(s, LANE_GATE, True)
    note_weight = [0] * CASAL_MAX_STEPS
    for i in range(gate_len):
        t = gate_ties[i]
        if weight[i] > note_weight[t]:
            note_weight[t] = weight[i]
    heaviest = max((weight[i] for i in range(gate_len) if s.steps[LANE_GATE][i] != 0), default=0)
    threshold = min(100 - x, heaviest)
    for i in range(gate_len):
        if s.steps[LANE_GATE][i] != 0 and note_weight[gate_ties[i]] < threshold:
            s.steps[LANE_GATE][i] = 0

    # Tension Y on PitchA
    if fig_set[LANE_PITCH_A]:
        written = list(s.steps[LANE_PITCH_A])
        pitch_ties = _tie_sets(s, LANE_PITCH_A, True)
        plen = s.length[LANE_PITCH_A]
        for i in range(plen):
            note = pitch_ties[i]
            h = _hash64(note, 3, seed)
            move = 1 if ((h >> 20) & 1) else -1
            if int(h % 100) >= (y * 60) // 100:
                continue
            keep = False
            for j in range(plen):
                if pitch_ties[j] == note:
                    v = written[j] + move
                    is_anchor = (weight[j] >= 100) if gate_len == plen else (j == 0)
                    if is_anchor or v < _lane_min(LANE_PITCH_A) or v > _lane_max(LANE_PITCH_A):
                        keep = True
                        break
            if not keep:
                s.steps[LANE_PITCH_A][i] = written[i] + move

    # Tension Y on ProbAB
    if fig_set[LANE_PITCH_B]:
        prob_lo, prob_hi = (0, 100)
        if isinstance(style.get("probB"), list) and len(style["probB"]) == 2:
            prob_lo, prob_hi = int(style["probB"][0]), int(style["probB"][1])
        tension = prob_lo + ((prob_hi - prob_lo) * y) // 100
        if not fig_set[LANE_PROB_AB]:
            s.length[LANE_PROB_AB] = fig_len[LANE_PITCH_B]
        for i in range(CASAL_MAX_STEPS):
            base100 = fig_steps[LANE_PROB_AB][i] if fig_set[LANE_PROB_AB] else 100
            val = (base100 * tension + 50) // 100
            s.steps[LANE_PROB_AB][i] = max(_lane_min(LANE_PROB_AB), min(_lane_max(LANE_PROB_AB), val))

    for l_idx in (LANE_PROB_AB, LANE_CHANCE, LANE_RATCHET):
        _keep_ties(s, l_idx)

    # Intensity Y on Velocity
    v_steps = fig_len[LANE_VELOCITY] if fig_set[LANE_VELOCITY] else gate_len
    s.length[LANE_VELOCITY] = max(1, min(CASAL_MAX_STEPS, v_steps))
    s.lane_on[LANE_VELOCITY] = True
    k_vel = (50 + y) / 100.0 * s.velocity / 100.0
    for i in range(CASAL_MAX_STEPS):
        if fig_set[LANE_VELOCITY]:
            base_v = fig_steps[LANE_VELOCITY][i]
        else:
            w = weight[i % max(gate_len, 1)]
            base_v = 100 if w >= 100 else 90
        v_out = int(round(base_v * k_vel))
        s.steps[LANE_VELOCITY][i] = max(_lane_min(LANE_VELOCITY), min(_lane_max(LANE_VELOCITY), v_out))

    # Voice settings from style
    if "voicing" in style:
        s.voicing = resolver.resolve_voicing(style["voicing"])
    if "strum" in style:
        s.strum = resolver.resolve_strum(style["strum"])
    if "voiceLeading" in style:
        s.voice_leading = bool(style["voiceLeading"])
    passing_from = int(style.get("passingFrom", 50))
    if "passing" in style and y >= passing_from:
        s.passing = resolver.resolve_passing(style["passing"])
    else:
        s.passing = "none"


def _apply_chord_obj(s: _PatternState, chord: dict[str, Any], resolver: _BlockResolver) -> None:
    if "harmonize" in chord:
        s.harmonize = HARMONIZE_MODES.index(chord["harmonize"])
    if "shape" in chord:
        s.shape = resolver.quality_shape_index(chord["shape"])
    if "stepsPerChord" in chord:
        s.steps_per_chord = int(chord["stepsPerChord"])
    if "cells" in chord:
        cells = chord["cells"]
        s.chord_degree = [0] * CASAL_MAX_CHORDS
        s.chord_quality = [0] * CASAL_MAX_CHORDS
        s.chord_steps = [0] * CASAL_MAX_CHORDS
        s.chord_length = len(cells)
        for i, cell in enumerate(cells):
            if "degree" in cell:
                s.chord_degree[i] = int(cell["degree"])
            elif "chromatic" in cell:
                s.chord_degree[i] = 12 + (int(cell["chromatic"]) % 12)
            if "quality" in cell:
                s.chord_quality[i] = resolver.quality_cell(cell["quality"])
            if "steps" in cell:
                s.chord_steps[i] = int(cell["steps"])


def _apply_pattern_obj(
    s: _PatternState,
    pat: dict[str, Any],
    styles_by_id: dict[str, dict[str, Any]],
    resolver: _BlockResolver,
) -> None:
    if "recipe" in pat:
        rec = pat["recipe"]
        st_id = str(rec["style"])
        if st_id not in styles_by_id:
            raise CasalValidationError([f"Recipe references unknown style {st_id!r}"])
        r_seed = int(rec.get("seed", 1))
        r_x = int(rec.get("x", 50))
        r_y = int(rec.get("y", 50))
        _apply_style_recipe(s, styles_by_id[st_id], r_seed, r_x, r_y, resolver)
        s.recipe_style = st_id
        s.recipe_seed = r_seed
        s.recipe_x = r_x
        s.recipe_y = r_y

    if "root" in pat:
        s.root = ROOTS.index(pat["root"])
    if "scale" in pat:
        s.mode = SCALES.index(pat["scale"])
    if "rate" in pat:
        s.rate = RATES.index(pat["rate"])
    if "swing" in pat:
        s.swing = int(pat["swing"])
    if "humanizeTime" in pat:
        s.humanize_time = int(pat["humanizeTime"])
    if "humanizeVelocity" in pat:
        s.humanize_velocity = int(pat["humanizeVelocity"])
    if "velocity" in pat:
        s.velocity = int(pat["velocity"])
    if "seed" in pat:
        s.seed = int(pat["seed"])
    if "pitchA" in pat:
        s.pitch_mode_a = PITCH_MODES.index(pat["pitchA"])
    if "pitchB" in pat:
        s.pitch_mode_b = PITCH_MODES.index(pat["pitchB"])

    if "voice" in pat:
        v = pat["voice"]
        if "mode" in v:
            s.voice_mode = VOICE_MODES.index(v["mode"])
        if "voicing" in v:
            s.voicing = resolver.resolve_voicing(v["voicing"])
        if "registerLow" in v:
            s.register_low = int(v["registerLow"])
        if "registerHigh" in v:
            s.register_high = int(v["registerHigh"])
        if "voiceLeading" in v:
            s.voice_leading = bool(v["voiceLeading"])
        if "strum" in v:
            s.strum = resolver.resolve_strum(v["strum"])
        if "passing" in v:
            s.passing = resolver.resolve_passing(v["passing"])

    if "chord" in pat:
        _apply_chord_obj(s, pat["chord"], resolver)

    if "lanes" in pat:
        for l_idx, l_key in enumerate(LANE_KEYS):
            if l_key not in pat["lanes"]:
                continue
            lane = pat["lanes"][l_key]
            if "length" in lane:
                s.length[l_idx] = int(lane["length"])
            if "on" in lane:
                s.lane_on[l_idx] = bool(lane["on"])
            if "direction" in lane:
                s.direction[l_idx] = DIRECTIONS.index(lane["direction"])
            if "rotate" in lane:
                s.rotation[l_idx] = int(lane["rotate"])
            if "rate" in lane and _can_rate_lane(l_idx):
                s.rate_shift[l_idx] = LANE_RATES.index(lane["rate"]) - 2
            if l_idx >= LANE_CC1 and "controller" in lane:
                s.cc_numbers[l_idx - LANE_CC1] = int(lane["controller"])
            if "locks" in lane:
                mask = 0
                for step_i in lane["locks"]:
                    mask |= 1 << int(step_i)
                s.locks[l_idx] = mask
            if "steps" in lane:
                s.steps[l_idx] = [_lane_neutral(l_idx)] * CASAL_MAX_STEPS
                for i, val in enumerate(lane["steps"][:CASAL_MAX_STEPS]):
                    s.steps[l_idx][i] = int(val)


def _is_whole_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_inline_voicing(val: Any, where: str, errors: list[str]) -> None:
    if not isinstance(val, dict):
        errors.append(f"{where}: voicing must be an inline object {{'name': ..., 'indices': [...]}}")
        return
    indices = val.get("indices")
    if not isinstance(indices, list) or not (1 <= len(indices) <= 8):
        errors.append(f"{where}.indices must be a list of 1..8 integers")
        return
    seen: set[int] = set()
    for i, item in enumerate(indices):
        if not _is_whole_int(item) or not (-12 <= item <= 24):
            errors.append(f"{where}.indices[{i}] must be integer -12..24, got {item!r}")
        elif item in seen:
            errors.append(f"{where}.indices contains duplicate index {item}")
        else:
            seen.add(item)


def _validate_inline_strum(val: Any, where: str, errors: list[str]) -> None:
    if val == "none":
        return
    if not isinstance(val, dict):
        errors.append(f"{where}: strum must be 'none' or an inline object")
        return
    order = val.get("order")
    if order not in STRUM_ORDERS:
        errors.append(f"{where}.order must be one of {STRUM_ORDERS}, got {order!r}")
    offsets = val.get("offsetsMs")
    if not isinstance(offsets, list) or not (1 <= len(offsets) <= 8) or not all(
        _is_whole_int(v) and 0 <= v <= 250 for v in offsets
    ):
        errors.append(f"{where}.offsetsMs must be a list of 1..8 integers in 0..250")
    velocity = val.get("velocity")
    if velocity is not None:
        if not isinstance(velocity, list) or not (1 <= len(velocity) <= 8) or not all(
            _is_whole_int(v) and -64 <= v <= 64 for v in velocity
        ):
            errors.append(f"{where}.velocity must be a list of 1..8 integers in -64..64")


def _validate_inline_passing(val: Any, where: str, known_qualities: set[str], errors: list[str]) -> None:
    if val == "none":
        return
    if not isinstance(val, dict):
        errors.append(f"{where}: passing must be 'none' or an inline object")
        return
    steps = val.get("steps")
    if not _is_whole_int(steps) or not (1 <= steps <= 8):
        errors.append(f"{where}.steps must be integer 1..8, got {steps!r}")
    has_semi = "semitones" in val
    has_deg = "degrees" in val
    if has_semi == has_deg:
        errors.append(f"{where} must set either 'semitones' or 'degrees' (not both)")
    elif has_semi:
        if not _is_whole_int(val["semitones"]) or not (-12 <= val["semitones"] <= 12):
            errors.append(f"{where}.semitones must be integer -12..12")
    else:
        if not _is_whole_int(val["degrees"]) or not (-12 <= val["degrees"] <= 12):
            errors.append(f"{where}.degrees must be integer -12..12")
    if "quality" in val:
        q = val["quality"]
        if not isinstance(q, str) or (q not in ("auto", "same") and q not in known_qualities):
            errors.append(f"{where}.quality unknown: {q!r}")
    if "chance" in val:
        ch = val["chance"]
        if not _is_whole_int(ch) or not (0 <= ch <= 100):
            errors.append(f"{where}.chance must be integer 0..100, got {ch!r}")


def _validate_style_figure(fig: Any, where: str, errors: list[str]) -> None:
    if not isinstance(fig, dict):
        errors.append(f"{where} must be an object")
        return
    if "voice" in fig and fig["voice"] not in VOICE_MODES:
        errors.append(f"{where}.voice must be one of {VOICE_MODES}, got {fig['voice']!r}")
    if "pitchA" in fig and fig["pitchA"] not in PITCH_MODES:
        errors.append(f"{where}.pitchA must be one of {PITCH_MODES}, got {fig['pitchA']!r}")
    if "pitchB" in fig and fig["pitchB"] not in PITCH_MODES:
        errors.append(f"{where}.pitchB must be one of {PITCH_MODES}, got {fig['pitchB']!r}")

    lanes = fig.get("lanes")
    if not isinstance(lanes, dict):
        errors.append(f"{where}.lanes must be an object")
        return
    if "gate" not in lanes:
        errors.append(f"{where}.lanes must include a 'gate' lane")
    for l_key, lane in lanes.items():
        if l_key not in LANE_KEYS:
            errors.append(f"{where}.lanes: unknown lane {l_key!r}")
            continue
        l_idx = LANE_KEYS.index(l_key)
        lw = f"{where}.lanes.{l_key}"
        if not isinstance(lane, dict):
            errors.append(f"{lw} must be an object")
            continue
        llen = lane.get("length")
        if not _is_whole_int(llen) or not (1 <= llen <= CASAL_MAX_STEPS):
            errors.append(f"{lw}.length must be integer 1..{CASAL_MAX_STEPS}, got {llen!r}")
            continue
        steps = lane.get("steps")
        if not isinstance(steps, list) or len(steps) > llen:
            errors.append(f"{lw}.steps must be a list of at most {llen} integers")
        else:
            lo, hi = _lane_min(l_idx), _lane_max(l_idx)
            for s_i, sv in enumerate(steps):
                if not _is_whole_int(sv) or not (lo <= sv <= hi):
                    errors.append(f"{lw}.steps[{s_i}] must be integer {lo}..{hi}, got {sv!r}")
                    break
        if "weights" in lane:
            if l_idx != LANE_GATE:
                errors.append(f"{lw}.weights is only valid on the 'gate' lane")
            else:
                weights = lane["weights"]
                if not isinstance(weights, list) or len(weights) > llen:
                    errors.append(f"{lw}.weights must be a list of at most {llen} integers in 0..100")
                else:
                    for w_i, wv in enumerate(weights):
                        if not _is_whole_int(wv) or not (0 <= wv <= 100):
                            errors.append(f"{lw}.weights[{w_i}] must be integer 0..100, got {wv!r}")
                            break
        if "direction" in lane and lane["direction"] not in DIRECTIONS:
            errors.append(f"{lw}.direction must be one of {DIRECTIONS}, got {lane['direction']!r}")
        if "rotate" in lane:
            rot = lane["rotate"]
            if not _is_whole_int(rot) or not (-31 <= rot <= 31):
                errors.append(f"{lw}.rotate must be integer -31..31, got {rot!r}")
        if "rate" in lane:
            lr = lane["rate"]
            if lr not in LANE_RATES or not _can_rate_lane(l_idx):
                errors.append(f"{lw}.rate invalid ({lr!r}); must be one of {LANE_RATES} on a modulatable lane")


def _validate_style(
    st: Any,
    where: str,
    seen_ids: set[str],
    known_qualities: set[str],
    errors: list[str],
) -> None:
    if not isinstance(st, dict):
        errors.append(f"{where} must be an object")
        return
    sid = st.get("id")
    if not isinstance(sid, str) or not sid.strip():
        errors.append(f"{where}.id must be a non-empty string")
    elif sid in seen_ids:
        errors.append(f"{where}.id {sid!r} is duplicated")
    else:
        seen_ids.add(sid)

    for forbidden in _STYLE_FORBIDDEN_KEYS:
        if forbidden in st:
            errors.append(f"{where}: forbidden key {forbidden!r} (key and harmony belong in parts, not styles)")

    if "rate" in st and st["rate"] not in RATES:
        errors.append(f"{where}.rate must be one of {RATES}, got {st['rate']!r}")
    if "kind" in st and st["kind"] not in FIGURE_KINDS:
        errors.append(f"{where}.kind must be one of {FIGURE_KINDS}, got {st['kind']!r}")
    if "energy" in st:
        en = st["energy"]
        if not _is_whole_int(en) or not (1 <= en <= 5):
            errors.append(f"{where}.energy must be integer 1..5, got {en!r}")
    if "description" in st:
        desc = st["description"]
        if not isinstance(desc, str) or len(desc) > 300:
            errors.append(f"{where}.description must be a string of at most 300 characters")
    if "tags" in st:
        tags = st["tags"]
        if not isinstance(tags, list) or len(tags) > 8:
            errors.append(f"{where}.tags must be a list of up to 8 lowercase tags")
        else:
            for ti, tag in enumerate(tags):
                if (
                    not isinstance(tag, str)
                    or not (1 <= len(tag) <= 24)
                    or not all(c in _TAG_CHARS for c in tag)
                ):
                    errors.append(
                        f"{where}.tags[{ti}] {tag!r} must be 1..24 chars of lowercase letters, digits, and hyphens"
                    )

    has_lanes = "lanes" in st
    has_variants = "variants" in st
    if has_lanes == has_variants:
        errors.append(f"{where} must define either 'lanes' or 'variants' (never both or neither)")
    elif has_variants:
        variants = st["variants"]
        if not isinstance(variants, list) or not (1 <= len(variants) <= CASAL_MAX_STYLE_VARIANTS):
            errors.append(f"{where}.variants must be a list of 1..{CASAL_MAX_STYLE_VARIANTS} pattern objects")
        else:
            for vi, var in enumerate(variants):
                _validate_style_figure(var, f"{where}.variants[{vi}]", errors)
    else:
        _validate_style_figure(st, where, errors)

    if "voicing" in st:
        _validate_inline_voicing(st["voicing"], f"{where}.voicing", errors)
    if "strum" in st:
        _validate_inline_strum(st["strum"], f"{where}.strum", errors)
    if "passing" in st:
        _validate_inline_passing(st["passing"], f"{where}.passing", known_qualities, errors)
    if "voiceLeading" in st and not isinstance(st["voiceLeading"], bool):
        errors.append(f"{where}.voiceLeading must be true or false")
    if "passingFrom" in st:
        pf = st["passingFrom"]
        if not _is_whole_int(pf) or not (0 <= pf <= 100):
            errors.append(f"{where}.passingFrom must be integer 0..100, got {pf!r}")
    if "probB" in st:
        pb = st["probB"]
        if (
            not isinstance(pb, list)
            or len(pb) != 2
            or not _is_whole_int(pb[0])
            or not _is_whole_int(pb[1])
            or not (0 <= pb[0] <= pb[1] <= 100)
        ):
            errors.append(f"{where}.probB must be [low, high] integers inside 0..100 with low <= high")
    if "suggested" in st:
        sg = st["suggested"]
        if not isinstance(sg, dict):
            errors.append(f"{where}.suggested must be an object")
        else:
            for sk in sg:
                if sk not in _SUGGESTED_KEYS:
                    errors.append(f"{where}.suggested: unknown key {sk!r}")
            if "swing" in sg and (not _is_whole_int(sg["swing"]) or not (50 <= sg["swing"] <= 75)):
                errors.append(f"{where}.suggested.swing must be integer 50..75")
            if "humanize_velocity" in sg and (
                not _is_whole_int(sg["humanize_velocity"]) or not (0 <= sg["humanize_velocity"] <= 30)
            ):
                errors.append(f"{where}.suggested.humanize_velocity must be integer 0..30")
            if "humanize_timing_ms" in sg and (
                not _is_whole_int(sg["humanize_timing_ms"]) or not (0 <= sg["humanize_timing_ms"] <= 20)
            ):
                errors.append(f"{where}.suggested.humanize_timing_ms must be integer 0..20")
            if "register" in sg:
                reg = sg["register"]
                if (
                    not isinstance(reg, list)
                    or len(reg) != 2
                    or not _is_whole_int(reg[0])
                    or not _is_whole_int(reg[1])
                    or not (0 <= reg[0] < reg[1] <= 127)
                ):
                    errors.append(f"{where}.suggested.register must be [low, high] with 0 <= low < high <= 127")
            if "harmony" in sg:
                h = sg["harmony"]
                valid_h = h == "in key" or (
                    isinstance(h, dict)
                    and set(h.keys()) == {"sameShape"}
                    and isinstance(h["sameShape"], str)
                    and h["sameShape"] in known_qualities
                )
                if not valid_h:
                    errors.append(
                        f"{where}.suggested.harmony must be 'in key' or {{'sameShape': '<known quality>'}}"
                    )


def _validate_pattern_recipe(
    rec: Any,
    where: str,
    visible_style_ids: set[str],
    errors: list[str],
) -> None:
    if not isinstance(rec, dict):
        errors.append(f"{where} must be an object")
        return
    for rk in rec:
        if rk not in _RECIPE_KEYS:
            errors.append(f"{where}: unknown key {rk!r}")
    sid = rec.get("style")
    if not isinstance(sid, str) or not sid:
        errors.append(f"{where}.style must be a non-empty style id string")
    elif sid not in visible_style_ids:
        errors.append(f"{where}.style {sid!r} not found in this track's embedded styles")
    if "seed" in rec and (not _is_whole_int(rec["seed"]) or not (0 <= rec["seed"] <= 2147483647)):
        errors.append(f"{where}.seed must be integer 0..2147483647")
    if "x" in rec and (not _is_whole_int(rec["x"]) or not (0 <= rec["x"] <= 100)):
        errors.append(f"{where}.x must be integer 0..100")
    if "y" in rec and (not _is_whole_int(rec["y"]) or not (0 <= rec["y"] <= 100)):
        errors.append(f"{where}.y must be integer 0..100")


def validate_casal_song(data: dict[str, Any]) -> list[str]:
    """Validate a parsed .casalsong JSON dict; returns a list of errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Casal song root must be a JSON object"]
    if data.get("format") != "casal-song":
        errors.append(f"format must be 'casal-song', got {data.get('format')!r}")
    if data.get("version") != 1:
        errors.append(f"version must be 1, got {data.get('version')!r}")
    if "data" in data:
        errors.append("Top-level 'data' key is rejected by Casal; embed voicings/strums/passing inline and styles per track")

    has_tracks = "tracks" in data
    has_patterns = "patterns" in data
    if has_tracks == has_patterns:
        errors.append("Song must have either 'tracks' or 'patterns' (not both)")

    known_qualities: set[str] = set(FACTORY_QUALITIES)
    if isinstance(data.get("qualities"), list):
        for q in data["qualities"]:
            if isinstance(q, dict) and isinstance(q.get("id"), str) and q["id"]:
                known_qualities.add(q["id"])

    if "key" in data:
        k = data["key"]
        if not isinstance(k, dict) or k.get("root") not in ROOTS or k.get("scale") not in SCALES:
            errors.append(f"Invalid song key: {k!r}")

    if "parts" in data:
        parts = data["parts"]
        if not isinstance(parts, list) or len(parts) > CASAL_NUM_PATTERNS:
            errors.append(f"parts must be a list of at most {CASAL_NUM_PATTERNS} parts")
        else:
            for idx, p in enumerate(parts):
                if not isinstance(p, dict):
                    errors.append(f"parts[{idx}] must be an object")
                    continue
                if "bars" in p:
                    b = p["bars"]
                    if not isinstance(b, int) or isinstance(b, bool) or not (1 <= b <= 64):
                        errors.append(f"parts[{idx}].bars must be integer 1..64, got {b!r}")
                if "key" in p:
                    pk = p["key"]
                    if not isinstance(pk, dict) or pk.get("root") not in ROOTS or pk.get("scale") not in SCALES:
                        errors.append(f"parts[{idx}].key invalid: {pk!r}")

    root_style_ids: set[str] = set()
    if "styles" in data:
        if not isinstance(data["styles"], list):
            errors.append("styles must be a list")
        else:
            for s_idx, st in enumerate(data["styles"]):
                _validate_style(st, f"styles[{s_idx}]", root_style_ids, known_qualities, errors)

    if has_patterns:
        pats = data["patterns"]
        if not isinstance(pats, list) or not (1 <= len(pats) <= CASAL_NUM_PATTERNS):
            errors.append(f"patterns must be a list of 1..{CASAL_NUM_PATTERNS} patterns")
        else:
            for p_idx, pat in enumerate(pats):
                if not isinstance(pat, dict):
                    errors.append(f"patterns[{p_idx}] must be an object")
                    continue
                if "recipe" in pat:
                    _validate_pattern_recipe(pat["recipe"], f"patterns[{p_idx}].recipe", root_style_ids, errors)

    if has_tracks:
        tracks = data["tracks"]
        if not isinstance(tracks, list) or not (1 <= len(tracks) <= 16):
            errors.append("tracks must be a list of 1..16 tracks")
        else:
            seen_names: set[str] = set()
            for idx, t in enumerate(tracks):
                if not isinstance(t, dict):
                    errors.append(f"tracks[{idx}] must be an object")
                    continue
                tname = t.get("name")
                if not isinstance(tname, str) or not tname.strip():
                    errors.append(f"tracks[{idx}].name must be a non-empty string")
                elif tname in seen_names:
                    errors.append(f"tracks[{idx}].name {tname!r} is duplicated")
                else:
                    seen_names.add(tname)

                track_style_ids: set[str] = set(root_style_ids)
                if "styles" in t:
                    if not isinstance(t["styles"], list):
                        errors.append(f"tracks[{idx}].styles must be a list")
                    else:
                        local_seen: set[str] = set()
                        for s_idx, st in enumerate(t["styles"]):
                            _validate_style(
                                st,
                                f"tracks[{idx}].styles[{s_idx}]",
                                local_seen,
                                known_qualities,
                                errors,
                            )
                        track_style_ids.update(local_seen)

                pats = t.get("patterns")
                if not isinstance(pats, list) or not (1 <= len(pats) <= CASAL_NUM_PATTERNS):
                    errors.append(f"tracks[{idx}].patterns must be a list of 1..{CASAL_NUM_PATTERNS} patterns")
                else:
                    for p_idx, pat in enumerate(pats):
                        if not isinstance(pat, dict):
                            errors.append(f"tracks[{idx}].patterns[{p_idx}] must be an object")
                            continue
                        if "recipe" in pat:
                            _validate_pattern_recipe(
                                pat["recipe"],
                                f"tracks[{idx}].patterns[{p_idx}].recipe",
                                track_style_ids,
                                errors,
                            )

    return errors


_SCALE_INTERVALS: dict[str, tuple[int, ...]] = {
    "Major": (0, 2, 4, 5, 7, 9, 11),
    "Natural minor": (0, 2, 3, 5, 7, 8, 10),
    "Harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "Melodic minor": (0, 2, 3, 5, 7, 9, 11),
    "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Phrygian": (0, 1, 3, 5, 7, 8, 10),
    "Lydian": (0, 2, 4, 6, 7, 9, 11),
    "Mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "Locrian": (0, 1, 3, 5, 6, 8, 10),
    "Major pentatonic": (0, 2, 4, 7, 9),
    "Minor pentatonic": (0, 3, 5, 7, 10),
    "Blues": (0, 3, 5, 6, 7, 10),
    "Whole tone": (0, 2, 4, 6, 8, 10),
    "Chromatic": tuple(range(12)),
    "Harmonic major": (0, 2, 4, 5, 7, 8, 11),
    "Double harmonic major": (0, 1, 4, 5, 7, 8, 11),
    "Hungarian minor": (0, 2, 3, 6, 7, 8, 11),
    "Neapolitan minor": (0, 1, 3, 5, 7, 8, 11),
    "Neapolitan major": (0, 1, 3, 5, 7, 9, 11),
    "Phrygian dominant": (0, 1, 4, 5, 7, 8, 10),
    "Dorian b2": (0, 1, 3, 5, 7, 9, 10),
    "Dorian #4": (0, 2, 3, 6, 7, 9, 10),
    "Lydian augmented": (0, 2, 4, 6, 8, 9, 11),
    "Lydian dominant": (0, 2, 4, 6, 7, 9, 10),
    "Mixolydian b6": (0, 2, 4, 5, 7, 8, 10),
    "Locrian #2": (0, 2, 3, 5, 6, 8, 10),
    "Altered": (0, 1, 3, 4, 6, 8, 10),
    "Whole-half diminished": (0, 2, 3, 5, 6, 8, 9, 11),
    "Half-whole diminished": (0, 1, 3, 4, 6, 7, 9, 10),
    "Augmented": (0, 3, 4, 7, 8, 11),
    "Major blues": (0, 2, 3, 4, 7, 9),
    "Hirajoshi": (0, 2, 3, 7, 8),
    "In-sen": (0, 1, 5, 7, 10),
    "Iwato": (0, 1, 5, 6, 10),
}

# Semitones above the chord root for the 22 factory qualities (custom qualities are not checked).
_QUALITY_INTERVALS: dict[str, tuple[int, ...]] = {
    "maj": (0, 4, 7), "min": (0, 3, 7), "dim": (0, 3, 6), "aug": (0, 4, 8),
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "power": (0, 7),
    "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10), "mmaj7": (0, 3, 7, 11), "m7b5": (0, 3, 6, 10), "dim7": (0, 3, 6, 9),
    "7sus4": (0, 5, 7, 10), "add9": (0, 4, 7, 2), "madd9": (0, 3, 7, 2),
    "9": (0, 4, 7, 10, 2), "maj9": (0, 4, 7, 11, 2), "m9": (0, 3, 7, 10, 2), "m11": (0, 3, 7, 10, 2, 5),
}
_PC_NAMES = ROOTS


def casal_scale_warnings(data: dict[str, Any]) -> list[str]:
    """Warnings (not errors) for a valid-shaped .casalsong whose notes leave its declared key.

    Checked: chord cells with an explicit factory quality (or a `fixedShape` shape) whose tones are
    outside the key, and `transpose` lanes whose semitone shift moves the scale off itself.
    Keys come from `parts[i].key`, else the song `key`; songs without a key are not checked.
    """
    warnings: list[str] = []
    if not isinstance(data, dict):
        return warnings

    def scale_of(key: Any) -> tuple[str, int, frozenset[int], tuple[int, ...]] | None:
        if not isinstance(key, dict) or key.get("root") not in ROOTS or key.get("scale") not in SCALES:
            return None
        ivs = _SCALE_INTERVALS[key["scale"]]
        root = ROOTS.index(key["root"])
        return f"{key['root']} {key['scale']}", root, frozenset((root + i) % 12 for i in ivs), ivs

    song_key = data.get("key")
    parts = data.get("parts") if isinstance(data.get("parts"), list) else []

    def key_for(index: int) -> Any:
        part = parts[index] if index < len(parts) and isinstance(parts[index], dict) else {}
        return part.get("key", song_key)

    def check_chord(chord: Any, key: Any, where: str) -> None:
        sc = scale_of(key)
        if sc is None or not isinstance(chord, dict) or not isinstance(chord.get("cells"), list):
            return
        label, root, pcs, ivs = sc
        shape = chord.get("shape") if chord.get("harmonize") == "fixedShape" else None
        for c_idx, cell in enumerate(chord["cells"]):
            if not isinstance(cell, dict) or not _is_whole_int(cell.get("degree")):
                continue
            quality = cell.get("quality", "auto")
            if quality == "auto":
                quality = shape
            tones = _QUALITY_INTERVALS.get(quality) if isinstance(quality, str) else None
            if tones is None:
                continue
            base = root + ivs[cell["degree"] % len(ivs)]
            outside = sorted({(base + t) % 12 for t in tones} - pcs)
            if outside:
                names = ", ".join(_PC_NAMES[pc] for pc in outside)
                warnings.append(
                    f"{where}.cells[{c_idx}] (degree {cell['degree']}, quality {quality!r}) has tones "
                    f"outside {label}: {names}. Use quality 'auto' for the diatonic chord or declare the "
                    "key that matches the notes."
                )

    for p_idx, part in enumerate(parts):
        if isinstance(part, dict):
            check_chord(part.get("chord"), key_for(p_idx), f"parts[{p_idx}].chord")

    tracks = data.get("tracks")
    if not isinstance(tracks, list):
        tracks = [{"name": "Track 1", "patterns": data.get("patterns")}]
    for t_idx, track in enumerate(tracks):
        pats = track.get("patterns") if isinstance(track, dict) else None
        if not isinstance(pats, list):
            continue
        for p_idx, pat in enumerate(pats):
            if not isinstance(pat, dict):
                continue
            where = f"tracks[{t_idx}].patterns[{p_idx}]"
            key = key_for(p_idx)
            check_chord(pat.get("chord"), key, f"{where}.chord")
            sc = scale_of(key)
            lanes = pat.get("lanes")
            tr = lanes.get("transpose") if isinstance(lanes, dict) else None
            if sc is None or not isinstance(tr, dict) or not tr.get("on") or not isinstance(tr.get("steps"), list):
                continue
            label, _root, pcs, _ivs = sc
            bad = sorted(
                {
                    v - 24
                    for v in tr["steps"]
                    if _is_whole_int(v) and v != 24 and {(pc + v - 24) % 12 for pc in pcs} - pcs
                }
            )
            if bad:
                shifts = ", ".join(f"{b:+d}" for b in bad)
                warnings.append(
                    f"{where}.lanes.transpose shifts by {shifts} st, which moves notes outside {label}. "
                    "Use shifts that keep the mode (octaves: +/-12) or declare the key that matches."
                )
    return warnings


def _select_track(tracks: list[dict[str, Any]], wanted: str | None, role: str | None) -> dict[str, Any]:
    if wanted:
        for t in tracks:
            if t["name"] == wanted:
                return t
        for t in tracks:
            if t["name"].lower() == wanted.lower():
                return t
        available = [t["name"] for t in tracks]
        raise CasalValidationError([f"Track {wanted!r} not found in Casal song (available: {available})"])

    if role:
        role_keywords: dict[str, tuple[str, ...]] = {
            "bass": ("bass", "sub"),
            "chords": ("chords", "chord", "piano", "keys", "organ", "stab"),
            "arpeggio": ("arp", "arpeggio", "pluck", "seq"),
            "melody": ("lead", "melody", "riff", "solo"),
            "pad": ("pad", "strings", "atmos", "wash"),
        }
        for kw in role_keywords.get(role.lower(), (role.lower(),)):
            for t in tracks:
                if kw in t["name"].lower():
                    return t
    return tracks[0]


def _escape_xml_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _escape_xml_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_casal_state_xml(
    song_source: dict[str, Any] | str | Path,
    options: CasalBuildOptions | None = None,
) -> str:
    """Convert a .casalsong into a valid <CASAL version="1"> XML string ready for JUCE VC2! packing."""
    opts = options or CasalBuildOptions()

    if isinstance(song_source, dict):
        song = song_source
    else:
        p = Path(song_source).expanduser()
        if not p.is_file():
            raise CasalValidationError([f"Casal song file not found: {p}"])
        try:
            song = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CasalValidationError([f"Invalid JSON in {p}: {exc}"]) from exc

    errors = validate_casal_song(song)
    if errors:
        raise CasalValidationError(errors)

    resolver = _BlockResolver(song)

    # Normalize single-track shorthand (`patterns` at root) to track list
    if "tracks" in song:
        tracks = song["tracks"]
    else:
        tracks = [
            {
                "name": "Track 1",
                "styles": song.get("styles", []),
                "patterns": song["patterns"],
                "active": song.get("active", 1),
            }
        ]

    track = _select_track(tracks, opts.track, opts.role)
    track_name = str(track["name"])
    own_harmony = bool(track.get("ownHarmony", False)) if opts.own_harmony is None else opts.own_harmony

    # Collect styles visible to this track (root styles + track styles)
    styles_by_id: dict[str, dict[str, Any]] = {}
    clean_library_styles: list[dict[str, Any]] = []
    for st in list(song.get("styles", [])) + list(track.get("styles", [])):
        if isinstance(st, dict) and isinstance(st.get("id"), str):
            styles_by_id[st["id"]] = st
            st_copy = copy.deepcopy(st)
            # Ensure inline blocks inside library styles are compatible with Casal's buildLibrary()
            if "voicing" in st_copy and isinstance(st_copy["voicing"], dict):
                st_copy["voicing"] = resolver.resolve_voicing(st_copy["voicing"])
            if "strum" in st_copy:
                if isinstance(st_copy["strum"], dict):
                    sid = resolver.resolve_strum(st_copy["strum"])
                    if sid == "none":
                        st_copy.pop("strum", None)
                    else:
                        st_copy["strum"] = sid
                elif st_copy["strum"] == "none":
                    st_copy.pop("strum", None)
            if "passing" in st_copy:
                if isinstance(st_copy["passing"], dict):
                    pid = resolver.resolve_passing(st_copy["passing"])
                    if pid == "none":
                        st_copy.pop("passing", None)
                    else:
                        st_copy["passing"] = pid
                elif st_copy["passing"] == "none":
                    st_copy.pop("passing", None)
            if "category" not in st_copy:
                st_copy["category"] = "song"
            # Strip pattern-only keys ('on', 'controller') from style lanes so <LIBRARY> stays canonical
            figs = st_copy.get("variants") if isinstance(st_copy.get("variants"), list) else [st_copy]
            for fig in figs:
                if isinstance(fig, dict) and isinstance(fig.get("lanes"), dict):
                    for lane_obj in fig["lanes"].values():
                        if isinstance(lane_obj, dict):
                            lane_obj.pop("on", None)
                            lane_obj.pop("controller", None)
            clean_library_styles.append(st_copy)

    # Instance-level settings
    adv_mode = 0
    slide_mode = 0
    bend_range = 2
    porta_time = 40
    if isinstance(track.get("settings"), dict):
        tset = track["settings"]
        if "advance" in tset and tset["advance"] in ADVANCE_MODES:
            adv_mode = ADVANCE_MODES.index(tset["advance"])
        if isinstance(tset.get("slide"), dict):
            sl = tset["slide"]
            if "mode" in sl and sl["mode"] in SLIDE_MODES:
                slide_mode = SLIDE_MODES.index(sl["mode"])
            if "bendRange" in sl:
                bend_range = int(sl["bendRange"])
            if "portamento" in sl:
                porta_time = int(sl["portamento"])

    # Apply synth profile (CasalSynthProfiles.h::choose sets bendRange + slideMode + synthProfile)
    synth_profile = opts.synth_profile
    if synth_profile in SYNTH_PROFILES:
        bend_range, slide_mode = SYNTH_PROFILES[synth_profile]

    # Build all 32 pattern slots
    patterns: list[_PatternState] = [_PatternState(channel=opts.channel) for _ in range(CASAL_NUM_PATTERNS)]

    song_key_root = ROOTS.index(song["key"]["root"]) if "key" in song else None
    song_key_mode = SCALES.index(song["key"]["scale"]) if "key" in song else None

    for i, pat_obj in enumerate(track.get("patterns", [])[:CASAL_NUM_PATTERNS]):
        _apply_pattern_obj(patterns[i], pat_obj, styles_by_id, resolver)
        if "name" in pat_obj and isinstance(pat_obj["name"], str):
            patterns[i].name = pat_obj["name"]

    # Apply common song parts (name, bars, key, chord unless ownHarmony) matching CasalSong.h::instanceBank()
    parts_list = song.get("parts", [])
    for i in range(CASAL_NUM_PATTERNS):
        if song_key_root is not None and song_key_mode is not None:
            patterns[i].root = song_key_root
            patterns[i].mode = song_key_mode
        if i < len(parts_list):
            part = parts_list[i]
            if "name" in part and isinstance(part["name"], str):
                patterns[i].name = part["name"]
            if "bars" in part:
                patterns[i].bars = int(part["bars"])
            if "key" in part:
                patterns[i].root = ROOTS.index(part["key"]["root"])
                patterns[i].mode = SCALES.index(part["key"]["scale"])
            if not own_harmony and "chord" in part:
                _apply_chord_obj(patterns[i], part["chord"], resolver)

    # Track voiceLock (optional)
    voice_lock_el: str | None = None
    if isinstance(track.get("voiceLock"), dict):
        vl_snap = _PatternState(channel=opts.channel)
        _apply_pattern_obj(vl_snap, track["voiceLock"], styles_by_id, resolver)
        voice_lock_el = (
            f'<VOICELOCK voice="{vl_snap.voice_mode}" voicing="{_escape_xml_attr(vl_snap.voicing)}" '
            f'registerLow="{vl_snap.register_low}" registerHigh="{vl_snap.register_high}" '
            f'voiceLeading="{1 if vl_snap.voice_leading else 0}" strum="{_escape_xml_attr(vl_snap.strum)}" '
            f'passing="{_escape_xml_attr(vl_snap.passing)}" pitchModeA="{vl_snap.pitch_mode_a}"/>'
        )

    active = (int(track.get("active", 1)) - 1) if opts.active is None else opts.active
    active = max(0, min(CASAL_NUM_PATTERNS - 1, active))

    song_name = str(song.get("name", ""))
    song_factory = opts.song_factory or str(song.get("id", ""))

    root_attrs = [
        f'version="{CASAL_STATE_VERSION}"',
        f'active="{active}"',
        'sync="1"',
        'muted="0"',
        'hostTranspose="0"',
        'recallMode="3"',
        'recallNote="0"',
        'transposeOn="1"',
        'followOn="0"',
        'bindOn="0"',
        'transposeLow="36"',
        'transposeHigh="60"',
        f'advMode="{adv_mode}"',
        'clockMode="0"',
        'trackOffset="0"',
        f'bendRange="{bend_range}"',
        f'slideMode="{slide_mode}"',
        f'portaTime="{porta_time}"',
        f'link="{1 if opts.link else 0}"',
        f'songMode="{1 if opts.song_mode else 0}"',
        f'followTrado="{1 if opts.follow_trado else 0}"',
        f'synthProfile="{_escape_xml_attr(synth_profile)}"',
        f'songPath="{_escape_xml_attr(opts.song_path)}"',
        f'songTrack="{_escape_xml_attr(track_name)}"',
        f'ownHarmony="{1 if own_harmony else 0}"',
        f'wantedTrack="{_escape_xml_attr(track_name)}"',
        f'songName="{_escape_xml_attr(song_name)}"',
        f'songFactory="{_escape_xml_attr(song_factory)}"',
    ]

    chunks: list[str] = [f'<?xml version="1.0" encoding="UTF-8"?> <CASAL {" ".join(root_attrs)}>']

    for idx, pat in enumerate(patterns):
        cc_str = ",".join(str(c) for c in pat.cc_numbers)
        pat_attrs = [
            f'root="{pat.root}"',
            f'mode="{pat.mode}"',
            f'rate="{pat.rate}"',
            f'swing="{pat.swing}"',
            f'humanizeTime="{pat.humanize_time}"',
            f'humanizeVelocity="{pat.humanize_velocity}"',
            f'velocity="{pat.velocity}"',
            f'channel="{pat.channel}"',
            f'seed="{pat.seed}"',
            f'harmonize="{pat.harmonize}"',
            f'shape="{pat.shape}"',
            f'voice="{pat.voice_mode}"',
            f'voicing="{_escape_xml_attr(pat.voicing)}"',
            f'registerLow="{pat.register_low}"',
            f'registerHigh="{pat.register_high}"',
            f'voiceLeading="{1 if pat.voice_leading else 0}"',
            f'strum="{_escape_xml_attr(pat.strum)}"',
            f'passing="{_escape_xml_attr(pat.passing)}"',
            f'pitchModeA="{pat.pitch_mode_a}"',
            f'pitchModeB="{pat.pitch_mode_b}"',
            f'ccNumbers="{cc_str}"',
            f'index="{idx}"',
            f'name="{_escape_xml_attr(pat.name)}"',
            f'recipeStyle="{_escape_xml_attr(pat.recipe_style)}"',
            f'recipeSeed="{pat.recipe_seed}"',
            f'recipeX="{pat.recipe_x}"',
            f'recipeY="{pat.recipe_y}"',
            f'bars="{pat.bars}"',
        ]
        chunks.append(f'<PATTERN {" ".join(pat_attrs)}>')
        for l_idx in range(CASAL_NUM_LANES):
            steps_csv = ",".join(str(v) for v in pat.steps[l_idx])
            chunks.append(
                f'<LANE id="{l_idx}" length="{pat.length[l_idx]}" on="{1 if pat.lane_on[l_idx] else 0}" '
                f'locks="{pat.locks[l_idx]}" direction="{pat.direction[l_idx]}" '
                f'rotation="{pat.rotation[l_idx]}" rateShift="{pat.rate_shift[l_idx]}" '
                f'steps="{steps_csv}"/>'
            )
        deg_csv = ",".join(str(v) for v in pat.chord_degree)
        qual_csv = ",".join(str(v) for v in pat.chord_quality)
        csteps_csv = ",".join(str(v) for v in pat.chord_steps)
        chunks.append(
            f'<CHORD length="{pat.chord_length}" stepsPerChord="{pat.steps_per_chord}" '
            f'degrees="{deg_csv}" qualities="{qual_csv}" steps="{csteps_csv}"/>'
        )
        chunks.append("</PATTERN>")

    if voice_lock_el is not None:
        chunks.append(voice_lock_el)

    # Optional <LIBRARY> carrying custom blocks and track styles
    lib_obj: dict[str, Any] = {}
    if resolver.custom_qualities:
        lib_obj["qualities"] = resolver.custom_qualities
    if resolver.custom_voicings:
        lib_obj["voicings"] = resolver.custom_voicings
    if resolver.custom_strums:
        lib_obj["strums"] = resolver.custom_strums
    if resolver.custom_passing:
        lib_obj["passing"] = resolver.custom_passing
    if clean_library_styles:
        lib_obj["styles"] = clean_library_styles
    if lib_obj:
        lib_json = json.dumps(lib_obj, separators=(",", ":"), ensure_ascii=False)
        chunks.append(f"<LIBRARY>{_escape_xml_text(lib_json)}</LIBRARY>")

    chunks.append("</CASAL>")
    xml_text = "".join(chunks)
    # Sanity-check XML well-formedness
    ET.fromstring(xml_text)
    return xml_text


def apply_casal_arrangement(
    song_source: dict[str, Any] | str | Path,
    arrangement: tuple[Any, ...] | list[Any],
) -> dict[str, Any]:
    """Return a deep-copied Casal song dict with parts and every track's patterns remapped to arrangement."""
    from ..manifest import resolve_part_index

    if isinstance(song_source, dict):
        song = copy.deepcopy(song_source)
    else:
        p = Path(song_source).expanduser()
        if not p.is_file():
            raise CasalValidationError([f"Casal song file not found: {p}"])
        song = json.loads(p.read_text(encoding="utf-8"))

    src_parts = song.get("parts")
    if not isinstance(src_parts, list) or not src_parts:
        # Fallback for single-track shorthand with root patterns
        if isinstance(song.get("patterns"), list) and song["patterns"]:
            src_parts = [
                {"name": str(p.get("name", f"Part {i + 1}"))} if isinstance(p, dict) else {"name": f"Part {i + 1}"}
                for i, p in enumerate(song["patterns"])
            ]
        else:
            raise CasalValidationError(["Casal song has no 'parts' list to remap"])

    resolved_indices: list[int] = []
    new_parts: list[dict[str, Any]] = []
    for idx, sec in enumerate(arrangement):
        sec_name = sec.name if hasattr(sec, "name") else str(sec["name"])
        sec_bars = int(sec.bars if hasattr(sec, "bars") else sec["bars"])
        selector = sec.casal_part if hasattr(sec, "casal_part") else sec.get("casal_part")
        src_idx = resolve_part_index(src_parts, selector, idx)
        if src_idx is None:
            avail = [f"{i}:{p.get('name', f'Part {i + 1}')}" for i, p in enumerate(src_parts)]
            raise CasalValidationError(
                [f"arrangement[{idx}] ({sec_name!r}): casal_part {selector if selector is not None else idx!r} not found (available: {avail})"]
            )
        resolved_indices.append(src_idx)
        remapped_part = copy.deepcopy(src_parts[src_idx])
        remapped_part["name"] = sec_name
        remapped_part["bars"] = sec_bars
        new_parts.append(remapped_part)

    song["parts"] = new_parts

    def _remap_patterns(patterns_list: list[Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, src_idx in enumerate(resolved_indices):
            sec = arrangement[idx]
            sec_name = sec.name if hasattr(sec, "name") else str(sec["name"])
            if 0 <= src_idx < len(patterns_list) and isinstance(patterns_list[src_idx], dict):
                pat_copy = copy.deepcopy(patterns_list[src_idx])
            else:
                pat_copy = {}
            pat_copy["name"] = sec_name
            out.append(pat_copy)
        return out

    if isinstance(song.get("tracks"), list):
        for tr in song["tracks"]:
            if isinstance(tr, dict):
                tr["patterns"] = _remap_patterns(tr.get("patterns", []))
                if isinstance(tr.get("active"), int) and tr["active"] > len(new_parts):
                    tr["active"] = 1
    elif isinstance(song.get("patterns"), list):
        song["patterns"] = _remap_patterns(song["patterns"])
        if isinstance(song.get("active"), int) and song["active"] > len(new_parts):
            song["active"] = 1

    return song


def build_casal_vstpreset(
    song_source: dict[str, Any] | str | Path,
    options: CasalBuildOptions | None = None,
) -> tuple[str, bytes]:
    """Return (xml_text, vstpreset_bytes) for a Casal track."""
    xml_text = build_casal_state_xml(song_source, options)
    return xml_text, pack_casal_vstpreset(xml_text)
