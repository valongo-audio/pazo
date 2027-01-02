"""Pure-Python validator and packer for Surge XT presets (.fxp / <patch> XML -> .clap-preset / .vstpreset).

Errors are for what cannot work, so the sound itself stays the author's choice:
- author == "Valongo Audio", zero third-party synth/brand names in metadata or filename
- MPE disabled (mpeEnabled == 0): Casal plays one channel
- at least one sound source (oscillator, noise or ring modulator) in a scene that plays
- no voice modulation source on a global parameter (crashes Surge XT)

`surge_preset_warnings` says the rest, which may be the design's choice: a controller lane that moves
nothing, a macro without name or target, a pitch bend range other than 2, too few voices for chords.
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
    pack_surge_sub3,
    unpack_surge_fxp_parts,
)
from .vital_state import (
    BRAND_RE,
    ROLE_ALIASES,
    STACKED_ROLES,
    STACKED_VOICES,
    bend_range_warning,
    lane_warning,
    macro_warnings,
)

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

SURGE_ROLES = ("arpeggio", "bass", "chords", "melody", "pad")
_SOURCES = ("o1", "o2", "o3", "noise", "ring12", "ring23")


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


def playing_scenes(params: ET.Element) -> tuple[str, ...]:
    """Scenes that sound: the active one in Single mode (0), both in Key Split, Dual and Channel Split."""
    if _param_int(params, "scenemode", 0):
        return ("a", "b")
    return ("b",) if _param_int(params, "scene_active", 0) else ("a",)


def surge_preset_warnings(root: ET.Element, *, role: str | None = None, preset_path: Path | None = None) -> list[str]:
    """What a valid patch leaves out or needs from the Casal track. Each may be the design's choice."""
    params = root.find("parameters")
    if params is None:
        return []
    sources = {int(m["source"]) for m in extract_surge_modulations(root)}
    cc_map = {
        _parse_int(c.get("p")): _parse_int(c.get("v")) for c in root.findall("dawExtraState/customcontrol_map/c")
    }
    warnings = []
    if MOD_SOURCE_MODWHEEL not in sources:
        warnings.append(lane_warning(1, "mod_wheel"))
    if not any(cc == 74 and macro is not None and MOD_SOURCE_MACRO_1 + macro in sources for macro, cc in cc_map.items()):
        warnings.append(lane_warning(74, "macro3"))
    for scene in playing_scenes(params):
        text = bend_range_warning(_param_int(params, f"{scene}_pbrange_up", 2), _param_int(params, f"{scene}_pbrange_dn", 2))
        if text and text not in warnings:
            warnings.append(text)
    labels = {_parse_int(entry.get("i")): entry.get("label") for entry in root.findall("customcontroller/entry")}
    warnings += macro_warnings([(i + 1, labels.get(i), MOD_SOURCE_MACRO_1 + i in sources) for i in range(8)])
    resolved = normalize_surge_role(role) if role else infer_surge_role(root, preset_path)
    if resolved in STACKED_ROLES:
        voices = _param_int(params, "polylimit", 16) or 0
        if all(_param_int(params, f"{scene}_polymode", 0) for scene in playing_scenes(params)):
            warnings.append(f"Role {resolved!r} gets stacked notes, and a mono play mode plays one at a time")
        elif voices < STACKED_VOICES:
            warnings.append(f"Role {resolved!r} gets stacked notes, and polylimit {voices} plays only {voices} at a time")
    return warnings + surge_modulation_warnings(root)


def surge_modulation_warnings(root: ET.Element) -> list[str]:
    """Point out routed ordinary LFOs whose base magnitude is zero."""
    params = root.find("parameters")
    if params is None:
        return []
    warnings = set()
    for route in extract_surge_modulations(root):
        source = route["source"]
        if not MOD_SOURCE_VOICE_LFO_1 <= source < MOD_SOURCE_SCENE_LFO_1 + 6:
            continue
        index = source - MOD_SOURCE_VOICE_LFO_1
        scene = "b" if route["destination"].startswith("b_") else "a"
        magnitude = params.find(f"{scene}_lfo{index}_magnitude")
        # Formula outputs do not necessarily use the ordinary LFO magnitude.
        if magnitude is None or _param_int(params, f"{scene}_lfo{index}_shape") == 9:
            continue
        if _parse_float(magnitude.get("value")) == 0:
            label = f"LFO {index + 1}" if index < 6 else f"Scene LFO {index - 5}"
            warnings.add(f"Scene {scene.upper()} {label} has an active route but base magnitude is zero; check magnitude or its modulation.")
    return sorted(warnings)


def load_surge_fxp_parts(source: str | Path | bytes) -> tuple[str, dict[int, bytes], Path | None]:
    """Load (xml_text, {slot_index: wt_bytes}, preset_path) from an .fxp path, bytes, or XML string."""
    xml_text, wavetables, _, path = _load_surge_fxp_full(source)
    return xml_text, wavetables, path


def _load_surge_fxp_full(source: str | Path | bytes) -> tuple[str, dict[int, bytes], bytes, Path | None]:
    if isinstance(source, str) and source.lstrip().startswith("<"):
        return source, {}, b"", None
    path: Path | None = None
    if isinstance(source, (str, Path)):
        path = Path(source).expanduser()
        raw = path.read_bytes()
    elif isinstance(source, bytes):
        raw = source
    else:
        raise TypeError(f"Unsupported Surge XT preset source type: {type(source).__name__}")
    if raw.startswith(b"CcnK"):
        xml, wavetables, trailing = unpack_surge_fxp_parts(raw)
        return xml, wavetables, trailing, path
    return raw.decode("utf-8"), {}, b"", path


def load_surge_fxp_payload(path: str | Path) -> tuple[str, dict[int, bytes], bytes]:
    """Load a preset for mutation or rendering, retaining native FX and snapshot data."""
    xml, wavetables, trailing, _ = _load_surge_fxp_full(path)
    return xml, wavetables, trailing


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

    scenes = playing_scenes(params)
    if not any((_param_int(params, f"{scene}_mute_{src}", 1) or 0) == 0 for scene in scenes for src in _SOURCES):
        names = " or ".join(f"Scene {scene.upper()}" for scene in scenes)
        errors.append(f"No active sound source in {names} (unmute an oscillator, the noise generator or a ring modulator)")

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

    if role is not None and normalize_surge_role(role) is None:
        errors.append(f"Unknown Surge XT role {role!r} (expected bass, chords, arpeggio, melody, or pad)")

    return errors


def build_surge_clap_preset(
    source: str | Path | bytes,
    *,
    role: str | None = None,
    stamp_author: str | None = "Valongo Audio",
) -> tuple[str, bytes]:
    """Load, validate, and pack a Surge XT preset (.fxp or XML, preserving embedded .wt) into a .clap-preset blob."""
    final_xml, wavetables, trailing = _prepare_surge_patch(source, role=role, stamp_author=stamp_author)
    return final_xml, pack_surge_clap_preset(pack_surge_sub3(final_xml, wavetables, trailing=trailing))


def _prepare_surge_patch(
    source: str | Path | bytes,
    *,
    role: str | None,
    stamp_author: str | None,
) -> tuple[str, dict[int, bytes], bytes]:
    xml_text, wavetables, trailing, preset_path = _load_surge_fxp_full(source)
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
    return final_xml, wavetables, trailing
