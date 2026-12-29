"""Pure-Python validator and packer for Surge XT presets (.fxp / <patch> XML -> .clap-preset / .vstpreset).

The contract is deliberately small so the sound itself stays the author's choice.
It only enforces integration:
- author == "Valongo Audio", zero third-party synth/brand names in metadata or filename
- MPE disabled (mpeEnabled == 0), pitch bend range == ±2 semitones
- active Mod Wheel / CC 1 (source=6) and CC 74 (Macro 3 via customcontrol_map, or Timbre) routings
- Macros 1-4 named (free names), resting at 0.0 and actively wired; Macros 5-8 wired whenever named
- opens on Scene A with at least one sound source (oscillator, noise or ring modulator)
- chords/pad polyphonic
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ..state_packers import (
    SURGE_WT_SLOTS,
    inspect_surge_wt,
    pack_surge_clap_preset,
    unpack_surge_fxp_full,
)
from .vital_state import BRAND_RE, ROLE_ALIASES

TOL = 1e-4
MOD_EPS = 1e-4

# Verified Surge XT 1.3.4 modsources enum indices
MOD_SOURCE_VELOCITY = 1
MOD_SOURCE_KEYTRACK = 2
MOD_SOURCE_PITCHBEND = 5
MOD_SOURCE_MODWHEEL = 6
MOD_SOURCE_MACRO_1 = 7
MOD_SOURCE_MACRO_2 = 8
MOD_SOURCE_MACRO_3 = 9
MOD_SOURCE_MACRO_4 = 10
MOD_SOURCE_MACRO_5 = 11
MOD_SOURCE_MACRO_6 = 12
MOD_SOURCE_MACRO_7 = 13
MOD_SOURCE_MACRO_8 = 14
MOD_SOURCE_AMP_EG = 15
MOD_SOURCE_FILTER_EG = 16
MOD_SOURCE_VOICE_LFO_1 = 17
MOD_SOURCE_VOICE_LFO_2 = 18
MOD_SOURCE_VOICE_LFO_3 = 19
MOD_SOURCE_SCENE_LFO_1 = 23
MOD_SOURCE_TIMBRE = 29

# Surge XT 1.3.4 per-voice modulation sources whose scene[s].modsources[src] slot is NULL:
# routing any of these onto a global/FX parameter (anything outside a_* / b_*) makes
# SurgeSynthesizer::processControl() dereference nullptr (SIGSEGV) during audio render,
# even when muted. Verified empirically on Surge XT 1.3.4 AU across sources 1..40.
VOICE_ONLY_MOD_SOURCES: frozenset[int] = frozenset(
    {
        1,   # ms_velocity
        2,   # ms_keytrack
        3,   # ms_polyaftertouch
        15,  # ms_ampeg
        16,  # ms_filtereg
        17,  # ms_lfo1
        18,  # ms_lfo2
        19,  # ms_lfo3
        20,  # ms_lfo4
        21,  # ms_lfo5
        22,  # ms_lfo6
        29,  # ms_timbre
        30,  # ms_releasevelocity
    }
)


def is_surge_scene_param(tag: str) -> bool:
    """Return True if a Surge XT XML parameter tag belongs to Scene A or Scene B."""
    return tag.startswith(("a_", "b_"))


def find_unsafe_global_modulations(root: ET.Element) -> list[dict[str, Any]]:
    """Return any modrouting (including muted ones) that routes a voice-only source to a global/FX param."""
    params = root.find("parameters")
    if params is None:
        return []
    unsafe: list[dict[str, Any]] = []
    for p_el in params:
        if is_surge_scene_param(p_el.tag):
            continue
        for mod in p_el.findall("modrouting"):
            src = _parse_int(mod.get("source"))
            if src is not None and src in VOICE_ONLY_MOD_SOURCES:
                unsafe.append({"source": src, "destination": p_el.tag})
    return unsafe

# Standardized Macro Front Panel (indices 0..3 in <customcontroller>)
# Macros 1-4 are required (free names, chosen per sound); Macro 3 receives CC 74.
SURGE_MACRO_SLOTS: tuple[tuple[int, str, int], ...] = (
    (0, "Energy", MOD_SOURCE_MACRO_1),
    (1, "Motion", MOD_SOURCE_MACRO_2),
    (2, "Character", MOD_SOURCE_MACRO_3),
    (3, "Texture", MOD_SOURCE_MACRO_4),
)

# Per-role rules are functional only: roles that play stacked notes must be polyphonic.
# playmode: 0=Poly, 1=Mono, 2=Mono ST, 3=Mono FP, 4=Mono ST+FP, 5=Latch
SURGE_ROLE_CONTRACT: dict[str, dict[str, Any]] = {
    "bass": {"poly_required": False},
    "melody": {"poly_required": False},
    "arpeggio": {"poly_required": False},
    "chords": {"poly_required": True},
    "pad": {"poly_required": True},
}
MIN_POLY_VOICES = 4


class SurgeValidationError(ValueError):
    """Raised when a Surge XT preset violates the Casal <-> Surge XT contract."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid Surge XT preset ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


def normalize_surge_role(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    return ROLE_ALIASES.get(raw.strip().lower())


def infer_surge_role(xml_or_root: str | ET.Element, path: Path | None = None) -> str | None:
    if isinstance(xml_or_root, ET.Element):
        root = xml_or_root
    else:
        try:
            root = ET.fromstring(xml_or_root)
        except ET.ParseError:
            root = None
    if path is not None:
        for anc in (path.parent, path.parent.parent):
            mapped = ROLE_ALIASES.get(anc.name.strip().lower())
            if mapped:
                return mapped
    if root is not None:
        meta = root.find("meta")
        if meta is not None:
            category = (meta.get("category") or "").strip().lower()
            for token in category.replace("/", " ").replace("-", " ").split():
                mapped = ROLE_ALIASES.get(token)
                if mapped:
                    return mapped
    return None


def _parse_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _parse_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(round(float(raw)))
    except ValueError:
        return None


def _param_el(params: ET.Element, tag: str) -> ET.Element | None:
    return params.find(tag)


def _param_int(params: ET.Element, tag: str, default: int | None = None) -> int | None:
    el = params.find(tag)
    if el is None:
        return default
    val = _parse_int(el.get("value"))
    return val if val is not None else default


def extract_surge_modulations(root: ET.Element) -> list[dict[str, Any]]:
    """Return active (unmuted, non-zero depth) modrouting entries from <parameters>."""
    params = root.find("parameters")
    if params is None:
        return []
    active: list[dict[str, Any]] = []
    for p_el in params:
        for mod in p_el.findall("modrouting"):
            src = _parse_int(mod.get("source"))
            depth = _parse_float(mod.get("depth"))
            muted = _parse_int(mod.get("muted")) or 0
            src_idx = _parse_int(mod.get("source_index")) or 0
            if src is None or depth is None:
                continue
            if muted == 0 and abs(depth) > MOD_EPS:
                active.append(
                    {
                        "source": src,
                        "destination": p_el.tag,
                        "depth": depth,
                        "source_index": src_idx,
                    }
                )
    return active


def load_surge_fxp_parts(source: str | Path | bytes) -> tuple[str, dict[int, bytes], Path | None]:
    """Load (xml_text, {slot_index: wt_bytes}, preset_path) from an .fxp path, bytes, or XML string."""
    preset_path: Path | None = None
    if isinstance(source, Path):
        preset_path = source
        raw = source.read_bytes()
        if raw.startswith(b"CcnK"):
            xml_text, wavetables = unpack_surge_fxp_full(raw)
            return xml_text, wavetables, preset_path
        return raw.decode("utf-8"), {}, preset_path
    if isinstance(source, bytes):
        if source.startswith(b"CcnK"):
            xml_text, wavetables = unpack_surge_fxp_full(source)
            return xml_text, wavetables, None
        return source.decode("utf-8"), {}, None
    if isinstance(source, str):
        stripped = source.lstrip()
        if stripped.startswith("<"):
            return source, {}, None
        p = Path(source).expanduser()
        preset_path = p
        raw = p.read_bytes()
        if raw.startswith(b"CcnK"):
            xml_text, wavetables = unpack_surge_fxp_full(raw)
            return xml_text, wavetables, preset_path
        return raw.decode("utf-8"), {}, preset_path
    raise TypeError(f"Unsupported Surge XT preset source type: {type(source).__name__}")


def load_surge_xml(source: str | Path | bytes) -> tuple[str, Path | None]:
    """Load Surge XT <patch> XML from an .fxp path, raw .fxp bytes, or XML string."""
    xml_text, _, preset_path = load_surge_fxp_parts(source)
    return xml_text, preset_path


def validate_surge_patch(
    xml_or_root: str | ET.Element,
    *,
    role: str | None = None,
    preset_path: Path | None = None,
    wavetables: dict[int, bytes] | None = None,
) -> list[str]:
    """Validate a Surge XT <patch> XML document (and optional embedded .wt chunks) against the contract."""
    errors: list[str] = []
    if isinstance(xml_or_root, ET.Element):
        root = xml_or_root
    else:
        try:
            root = ET.fromstring(xml_or_root)
        except ET.ParseError as exc:
            return [f"Invalid Surge XT XML: {exc}"]

    if root.tag != "patch":
        return [f"Surge XT XML root must be <patch>, got <{root.tag}>"]

    meta = root.find("meta")
    if meta is None:
        errors.append("Missing required <meta> element")
    else:
        name = (meta.get("name") or "").strip()
        author = (meta.get("author") or "").strip()
        if not name:
            errors.append("<meta name=...> must be non-empty")
        if author != "Valongo Audio":
            errors.append(f"<meta author=...> must be 'Valongo Audio', got {author!r}")
        for attr in ("name", "author", "category", "comment"):
            val = meta.get(attr) or ""
            match = BRAND_RE.search(val)
            if match:
                errors.append(f"Third-party brand name {match.group(0)!r} found in <meta {attr}=...>")

    if preset_path is not None:
        match = BRAND_RE.search(preset_path.name)
        if match:
            errors.append(f"Third-party brand name {match.group(0)!r} found in filename {preset_path.name!r}")

    extra_osc = root.find("extraoscdata")
    if extra_osc is not None:
        for child in extra_osc:
            wt_name = (child.get("wavetable_display_name") or "").strip()
            if wt_name:
                match = BRAND_RE.search(wt_name)
                if match:
                    errors.append(
                        f"Third-party brand name {match.group(0)!r} found in wavetable_display_name {wt_name!r}"
                    )

    if wavetables:
        for slot, blob in wavetables.items():
            if not (0 <= int(slot) < SURGE_WT_SLOTS):
                errors.append(f"Invalid embedded wavetable slot index {slot!r} (expected 0..{SURGE_WT_SLOTS - 1})")
                continue
            try:
                inspect_surge_wt(blob)
            except ValueError as exc:
                errors.append(f"Invalid embedded wavetable in slot {slot}: {exc}")

    params = root.find("parameters")
    if params is None:
        errors.append("Missing required <parameters> element")
        return errors

    # MPE disabled (zero-config Channel 1 MIDI)
    daw_extra = root.find("dawExtraState")
    if daw_extra is not None:
        mpe_el = daw_extra.find("mpeEnabled")
        if mpe_el is not None:
            mpe_val = _parse_int(mpe_el.get("v"))
            if mpe_val != 0:
                errors.append(f"dawExtraState/mpeEnabled must be 0, got {mpe_val!r}")

    # Pitch bend range ±2 semitones
    pb_up = _param_int(params, "a_pbrange_up")
    pb_dn = _param_int(params, "a_pbrange_dn")
    if pb_up != 2 or pb_dn != 2:
        errors.append(f"Pitch bend range must be ±2 st (a_pbrange_up=2, a_pbrange_dn=2), got +{pb_up}/-{pb_dn}")

    # Clean UI opening state: Scene A active
    scene_active = _param_int(params, "scene_active", 0)
    if scene_active != 0:
        errors.append(f"scene_active must be 0 (Scene A focused for clean UI), got {scene_active!r}")

    # Sound source: any unmuted oscillator, noise or ring modulator in Scene A
    sources = [f"o{i}" for i in (1, 2, 3)] + ["noise", "ring12", "ring23"]
    if not any((_param_int(params, f"a_mute_{src}", 1) or 0) == 0 for src in sources):
        errors.append("No active Scene A sound source (unmute an oscillator, the noise generator or a ring modulator)")

    # Surge XT crashes (SIGSEGV in SurgeSynthesizer::processControl) if a voice-only
    # modsource targets a global/FX parameter (anything outside a_* / b_*).
    for bad in find_unsafe_global_modulations(root):
        dst = bad["destination"]
        src = bad["source"]
        hint = " Use 'scene_volume' ('a_volume') instead of global 'volume'." if dst == "volume" else ""
        errors.append(
            f"Voice-only modulation source={src} cannot target global parameter {dst!r} "
            f"(crashes Surge XT AU/DSP). Route voice sources to Scene A/B (a_*/b_*) parameters, "
            f"or use a global/scene source (mod_wheel, macro1..8, slfo1).{hint}"
        )

    # Modulations: CC 1 and CC 74 must do something; what they do is free.
    active_mods = extract_surge_modulations(root)
    by_source: dict[int, list[dict[str, Any]]] = {}
    for m in active_mods:
        by_source.setdefault(int(m["source"]), []).append(m)

    if not by_source.get(MOD_SOURCE_MODWHEEL):
        errors.append("Missing active Mod Wheel / CC 1 (source=6) modulation (Casal's intensity lane)")

    cc74_mapped_sources: list[int] = []
    if daw_extra is not None:
        ccm = daw_extra.find("customcontrol_map")
        if ccm is not None:
            for c_el in ccm.findall("c"):
                p_idx = _parse_int(c_el.get("p"))
                cc_num = _parse_int(c_el.get("v"))
                if p_idx is not None and 0 <= p_idx <= 7 and cc_num == 74:
                    cc74_mapped_sources.append(MOD_SOURCE_MACRO_1 + p_idx)
    has_cc74_macro = any(bool(by_source.get(src)) for src in cc74_mapped_sources)
    if not (has_cc74_macro or by_source.get(MOD_SOURCE_TIMBRE)):
        errors.append(
            "Missing active CC 74 routing (Casal's character lane): give Macro 3 (mapped to CC 74) a modulation target"
        )

    # Standardized UI Macro Front Panel (<customcontroller>)
    cc_el = root.find("customcontroller")
    if cc_el is None:
        errors.append("Missing <customcontroller> element for Macro Front Panel")
    else:
        entries: dict[int, ET.Element] = {}
        for entry in cc_el.findall("entry"):
            idx = _parse_int(entry.get("i"))
            if idx is not None:
                entries[idx] = entry

        for idx, _default_label, mod_src in SURGE_MACRO_SLOTS:
            entry = entries.get(idx)
            if entry is None:
                errors.append(f"Missing Macro {idx + 1} (<customcontroller><entry i='{idx}'/>)")
                continue
            label = (entry.get("label") or "").strip()
            if not label or label == "-":
                errors.append(f"Macro {idx + 1} needs a name (free choice), got {label!r}")
            val = _parse_float(entry.get("v"))
            if val is None or abs(val) > TOL:
                errors.append(f"Macro {idx + 1} ({label}) resting value must be 0.0, got {entry.get('v')!r}")
            if not by_source.get(mod_src):
                errors.append(f"Macro {idx + 1} ({label}, source={mod_src}) has no active modulation")

        # Optional Macros 5-8: must rest at 0.0 and, if named, must have active modulations
        for idx in range(4, 8):
            entry = entries.get(idx)
            if entry is None:
                continue
            val = _parse_float(entry.get("v"))
            if val is not None and abs(val) > TOL:
                errors.append(f"Macro {idx + 1} resting value must be 0.0, got {entry.get('v')!r}")
            label = (entry.get("label") or "").strip()
            if label and label != "-":
                mod_src = MOD_SOURCE_MACRO_1 + idx
                if not by_source.get(mod_src):
                    errors.append(
                        f"Macro {idx + 1} is labeled {label!r} but has no active modulation (source={mod_src})"
                    )

    # Role-specific contract checks
    resolved_role = normalize_surge_role(role) if role is not None else infer_surge_role(root, preset_path)
    if role is not None and resolved_role is None:
        errors.append(f"Unknown Surge XT role {role!r} (expected bass, chords, arpeggio, melody, or pad)")
    if resolved_role is not None:
        spec = SURGE_ROLE_CONTRACT[resolved_role]
        if spec["poly_required"]:
            playmode = _param_int(params, "a_polymode")
            polylimit = _param_int(params, "polylimit")
            if playmode != 0:
                errors.append(f"Role '{resolved_role}' plays stacked notes: a_polymode must be 0 (Poly), got {playmode!r}")
            if polylimit is None or polylimit < MIN_POLY_VOICES:
                errors.append(f"Role '{resolved_role}' plays stacked notes: polylimit must be >= {MIN_POLY_VOICES}, got {polylimit!r}")

    return errors


def build_surge_clap_preset(
    source: str | Path | bytes,
    *,
    role: str | None = None,
    stamp_author: str | None = "Valongo Audio",
) -> tuple[str, bytes]:
    """Load, validate, and pack a Surge XT preset (.fxp or XML, preserving embedded .wt) into a .clap-preset blob."""
    final_xml, wavetables = _prepare_surge_patch(source, role=role, stamp_author=stamp_author)
    return final_xml, pack_surge_clap_preset(final_xml, wavetables=wavetables or None)


def _prepare_surge_patch(
    source: str | Path | bytes,
    *,
    role: str | None,
    stamp_author: str | None,
) -> tuple[str, dict[int, bytes]]:
    xml_text, wavetables, preset_path = load_surge_fxp_parts(source)
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SurgeValidationError([f"Invalid Surge XT XML: {exc}"]) from exc

    if stamp_author is not None:
        meta = root.find("meta")
        if meta is not None:
            meta.set("author", stamp_author)

    errors = validate_surge_patch(root, role=role, preset_path=preset_path, wavetables=wavetables)
    if errors:
        raise SurgeValidationError(errors)

    final_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + ET.tostring(
        root, encoding="unicode"
    )
    return final_xml, wavetables
