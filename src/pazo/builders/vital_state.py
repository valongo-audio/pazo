"""Pure-Python validator and packer for Vital presets (.vital JSON -> .clap-preset / .vstpreset).

Errors are for what cannot work, so the sound itself stays the author's choice:
- author == "Valongo Audio" (factory "Casal" presets allowed when explicitly permitted)
- zero third-party synth/brand names in metadata or filename
- MPE disabled (mpe_enabled == 0, mpe == 0): Casal plays one channel
- a sound source, and no enabled oscillator routed into a disabled filter (silence trap)

`vital_preset_warnings` says the rest, which may be the design's choice: a controller lane that moves
nothing, a macro without name or target, a pitch bend range other than 2, too few voices for chords.
"""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from typing import Any

from ..state_packers import pack_vital_clap_preset

TOL = 1e-4
MOD_EPS = 1e-4

# Macro slots: none to four, with free names.
MACRO_SLOTS: tuple[tuple[str, str], ...] = (
    ("macro1", "macro_control_1"),
    ("macro2", "macro_control_2"),
    ("macro3", "macro_control_3"),
    ("macro4", "macro_control_4"),
)

BRAND_RE = re.compile(
    r"\b(?:moog|legend|diva|prophet|juno|oberheim|roland|serum|massive|sylenth|u-he|arturia|synapse)\b",
    re.IGNORECASE,
)

ROLE_ALIASES: dict[str, str] = {
    "bass": "bass",
    "chords": "chords",
    "chord": "chords",
    "keys": "chords",
    "key": "chords",
    "arpeggio": "arpeggio",
    "arp": "arpeggio",
    "pluck": "arpeggio",
    "sequence": "arpeggio",
    "seq": "arpeggio",
    "melody": "melody",
    "lead": "melody",
    "pad": "pad",
    "pads": "pad",
}

# Casal sends these roles several notes at once.
STACKED_ROLES = frozenset({"chords", "pad"})
STACKED_VOICES = 4

# Vital oscillator destinations: 0=Filter 1, 1=Filter 2, 2=Filter 1+2, 3=Effects,
# 4=Direct Out, 5..13 = individual effects. Only filter routes can be silence traps.
OSC_DESTINATIONS = (
    "Filter 1", "Filter 2", "Filter 1+2", "Effects", "Direct Out", "Chorus", "Compressor",
    "Delay", "Distortion", "EQ", "FX Filter", "Flanger", "Phaser", "Reverb",
)

REQUIRED_TOP_KEYS = ("author", "preset_name", "preset_style", "settings")


class VitalValidationError(ValueError):
    """Raised when a .vital preset violates the Casal <-> Vital contract."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid Vital preset ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _get_num(settings: dict[str, Any], key: str, default: float | None = None) -> float | None:
    val = settings.get(key, default)
    return float(val) if _is_num(val) else None


def _approx_eq(val: float | None, target: float) -> bool:
    return val is not None and abs(val - target) <= TOL


def _in_range(val: float | None, lo: float, hi: float) -> bool:
    return val is not None and (lo - TOL) <= val <= (hi + TOL)


def normalize_vital_role(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    return ROLE_ALIASES.get(raw.strip().lower())


def infer_vital_role(data: dict[str, Any], path: Path | None = None) -> str | None:
    if path is not None:
        for anc in (path.parent, path.parent.parent):
            mapped = ROLE_ALIASES.get(anc.name.strip().lower())
            if mapped:
                return mapped
    style = data.get("preset_style")
    if isinstance(style, str):
        return ROLE_ALIASES.get(style.strip().lower())
    return None


def extract_active_modulations(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Return active (non-bypassed, non-zero amount) modulation slots from settings."""
    mods = settings.get("modulations")
    if not isinstance(mods, list):
        return []
    active: list[dict[str, Any]] = []
    for idx, entry in enumerate(mods):
        if not isinstance(entry, dict):
            continue
        src = entry.get("source")
        dst = entry.get("destination")
        if not (isinstance(src, str) and src and isinstance(dst, str) and dst):
            continue
        slot = idx + 1
        amt = _get_num(settings, f"modulation_{slot}_amount", 0.0) or 0.0
        bypass = _get_num(settings, f"modulation_{slot}_bypass", 0.0) or 0.0
        power = _get_num(settings, f"modulation_{slot}_power", 0.0) or 0.0
        bipolar = _get_num(settings, f"modulation_{slot}_bipolar", 0.0) or 0.0
        if abs(amt) > MOD_EPS and bypass < 0.5:
            active.append(
                {
                    "slot": slot,
                    "source": src,
                    "destination": dst,
                    "amount": amt,
                    "power": power,
                    "bipolar": bipolar >= 0.5,
                }
            )
    return active


def lane_warning(cc: int, source: str) -> str:
    return f"CC {cc} ({source}) moves nothing: a Casal lane on it does nothing with this preset"


def bend_range_warning(up: float | None, down: float | None) -> str | None:
    """Casal bends by one whole range, 1..24, which has to be the synth's; every profile sets 2."""
    if up == down == 2:
        return None
    if up == down and up is not None and float(up).is_integer() and 1 <= up <= 24:
        return f"Pitch bend range is ±{up:g} st: give the Casal track the same range (its profiles set ±2), or slides land out of tune"
    return f"Pitch bend range is +{up}/-{down} st: Casal slides need one whole range from 1 to 24, equal up and down"


def is_named_macro(label: Any) -> bool:
    """Whether the author named it: an untouched macro reads `MACRO 1` in Vital and `-` in Surge XT."""
    text = str(label or "").strip()
    return bool(text) and text != "-" and re.fullmatch(r"macro\s*\d", text, re.IGNORECASE) is None


def macro_warnings(macros: list[tuple[int, Any, bool]]) -> list[str]:
    """`macros` holds `(number, label, routed)`: a knob on the panel should say what it does, and do it."""
    found = []
    for number, label, routed in macros:
        if is_named_macro(label) and not routed:
            found.append(f"Macro {number} is named {str(label).strip()!r} but moves nothing")
        elif routed and not is_named_macro(label):
            found.append(f"Macro {number} is routed but has no name")
    return found


def vital_preset_warnings(data: dict[str, Any], *, role: str | None = None, preset_path: Path | None = None) -> list[str]:
    """What a valid preset leaves out or needs from the Casal track. Each may be the design's choice."""
    settings = data.get("settings") if isinstance(data, dict) else None
    if not isinstance(settings, dict):
        return []
    sources = {m["source"] for m in extract_active_modulations(settings)}
    warnings = [lane_warning(cc, source) for cc, source in ((1, "mod_wheel"), (74, "slide")) if source not in sources]
    bend = _get_num(settings, "pitch_bend_range", 2.0)
    if text := bend_range_warning(bend, bend):
        warnings.append(text)
    warnings += macro_warnings([(i, data.get(key), src in sources) for i, (key, src) in enumerate(MACRO_SLOTS, 1)])
    resolved = normalize_vital_role(role) if role else infer_vital_role(data, preset_path)
    voices = _get_num(settings, "polyphony", 8.0) or 0.0
    if resolved in STACKED_ROLES and voices < STACKED_VOICES:
        warnings.append(f"Role {resolved!r} gets stacked notes, and polyphony {voices:g} plays only {voices:g} at a time")
    return warnings


def validate_vital_preset(
    data: dict[str, Any],
    *,
    role: str | None = None,
    preset_path: Path | None = None,
    allow_factory_casal_author: bool = False,
) -> list[str]:
    """Validate a parsed .vital JSON dictionary against the Casal <-> Vital integration contract."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Vital preset root must be a JSON object"]

    for key in REQUIRED_TOP_KEYS:
        if key not in data:
            errors.append(f"Missing required top-level key '{key}'")

    preset_name = data.get("preset_name")
    if "preset_name" in data and (not isinstance(preset_name, str) or not preset_name.strip()):
        errors.append("preset_name must be a non-empty string")

    author = data.get("author")
    allowed_authors = {"Valongo Audio", "Casal"} if allow_factory_casal_author else {"Valongo Audio"}
    if not isinstance(author, str) or author.strip() not in allowed_authors:
        expected = "'Valongo Audio' (or factory 'Casal')" if allow_factory_casal_author else "'Valongo Audio'"
        errors.append(f"author must be {expected}, got {author!r}")

    for meta_key in ("author", "preset_name", "preset_style", "comments"):
        val = data.get(meta_key)
        if isinstance(val, str) and val:
            match = BRAND_RE.search(val)
            if match:
                errors.append(f"Third-party brand name {match.group(0)!r} found in '{meta_key}'")

    if preset_path is not None:
        match = BRAND_RE.search(preset_path.name)
        if match:
            errors.append(f"Third-party brand name {match.group(0)!r} found in filename {preset_path.name!r}")

    settings = data.get("settings")
    if not isinstance(settings, dict):
        errors.append("'settings' must be a JSON object")
        return errors

    # Base MIDI contract
    for mpe_key in ("mpe_enabled", "mpe"):
        if mpe_key in settings:
            mpe = _get_num(settings, mpe_key)
            if not _approx_eq(mpe, 0.0):
                errors.append(f"settings.{mpe_key} must be 0.0 (MPE disabled), got {settings.get(mpe_key)!r}")

    if role is not None and normalize_vital_role(role) is None:
        errors.append(f"Unknown Vital role {role!r}")

    if not isinstance(settings.get("modulations"), list):
        errors.append("settings.modulations must be a list")

    # Sound source and silence traps
    f1_on = (_get_num(settings, "filter_1_on", 0.0) or 0.0) >= 0.5
    f2_on = (_get_num(settings, "filter_2_on", 0.0) or 0.0) >= 0.5
    active_oscs = [i for i in (1, 2, 3) if (_get_num(settings, f"osc_{i}_on", 0.0) or 0.0) >= 0.5]
    sample_on = (_get_num(settings, "sample_on", 0.0) or 0.0) >= 0.5
    if not active_oscs and not sample_on:
        errors.append("No active sound source (osc_1_on..osc_3_on or sample_on must be enabled)")

    for n in active_oscs:
        dest_num = _get_num(settings, f"osc_{n}_destination", 0.0)
        dest = int(round(dest_num)) if dest_num is not None else -1
        if dest == 0 and not f1_on:
            errors.append(f"osc_{n}_destination is 0 (Filter 1), but filter_1_on is 0 (silent); enable it or route elsewhere")
        elif dest == 1 and not f2_on:
            errors.append(f"osc_{n}_destination is 1 (Filter 2), but filter_2_on is 0 (silent); enable it or route elsewhere")
        elif dest == 2 and not (f1_on or f2_on):
            errors.append(f"osc_{n}_destination is 2 (Filter 1+2), but both filters are off (silent)")
        elif not 0 <= dest < len(OSC_DESTINATIONS):
            errors.append(f"osc_{n}_destination is {dest_num!r}; valid range is 0..{len(OSC_DESTINATIONS) - 1}")

    return errors


def build_vital_clap_preset(
    preset_source: dict[str, Any] | str | Path,
    *,
    role: str | None = None,
    allow_factory_casal_author: bool = True,
    stamp_author: str = "Valongo Audio",
) -> tuple[dict[str, Any], bytes]:
    """Validate a .vital preset, stamp author='Valongo Audio', and pack into a .clap-preset blob."""
    data = _prepare_vital_preset(
        preset_source, role=role, allow_factory_casal_author=allow_factory_casal_author, stamp_author=stamp_author
    )
    return data, pack_vital_clap_preset(data)


def _prepare_vital_preset(
    preset_source: dict[str, Any] | str | Path,
    *,
    role: str | None,
    allow_factory_casal_author: bool,
    stamp_author: str,
) -> dict[str, Any]:
    preset_path: Path | None = None
    if isinstance(preset_source, dict):
        data = copy.deepcopy(preset_source)
    else:
        preset_path = Path(preset_source).expanduser()
        if not preset_path.is_file():
            raise VitalValidationError([f"Vital preset file not found: {preset_path}"])
        try:
            data = json.loads(preset_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise VitalValidationError([f"Invalid JSON in {preset_path}: {exc}"]) from exc

    errors = validate_vital_preset(
        data,
        role=role,
        preset_path=preset_path,
        allow_factory_casal_author=allow_factory_casal_author,
    )
    if errors:
        raise VitalValidationError(errors)

    if stamp_author:
        data["author"] = stamp_author
    return data
