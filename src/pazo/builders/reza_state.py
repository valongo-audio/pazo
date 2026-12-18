"""Pure-Python state builder and validator for Reza (.rezakit / <REZA> XML -> .vstpreset)."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from ..state_packers import pack_reza_vstpreset

REZA_STATE_VERSION = 1
REZA_VOICE_VERSION = 1
REZA_NUM_VOICES = 16
REZA_MAX_CHOKE_GROUP = 4

# Exact Kick A base frequencies (Hz) per Reza Model index (0=CLUB, 1=WARM, 2=PCM, 3=SNAP, 4=REZA),
# verified from drum-synth/library/engines/{club,warm,pcm,snap,reza}.xml.
KICK_A_BASE_FREQ_HZ: dict[int, float] = {
    0: 52.75,
    1: 47.7,
    2: 64.3,
    3: 55.0,
    4: 50.0,
}

PITCH_CLASS_MAP: dict[str, int] = {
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

# Exact 21 master parameter specs (name, min, max) matching drum-synth/Source/RezaParams.h.
MASTER_PARAM_SPECS: tuple[tuple[str, float, float], ...] = (
    ("master_glue", 0.0, 100.0),
    ("master_drive", 0.0, 100.0),
    ("master_drive_mode", 0.0, 2.0),
    ("master_transients", -100.0, 100.0),
    ("master_boom", 0.0, 100.0),
    ("master_tilt", -100.0, 100.0),
    ("master_mix", 0.0, 100.0),
    ("master_clip", 0.0, 1.0),
    ("master_vol", -60.0, 6.0),
    ("master_humanize", 0.0, 100.0),
    ("master_room_size", 0.0, 100.0),
    ("master_room_damp", 0.0, 100.0),
    ("master_room_hpf", 60.0, 1200.0),
    ("master_room_return", 0.0, 100.0),
    ("master_room_duck", 0.0, 100.0),
    ("master_snare_buzz", 0.0, 100.0),
    ("master_macro_decay", -100.0, 100.0),
    ("master_macro_tone", -100.0, 100.0),
    ("master_macro_punch", -100.0, 100.0),
    ("master_macro_tune", -12.0, 12.0),
    ("master_macro_tune_scope", 0.0, 1.0),
)

# Exact 50 voice parameter specs (name, min, max) matching drum-synth/Source/RezaParams.h.
VOICE_PARAM_SPECS: tuple[tuple[str, float, float], ...] = (
    ("tune", -12.0, 12.0),
    ("decay", 0.0, 100.0),
    ("tone", 0.0, 100.0),
    ("punch", 0.0, 100.0),
    ("drive", 0.0, 100.0),
    ("filter", -100.0, 100.0),
    ("vol", -60.0, 6.0),
    ("pan", -100.0, 100.0),
    ("mute", 0.0, 1.0),
    ("solo", 0.0, 1.0),
    ("sample_mix", 0.0, 100.0),
    ("sample_pitch", -24.0, 24.0),
    ("sample_start", 0.0, 90.0),
    ("sample_decay", 0.0, 100.0),
    ("humanize", 0.0, 100.0),
    ("gear_pitch_depth", 0.0, 200.0),
    ("gear_pitch_time", 25.0, 250.0),
    ("gear_body_noise", -100.0, 100.0),
    ("gear_vel_curve", -100.0, 100.0),
    ("room_send", 0.0, 100.0),
    ("sample_filter", -100.0, 100.0),
    ("sample_reverse", 0.0, 1.0),
    ("sample_phase_invert", 0.0, 1.0),
    ("sample_chromatic", 0.0, 1.0),
    ("sample_chromatic_range", 1.0, 24.0),
    ("eq_hpf", 20.0, 400.0),
    ("eq_low", -12.0, 12.0),
    ("eq_mid", -12.0, 12.0),
    ("eq_mid_freq", 250.0, 4500.0),
    ("eq_high", -12.0, 12.0),
    ("comp_thresh", -42.0, 0.0),
    ("comp_ratio", 1.5, 12.0),
    ("comp_makeup", 0.0, 12.0),
    ("comp_mode", 0.0, 1.0),
    ("sculpt_color_mode", 0.0, 3.0),
    ("sculpt_color_amt", 0.0, 100.0),
    ("sculpt_filt_mode", 0.0, 2.0),
    ("sculpt_filt_cutoff", 80.0, 16000.0),
    ("sculpt_filt_env", -100.0, 100.0),
    ("sculpt_filt_reso", 0.0, 100.0),
    ("sculpt_snap_amt", 0.0, 100.0),
    ("sculpt_snap_freq", 150.0, 1000.0),
    ("sculpt_excite_amt", 0.0, 100.0),
    ("sculpt_excite_focus", 500.0, 6000.0),
    ("syn_wave", 0.0, 2.0),
    ("syn_mod", 0.0, 3.0),
    ("syn_noise_filter", 0.0, 2.0),
    ("syn_noise_reso", 0.0, 100.0),
    ("syn_noise_gate", 0.0, 1.0),
    ("model", 0.0, 4.0),
)


class RezaValidationError(ValueError):
    """Raised when a <REZA> XML kit fails validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid Reza kit XML ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


@dataclass(frozen=True)
class RezaBuildOptions:
    kit_key: str | None = None
    tune_scope: str = "tonal"  # "tonal" (1) or "all" (0)
    kit_name: str | None = None
    midi_channel: int | None = None


def _escape_xml_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _format_float(val: float) -> str:
    if abs(val) < 1e-6:
        val = 0.0
    if abs(val - round(val)) < 1e-5:
        return str(int(round(val)))
    return f"{val:.4f}".rstrip("0").rstrip(".")


def compute_macro_tune_for_key(kick_model: int, kick_tune_st: float, target_pitch_class: int) -> float:
    """Compute the Global Tune semitone offset in [-12, +12] that tunes Kick A to target_pitch_class."""
    # Matches Reza's computeMacroTuneForKey().
    base_hz = KICK_A_BASE_FREQ_HZ.get(kick_model, KICK_A_BASE_FREQ_HZ[0])
    kick_hz = base_hz * (2.0 ** (kick_tune_st / 12.0))
    kick_midi = 69.0 + 12.0 * math.log2(max(8.0, kick_hz) / 440.0)
    current_pc = ((kick_midi % 12.0) + 12.0) % 12.0
    target_pc = max(0, min(11, int(target_pitch_class)))
    delta = float(target_pc) - current_pc
    while delta > 6.0:
        delta -= 12.0
    while delta < -6.0:
        delta += 12.0
    rounded = math.floor(delta * 10.0 + 0.5) * 0.1 if delta >= 0 else -math.floor(-delta * 10.0 + 0.5) * 0.1
    return max(-12.0, min(12.0, rounded))


def _parse_int_attr(elem: ET.Element, name: str, lo: int, hi: int, where: str, errors: list[str]) -> int | None:
    raw = elem.attrib.get(name)
    if raw is None:
        errors.append(f"{where}: missing required integer attribute '{name}'")
        return None
    try:
        v = int(raw)
    except ValueError:
        errors.append(f"{where}: attribute '{name}' must be integer, got {raw!r}")
        return None
    if not (lo <= v <= hi):
        errors.append(f"{where}: attribute '{name}' out of range [{lo}, {hi}], got {v}")
        return None
    return v


def _parse_float_attr(elem: ET.Element, name: str, lo: float, hi: float, where: str, errors: list[str]) -> float | None:
    raw = elem.attrib.get(name)
    if raw is None:
        errors.append(f"{where}: missing required float attribute '{name}'")
        return None
    try:
        v = float(raw)
    except ValueError:
        errors.append(f"{where}: attribute '{name}' must be a number, got {raw!r}")
        return None
    if not math.isfinite(v) or v < lo - 1e-5 or v > hi + 1e-5:
        errors.append(f"{where}: attribute '{name}' out of range [{lo}, {hi}], got {v}")
        return None
    return v


def validate_reza_xml(xml_text: str) -> list[str]:
    """Validate a <REZA version="1"> XML document; returns a list of errors (empty = valid)."""
    errors: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [f"Malformed XML: {exc}"]

    if root.tag != "REZA":
        errors.append(f"Root tag must be <REZA>, got <{root.tag}>")
        return errors

    _parse_int_attr(root, "version", REZA_STATE_VERSION, REZA_STATE_VERSION, "<REZA>", errors)

    seen_global = False
    seen_master = False
    seen_ccmap = False
    seen_voices: set[int] = set()

    for child in root:
        if child.tag == "GLOBAL":
            if seen_global:
                errors.append("Duplicate <GLOBAL> element")
            seen_global = True
            _parse_int_attr(child, "midiChannel", 0, 16, "<GLOBAL>", errors)
            if "kitName" not in child.attrib:
                errors.append("<GLOBAL>: missing required attribute 'kitName'")
            _parse_int_attr(child, "ccvoice", 0, REZA_NUM_VOICES - 1, "<GLOBAL>", errors)
        elif child.tag == "MASTER":
            if seen_master:
                errors.append("Duplicate <MASTER> element")
            seen_master = True
            for pname, lo, hi in MASTER_PARAM_SPECS:
                _parse_float_attr(child, pname, lo, hi, "<MASTER>", errors)
        elif child.tag == "CCMAP":
            if seen_ccmap:
                errors.append("Duplicate <CCMAP> element")
            seen_ccmap = True
            for cc_el in child:
                if cc_el.tag != "CC":
                    errors.append(f"<CCMAP>: unexpected child <{cc_el.tag}>")
                    continue
                _parse_int_attr(cc_el, "cc", 0, 127, "<CC>", errors)
                _parse_int_attr(cc_el, "param", 0, 0x7FFF, "<CC>", errors)
                if cc_el.attrib.get("kind") not in ("v", "m"):
                    errors.append(f"<CC>: 'kind' must be 'v' or 'm', got {cc_el.attrib.get('kind')!r}")
        elif child.tag == "VOICE":
            idx = _parse_int_attr(child, "index", 0, REZA_NUM_VOICES - 1, "<VOICE>", errors)
            where = f"<VOICE index={idx}>"
            if idx is not None:
                if idx in seen_voices:
                    errors.append(f"Duplicate voice index {idx}")
                seen_voices.add(idx)
            _parse_int_attr(child, "midiNote", 0, 127, where, errors)
            _parse_int_attr(child, "chokeGroup", 0, REZA_MAX_CHOKE_GROUP, where, errors)
            _parse_int_attr(child, "outputBus", 0, REZA_NUM_VOICES, where, errors)
            for pname, lo, hi in VOICE_PARAM_SPECS:
                _parse_float_attr(child, pname, lo, hi, where, errors)
        else:
            errors.append(f"Unexpected child element <{child.tag}> under <REZA>")

    if not seen_global:
        errors.append("Missing required <GLOBAL> element")
    if not seen_master:
        errors.append("Missing required <MASTER> element")
    missing_voices = sorted(set(range(REZA_NUM_VOICES)) - seen_voices)
    if missing_voices:
        errors.append(f"Missing <VOICE> index(es): {missing_voices}")

    return errors


_VOICE_PARAM_RANGES: dict[str, tuple[float, float]] = {
    name: (lo, hi) for name, lo, hi in VOICE_PARAM_SPECS
}

_REZA_VOICE_SECTION_PARAMS: dict[str, tuple[str, ...]] = {
    "SYNTH": (
        "model",
        "tune",
        "decay",
        "tone",
        "punch",
        "drive",
        "filter",
        "syn_wave",
        "syn_mod",
        "syn_noise_filter",
        "syn_noise_reso",
        "syn_noise_gate",
    ),
    "GEAR": (
        "humanize",
        "gear_pitch_depth",
        "gear_pitch_time",
        "gear_body_noise",
        "gear_vel_curve",
    ),
    "SCULPT": (
        "sculpt_color_mode",
        "sculpt_color_amt",
        "sculpt_filt_mode",
        "sculpt_filt_cutoff",
        "sculpt_filt_env",
        "sculpt_filt_reso",
        "sculpt_snap_amt",
        "sculpt_snap_freq",
        "sculpt_excite_amt",
        "sculpt_excite_focus",
    ),
    "SAMPLE": (
        "sample_mix",
        "sample_pitch",
        "sample_start",
        "sample_decay",
        "sample_filter",
        "sample_reverse",
        "sample_phase_invert",
        "sample_chromatic",
        "sample_chromatic_range",
    ),
}

_REZA_VOICE_FORBIDDEN_ATTRS: frozenset[str] = frozenset(
    {
        "midiNote",
        "chokeGroup",
        "outputBus",
        "vol",
        "pan",
        "mute",
        "solo",
        "room_send",
        "eq_hpf",
        "eq_low",
        "eq_mid",
        "eq_mid_freq",
        "eq_high",
        "comp_thresh",
        "comp_ratio",
        "comp_makeup",
        "comp_mode",
    }
)


def validate_reza_voice_xml(xml_text: str) -> list[str]:
    """Validate a <REZA_VOICE version="1"> single-voice preset XML; returns a list of errors."""
    errors: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [f"Malformed XML: {exc}"]

    if root.tag != "REZA_VOICE":
        return [f"Root tag must be <REZA_VOICE>, got <{root.tag}>"]

    _parse_int_attr(root, "version", REZA_VOICE_VERSION, REZA_VOICE_VERSION, "<REZA_VOICE>", errors)
    if not root.attrib.get("name", "").strip():
        errors.append("<REZA_VOICE>: missing non-empty required attribute 'name'")
    if "sourceVoice" in root.attrib:
        _parse_int_attr(root, "sourceVoice", 0, REZA_NUM_VOICES - 1, "<REZA_VOICE>", errors)

    seen_sections: set[str] = set()
    for child in root:
        tag = child.tag
        if tag not in _REZA_VOICE_SECTION_PARAMS:
            errors.append(f"Unexpected child element <{tag}> under <REZA_VOICE>")
            continue
        if tag in seen_sections:
            errors.append(f"Duplicate <{tag}> element under <REZA_VOICE>")
        seen_sections.add(tag)

        where = f"<{tag}>"
        for attr in child.attrib:
            if attr in _REZA_VOICE_FORBIDDEN_ATTRS:
                errors.append(f"{where}: forbidden mixer/routing attribute '{attr}' in <REZA_VOICE>")
        if tag == "SAMPLE" and "samplePath" not in child.attrib:
            errors.append("<SAMPLE>: missing required attribute 'samplePath'")
        for pname in _REZA_VOICE_SECTION_PARAMS[tag]:
            lo, hi = _VOICE_PARAM_RANGES[pname]
            _parse_float_attr(child, pname, lo, hi, where, errors)

    missing_sections = [sec for sec in _REZA_VOICE_SECTION_PARAMS if sec not in seen_sections]
    if missing_sections:
        errors.append(f"<REZA_VOICE>: missing required child element(s): {missing_sections}")

    return errors


def build_reza_state_xml(
    kit_source: str | Path,
    options: RezaBuildOptions | None = None,
) -> str:
    """Load, validate, apply optional Kit Key / metadata overrides, and emit canonical <REZA version="1"> XML."""
    opts = options or RezaBuildOptions()
    if isinstance(kit_source, Path) or (isinstance(kit_source, str) and not kit_source.lstrip().startswith("<")):
        p = Path(kit_source).expanduser()
        if not p.is_file():
            raise RezaValidationError([f"Reza kit file not found: {p}"])
        xml_text = p.read_text(encoding="utf-8")
    else:
        xml_text = kit_source

    errors = validate_reza_xml(xml_text)
    if errors:
        raise RezaValidationError(errors)

    root = ET.fromstring(xml_text)
    global_el = root.find("GLOBAL")
    master_el = root.find("MASTER")
    ccmap_el = root.find("CCMAP")
    assert global_el is not None and master_el is not None

    voices: dict[int, ET.Element] = {}
    for v_el in root.findall("VOICE"):
        voices[int(v_el.attrib["index"])] = v_el

    midi_channel = int(global_el.attrib["midiChannel"])
    if opts.midi_channel is not None:
        if not (0 <= opts.midi_channel <= 16):
            raise RezaValidationError([f"midi_channel must be 0..16, got {opts.midi_channel}"])
        midi_channel = opts.midi_channel

    kit_name = opts.kit_name if opts.kit_name is not None else global_el.attrib["kitName"]
    ccvoice = int(global_el.attrib["ccvoice"])

    master_vals: dict[str, float] = {
        pname: float(master_el.attrib[pname]) for pname, _, _ in MASTER_PARAM_SPECS
    }

    if opts.kit_key is not None:
        norm_key = opts.kit_key.strip()
        norm_key = norm_key[0].upper() + norm_key[1:] if norm_key else ""
        if norm_key not in PITCH_CLASS_MAP:
            raise RezaValidationError([f"Unknown Kit Key pitch class: {opts.kit_key!r}"])
        kick_el = voices[0]
        kick_model = int(round(float(kick_el.attrib["model"])))
        kick_tune = float(kick_el.attrib["tune"])
        macro_tune = compute_macro_tune_for_key(kick_model, kick_tune, PITCH_CLASS_MAP[norm_key])
        master_vals["master_macro_tune"] = macro_tune
        scope_lower = opts.tune_scope.strip().lower()
        if scope_lower not in ("tonal", "all"):
            raise RezaValidationError([f"tune_scope must be 'tonal' or 'all', got {opts.tune_scope!r}"])
        master_vals["master_macro_tune_scope"] = 1.0 if scope_lower == "tonal" else 0.0

    lines: list[str] = [f'<REZA version="{REZA_STATE_VERSION}">']
    lines.append(
        f'  <GLOBAL midiChannel="{midi_channel}" kitName="{_escape_xml_attr(kit_name)}" ccvoice="{ccvoice}"/>'
    )

    if ccmap_el is not None:
        cc_children = list(ccmap_el)
        if cc_children:
            lines.append("  <CCMAP>")
            for cc_el in cc_children:
                lines.append(
                    f'    <CC cc="{int(cc_el.attrib["cc"])}" kind="{cc_el.attrib["kind"]}" '
                    f'param="{int(cc_el.attrib["param"])}"/>'
                )
            lines.append("  </CCMAP>")

    master_attrs = " ".join(f'{pname}="{_format_float(master_vals[pname])}"' for pname, _, _ in MASTER_PARAM_SPECS)
    lines.append(f"  <MASTER {master_attrs}/>")

    for idx in range(REZA_NUM_VOICES):
        v_el = voices[idx]
        sample_path = _escape_xml_attr(v_el.attrib.get("samplePath", ""))
        header = (
            f'index="{idx}" midiNote="{int(v_el.attrib["midiNote"])}" '
            f'chokeGroup="{int(v_el.attrib["chokeGroup"])}" '
            f'outputBus="{int(v_el.attrib["outputBus"])}" '
            f'samplePath="{sample_path}"'
        )
        v_attrs = " ".join(
            f'{pname}="{_format_float(float(v_el.attrib[pname]))}"' for pname, _, _ in VOICE_PARAM_SPECS
        )
        lines.append(f"  <VOICE {header} {v_attrs}/>")

    lines.append("</REZA>\n")
    return "\n".join(lines)


def build_reza_vstpreset(
    kit_source: str | Path,
    options: RezaBuildOptions | None = None,
) -> tuple[str, bytes]:
    """Return (xml_text, vstpreset_bytes) for a Reza kit."""
    xml_text = build_reza_state_xml(kit_source, options)
    return xml_text, pack_reza_vstpreset(xml_text)
