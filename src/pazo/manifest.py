"""Session manifest schema, loader, and strict validator for Pazo (.pazo.json)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA_VERSION = 1
SUPPORTED_DAWS = ("bitwig", "cubase", "studiopro")
DAW_ALIASES: dict[str, str] = {
    "fender": "studiopro",
    "fender-studio-pro": "studiopro",
    "studio-pro": "studiopro",
    "studio_pro": "studiopro",
}
DAW_CHOICES = SUPPORTED_DAWS + tuple(DAW_ALIASES)


def normalize_daw(raw: str) -> str:
    """Return the canonical DAW profile key for a name or alias (e.g. 'fender' -> 'studiopro')."""
    if not isinstance(raw, str):
        raise ValueError(f"daw must be a string, got {raw!r}")
    key = raw.strip().lower()
    key = DAW_ALIASES.get(key, key)
    if key not in SUPPORTED_DAWS:
        raise ValueError(f"Unsupported target DAW {raw!r}; expected one of {DAW_CHOICES}")
    return key

CANONICAL_ROLES = ("drums", "bass", "chords", "arpeggio", "melody", "pad", "other")
ROLE_ALIASES: dict[str, str] = {
    "drums": "drums",
    "drum": "drums",
    "percussion": "drums",
    "perc": "drums",
    "bass": "bass",
    "chords": "chords",
    "chord": "chords",
    "keys": "chords",
    "piano": "chords",
    "arpeggio": "arpeggio",
    "arp": "arpeggio",
    "melody": "melody",
    "lead": "melody",
    "pad": "pad",
    "pads": "pad",
    "other": "other",
    "fx": "other",
}

ROLE_DEFAULT_COLORS: dict[str, str] = {
    "drums": "#ff5706",
    "bass": "#3b82f6",
    "chords": "#c69f70",
    "arpeggio": "#10b981",
    "melody": "#a855f7",
    "pad": "#ec4899",
    "other": "#64748b",
}

VALID_CHAINS = ("trado", "casal", "casal_vital", "casal_surge", "vital", "surge", "reza", "midi")
VALID_SYNTH_PREFERENCES = ("auto", "vital", "surge")
VALID_DENOMINATORS = (1, 2, 4, 8, 16, 32)
VALID_PITCH_CLASSES: dict[str, int] = {
    "C": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
}

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_KEY_STRING_RE = re.compile(r"^\s*([A-Ga-g][#b]?)(?:\s+(.+?))?\s*$")


class ManifestValidationError(ValueError):
    """Raised when a Pazo session manifest fails schema or asset validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        joined = "\n".join(f"  - {err}" for err in self.errors)
        super().__init__(f"Invalid Pazo session manifest ({len(self.errors)} error(s)):\n{joined}")


@dataclass(frozen=True)
class TimeSignature:
    numerator: int = 4
    denominator: int = 4


@dataclass(frozen=True)
class MusicalKey:
    root: str
    scale: str = "Natural minor"

    @property
    def pitch_class(self) -> int:
        return VALID_PITCH_CLASSES[self.root]


@dataclass(frozen=True)
class EqBandSpec:
    band_type: str  # highPass, lowPass, bandPass, lowShelf, highShelf, bell, notch
    freq: float
    gain_db: float = 0.0
    q: float = 0.707
    order: int | None = None
    enabled: bool = True


@dataclass(frozen=True)
class StockFxSpec:
    kind: str  # "eq", "compressor", "limiter", "gate"
    name: str | None = None
    enabled: bool = True
    # EQ
    bands: tuple[EqBandSpec, ...] = ()
    # Shared gain / dynamics
    input_gain_db: float = 0.0
    output_gain_db: float = 0.0
    threshold_db: float = -18.0
    ratio: float = 2.0  # musical R:1 (>= 1.0)
    attack_ms: float = 10.0
    release_ms: float = 120.0
    auto_makeup: bool = False
    range_db: float = -60.0  # NoiseGate range (-120..0 dB)


@dataclass(frozen=True)
class MasterBusSpec:
    volume: float = 1.0
    pan: float = 0.5
    mute: bool = False
    devices: tuple[StockFxSpec, ...] = ()


@dataclass(frozen=True)
class FxBusSpec:
    id: str
    name: str
    color: str = "#5b6b7a"
    volume: float = 1.0
    pan: float = 0.5
    mute: bool = False
    devices: tuple[StockFxSpec, ...] = ()


@dataclass(frozen=True)
class SendSpec:
    bus: str
    level: float = 0.0
    enabled: bool = False


@dataclass(frozen=True)
class MidiNoteSpec:
    time: float
    duration: float
    key: int
    velocity: float = 0.8
    channel: int = 0


@dataclass(frozen=True)
class MidiClipSpec:
    name: str
    time: float = 0.0
    duration: float = 16.0
    notes: tuple[MidiNoteSpec, ...] = ()


@dataclass(frozen=True)
class TradoInput:
    song: Path
    kit: Path | None = None
    link_send: bool = True
    song_mode: bool = True
    active: int = 0
    channel: int = 1
    sync: bool = True


@dataclass(frozen=True)
class RezaInput:
    kit: Path
    kit_key: str | None = None
    tune_scope: str = "tonal"
    kit_name: str | None = None
    midi_channel: int = 0


@dataclass(frozen=True)
class CasalInput:
    song: Path
    track: str | None = None
    synth_profile: str = "vital"
    link: bool = True
    song_mode: bool = True
    follow_trado: bool = True
    active: int | None = None
    own_harmony: bool | None = None


@dataclass(frozen=True)
class VitalInput:
    preset: Path
    role: str | None = None


@dataclass(frozen=True)
class SurgeInput:
    preset: Path
    role: str | None = None


@dataclass(frozen=True)
class TrackSpec:
    name: str
    role: str
    chain: str
    color: str
    comment: str = ""
    volume: float = 0.794328
    pan: float = 0.5
    mute: bool = False
    solo: bool = False
    sends: tuple[SendSpec, ...] = ()
    trado: TradoInput | None = None
    reza: RezaInput | None = None
    casal: CasalInput | None = None
    vital: VitalInput | None = None
    surge: SurgeInput | None = None
    insert_fx: tuple[StockFxSpec, ...] = ()
    midi_clips: tuple[MidiClipSpec, ...] = ()
    instrument: str | None = None  # the musician's own VST3 instrument, resolved at build time
    instrument_state: str | None = None  # optional saved state of it (.vstpreset or a Bitwig .dawproject)


@dataclass(frozen=True)
class ArrangementSectionSpec:
    name: str
    bars: int
    trado_part: int | str | None = None
    casal_part: int | str | None = None


@dataclass(frozen=True)
class SessionManifest:
    schema: int
    title: str
    tempo: float
    time_signature: TimeSignature
    tracks: tuple[TrackSpec, ...]
    author: str = "Valongo Audio"
    genre: str = ""
    comment: str = ""
    key: MusicalKey | None = None
    daw: str = "bitwig"
    synth_preference: str = "auto"
    song_mode: bool = True
    scenes: int = 8
    arrangement: tuple[ArrangementSectionSpec, ...] = ()
    fx_buses: tuple[FxBusSpec, ...] = field(
        default_factory=lambda: (FxBusSpec(id="fx1", name="FX 1"),)
    )
    master: MasterBusSpec = field(default_factory=MasterBusSpec)
    base_dir: Path | None = None


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _normalize_root(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return None
    normalized = s[0].upper() + s[1:]
    if normalized in VALID_PITCH_CLASSES:
        return normalized
    return None


def _resolve_path(raw: str, base_dir: Path | None) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p


def _parse_time_signature(raw: Any, errors: list[str]) -> TimeSignature:
    if raw is None:
        return TimeSignature(4, 4)
    if isinstance(raw, str):
        parts = raw.strip().split("/")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            errors.append(f"time_signature: expected 'N/D' string (e.g. '4/4'), got {raw!r}")
            return TimeSignature(4, 4)
        num, den = int(parts[0]), int(parts[1])
    elif isinstance(raw, dict):
        unknown = set(raw.keys()) - {"numerator", "denominator"}
        if unknown:
            errors.append(f"time_signature: unknown keys {sorted(unknown)}")
        num = raw.get("numerator")
        den = raw.get("denominator")
        if not _is_int(num) or not _is_int(den):
            errors.append("time_signature: 'numerator' and 'denominator' must be integers")
            return TimeSignature(4, 4)
    else:
        errors.append("time_signature: must be a string ('4/4') or object ({numerator, denominator})")
        return TimeSignature(4, 4)

    if not (1 <= num <= 32):
        errors.append(f"time_signature.numerator must be 1..32, got {num}")
    if den not in VALID_DENOMINATORS:
        errors.append(f"time_signature.denominator must be one of {VALID_DENOMINATORS}, got {den}")
    return TimeSignature(num, den)


def _parse_key(raw: Any, errors: list[str]) -> MusicalKey | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        m = _KEY_STRING_RE.match(raw)
        if not m:
            errors.append(f"key: invalid key string {raw!r} (expected e.g. 'A minor' or 'F#')")
            return None
        root = _normalize_root(m.group(1))
        if root is None:
            errors.append(f"key: unknown pitch class in {raw!r}")
            return None
        scale = m.group(2).strip() if m.group(2) else "Natural minor"
        return MusicalKey(root=root, scale=scale)
    if isinstance(raw, dict):
        unknown = set(raw.keys()) - {"root", "scale"}
        if unknown:
            errors.append(f"key: unknown keys {sorted(unknown)}")
        raw_root = raw.get("root")
        if not isinstance(raw_root, str):
            errors.append("key.root must be a pitch class string (e.g. 'A', 'F#', 'Bb')")
            return None
        root = _normalize_root(raw_root)
        if root is None:
            errors.append(f"key.root: unknown pitch class {raw_root!r}")
            return None
        scale = raw.get("scale", "Natural minor")
        if not isinstance(scale, str) or not scale.strip():
            errors.append("key.scale must be a non-empty string")
            return None
        return MusicalKey(root=root, scale=scale.strip())
    errors.append("key: must be a string (e.g. 'A minor') or object ({root, scale})")
    return None


_EQ_BAND_ALIASES: dict[str, str] = {
    "highpass": "highPass",
    "high_pass": "highPass",
    "hpf": "highPass",
    "lowcut": "highPass",
    "low_cut": "highPass",
    "lowpass": "lowPass",
    "low_pass": "lowPass",
    "lpf": "lowPass",
    "highcut": "lowPass",
    "high_cut": "lowPass",
    "bandpass": "bandPass",
    "band_pass": "bandPass",
    "bpf": "bandPass",
    "lowshelf": "lowShelf",
    "low_shelf": "lowShelf",
    "highshelf": "highShelf",
    "high_shelf": "highShelf",
    "bell": "bell",
    "peak": "bell",
    "notch": "notch",
}

_STOCK_FX_ALIASES: dict[str, str] = {
    "eq": "eq",
    "equalizer": "eq",
    "eq+": "eq",
    "compressor": "compressor",
    "comp": "compressor",
    "limiter": "limiter",
    "peak_limiter": "limiter",
    "gate": "gate",
    "noisegate": "gate",
    "noise_gate": "gate",
}


def _parse_stock_fx_list(raw: Any, where: str, errors: list[str]) -> tuple[StockFxSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"{where} must be a list of stock FX device objects")
        return ()
    if len(raw) > 16:
        errors.append(f"{where} supports at most 16 stock FX devices, got {len(raw)}")
        return ()

    out: list[StockFxSpec] = []
    for idx, item in enumerate(raw):
        fw = f"{where}[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{fw}: must be an object")
            continue
        raw_type = item.get("type")
        if not isinstance(raw_type, str) or raw_type.strip().lower() not in _STOCK_FX_ALIASES:
            errors.append(f"{fw}.type must be one of ('eq', 'compressor', 'limiter', 'gate'), got {raw_type!r}")
            continue
        kind = _STOCK_FX_ALIASES[raw_type.strip().lower()]

        dname = item.get("name")
        if dname is not None and (not isinstance(dname, str) or not dname.strip()):
            errors.append(f"{fw}.name must be a non-empty string")
            dname = None
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            errors.append(f"{fw}.enabled must be a boolean")
            enabled = True

        if kind == "eq":
            unknown = set(item.keys()) - {"type", "name", "enabled", "bands", "input_gain_db", "output_gain_db"}
            if unknown:
                errors.append(f"{fw} (eq): unknown key(s) {sorted(unknown)}")
            in_g = item.get("input_gain_db", 0.0)
            out_g = item.get("output_gain_db", 0.0)
            if not _is_number(in_g) or not (-24.0 <= float(in_g) <= 24.0):
                errors.append(f"{fw}.input_gain_db must be in [-24, 24], got {in_g!r}")
                in_g = 0.0
            if not _is_number(out_g) or not (-24.0 <= float(out_g) <= 24.0):
                errors.append(f"{fw}.output_gain_db must be in [-24, 24], got {out_g!r}")
                out_g = 0.0
            raw_bands = item.get("bands", [])
            if not isinstance(raw_bands, list) or len(raw_bands) > 16:
                errors.append(f"{fw}.bands must be a list of 0..16 EQ band objects")
                raw_bands = []
            bands: list[EqBandSpec] = []
            for bidx, b in enumerate(raw_bands):
                bw = f"{fw}.bands[{bidx}]"
                if not isinstance(b, dict):
                    errors.append(f"{bw}: must be an object")
                    continue
                b_unknown = set(b.keys()) - {"type", "freq", "gain_db", "q", "order", "enabled"}
                if b_unknown:
                    errors.append(f"{bw}: unknown key(s) {sorted(b_unknown)}")
                btype_raw = b.get("type", "bell")
                if not isinstance(btype_raw, str) or btype_raw.strip().lower() not in _EQ_BAND_ALIASES:
                    errors.append(f"{bw}.type invalid: {btype_raw!r}")
                    continue
                btype = _EQ_BAND_ALIASES[btype_raw.strip().lower()]
                freq = b.get("freq")
                if not _is_number(freq) or not (20.0 <= float(freq) <= 20000.0):
                    errors.append(f"{bw}.freq must be in [20, 20000] Hz, got {freq!r}")
                    continue
                gain_db = b.get("gain_db", 0.0)
                if not _is_number(gain_db) or not (-24.0 <= float(gain_db) <= 24.0):
                    errors.append(f"{bw}.gain_db must be in [-24, 24] dB, got {gain_db!r}")
                    gain_db = 0.0
                q = b.get("q", 0.707)
                if not _is_number(q) or not (0.1 <= float(q) <= 16.0):
                    errors.append(f"{bw}.q must be in [0.1, 16.0], got {q!r}")
                    q = 0.707
                order = b.get("order")
                if order is not None and (not _is_int(order) or not (1 <= order <= 8)):
                    errors.append(f"{bw}.order must be integer 1..8, got {order!r}")
                    order = None
                if order is None and btype in ("highPass", "lowPass"):
                    order = 2
                ben = b.get("enabled", True)
                if not isinstance(ben, bool):
                    errors.append(f"{bw}.enabled must be a boolean")
                    ben = True
                bands.append(
                    EqBandSpec(
                        band_type=btype,
                        freq=float(freq),
                        gain_db=float(gain_db),
                        q=float(q),
                        order=order,
                        enabled=ben,
                    )
                )
            out.append(
                StockFxSpec(
                    kind="eq",
                    name=dname.strip() if isinstance(dname, str) else None,
                    enabled=enabled,
                    bands=tuple(bands),
                    input_gain_db=float(in_g),
                    output_gain_db=float(out_g),
                )
            )
        elif kind == "compressor":
            unknown = set(item.keys()) - {
                "type",
                "name",
                "enabled",
                "threshold_db",
                "ratio",
                "attack_ms",
                "release_ms",
                "input_gain_db",
                "output_gain_db",
                "auto_makeup",
            }
            if unknown:
                errors.append(f"{fw} (compressor): unknown key(s) {sorted(unknown)}")
            thresh = item.get("threshold_db", -18.0)
            ratio = item.get("ratio", 2.0)
            att = item.get("attack_ms", 10.0)
            rel = item.get("release_ms", 120.0)
            in_g = item.get("input_gain_db", 0.0)
            out_g = item.get("output_gain_db", 0.0)
            am = item.get("auto_makeup", False)
            if not _is_number(thresh) or not (-60.0 <= float(thresh) <= 0.0):
                errors.append(f"{fw}.threshold_db must be in [-60, 0] dB, got {thresh!r}")
                thresh = -18.0
            if not _is_number(ratio) or not (1.0 <= float(ratio) <= 100.0):
                errors.append(f"{fw}.ratio must be musical ratio R:1 in [1.0, 100.0], got {ratio!r}")
                ratio = 2.0
            if not _is_number(att) or not (0.2 <= float(att) <= 200.0):
                errors.append(f"{fw}.attack_ms must be in [0.2, 200.0] ms, got {att!r}")
                att = 10.0
            if not _is_number(rel) or not (10.0 <= float(rel) <= 2000.0):
                errors.append(f"{fw}.release_ms must be in [10.0, 2000.0] ms, got {rel!r}")
                rel = 120.0
            if not _is_number(in_g) or not (-20.0 <= float(in_g) <= 20.0):
                errors.append(f"{fw}.input_gain_db must be in [-20, 20] dB, got {in_g!r}")
                in_g = 0.0
            if not _is_number(out_g) or not (-20.0 <= float(out_g) <= 20.0):
                errors.append(f"{fw}.output_gain_db must be in [-20, 20] dB, got {out_g!r}")
                out_g = 0.0
            if not isinstance(am, bool):
                errors.append(f"{fw}.auto_makeup must be a boolean")
                am = False
            out.append(
                StockFxSpec(
                    kind="compressor",
                    name=dname.strip() if isinstance(dname, str) else None,
                    enabled=enabled,
                    threshold_db=float(thresh),
                    ratio=float(ratio),
                    attack_ms=float(att),
                    release_ms=float(rel),
                    input_gain_db=float(in_g),
                    output_gain_db=float(out_g),
                    auto_makeup=am,
                )
            )
        elif kind == "limiter":
            unknown = set(item.keys()) - {
                "type",
                "name",
                "enabled",
                "ceiling_db",
                "threshold_db",
                "input_gain_db",
                "release_ms",
            }
            if unknown:
                errors.append(f"{fw} (limiter): unknown key(s) {sorted(unknown)}")
            ceil_raw = item.get("ceiling_db", item.get("threshold_db", -1.0))
            in_g = item.get("input_gain_db", 0.0)
            rel = item.get("release_ms", 150.0)
            if not _is_number(ceil_raw) or not (-36.0 <= float(ceil_raw) <= 0.0):
                errors.append(f"{fw}.ceiling_db must be in [-36, 0] dB, got {ceil_raw!r}")
                ceil_raw = -1.0
            if not _is_number(in_g) or not (-36.0 <= float(in_g) <= 36.0):
                errors.append(f"{fw}.input_gain_db must be in [-36, 36] dB, got {in_g!r}")
                in_g = 0.0
            if not _is_number(rel) or not (10.0 <= float(rel) <= 10000.0):
                errors.append(f"{fw}.release_ms must be in [10, 10000] ms, got {rel!r}")
                rel = 150.0
            out.append(
                StockFxSpec(
                    kind="limiter",
                    name=dname.strip() if isinstance(dname, str) else None,
                    enabled=enabled,
                    threshold_db=float(ceil_raw),
                    input_gain_db=float(in_g),
                    release_ms=float(rel),
                )
            )
        elif kind == "gate":
            unknown = set(item.keys()) - {
                "type",
                "name",
                "enabled",
                "threshold_db",
                "range_db",
                "attack_ms",
                "release_ms",
            }
            if unknown:
                errors.append(f"{fw} (gate): unknown key(s) {sorted(unknown)}")
            thresh = item.get("threshold_db", -40.0)
            rng = item.get("range_db", -60.0)
            att = item.get("attack_ms", 1.0)
            rel = item.get("release_ms", 50.0)
            if not _is_number(thresh) or not (-120.0 <= float(thresh) <= 0.0):
                errors.append(f"{fw}.threshold_db must be in [-120, 0] dB, got {thresh!r}")
                thresh = -40.0
            if not _is_number(rng) or not (-120.0 <= float(rng) <= 0.0):
                errors.append(f"{fw}.range_db must be in [-120, 0] dB, got {rng!r}")
                rng = -60.0
            if not _is_number(att) or not (0.1 <= float(att) <= 100.0):
                errors.append(f"{fw}.attack_ms must be in [0.1, 100.0] ms, got {att!r}")
                att = 1.0
            if not _is_number(rel) or not (1.0 <= float(rel) <= 1000.0):
                errors.append(f"{fw}.release_ms must be in [1.0, 1000.0] ms, got {rel!r}")
                rel = 50.0
            out.append(
                StockFxSpec(
                    kind="gate",
                    name=dname.strip() if isinstance(dname, str) else None,
                    enabled=enabled,
                    threshold_db=float(thresh),
                    range_db=float(rng),
                    attack_ms=float(att),
                    release_ms=float(rel),
                )
            )
    return tuple(out)


def _parse_master(raw: Any, errors: list[str]) -> MasterBusSpec:
    if raw is None:
        return MasterBusSpec()
    if not isinstance(raw, dict):
        errors.append("master must be an object")
        return MasterBusSpec()
    unknown = set(raw.keys()) - {"volume", "volume_db", "pan", "mute", "devices"}
    if unknown:
        errors.append(f"master: unknown key(s) {sorted(unknown)}")
    vol = 1.0
    if "volume" in raw and "volume_db" in raw:
        errors.append("master: specify either 'volume' or 'volume_db', not both")
    elif "volume_db" in raw:
        vdb = raw["volume_db"]
        if not _is_number(vdb) or not (-60.0 <= float(vdb) <= 6.0):
            errors.append(f"master.volume_db must be in [-60, 6] dB, got {vdb!r}")
        else:
            vol = round(10.0 ** (float(vdb) / 20.0), 6)
    elif "volume" in raw:
        v = raw["volume"]
        if not _is_number(v) or not (0.0 <= float(v) <= 2.0):
            errors.append(f"master.volume must be in [0.0, 2.0], got {v!r}")
        else:
            vol = float(v)
    pan = raw.get("pan", 0.5)
    if not _is_number(pan) or not (0.0 <= float(pan) <= 1.0):
        errors.append(f"master.pan must be in [0.0, 1.0], got {pan!r}")
        pan = 0.5
    mute = raw.get("mute", False)
    if not isinstance(mute, bool):
        errors.append("master.mute must be a boolean")
        mute = False
    devices = _parse_stock_fx_list(raw.get("devices"), "master.devices", errors)
    return MasterBusSpec(volume=vol, pan=float(pan), mute=mute, devices=devices)


def _parse_fx_buses(raw: Any, errors: list[str]) -> tuple[FxBusSpec, ...]:
    if raw is None:
        return (FxBusSpec(id="fx1", name="FX 1"),)
    if not isinstance(raw, list):
        errors.append("fx_buses must be a list of FX bus objects")
        return ()
    buses: list[FxBusSpec] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw):
        where = f"fx_buses[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        unknown = set(item.keys()) - {"id", "name", "color", "volume", "pan", "mute", "devices"}
        if unknown:
            errors.append(f"{where}: unknown keys {sorted(unknown)}")
        bus_id = item.get("id")
        if not isinstance(bus_id, str) or not bus_id.strip():
            errors.append(f"{where}.id must be a non-empty string")
            continue
        if bus_id in seen_ids:
            errors.append(f"{where}.id {bus_id!r} is duplicated")
            continue
        seen_ids.add(bus_id)
        name = item.get("name", bus_id)
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}.name must be a non-empty string")
            name = bus_id
        color = item.get("color", "#5b6b7a")
        if not isinstance(color, str) or not _HEX_COLOR_RE.match(color):
            errors.append(f"{where}.color must be a #RRGGBB hex string, got {color!r}")
            color = "#5b6b7a"
        vol = item.get("volume", 1.0)
        if not _is_number(vol) or not (0.0 <= float(vol) <= 2.0):
            errors.append(f"{where}.volume must be a number in [0.0, 2.0], got {vol!r}")
            vol = 1.0
        pan = item.get("pan", 0.5)
        if not _is_number(pan) or not (0.0 <= float(pan) <= 1.0):
            errors.append(f"{where}.pan must be a number in [0.0, 1.0], got {pan!r}")
            pan = 0.5
        mute = item.get("mute", False)
        if not isinstance(mute, bool):
            errors.append(f"{where}.mute must be a boolean")
            mute = False
        devices = _parse_stock_fx_list(item.get("devices"), f"{where}.devices", errors)
        buses.append(
            FxBusSpec(
                id=bus_id,
                name=name,
                color=color,
                volume=float(vol),
                pan=float(pan),
                mute=mute,
                devices=devices,
            )
        )
    return tuple(buses)


def _parse_midi_clips(raw: Any, where: str, errors: list[str]) -> tuple[MidiClipSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"{where}.midi_clips must be a list")
        return ()
    clips: list[MidiClipSpec] = []
    for cidx, clip in enumerate(raw):
        cwhere = f"{where}.midi_clips[{cidx}]"
        if not isinstance(clip, dict):
            errors.append(f"{cwhere}: must be an object")
            continue
        unknown = set(clip.keys()) - {"name", "time", "duration", "notes"}
        if unknown:
            errors.append(f"{cwhere}: unknown keys {sorted(unknown)}")
        cname = clip.get("name", f"Clip {cidx + 1}")
        if not isinstance(cname, str) or not cname.strip():
            errors.append(f"{cwhere}.name must be a non-empty string")
            cname = f"Clip {cidx + 1}"
        ctime = clip.get("time", 0.0)
        if not _is_number(ctime) or float(ctime) < 0.0:
            errors.append(f"{cwhere}.time must be >= 0.0")
            ctime = 0.0
        cdur = clip.get("duration", 16.0)
        if not _is_number(cdur) or float(cdur) <= 0.0:
            errors.append(f"{cwhere}.duration must be > 0.0")
            cdur = 16.0
        raw_notes = clip.get("notes", [])
        if not isinstance(raw_notes, list):
            errors.append(f"{cwhere}.notes must be a list")
            raw_notes = []
        notes: list[MidiNoteSpec] = []
        for nidx, note in enumerate(raw_notes):
            nwhere = f"{cwhere}.notes[{nidx}]"
            if not isinstance(note, dict):
                errors.append(f"{nwhere}: must be an object")
                continue
            n_unknown = set(note.keys()) - {"time", "duration", "key", "velocity", "channel"}
            if n_unknown:
                errors.append(f"{nwhere}: unknown keys {sorted(n_unknown)}")
            nt = note.get("time")
            nd = note.get("duration")
            nk = note.get("key")
            nv = note.get("velocity", 0.8)
            nch = note.get("channel", 0)
            if not _is_number(nt) or float(nt) < 0.0:
                errors.append(f"{nwhere}.time must be a number >= 0.0")
                continue
            if not _is_number(nd) or float(nd) <= 0.0:
                errors.append(f"{nwhere}.duration must be a number > 0.0")
                continue
            if not _is_int(nk) or not (0 <= nk <= 127):
                errors.append(f"{nwhere}.key must be a MIDI note integer 0..127")
                continue
            if not _is_number(nv):
                errors.append(f"{nwhere}.velocity must be a number")
                continue
            vel_f = float(nv)
            if 1.0 < vel_f <= 127.0:
                vel_f = vel_f / 127.0
            if not (0.0 <= vel_f <= 1.0):
                errors.append(f"{nwhere}.velocity must be in [0.0, 1.0] (or MIDI 1..127)")
                continue
            if not _is_int(nch) or not (0 <= nch <= 15):
                errors.append(f"{nwhere}.channel must be 0..15")
                continue
            notes.append(
                MidiNoteSpec(
                    time=float(nt),
                    duration=float(nd),
                    key=nk,
                    velocity=vel_f,
                    channel=nch,
                )
            )
        clips.append(MidiClipSpec(name=cname, time=float(ctime), duration=float(cdur), notes=tuple(notes)))
    return tuple(clips)


def resolve_part_index(
    parts: list[dict[str, Any]],
    selector: int | str | None,
    fallback_index: int,
) -> int | None:
    """Resolve a part selector (0-based index, part name, or default slot) against a song parts list."""
    if not parts:
        return None
    if selector is None:
        return fallback_index if 0 <= fallback_index < len(parts) else None
    if isinstance(selector, int) and not isinstance(selector, bool):
        return selector if 0 <= selector < len(parts) else None
    if isinstance(selector, str):
        wanted = selector.strip()
        for idx, p in enumerate(parts):
            if isinstance(p, dict) and str(p.get("name", "")).strip() == wanted:
                return idx
        wanted_low = wanted.lower()
        for idx, p in enumerate(parts):
            if isinstance(p, dict) and str(p.get("name", "")).strip().lower() == wanted_low:
                return idx
    return None


def _parse_arrangement(raw: Any, errors: list[str]) -> tuple[ArrangementSectionSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) == 0:
        errors.append("arrangement must be a non-empty list of section objects (1..32)")
        return ()
    if len(raw) > 32:
        errors.append(f"arrangement supports at most 32 sections (Trado/Casal slot limit), got {len(raw)}")
        return ()

    sections: list[ArrangementSectionSpec] = []
    allowed = {"name", "bars", "trado_part", "casal_part"}
    for idx, item in enumerate(raw):
        where = f"arrangement[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        unknown = set(item.keys()) - allowed
        if unknown:
            errors.append(f"{where}: unknown key(s) {sorted(unknown)}")
        sname = item.get("name")
        if not isinstance(sname, str) or not sname.strip():
            errors.append(f"{where}.name must be a non-empty string")
            sname_clean = f"Part {idx + 1}"
        elif len(sname.strip()) > 64:
            errors.append(f"{where}.name must be at most 64 characters")
            sname_clean = sname.strip()[:64]
        else:
            sname_clean = sname.strip()

        bars = item.get("bars")
        if not _is_int(bars) or not (1 <= bars <= 64):
            errors.append(f"{where}.bars must be an integer in 1..64, got {bars!r}")
            bars_val = 4
        else:
            bars_val = bars

        def _parse_part_ref(key: str) -> int | str | None:
            val = item.get(key)
            if val is None:
                return None
            if _is_int(val):
                if not (0 <= val <= 31):
                    errors.append(f"{where}.{key} index must be 0..31, got {val!r}")
                    return None
                return val
            if isinstance(val, str) and val.strip():
                return val.strip()
            errors.append(f"{where}.{key} must be a 0-based integer index or non-empty part name, got {val!r}")
            return None

        sections.append(
            ArrangementSectionSpec(
                name=sname_clean,
                bars=bars_val,
                trado_part=_parse_part_ref("trado_part"),
                casal_part=_parse_part_ref("casal_part"),
            )
        )
    return tuple(sections)


def _load_song_parts(path: Path) -> list[dict[str, Any]] | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(raw, dict):
        return None
    parts = raw.get("parts")
    if isinstance(parts, list) and parts:
        return [p for p in parts if isinstance(p, dict)]
    # Single-track Casal shorthand without root parts
    if isinstance(raw.get("patterns"), list) and raw["patterns"]:
        return [p for p in raw["patterns"] if isinstance(p, dict)]
    return None


def _validate_song_mode_alignment(
    tracks: list[TrackSpec],
    arrangement: tuple[ArrangementSectionSpec, ...],
    errors: list[str],
) -> None:
    trado_songs: dict[Path, list[dict[str, Any]]] = {}
    casal_songs: dict[Path, list[dict[str, Any]]] = {}

    for t in tracks:
        if t.trado is not None and t.trado.song_mode and t.trado.song.is_file():
            if t.trado.song not in trado_songs:
                parts = _load_song_parts(t.trado.song)
                if parts is not None:
                    trado_songs[t.trado.song] = parts
        if t.casal is not None and t.casal.song_mode and t.casal.song.is_file():
            if t.casal.song not in casal_songs:
                parts = _load_song_parts(t.casal.song)
                if parts is not None:
                    casal_songs[t.casal.song] = parts

    if arrangement:
        for path, parts in trado_songs.items():
            avail = [f"{i}:{p.get('name', f'Part {i + 1}')}" for i, p in enumerate(parts)]
            for idx, sec in enumerate(arrangement):
                resolved = resolve_part_index(parts, sec.trado_part, idx)
                if resolved is None:
                    ref = sec.trado_part if sec.trado_part is not None else idx
                    errors.append(
                        f"arrangement[{idx}] ({sec.name!r}): trado_part {ref!r} not found in "
                        f"{path.name} (available: {avail})"
                    )
        for path, parts in casal_songs.items():
            avail = [f"{i}:{p.get('name', f'Part {i + 1}')}" for i, p in enumerate(parts)]
            for idx, sec in enumerate(arrangement):
                resolved = resolve_part_index(parts, sec.casal_part, idx)
                if resolved is None:
                    ref = sec.casal_part if sec.casal_part is not None else idx
                    errors.append(
                        f"arrangement[{idx}] ({sec.name!r}): casal_part {ref!r} not found in "
                        f"{path.name} (available: {avail})"
                    )
        return

    # No explicit arrangement: verify Trado and Casal Song Mode songs align directly.
    if trado_songs and casal_songs:
        for tpath, tparts in trado_songs.items():
            tnames = [str(p.get("name", f"Part {i + 1}")) for i, p in enumerate(tparts)]
            for cpath, cparts in casal_songs.items():
                cnames = [str(p.get("name", f"Part {i + 1}")) for i, p in enumerate(cparts)]
                if len(tparts) != len(cparts):
                    errors.append(
                        f"Song Mode part count mismatch: Trado song {tpath.name!r} has {len(tparts)} part(s) "
                        f"({tnames}) while Casal song {cpath.name!r} has {len(cparts)} part(s) ({cnames}). "
                        f"Add a top-level 'arrangement' list in session.pazo.json to map sections and bars, "
                        f"or align the part counts in both song files."
                    )
                    continue
                for idx, (tp, cp) in enumerate(zip(tparts, cparts)):
                    tb = tp.get("bars")
                    cb = cp.get("bars")
                    if isinstance(tb, int) and isinstance(cb, int) and tb > 0 and cb > 0 and tb != cb:
                        errors.append(
                            f"Song Mode bars mismatch at part[{idx}]: Trado {tpath.name!r} has bars={tb} "
                            f"while Casal {cpath.name!r} has bars={cb}. Align both files or define a shared "
                            f"top-level 'arrangement'."
                        )


def inspect_manifest_warnings(manifest: SessionManifest) -> list[str]:
    """Return non-fatal musical/structural warnings for a validated SessionManifest."""
    warnings: list[str] = []
    beats_per_bar = manifest.time_signature.numerator * (4.0 / manifest.time_signature.denominator)
    sec_per_bar = (beats_per_bar * 60.0) / manifest.tempo

    if manifest.arrangement:
        total_bars = sum(s.bars for s in manifest.arrangement)
        est_sec = total_bars * sec_per_bar
        if est_sec < 60.0:
            warnings.append(
                f"Short Song Mode arrangement: {total_bars} bars at {manifest.tempo:g} BPM is ~{est_sec:.0f}s "
                f"(typical full tracks are 64-128 bars / 2-4 min)."
            )
        return warnings

    # Check if any Song Mode song omits explicit `bars`
    checked: set[Path] = set()
    missing_bars_songs: list[str] = []
    min_est_bars: int | None = None
    for t in manifest.tracks:
        song_path: Path | None = None
        if t.trado is not None and t.trado.song_mode:
            song_path = t.trado.song
        elif t.casal is not None and t.casal.song_mode:
            song_path = t.casal.song
        if song_path is None or song_path in checked or not song_path.is_file():
            continue
        checked.add(song_path)
        parts = _load_song_parts(song_path)
        if not parts:
            continue
        explicit_bars = [int(p["bars"]) for p in parts if isinstance(p.get("bars"), int) and p["bars"] > 0]
        if len(explicit_bars) < len(parts):
            missing_bars_songs.append(song_path.name)
        else:
            total = sum(explicit_bars)
            min_est_bars = total if min_est_bars is None else min(min_est_bars, total)

    if missing_bars_songs:
        warnings.append(
            f"Song Mode song(s) without explicit per-part 'bars': {', '.join(missing_bars_songs)}. "
            f"Without 'bars', each part plays only its natural pattern length (~1-2 bars, ~30-45s total). "
            f"Add a top-level 'arrangement' list (with bars per section) or set 'bars' on every part."
        )
    elif min_est_bars is not None:
        est_sec = min_est_bars * sec_per_bar
        if est_sec < 60.0:
            warnings.append(
                f"Short Song Mode duration: {min_est_bars} bars at {manifest.tempo:g} BPM is ~{est_sec:.0f}s."
            )
    return warnings


def _parse_external_instrument(
    raw: Any, chain: str, where: str, errors: list[str]
) -> tuple[str | None, str | None]:
    """`instrument`: the musician's own VST3 instrument, as a name or `{"plugin": name, "state": path}`."""
    if raw is None:
        return None, None
    state: str | None = None
    if isinstance(raw, dict):
        unknown = set(raw.keys()) - {"plugin", "state"}
        if unknown:
            errors.append(f"{where}.instrument: unknown key(s) {sorted(unknown)}")
        st = raw.get("state")
        if st is not None:
            if isinstance(st, str) and st.strip():
                state = st.strip()
            else:
                errors.append(f"{where}.instrument.state must be a file path string")
        raw = raw.get("plugin")
    if not isinstance(raw, str) or not raw.strip():
        errors.append(f"{where}.instrument must be a plugin name string (or {{\"plugin\": name}})")
        return None, None
    if chain not in ("trado", "casal", "midi"):
        errors.append(
            f"{where}.instrument is only allowed on 'trado', 'casal' or 'midi' tracks (chain={chain!r} already has its own instrument)"
        )
        return None, None
    return raw.strip(), state


def _infer_chain(track_raw: dict[str, Any]) -> str | None:
    has_trado = "trado" in track_raw and track_raw["trado"] is not None
    has_reza = "reza" in track_raw and track_raw["reza"] is not None
    has_casal = "casal" in track_raw and track_raw["casal"] is not None
    has_vital = "vital" in track_raw and track_raw["vital"] is not None
    has_surge = "surge" in track_raw and track_raw["surge"] is not None

    if has_trado and not (has_casal or has_vital or has_surge):
        return "trado"  # in front of the drum instrument: Reza, another plug-in (`instrument`) or the musician's
    if has_casal and not (has_trado or has_reza or has_vital or has_surge):
        return "casal"
    if has_casal and has_vital and not (has_trado or has_reza or has_surge):
        return "casal_vital"
    if has_casal and has_surge and not (has_trado or has_reza or has_vital):
        return "casal_surge"
    if has_vital and not (has_trado or has_reza or has_casal or has_surge):
        return "vital"
    if has_surge and not (has_trado or has_reza or has_casal or has_vital):
        return "surge"
    if has_reza and not (has_trado or has_casal or has_vital or has_surge):
        return "reza"
    if not (has_trado or has_reza or has_casal or has_vital or has_surge) and "midi_clips" in track_raw:
        return "midi"
    return None


def validate_manifest(
    data: dict[str, Any],
    *,
    base_dir: Path | None = None,
    validate_paths: bool = True,
) -> SessionManifest:
    """Validate a raw manifest dict and return a normalized SessionManifest.

    Raises ManifestValidationError with all actionable issues collected.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        raise ManifestValidationError(["Manifest root must be a JSON object"])

    allowed_root = {
        "schema",
        "title",
        "author",
        "genre",
        "comment",
        "tempo",
        "time_signature",
        "key",
        "daw",
        "synth_preference",
        "song_mode",
        "scenes",
        "arrangement",
        "fx_buses",
        "master",
        "tracks",
    }
    unknown_root = set(data.keys()) - allowed_root
    if unknown_root:
        errors.append(f"Unknown top-level key(s): {sorted(unknown_root)}")

    schema = data.get("schema", SUPPORTED_SCHEMA_VERSION)
    if not _is_int(schema) or schema != SUPPORTED_SCHEMA_VERSION:
        errors.append(f"schema must be {SUPPORTED_SCHEMA_VERSION}, got {schema!r}")

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("title is required and must be a non-empty string")
        title_clean = ""
    elif len(title.strip()) > 120:
        errors.append("title must be at most 120 characters")
        title_clean = title.strip()
    else:
        title_clean = title.strip()

    author = data.get("author", "Valongo Audio")
    if not isinstance(author, str) or not author.strip():
        errors.append("author must be a non-empty string")
        author = "Valongo Audio"

    genre = data.get("genre", "")
    if not isinstance(genre, str):
        errors.append("genre must be a string")
        genre = ""

    comment = data.get("comment", "")
    if not isinstance(comment, str):
        errors.append("comment must be a string")
        comment = ""

    tempo = data.get("tempo")
    if not _is_number(tempo) or not (20.0 <= float(tempo) <= 666.0):
        errors.append(f"tempo is required and must be a number in [20, 666] BPM, got {tempo!r}")
        tempo_f = 120.0
    else:
        tempo_f = float(tempo)

    time_sig = _parse_time_signature(data.get("time_signature"), errors)
    musical_key = _parse_key(data.get("key"), errors)

    daw = data.get("daw", "bitwig")
    try:
        daw_norm = normalize_daw(daw)
    except ValueError:
        errors.append(f"daw must be one of {DAW_CHOICES}, got {daw!r}")
        daw_norm = "bitwig"

    synth_pref = data.get("synth_preference", "auto")
    if not isinstance(synth_pref, str) or synth_pref.strip().lower() not in VALID_SYNTH_PREFERENCES:
        errors.append(
            f"synth_preference must be one of {VALID_SYNTH_PREFERENCES}, got {synth_pref!r}"
        )
        synth_pref_norm = "auto"
    else:
        synth_pref_norm = synth_pref.strip().lower()

    song_mode = data.get("song_mode", True)
    if not isinstance(song_mode, bool):
        errors.append("song_mode must be a boolean")
        song_mode = True

    scenes = data.get("scenes", 8)
    if not _is_int(scenes) or not (1 <= scenes <= 32):
        errors.append(f"scenes must be an integer 1..32, got {scenes!r}")
        scenes = 8

    arrangement = _parse_arrangement(data.get("arrangement"), errors)
    fx_buses = _parse_fx_buses(data.get("fx_buses"), errors)
    master = _parse_master(data.get("master"), errors)
    bus_ids = {b.id for b in fx_buses}

    raw_tracks = data.get("tracks")
    if not isinstance(raw_tracks, list) or len(raw_tracks) == 0:
        errors.append("tracks is required and must be a non-empty list")
        raw_tracks = []
    elif len(raw_tracks) > 64:
        errors.append(f"tracks supports at most 64 tracks, got {len(raw_tracks)}")

    allowed_track_keys = {
        "name",
        "role",
        "chain",
        "color",
        "comment",
        "volume",
        "volume_db",
        "pan",
        "mute",
        "solo",
        "sends",
        "trado",
        "reza",
        "casal",
        "vital",
        "surge",
        "insert_fx",
        "midi_clips",
        "instrument",
    }

    tracks: list[TrackSpec] = []
    for idx, t in enumerate(raw_tracks):
        where = f"tracks[{idx}]"
        if not isinstance(t, dict):
            errors.append(f"{where}: must be an object")
            continue
        unknown_t = set(t.keys()) - allowed_track_keys
        if unknown_t:
            errors.append(f"{where}: unknown key(s) {sorted(unknown_t)}")

        tname = t.get("name")
        if not isinstance(tname, str) or not tname.strip():
            errors.append(f"{where}.name is required and must be a non-empty string")
            tname_clean = f"Track {idx + 1}"
        else:
            tname_clean = tname.strip()

        raw_role = t.get("role")
        if not isinstance(raw_role, str) or raw_role.strip().lower() not in ROLE_ALIASES:
            errors.append(
                f"{where}.role must be one of {CANONICAL_ROLES} (aliases: arp, lead, keys, perc), got {raw_role!r}"
            )
            role = "other"
        else:
            role = ROLE_ALIASES[raw_role.strip().lower()]

        raw_chain = t.get("chain")
        if raw_chain is None:
            chain = _infer_chain(t)
            if chain is None:
                errors.append(
                    f"{where}.chain could not be inferred; specify 'chain' as one of {VALID_CHAINS} "
                    "and provide its matching plugin/asset blocks"
                )
                continue
        elif not isinstance(raw_chain, str) or raw_chain not in VALID_CHAINS:
            errors.append(f"{where}.chain must be one of {VALID_CHAINS}, got {raw_chain!r}")
            continue
        else:
            chain = raw_chain

        color = t.get("color", ROLE_DEFAULT_COLORS[role])
        if not isinstance(color, str) or not _HEX_COLOR_RE.match(color):
            errors.append(f"{where}.color must be a #RRGGBB hex string, got {color!r}")
            color = ROLE_DEFAULT_COLORS[role]

        tcomment = t.get("comment", "")
        if not isinstance(tcomment, str):
            errors.append(f"{where}.comment must be a string")
            tcomment = ""

        if "volume" in t and "volume_db" in t:
            errors.append(f"{where}: specify either 'volume' (linear) or 'volume_db', not both")
            volume = 0.794328
        elif "volume_db" in t:
            vdb = t["volume_db"]
            if not _is_number(vdb) or not (-60.0 <= float(vdb) <= 6.0):
                errors.append(f"{where}.volume_db must be in [-60.0, 6.0], got {vdb!r}")
                volume = 0.794328
            else:
                volume = 0.0 if float(vdb) <= -60.0 else min(2.0, 10.0 ** (float(vdb) / 20.0))
        else:
            vol = t.get("volume", 0.794328)
            if not _is_number(vol) or not (0.0 <= float(vol) <= 2.0):
                errors.append(f"{where}.volume must be in [0.0, 2.0], got {vol!r}")
                volume = 0.794328
            else:
                volume = float(vol)

        pan = t.get("pan", 0.5)
        if not _is_number(pan) or not (0.0 <= float(pan) <= 1.0):
            errors.append(f"{where}.pan must be in [0.0, 1.0], got {pan!r}")
            pan = 0.5
        else:
            pan = float(pan)

        mute = t.get("mute", False)
        if not isinstance(mute, bool):
            errors.append(f"{where}.mute must be a boolean")
            mute = False

        solo = t.get("solo", False)
        if not isinstance(solo, bool):
            errors.append(f"{where}.solo must be a boolean")
            solo = False

        sends_list: list[SendSpec] = []
        raw_sends = t.get("sends", [])
        if not isinstance(raw_sends, list):
            errors.append(f"{where}.sends must be a list")
        else:
            for sidx, s in enumerate(raw_sends):
                swhere = f"{where}.sends[{sidx}]"
                if not isinstance(s, dict):
                    errors.append(f"{swhere}: must be an object")
                    continue
                s_unknown = set(s.keys()) - {"bus", "level", "enabled"}
                if s_unknown:
                    errors.append(f"{swhere}: unknown key(s) {sorted(s_unknown)}")
                sbus = s.get("bus")
                if not isinstance(sbus, str) or sbus not in bus_ids:
                    errors.append(f"{swhere}.bus {sbus!r} does not match any fx_buses id {sorted(bus_ids)}")
                    continue
                slevel = s.get("level", 0.0)
                if not _is_number(slevel) or not (0.0 <= float(slevel) <= 1.0):
                    errors.append(f"{swhere}.level must be in [0.0, 1.0], got {slevel!r}")
                    continue
                senabled = s.get("enabled", float(slevel) > 0.0)
                if not isinstance(senabled, bool):
                    errors.append(f"{swhere}.enabled must be a boolean")
                    continue
                sends_list.append(SendSpec(bus=sbus, level=float(slevel), enabled=senabled))

        trado_in: TradoInput | None = None
        reza_in: RezaInput | None = None
        casal_in: CasalInput | None = None
        vital_in: VitalInput | None = None
        surge_in: SurgeInput | None = None

        # Validate plugin inputs against chain topology
        expected_plugins: dict[str, set[str]] = {
            "trado": {"trado"},
            "casal": {"casal"},
            "casal_vital": {"casal", "vital"},
            "casal_surge": {"casal", "surge"},
            "vital": {"vital"},
            "surge": {"surge"},
            "reza": {"reza"},
            "midi": set(),
        }
        present_plugins = {k for k in ("trado", "reza", "casal", "vital", "surge") if t.get(k) is not None}
        needed = expected_plugins[chain]
        # Trado drives whatever drum instrument is on its track: Reza is one option, never a requirement.
        optional_plugins = {"trado": {"reza"}}.get(chain, set())
        needed = needed | (optional_plugins & present_plugins)
        missing_p = needed - present_plugins
        extra_p = present_plugins - needed
        if missing_p:
            errors.append(f"{where} (chain={chain!r}): missing required block(s) {sorted(missing_p)}")
        if extra_p:
            errors.append(f"{where} (chain={chain!r}): unexpected plugin block(s) {sorted(extra_p)}")

        if "trado" in needed and isinstance(t.get("trado"), dict):
            tr = t["trado"]
            tr_unknown = set(tr.keys()) - {"song", "kit", "link_send", "song_mode", "active", "channel", "sync"}
            if tr_unknown:
                errors.append(f"{where}.trado: unknown key(s) {sorted(tr_unknown)}")
            song_raw = tr.get("song")
            if not isinstance(song_raw, str) or not song_raw.strip():
                errors.append(f"{where}.trado.song must be a non-empty file path string")
            else:
                song_path = _resolve_path(song_raw, base_dir)
                if validate_paths and not song_path.is_file():
                    errors.append(f"{where}.trado.song file does not exist: {song_path}")
                kit_raw = tr.get("kit")
                kit_path: Path | None = None
                if kit_raw is not None:
                    if not isinstance(kit_raw, str) or not kit_raw.strip():
                        errors.append(f"{where}.trado.kit must be a non-empty file path string")
                    else:
                        kit_path = _resolve_path(kit_raw, base_dir)
                        if validate_paths and not kit_path.is_file():
                            errors.append(f"{where}.trado.kit file does not exist: {kit_path}")
                link_send = tr.get("link_send", True)
                tr_song_mode = tr.get("song_mode", song_mode)
                tr_active = tr.get("active", 0)
                tr_channel = tr.get("channel", 1)
                tr_sync = tr.get("sync", True)
                if not isinstance(link_send, bool):
                    errors.append(f"{where}.trado.link_send must be a boolean")
                if not isinstance(tr_song_mode, bool):
                    errors.append(f"{where}.trado.song_mode must be a boolean")
                if not _is_int(tr_active) or not (0 <= tr_active <= 31):
                    errors.append(f"{where}.trado.active must be an integer 0..31")
                if not _is_int(tr_channel) or not (1 <= tr_channel <= 16):
                    errors.append(f"{where}.trado.channel must be an integer 1..16")
                if not isinstance(tr_sync, bool):
                    errors.append(f"{where}.trado.sync must be a boolean")
                trado_in = TradoInput(
                    song=song_path,
                    kit=kit_path,
                    link_send=bool(link_send),
                    song_mode=bool(tr_song_mode),
                    active=tr_active if _is_int(tr_active) else 0,
                    channel=tr_channel if _is_int(tr_channel) else 1,
                    sync=bool(tr_sync),
                )
        elif "trado" in needed and t.get("trado") is not None:
            errors.append(f"{where}.trado must be an object")

        if "reza" in needed and isinstance(t.get("reza"), dict):
            rz = t["reza"]
            rz_unknown = set(rz.keys()) - {"kit", "kit_key", "tune_scope", "kit_name", "midi_channel"}
            if rz_unknown:
                errors.append(f"{where}.reza: unknown key(s) {sorted(rz_unknown)}")
            rkit_raw = rz.get("kit")
            if not isinstance(rkit_raw, str) or not rkit_raw.strip():
                errors.append(f"{where}.reza.kit must be a non-empty file path string")
            else:
                rkit_path = _resolve_path(rkit_raw, base_dir)
                if validate_paths and not rkit_path.is_file():
                    errors.append(f"{where}.reza.kit file does not exist: {rkit_path}")
                kit_key_raw = rz.get("kit_key")
                kit_key: str | None = None
                if kit_key_raw is not None:
                    if not isinstance(kit_key_raw, str) or _normalize_root(kit_key_raw) is None:
                        errors.append(f"{where}.reza.kit_key must be a pitch class (e.g. 'A', 'F#'), got {kit_key_raw!r}")
                    else:
                        kit_key = _normalize_root(kit_key_raw)
                tune_scope = rz.get("tune_scope", "tonal")
                if not isinstance(tune_scope, str) or tune_scope.lower() not in ("tonal", "all"):
                    errors.append(f"{where}.reza.tune_scope must be 'tonal' or 'all', got {tune_scope!r}")
                    tune_scope = "tonal"
                else:
                    tune_scope = tune_scope.lower()
                kit_name = rz.get("kit_name")
                if kit_name is not None and (not isinstance(kit_name, str) or not kit_name.strip()):
                    errors.append(f"{where}.reza.kit_name must be a non-empty string")
                midi_ch = rz.get("midi_channel", 0)
                if not _is_int(midi_ch) or not (0 <= midi_ch <= 16):
                    errors.append(f"{where}.reza.midi_channel must be an integer 0..16")
                    midi_ch = 0
                reza_in = RezaInput(
                    kit=rkit_path,
                    kit_key=kit_key,
                    tune_scope=tune_scope,
                    kit_name=kit_name.strip() if isinstance(kit_name, str) and kit_name.strip() else title_clean,
                    midi_channel=midi_ch,
                )
        elif "reza" in needed and t.get("reza") is not None:
            errors.append(f"{where}.reza must be an object")

        if "casal" in needed and isinstance(t.get("casal"), dict):
            cs = t["casal"]
            cs_unknown = set(cs.keys()) - {
                "song",
                "track",
                "synth_profile",
                "link",
                "song_mode",
                "follow_trado",
                "active",
                "own_harmony",
            }
            if cs_unknown:
                errors.append(f"{where}.casal: unknown key(s) {sorted(cs_unknown)}")
            csong_raw = cs.get("song")
            if not isinstance(csong_raw, str) or not csong_raw.strip():
                errors.append(f"{where}.casal.song must be a non-empty file path string")
            else:
                csong_path = _resolve_path(csong_raw, base_dir)
                if validate_paths and not csong_path.is_file():
                    errors.append(f"{where}.casal.song file does not exist: {csong_path}")
                ctrack = cs.get("track")
                if ctrack is not None and (not isinstance(ctrack, str) or not ctrack.strip()):
                    errors.append(f"{where}.casal.track must be a non-empty string")
                default_profile = "surge-xt" if chain == "casal_surge" else "vital"
                profile = cs.get("synth_profile", default_profile)
                if not isinstance(profile, str) or (profile != "" and not re.match(r"^[a-z0-9-]{1,32}$", profile)):
                    errors.append(f"{where}.casal.synth_profile must be '' or [a-z0-9-]{{1,32}}, got {profile!r}")
                    profile = default_profile
                clink = cs.get("link", True)
                cs_song_mode = cs.get("song_mode", song_mode)
                cfollow = cs.get("follow_trado", True)
                cactive = cs.get("active")
                cown = cs.get("own_harmony")
                if not isinstance(clink, bool):
                    errors.append(f"{where}.casal.link must be a boolean")
                if not isinstance(cs_song_mode, bool):
                    errors.append(f"{where}.casal.song_mode must be a boolean")
                if not isinstance(cfollow, bool):
                    errors.append(f"{where}.casal.follow_trado must be a boolean")
                if cactive is not None and (not _is_int(cactive) or not (0 <= cactive <= 31)):
                    errors.append(f"{where}.casal.active must be an integer 0..31")
                    cactive = None
                if cown is not None and not isinstance(cown, bool):
                    errors.append(f"{where}.casal.own_harmony must be a boolean")
                    cown = None
                casal_in = CasalInput(
                    song=csong_path,
                    track=ctrack.strip() if isinstance(ctrack, str) and ctrack.strip() else None,
                    synth_profile=profile,
                    link=bool(clink),
                    song_mode=bool(cs_song_mode),
                    follow_trado=bool(cfollow),
                    active=cactive,
                    own_harmony=cown,
                )
        elif "casal" in needed and t.get("casal") is not None:
            errors.append(f"{where}.casal must be an object")

        if "vital" in needed and isinstance(t.get("vital"), dict):
            vt = t["vital"]
            vt_unknown = set(vt.keys()) - {"preset", "role"}
            if vt_unknown:
                errors.append(f"{where}.vital: unknown key(s) {sorted(vt_unknown)}")
            vpreset_raw = vt.get("preset")
            if not isinstance(vpreset_raw, str) or not vpreset_raw.strip():
                errors.append(f"{where}.vital.preset must be a non-empty file path string")
            else:
                vpreset_path = _resolve_path(vpreset_raw, base_dir)
                if validate_paths and not vpreset_path.is_file():
                    errors.append(f"{where}.vital.preset file does not exist: {vpreset_path}")
                vrole = vt.get("role")
                if vrole is not None:
                    if not isinstance(vrole, str) or vrole.strip().lower() not in ROLE_ALIASES:
                        errors.append(f"{where}.vital.role invalid: {vrole!r}")
                        vrole = None
                    else:
                        vrole = ROLE_ALIASES[vrole.strip().lower()]
                vital_in = VitalInput(preset=vpreset_path, role=vrole)
        elif "vital" in needed and t.get("vital") is not None:
            errors.append(f"{where}.vital must be an object")

        if "surge" in needed and isinstance(t.get("surge"), dict):
            sg = t["surge"]
            sg_unknown = set(sg.keys()) - {"preset", "role"}
            if sg_unknown:
                errors.append(f"{where}.surge: unknown key(s) {sorted(sg_unknown)}")
            spreset_raw = sg.get("preset")
            if not isinstance(spreset_raw, str) or not spreset_raw.strip():
                errors.append(f"{where}.surge.preset must be a non-empty file path string")
            else:
                spreset_path = _resolve_path(spreset_raw, base_dir)
                if validate_paths and not spreset_path.is_file():
                    errors.append(f"{where}.surge.preset file does not exist: {spreset_path}")
                srole = sg.get("role")
                if srole is not None:
                    if not isinstance(srole, str) or srole.strip().lower() not in ROLE_ALIASES:
                        errors.append(f"{where}.surge.role invalid: {srole!r}")
                        srole = None
                    else:
                        srole = ROLE_ALIASES[srole.strip().lower()]
                surge_in = SurgeInput(preset=spreset_path, role=srole)
        elif "surge" in needed and t.get("surge") is not None:
            errors.append(f"{where}.surge must be an object")

        insert_fx = _parse_stock_fx_list(t.get("insert_fx"), f"{where}.insert_fx", errors)
        midi_clips = _parse_midi_clips(t.get("midi_clips"), where, errors)
        instrument_name, instrument_state = _parse_external_instrument(t.get("instrument"), chain, where, errors)
        if instrument_name and reza_in is not None:
            errors.append(f"{where}: one drum instrument per track: 'reza' or 'instrument', not both")

        tracks.append(
            TrackSpec(
                name=tname_clean,
                role=role,
                chain=chain,
                color=color,
                comment=tcomment,
                volume=volume,
                pan=pan,
                mute=mute,
                solo=solo,
                sends=tuple(sends_list),
                trado=trado_in,
                reza=reza_in,
                casal=casal_in,
                vital=vital_in,
                surge=surge_in,
                insert_fx=insert_fx,
                midi_clips=midi_clips,
                instrument=instrument_name,
                instrument_state=instrument_state,
            )
        )

    if validate_paths and not errors:
        _validate_song_mode_alignment(tracks, arrangement, errors)

    if errors:
        raise ManifestValidationError(errors)

    return SessionManifest(
        schema=schema,
        title=title_clean,
        tempo=tempo_f,
        time_signature=time_sig,
        tracks=tuple(tracks),
        author=author.strip(),
        genre=genre.strip(),
        comment=comment.strip(),
        key=musical_key,
        daw=daw_norm,
        synth_preference=synth_pref_norm,
        song_mode=song_mode,
        scenes=scenes,
        arrangement=arrangement,
        fx_buses=fx_buses,
        master=master,
        base_dir=base_dir,
    )


def load_manifest(path: str | Path, *, validate_paths: bool = True) -> SessionManifest:
    """Load and strictly validate a session.pazo.json file from disk."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise ManifestValidationError([f"Manifest file not found: {p}"])
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestValidationError([f"Invalid JSON in {p}: {exc}"]) from exc
    return validate_manifest(raw, base_dir=p.parent, validate_paths=validate_paths)
