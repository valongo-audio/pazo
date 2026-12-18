"""DAWproject compiler and validator for Pazo (.pazo.json -> .dawproject).

Implements explicit per-DAW `.dawproject` v1.0 profiles (`DAW_PROFILES`):
- `bitwig`: empirically verified Bitwig Studio 6.1 topology (Trado in front of the drum instrument, Casal -> Vital/Surge XT
  inside one device chain; Vital / Surge XT as CLAP `.clap-preset`).
- `cubase` / `studiopro` (alias `fender`): every plugin as VST3 `.vstpreset` (Cubase has no CLAP;
  Vital / Surge XT VST3 states verified byte-exact), instrument first then the Trado / Casal
  `audioFX` insert on the same track (Cubase 16 export order). DAWproject v1.0 has no MIDI routing
  element, so the build emits a warning telling the user which MIDI Input to pick (one click).
- Fresh UUID4 for every `plugins/<uuid>.vstpreset` and `plugins/<uuid>.clap-preset`
- Full post-build ZIP & XML integrity validation (incl. XSD `Channel` child order)
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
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
    build_surge_clap_preset,
    build_surge_vstpreset,
    build_trado_vstpreset,
    build_vital_clap_preset,
    build_vital_vstpreset,
)
from .build_report import TrackSource, WarningGroup, report_fields
from .variety import VarietyNote
from .manifest import (
    SessionManifest,
    StockFxSpec,
    TrackSpec,
    _load_song_parts,
    inspect_manifest_warnings,
    load_manifest,
    normalize_daw,
)
from . import __version__
from .external_plugins import ExternalInstrument, resolve_track_instruments
from .presets import prepare_session_presets
from .state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_CLAP_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_CLAP_ID,
    VITAL_VST3_ID,
    fresh_preset_path,
    unpack_juce_xml_binary,
    unpack_surge_clap_preset,
    unpack_surge_vstpreset,
    unpack_vital_clap_preset,
    unpack_vital_vstpreset,
    unpack_vst3_preset,
)


class DawprojectValidationError(ValueError):
    """Raised when a compiled or inspected .dawproject archive fails integrity checks."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid .dawproject archive ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


@dataclass(frozen=True)
class BuildResult:
    output_path: Path
    daw: str
    track_count: int
    plugin_states: tuple[str, ...]
    synced_files: tuple[Path, ...]
    warnings: tuple[str, ...] = ()
    warning_groups: tuple[WarningGroup, ...] = ()  # SPEC 10.10
    tracks: tuple[TrackSource, ...] = ()
    report: str = ""
    variety: tuple[VarietyNote, ...] = ()  # SPEC 10.11

    def as_tool_result(self) -> dict[str, Any]:
        """The MCP payload of the three builders (SPEC 10.10)."""
        return {
            "ok": True,
            "output_path": str(self.output_path),
            "daw": self.daw,
            "track_count": self.track_count,
            "plugin_states": list(self.plugin_states),
            "synced_files": [str(p) for p in self.synced_files],
            "warnings": [g.as_dict() for g in self.warning_groups],
            "tracks": [t.as_dict() for t in self.tracks],
            "report": self.report,
            "variety": [n.as_dict() for n in self.variety],
        }


@dataclass(frozen=True)
class DawProfile:
    """Target-DAW topology choices for one `.dawproject` flavour."""

    key: str
    label: str
    application_name: str
    application_version: str
    synth_plugin_format: str  # "clap" (Bitwig) or "vst3" (Cubase / Studio Pro)
    drivers_before_instrument: bool  # Trado / Casal device before the instrument in <Devices>
    bitwig_stock_device_ids: bool  # Bitwig-internal deviceID / deviceName on stock DSP devices
    master_as_track: bool  # Master channel wrapped in a <Track> (Bitwig) vs top-level <Channel> (Cubase)
    midi_input_hint: str | None  # Per-track instruction when the DAW needs a manual MIDI Input pick


DAW_PROFILES: dict[str, DawProfile] = {
    "bitwig": DawProfile(
        key="bitwig",
        label="Bitwig Studio",
        application_name="Bitwig Studio",
        application_version="6.1",
        synth_plugin_format="clap",
        drivers_before_instrument=True,
        bitwig_stock_device_ids=True,
        master_as_track=True,
        midi_input_hint=None,
    ),
    "cubase": DawProfile(
        key="cubase",
        label="Cubase",
        application_name="Pazo",
        application_version=__version__,
        synth_plugin_format="vst3",
        drivers_before_instrument=False,
        bitwig_stock_device_ids=False,
        master_as_track=False,
        midi_input_hint=(
            "In Cubase, select track '{track}' and in the Inspector set its MIDI Input (input routing) to "
            "'{driver}' (the {driver} insert on the same track) so {driver} drives {instrument}."
        ),
    ),
    "studiopro": DawProfile(
        key="studiopro",
        label="Studio Pro",
        application_name="Pazo",
        application_version=__version__,
        synth_plugin_format="vst3",
        drivers_before_instrument=True,
        bitwig_stock_device_ids=False,
        master_as_track=True,
        midi_input_hint=(
            "In Studio Pro, set the input of instrument track '{track}' to "
            "'{track} \u00b7 Inserts \u00b7 {driver}/MIDI Output 1' (monitor on) so {driver} drives {instrument}."
        ),
    ),
}

DEVICE_ROLES = ("instrument", "noteFX", "audioFX", "analyzer")
_XSD_CHANNEL_CHILD_ORDER = ("Devices", "Mute", "Pan", "Sends", "Volume")


def get_daw_profile(daw: str) -> DawProfile:
    """Return the DawProfile for a DAW name or alias ('bitwig', 'cubase', 'studiopro', 'fender', ...)."""
    return DAW_PROFILES[normalize_daw(daw)]


class _IdGen:
    def __init__(self) -> None:
        self._n = 0

    def next(self) -> str:
        val = f"id{self._n}"
        self._n += 1
        return val


def _escape_xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _fmt6(val: float) -> str:
    return f"{float(val):.6f}"


def _build_metadata_xml(manifest: SessionManifest) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        "<MetaData>\n"
        f"    <Title>{_escape_xml(manifest.title)}</Title>\n"
        f"    <Artist>{_escape_xml(manifest.author)}</Artist>\n"
        "    <Album></Album>\n"
        "    <OriginalArtist></OriginalArtist>\n"
        f"    <Songwriter>{_escape_xml(manifest.author)}</Songwriter>\n"
        f"    <Producer>{_escape_xml(manifest.author)}</Producer>\n"
        "    <Year></Year>\n"
        f"    <Genre>{_escape_xml(manifest.genre)}</Genre>\n"
        "    <Copyright></Copyright>\n"
        f"    <Comment>{_escape_xml(manifest.comment)}</Comment>\n"
        "</MetaData>\n"
    )


_BITWIG_DEVICE_ORDER = ("trado", "reza", "casal", "vital", "surge", "external")
_VST3_HOST_DEVICE_ORDER = ("external", "reza", "vital", "surge", "trado", "casal")


def _pack_track_devices(
    track: TrackSpec,
    manifest: SessionManifest,
    used_paths: set[str],
    blobs: dict[str, bytes],
    profile: DawProfile = DAW_PROFILES["bitwig"],
    external: ExternalInstrument | None = None,
) -> list[dict[str, str]]:
    """Build and pack all plugin states for a track, returning ordered device descriptors."""
    by_kind: dict[str, dict[str, str]] = {}

    def alloc_path(ext: str) -> str:
        path = fresh_preset_path(ext)
        while path in used_paths:
            path = fresh_preset_path(ext)
        used_paths.add(path)
        return path

    if external is not None and external.state_preset is not None:
        # The musician's own instrument. A DAW can only load a third-party VST3 from a saved state
        # (a missing one is dropped, an empty one is rejected), so it is written only with one.
        sp = alloc_path("vstpreset")
        blobs[sp] = external.state_preset
        by_kind["external"] = {
            "tag": "Vst3Plugin",
            "deviceID": external.class_id,
            "deviceName": external.name,
            "deviceRole": "instrument",
            "name": external.name,
            "statePath": sp,
        }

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
        sp = alloc_path("vstpreset")
        blobs[sp] = blob
        by_kind["trado"] = {
            "tag": "Vst3Plugin",
            "deviceID": TRADO_VST3_ID,
            "deviceName": "Trado",
            "deviceRole": "audioFX",
            "name": "Trado",
            "statePath": sp,
        }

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
        sp = alloc_path("vstpreset")
        blobs[sp] = blob
        by_kind["reza"] = {
            "tag": "Vst3Plugin",
            "deviceID": REZA_VST3_ID,
            "deviceName": "Reza",
            "deviceRole": "instrument",
            "name": "Reza",
            "statePath": sp,
        }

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
        sp = alloc_path("vstpreset")
        blobs[sp] = blob
        by_kind["casal"] = {
            "tag": "Vst3Plugin",
            "deviceID": CASAL_VST3_ID,
            "deviceName": "Casal",
            "deviceRole": "audioFX",
            "name": "Casal",
            "statePath": sp,
        }

    use_vst3_synths = profile.synth_plugin_format == "vst3"

    if track.vital is not None:
        vital_builder = build_vital_vstpreset if use_vst3_synths else build_vital_clap_preset
        _, blob = vital_builder(
            track.vital.preset,
            role=track.vital.role or (track.role if track.role != "other" else None),
            allow_factory_casal_author=True,
            stamp_author="Valongo Audio",
        )
        sp = alloc_path("vstpreset" if use_vst3_synths else "clap-preset")
        blobs[sp] = blob
        by_kind["vital"] = {
            "tag": "Vst3Plugin" if use_vst3_synths else "ClapPlugin",
            "deviceID": VITAL_VST3_ID if use_vst3_synths else VITAL_CLAP_ID,
            "deviceName": "Vital",
            "deviceRole": "instrument",
            "name": "Vital",
            "statePath": sp,
        }

    if track.surge is not None:
        surge_builder = build_surge_vstpreset if use_vst3_synths else build_surge_clap_preset
        _, blob = surge_builder(
            track.surge.preset,
            role=track.surge.role or (track.role if track.role != "other" else None),
            stamp_author="Valongo Audio",
        )
        sp = alloc_path("vstpreset" if use_vst3_synths else "clap-preset")
        blobs[sp] = blob
        by_kind["surge"] = {
            "tag": "Vst3Plugin" if use_vst3_synths else "ClapPlugin",
            "deviceID": SURGE_XT_VST3_ID if use_vst3_synths else SURGE_XT_CLAP_ID,
            "deviceName": "Surge XT",
            "deviceRole": "instrument",
            "name": "Surge XT",
            "statePath": sp,
        }

    order = _BITWIG_DEVICE_ORDER if profile.drivers_before_instrument else _VST3_HOST_DEVICE_ORDER
    return [by_kind[k] for k in order if k in by_kind]


def _midi_input_warnings(manifest: SessionManifest, profile: DawProfile) -> list[str]:
    """Per-track MIDI Input instructions for DAWs where DAWproject cannot express the routing."""
    if profile.midi_input_hint is None:
        return []
    out: list[str] = []
    for track in manifest.tracks:
        instruments = [n for n, spec in (("Reza", track.reza), ("Vital", track.vital), ("Surge XT", track.surge)) if spec]
        for driver, spec in (("Trado", track.trado), ("Casal", track.casal)):
            if spec is None or not instruments:
                continue
            out.append(
                f"{profile.label}: DAWproject v1.0 has no MIDI routing element, so the MIDI Input of track "
                f"'{track.name}' cannot be preset. "
                + profile.midi_input_hint.format(track=track.name, driver=driver, instrument=instruments[0])
            )
    return out


BITWIG_EQ_PLUS_ID = "e4815188-ba6f-4d14-bcfc-2dcb8f778ccb"
BITWIG_COMPRESSOR_ID = "2b1b4787-8d74-4138-877b-9197209eef0f"
BITWIG_PEAK_LIMITER_ID = "8da7251e-2578-4bcc-b3c4-8f4ec2e115d0"
BITWIG_GATE_ID = "556300ac-3a6e-4423-966a-5d5dde459a1b"


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


_MARKER_PALETTE = ("#6E7F91", "#4B9B7E", "#D99B38", "#D1524B", "#7B68A8", "#4D9C9B")


def _marker_color(name: str, index: int) -> str:
    low = name.lower()
    if any(tok in low for tok in ("intro", "outro", "coda", "end")):
        return "#6E7F91"
    if any(tok in low for tok in ("break", "bridge", "interlude", "ambient", "calm")):
        return "#7B68A8"
    if any(tok in low for tok in ("build", "pre", "riser", "turnaround", "fill", "trans")):
        return "#D99B38"
    if any(tok in low for tok in ("drop", "chorus", "climax", "hook", "peak", "anthem")):
        return "#D1524B"
    if any(tok in low for tok in ("verse", "groove", "main", "drive")):
        return "#4B9B7E"
    return _MARKER_PALETTE[index % len(_MARKER_PALETTE)]


def _collect_sections(manifest: SessionManifest) -> list[tuple[str, int]]:
    """Return `(name, bars)` per section from the arrangement or the Song Mode parts."""
    sections: list[tuple[str, int]] = []

    if manifest.arrangement:
        sections = [(sec.name, sec.bars) for sec in manifest.arrangement]
    else:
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
            parsed: list[tuple[str, int]] = []
            valid = True
            for idx, part in enumerate(parts):
                bars = part.get("bars")
                if not isinstance(bars, int) or isinstance(bars, bool) or bars <= 0:
                    valid = False
                    break
                pname = str(part.get("name") or f"Part {idx + 1}").strip() or f"Part {idx + 1}"
                parsed.append((pname, bars))
            if valid and parsed:
                sections = parsed
                break

    return sections


def _collect_section_markers(manifest: SessionManifest) -> list[tuple[str, float, str]]:
    """Build timeline Cue Markers (name, time_beats, hex_color) from arrangement or Song Mode parts."""
    beats_per_bar = manifest.time_signature.numerator * (4.0 / manifest.time_signature.denominator)
    markers: list[tuple[str, float, str]] = []
    cursor_beats = 0.0
    for idx, (name, bars) in enumerate(_collect_sections(manifest)):
        markers.append((name, cursor_beats, _marker_color(name, idx)))
        cursor_beats += bars * beats_per_bar
    return markers


def _stock_ident(profile: DawProfile, bitwig_id: str, bitwig_name: str, generic_name: str) -> str:
    """deviceID/deviceName attributes for a stock DSP device (Bitwig IDs only in the Bitwig profile)."""
    if profile.bitwig_stock_device_ids:
        return f'deviceID="{bitwig_id}" deviceName="{bitwig_name}" '
    return f'deviceName="{generic_name}" '


def _append_stock_fx_xml(
    lines: list[str],
    fx_list: tuple[StockFxSpec, ...],
    ids: _IdGen,
    profile: DawProfile = DAW_PROFILES["bitwig"],
) -> None:
    """Append standard .dawproject v1.0 stock DSP devices (Bitwig 6.1 verified IDs & units)."""
    for fx in fx_list:
        en_str = "true" if fx.enabled else "false"
        if fx.kind == "eq":
            dname = fx.name or "EQ+"
            lines.append(
                f'                    <Equalizer {_stock_ident(profile, BITWIG_EQ_PLUS_ID, "EQ+", "EQ")}'
                f'deviceRole="audioFX" loaded="true" id="{ids.next()}" name="{_escape_xml(dname)}">'
            )
            lines.append("                        <Parameters/>")
            lines.append(f'                        <Enabled value="{en_str}" id="{ids.next()}" name="On/Off"/>')
            for b in fx.bands:
                order_attr = f' order="{b.order}"' if b.order is not None else ""
                ben_str = "true" if b.enabled else "false"
                lines.append(f'                        <Band type="{b.band_type}"{order_attr}>')
                lines.append(
                    f'                            <Freq max="20000.000000" min="20.000000" unit="hertz" '
                    f'value="{_fmt6(b.freq)}" id="{ids.next()}" name="Frequency"/>'
                )
                lines.append(
                    f'                            <Gain max="24.000000" min="-24.000000" unit="decibel" '
                    f'value="{_fmt6(b.gain_db)}" id="{ids.next()}" name="Gain"/>'
                )
                lines.append(
                    f'                            <Q max="16.000000" min="0.100000" unit="linear" '
                    f'value="{_fmt6(b.q)}" id="{ids.next()}" name="Q"/>'
                )
                lines.append(
                    f'                            <Enabled value="{ben_str}" id="{ids.next()}" name="Enabled"/>'
                )
                lines.append("                        </Band>")
            if abs(fx.input_gain_db) > 1e-6:
                lines.append(
                    f'                        <InputGain max="24.000000" min="-24.000000" unit="decibel" '
                    f'value="{_fmt6(fx.input_gain_db)}" id="{ids.next()}" name="Input Gain"/>'
                )
            if abs(fx.output_gain_db) > 1e-6:
                lines.append(
                    f'                        <OutputGain max="24.000000" min="-24.000000" unit="decibel" '
                    f'value="{_fmt6(fx.output_gain_db)}" id="{ids.next()}" name="Output Gain"/>'
                )
            lines.append("                    </Equalizer>")

        elif fx.kind == "compressor":
            dname = fx.name or "Compressor"
            # Bitwig Compressor Ratio uses percent: (1 - 1/R) * 100 (e.g. 2:1 -> 50%, 4:1 -> 75%)
            ratio_pct = _clamp((1.0 - (1.0 / max(1.0, fx.ratio))) * 100.0, 0.0, 100.0)
            att_s = _clamp(fx.attack_ms / 1000.0, 0.000204, 0.070795)
            rel_s = _clamp(fx.release_ms / 1000.0, 0.038905, 1.412538)
            am_str = "true" if fx.auto_makeup else "false"
            lines.append(
                f'                    <Compressor {_stock_ident(profile, BITWIG_COMPRESSOR_ID, "Compressor", "Compressor")}'
                f'deviceRole="audioFX" loaded="true" id="{ids.next()}" name="{_escape_xml(dname)}">'
            )
            lines.append("                        <Parameters/>")
            lines.append(f'                        <Enabled value="{en_str}" id="{ids.next()}" name="On/Off"/>')
            lines.append(
                f'                        <Attack max="0.070795" min="0.000204" unit="seconds" '
                f'value="{_fmt6(att_s)}" id="{ids.next()}" name="Attack"/>'
            )
            lines.append(f'                        <AutoMakeup value="{am_str}" id="{ids.next()}" name="Makeup Gain"/>')
            lines.append(
                f'                        <InputGain max="20.000000" min="-20.000000" unit="decibel" '
                f'value="{_fmt6(fx.input_gain_db)}" id="{ids.next()}" name="Input Gain"/>'
            )
            lines.append(
                f'                        <OutputGain max="20.000000" min="-20.000000" unit="decibel" '
                f'value="{_fmt6(fx.output_gain_db)}" id="{ids.next()}" name="Output Gain"/>'
            )
            lines.append(
                f'                        <Ratio max="100.000000" min="0.000000" unit="percent" '
                f'value="{_fmt6(ratio_pct)}" id="{ids.next()}" name="Ratio"/>'
            )
            lines.append(
                f'                        <Release max="1.412538" min="0.038905" unit="seconds" '
                f'value="{_fmt6(rel_s)}" id="{ids.next()}" name="Release"/>'
            )
            lines.append(
                f'                        <Threshold max="0.000000" min="-60.000000" unit="decibel" '
                f'value="{_fmt6(fx.threshold_db)}" id="{ids.next()}" name="Threshold"/>'
            )
            lines.append("                    </Compressor>")

        elif fx.kind == "limiter":
            dname = fx.name or "Peak Limiter"
            rel_s = _clamp(fx.release_ms / 1000.0, 0.01, 10.0)
            lines.append(
                f'                    <Limiter {_stock_ident(profile, BITWIG_PEAK_LIMITER_ID, "Peak Limiter", "Limiter")}'
                f'deviceRole="audioFX" loaded="true" id="{ids.next()}" name="{_escape_xml(dname)}">'
            )
            lines.append("                        <Parameters/>")
            lines.append(f'                        <Enabled value="{en_str}" id="{ids.next()}" name="On/Off"/>')
            lines.append(
                f'                        <InputGain max="36.000000" min="-36.000000" unit="decibel" '
                f'value="{_fmt6(fx.input_gain_db)}" id="{ids.next()}" name="Input Gain"/>'
            )
            lines.append(
                f'                        <Release max="10.000000" min="0.010000" unit="seconds" '
                f'value="{_fmt6(rel_s)}" id="{ids.next()}" name="Release"/>'
            )
            lines.append(
                f'                        <Threshold max="0.000000" min="-36.000000" unit="decibel" '
                f'value="{_fmt6(fx.threshold_db)}" id="{ids.next()}" name="Ceiling"/>'
            )
            lines.append("                    </Limiter>")

        elif fx.kind == "gate":
            dname = fx.name or "Gate"
            att_s = _clamp(fx.attack_ms / 1000.0, 0.0001, 0.1)
            rel_s = _clamp(fx.release_ms / 1000.0, 0.001, 1.0)
            lines.append(
                f'                    <NoiseGate {_stock_ident(profile, BITWIG_GATE_ID, "Gate", "Gate")}'
                f'deviceRole="audioFX" loaded="true" id="{ids.next()}" name="{_escape_xml(dname)}">'
            )
            lines.append("                        <Parameters/>")
            lines.append(f'                        <Enabled value="{en_str}" id="{ids.next()}" name="On/Off"/>')
            lines.append(
                f'                        <Attack max="0.100000" min="0.000100" unit="seconds" '
                f'value="{_fmt6(att_s)}" id="{ids.next()}" name="Attack"/>'
            )
            lines.append(
                f'                        <Range max="-120.000000" min="-0.000000" unit="decibel" '
                f'value="{_fmt6(fx.range_db)}" id="{ids.next()}" name="Gain Reduction Amount"/>'
            )
            lines.append(
                f'                        <Release max="1.000000" min="0.001000" unit="seconds" '
                f'value="{_fmt6(rel_s)}" id="{ids.next()}" name="Release"/>'
            )
            lines.append(
                f'                        <Threshold max="0.000000" min="-inf" unit="decibel" '
                f'value="{_fmt6(fx.threshold_db)}" id="{ids.next()}" name="Threshold"/>'
            )
            lines.append("                    </NoiseGate>")


def _build_project_xml(
    manifest: SessionManifest,
    blobs: dict[str, bytes],
    profile: DawProfile = DAW_PROFILES["bitwig"],
    external: dict[int, ExternalInstrument] | None = None,
) -> str:
    ids = _IdGen()
    used_paths: set[str] = set()

    tempo_id = ids.next()
    timesig_id = ids.next()

    # Pre-allocate Master track/channel IDs and FX bus track/channel IDs so sends/destinations resolve cleanly.
    master_track_id = ids.next()
    master_channel_id = ids.next()

    fx_entries: list[tuple[Any, str, str]] = []
    for bus in manifest.fx_buses:
        fx_entries.append((bus, ids.next(), ids.next()))
    bus_id_to_channel_id = {bus.id: ch_id for bus, _, ch_id in fx_entries}

    all_track_ids_in_order: list[str] = []
    track_midi_clips: dict[str, tuple[Any, ...]] = {}

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Project version="1.0">',
        f'    <Application name="{_escape_xml(profile.application_name)}" '
        f'version="{_escape_xml(profile.application_version)}"/>',
        "    <Transport>",
        (
            f'        <Tempo max="666.000000" min="20.000000" unit="bpm" '
            f'value="{_fmt6(manifest.tempo)}" id="{tempo_id}" name="Tempo"/>'
        ),
        (
            f'        <TimeSignature denominator="{manifest.time_signature.denominator}" '
            f'numerator="{manifest.time_signature.numerator}" id="{timesig_id}" name="Time Signature"/>'
        ),
        "    </Transport>",
        "    <Structure>",
    ]

    # Regular tracks
    for track_index, track in enumerate(manifest.tracks):
        tr_id = ids.next()
        ch_id = ids.next()
        all_track_ids_in_order.append(tr_id)
        if track.midi_clips:
            track_midi_clips[tr_id] = track.midi_clips

        devices = _pack_track_devices(
            track, manifest, used_paths, blobs, profile, (external or {}).get(track_index)
        )
        send_map = {s.bus: s for s in track.sends}

        lines.append(
            f'        <Track contentType="notes" loaded="true" id="{tr_id}" '
            f'name="{_escape_xml(track.name)}" color="{track.color}" comment="{_escape_xml(track.comment)}">'
        )
        lines.append(
            f'            <Channel audioChannels="2" destination="{master_channel_id}" '
            f'role="regular" solo="{"true" if track.solo else "false"}" id="{ch_id}">'
        )

        if devices or track.insert_fx:
            lines.append("                <Devices>")
            for dev in devices:
                dev_id = ids.next()
                en_id = ids.next()
                lines.append(
                    f'                    <{dev["tag"]} deviceID="{dev["deviceID"]}" '
                    f'deviceName="{_escape_xml(dev["deviceName"])}" deviceRole="{dev["deviceRole"]}" '
                    f'loaded="true" id="{dev_id}" name="{_escape_xml(dev["name"])}">'
                )
                lines.append("                        <Parameters/>")
                lines.append(f'                        <Enabled value="true" id="{en_id}" name="On/Off"/>')
                if dev["statePath"]:
                    lines.append(f'                        <State path="{dev["statePath"]}"/>')
                lines.append(f'                    </{dev["tag"]}>')
            _append_stock_fx_xml(lines, track.insert_fx, ids, profile)
            lines.append("                </Devices>")

        lines.append(f'                <Mute value="{"true" if track.mute else "false"}" id="{ids.next()}" name="Mute"/>')
        lines.append(
            f'                <Pan max="1.000000" min="0.000000" unit="normalized" '
            f'value="{_fmt6(track.pan)}" id="{ids.next()}" name="Pan"/>'
        )
        if fx_entries:
            lines.append("                <Sends>")
            for bus, _, fx_ch_id in fx_entries:
                s = send_map.get(bus.id)
                en_str = "true" if (s is not None and s.enabled) else "false"
                lvl = s.level if s is not None else 0.0
                lines.append(f'                    <Send destination="{fx_ch_id}" type="post" id="{ids.next()}">')
                lines.append(f'                        <Enable value="{en_str}" id="{ids.next()}"/>')
                lines.append(
                    f'                        <Volume max="1.000000" min="0.000000" unit="linear" '
                    f'value="{_fmt6(lvl)}" id="{ids.next()}" name="Send"/>'
                )
                lines.append("                    </Send>")
            lines.append("                </Sends>")
        lines.append(
            f'                <Volume max="2.000000" min="0.000000" unit="linear" '
            f'value="{_fmt6(track.volume)}" id="{ids.next()}" name="Volume"/>'
        )
        lines.append("            </Channel>")
        lines.append("        </Track>")

    # FX return buses
    for bus, fx_tr_id, fx_ch_id in fx_entries:
        all_track_ids_in_order.append(fx_tr_id)
        lines.append(
            f'        <Track contentType="audio" loaded="true" id="{fx_tr_id}" '
            f'name="{_escape_xml(bus.name)}" comment="">'
        )
        lines.append(
            f'            <Channel audioChannels="2" destination="{master_channel_id}" '
            f'role="effect" solo="false" id="{fx_ch_id}">'
        )
        if bus.devices:
            lines.append("                <Devices>")
            _append_stock_fx_xml(lines, bus.devices, ids, profile)
            lines.append("                </Devices>")
        lines.append(f'                <Mute value="{"true" if bus.mute else "false"}" id="{ids.next()}" name="Mute"/>')
        lines.append(
            f'                <Pan max="1.000000" min="0.000000" unit="normalized" '
            f'value="{_fmt6(bus.pan)}" id="{ids.next()}" name="Pan"/>'
        )
        lines.append("                <Sends>")
        for dest_bus in manifest.fx_buses:
            dest_ch_id = bus_id_to_channel_id[dest_bus.id]
            lines.append(f'                    <Send destination="{dest_ch_id}" type="post" id="{ids.next()}">')
            lines.append(f'                        <Enable value="false" id="{ids.next()}"/>')
            lines.append(
                f'                        <Volume max="1.000000" min="0.000000" unit="linear" '
                f'value="0.000000" id="{ids.next()}" name="Send"/>'
            )
            lines.append("                    </Send>")
        lines.append("                </Sends>")
        lines.append(
            f'                <Volume max="2.000000" min="0.000000" unit="linear" '
            f'value="{_fmt6(bus.volume)}" id="{ids.next()}" name="Volume"/>'
        )
        lines.append("            </Channel>")
        lines.append("        </Track>")

    # Master: Bitwig wraps it in a <Track>; Cubase 16 exports a top-level <Channel role="master">
    # (both valid: the XSD <Structure> accepts a choice of Track and Channel).
    if profile.master_as_track:
        all_track_ids_in_order.append(master_track_id)
        lines.append(
            f'        <Track contentType="audio notes" loaded="true" id="{master_track_id}" name="Master" comment="">'
        )
        lines.append(f'            <Channel audioChannels="2" role="master" solo="false" id="{master_channel_id}">')
        pad = "                "
    else:
        lines.append(
            f'        <Channel audioChannels="2" role="master" solo="false" id="{master_channel_id}" name="Master">'
        )
        pad = "            "
    master_body: list[str] = []
    if manifest.master.devices:
        master_body.append("                <Devices>")
        _append_stock_fx_xml(master_body, manifest.master.devices, ids, profile)
        master_body.append("                </Devices>")
    master_body.append(
        f'                <Mute value="{"true" if manifest.master.mute else "false"}" id="{ids.next()}" name="Mute"/>'
    )
    master_body.append(
        f'                <Pan max="1.000000" min="0.000000" unit="normalized" '
        f'value="{_fmt6(manifest.master.pan)}" id="{ids.next()}" name="Pan"/>'
    )
    master_body.append(
        f'                <Volume max="2.000000" min="0.000000" unit="linear" '
        f'value="{_fmt6(manifest.master.volume)}" id="{ids.next()}" name="Volume"/>'
    )
    if profile.master_as_track:
        lines.extend(master_body)
        lines.append("            </Channel>")
        lines.append("        </Track>")
    else:
        lines.extend(pad + ln[16:] if ln.startswith(" " * 16) else ln for ln in master_body)
        lines.append("        </Channel>")
    lines.append("    </Structure>")

    # Arrangement lanes (+ optional native MIDI clips)
    lines.append(f'    <Arrangement id="{ids.next()}">')
    lines.append(f'        <Lanes timeUnit="beats" id="{ids.next()}">')
    for tr_id in all_track_ids_in_order:
        clips = track_midi_clips.get(tr_id)
        lines.append(f'            <Lanes track="{tr_id}" id="{ids.next()}">')
        if not clips:
            lines.append(f'                <Clips id="{ids.next()}"/>')
        else:
            lines.append(f'                <Clips id="{ids.next()}">')
            for clip in clips:
                lines.append(
                    f'                    <Clip time="{_fmt6(clip.time)}" duration="{_fmt6(clip.duration)}" '
                    f'playStart="0.000000" name="{_escape_xml(clip.name)}">'
                )
                lines.append("                        <Notes>")
                for note in clip.notes:
                    lines.append(
                        f'                            <Note time="{_fmt6(note.time)}" duration="{_fmt6(note.duration)}" '
                        f'key="{note.key}" vel="{_fmt6(note.velocity)}" channel="{note.channel}"/>'
                    )
                lines.append("                        </Notes>")
                lines.append("                    </Clip>")
            lines.append("                </Clips>")
        lines.append("            </Lanes>")
    lines.append("        </Lanes>")
    section_markers = _collect_section_markers(manifest)
    if section_markers:
        lines.append(f'        <Markers timeUnit="beats" id="{ids.next()}">')
        for m_name, m_time, m_color in section_markers:
            lines.append(
                f'            <Marker id="{ids.next()}" name="{_escape_xml(m_name)}" '
                f'color="{m_color}" time="{_fmt6(m_time)}"/>'
            )
        lines.append("        </Markers>")
    lines.append("    </Arrangement>")

    # Scenes
    lines.append("    <Scenes>")
    for s_idx in range(1, manifest.scenes + 1):
        lines.append(f'        <Scene id="{ids.next()}" name="Scene {s_idx}" comment="">')
        lines.append(f'            <Lanes id="{ids.next()}">')
        for tr_id in all_track_ids_in_order:
            lines.append(f'                <ClipSlot hasStop="true" track="{tr_id}" id="{ids.next()}"/>')
        lines.append("            </Lanes>")
        lines.append("        </Scene>")
    lines.append("    </Scenes>")
    lines.append("</Project>\n")
    return "\n".join(lines)


def validate_dawproject(archive_path: str | Path) -> list[str]:
    """Validate a .dawproject archive for structural, XML, UUID, and plugin-state integrity."""
    errors: list[str] = []
    p = Path(archive_path).expanduser()
    if not p.is_file():
        return [f"Archive file not found: {p}"]

    try:
        z = zipfile.ZipFile(p, "r")
    except zipfile.BadZipFile as exc:
        return [f"Not a valid ZIP archive: {exc}"]

    with z:
        names = z.namelist()
        name_set = set(names)
        if len(names) != len(name_set):
            errors.append("Archive contains duplicate ZIP entry paths")

        for req in ("metadata.xml", "project.xml"):
            if req not in name_set:
                errors.append(f"Missing required entry '{req}'")

        if "metadata.xml" in name_set:
            try:
                mroot = ET.fromstring(z.read("metadata.xml").decode("utf-8"))
                if mroot.tag != "MetaData":
                    errors.append(f"metadata.xml root must be <MetaData>, got <{mroot.tag}>")
            except (ET.ParseError, UnicodeDecodeError) as exc:
                errors.append(f"metadata.xml parse error: {exc}")

        if "project.xml" not in name_set:
            return errors

        try:
            proot = ET.fromstring(z.read("project.xml").decode("utf-8"))
        except (ET.ParseError, UnicodeDecodeError) as exc:
            errors.append(f"project.xml parse error: {exc}")
            return errors

        if proot.tag != "Project":
            errors.append(f"project.xml root must be <Project>, got <{proot.tag}>")

        # Collect track & channel IDs for referential integrity
        track_ids: set[str] = set()
        channel_ids: set[str] = set()
        struct = proot.find("Structure")
        if struct is None:
            errors.append("project.xml missing <Structure>")
        else:
            for child in struct:
                if child.tag not in ("Track", "Channel"):
                    errors.append(f"<Structure> accepts only <Track>/<Channel> children, got <{child.tag}>")
            for tr in struct.iter("Track"):
                tid = tr.attrib.get("id")
                if tid:
                    track_ids.add(tid)
            all_channels = list(struct.iter("Channel"))
            for ch in all_channels:
                if ch.attrib.get("id"):
                    channel_ids.add(ch.attrib["id"])

            # Verify XSD child order, device roles, Channel destinations, and Send destinations
            for ch in all_channels:
                order = [c.tag for c in ch]
                ranks = [_XSD_CHANNEL_CHILD_ORDER.index(t) for t in order if t in _XSD_CHANNEL_CHILD_ORDER]
                if ranks != sorted(ranks):
                    errors.append(
                        f"Channel {ch.attrib.get('id')} children {order} violate XSD order {list(_XSD_CHANNEL_CHILD_ORDER)}"
                    )
                for dev in ch.findall("Devices/*"):
                    role = dev.attrib.get("deviceRole")
                    if role not in DEVICE_ROLES:
                        errors.append(f"Device <{dev.tag} id={dev.attrib.get('id')!r}> has invalid deviceRole {role!r}")
                    if not dev.attrib.get("deviceName"):
                        errors.append(f"Device <{dev.tag} id={dev.attrib.get('id')!r}> missing required deviceName")
                dest = ch.attrib.get("destination")
                if dest and dest not in channel_ids:
                    errors.append(f"Channel {ch.attrib.get('id')} references unknown destination {dest!r}")
                for send in ch.findall("Sends/Send"):
                    sdest = send.attrib.get("destination")
                    if sdest and sdest not in channel_ids:
                        errors.append(f"Send {send.attrib.get('id')} references unknown destination {sdest!r}")

        # Verify Arrangement and Scenes track references
        for lane in proot.findall("Arrangement//Lanes"):
            tref = lane.attrib.get("track")
            if tref and tref not in track_ids:
                errors.append(f"Arrangement <Lanes track={tref!r}> references unknown Track")
        for slot in proot.findall("Scenes//ClipSlot"):
            tref = slot.attrib.get("track")
            if tref and tref not in track_ids:
                errors.append(f"Scene <ClipSlot track={tref!r}> references unknown Track")

        # Verify Arrangement Cue Markers when present
        for marker in proot.findall("Arrangement/Markers/Marker"):
            mtime = marker.attrib.get("time")
            if mtime is None:
                errors.append("Arrangement <Marker> missing required 'time' attribute")
            else:
                try:
                    if float(mtime) < 0.0:
                        errors.append(f"Arrangement <Marker> has negative time {mtime!r}")
                except ValueError:
                    errors.append(f"Arrangement <Marker> has non-numeric time {mtime!r}")

        # Verify every <State path="..."/> exists, has a unique UUID filename, and unpacks cleanly
        seen_state_paths: set[str] = set()
        seen_uuids: set[str] = set()
        for state_el in proot.findall(".//State"):
            spath = state_el.attrib.get("path")
            if not spath:
                errors.append("Found <State> element without 'path' attribute")
                continue
            if spath in seen_state_paths:
                errors.append(f"Duplicate <State path={spath!r}> (Bitwig requires a unique UUID per plugin)")
            seen_state_paths.add(spath)
            stem = Path(spath).stem
            if stem in seen_uuids:
                errors.append(f"Duplicate plugin preset UUID {stem!r}")
            seen_uuids.add(stem)

            if spath not in name_set:
                errors.append(f"Missing plugin state blob inside archive: {spath}")
                continue

            raw = z.read(spath)
            try:
                if spath.endswith(".clap-preset"):
                    if raw.startswith(b"clap") and len(raw) >= 8:
                        id_len = int.from_bytes(raw[4:8], "big")
                        clap_id = raw[8 : 8 + id_len].decode("ascii", errors="replace")
                    else:
                        clap_id = ""
                    if clap_id == SURGE_XT_CLAP_ID:
                        xml_str = unpack_surge_clap_preset(raw)
                        sroot = ET.fromstring(xml_str)
                        if sroot.tag != "patch":
                            errors.append(f"{spath}: invalid Surge XT <patch> XML payload")
                    else:
                        parsed = unpack_vital_clap_preset(raw)
                        if not isinstance(parsed, dict) or "settings" not in parsed:
                            errors.append(f"{spath}: invalid Vital JSON payload")
                elif spath.endswith(".vstpreset"):
                    cid, payload = unpack_vst3_preset(raw)
                    if cid == VITAL_VST3_ID:
                        parsed = unpack_vital_vstpreset(raw)
                        if not isinstance(parsed, dict) or "settings" not in parsed:
                            errors.append(f"{spath}: invalid Vital JSON payload")
                    elif cid == SURGE_XT_VST3_ID:
                        if ET.fromstring(unpack_surge_vstpreset(raw)).tag != "patch":
                            errors.append(f"{spath}: invalid Surge XT <patch> XML payload")
                    elif cid == CASAL_VST3_ID:
                        xml_str = unpack_juce_xml_binary(payload)
                        ET.fromstring(xml_str)
                    elif cid in (TRADO_VST3_ID, REZA_VST3_ID):
                        ET.fromstring(payload.decode("utf-8"))
                    elif len(cid) == 32:
                        pass  # the musician's own instrument: its saved state is opaque to Pazo
                else:
                    errors.append(f"{spath}: unrecognized preset extension")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{spath}: failed to unpack/parse state ({exc})")

    return errors


def build_dawproject(
    manifest: SessionManifest | str | Path,
    output_path: str | Path,
    *,
    daw: str | None = None,
    sync_user_folders: bool = False,
    sync_vstpresets: bool = False,
) -> BuildResult:
    """Compile a SessionManifest (or manifest path) into a validated .dawproject archive."""
    spec = manifest if isinstance(manifest, SessionManifest) else load_manifest(manifest, validate_paths=True)
    profile = get_daw_profile(daw or spec.daw or "bitwig")
    target_daw = profile.key

    blobs: dict[str, bytes] = {}
    metadata_xml = _build_metadata_xml(spec)
    external, external_warnings = resolve_track_instruments(spec)
    for idx in sorted(external):
        if external[idx].state_preset is None:
            external_warnings.append(
                f"{spec.tracks[idx].name}: {external[idx].name} is not added to this project: {profile.label} "
                "can only load a third-party plug-in from a saved state. Save the plug-in once from "
                f"{profile.label} and pass that file as instrument.state, or load it on the track by hand"
            )
            del external[idx]
    project_xml = _build_project_xml(spec, blobs, profile, external)

    out = Path(output_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_suffix(out.suffix + ".tmp")

    with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("metadata.xml", metadata_xml.encode("utf-8"))
        z.writestr("project.xml", project_xml.encode("utf-8"))
        for spath, data in blobs.items():
            z.writestr(spath, data)

    errors = validate_dawproject(tmp_out)
    if errors:
        tmp_out.unlink(missing_ok=True)
        raise DawprojectValidationError(errors)

    tmp_out.replace(out)

    synced: tuple[Path, ...] = ()
    sync_warnings: tuple[str, ...] = ()
    if sync_user_folders or sync_vstpresets:
        prepared = prepare_session_presets(spec, include_vstpresets=sync_vstpresets)
        synced = prepared.written_files
        sync_warnings = prepared.warnings

    warnings = (
        tuple(inspect_manifest_warnings(spec))
        + tuple(_midi_input_warnings(spec, profile))
        + tuple(external_warnings)
        + sync_warnings
    )

    return BuildResult(
        output_path=out,
        daw=target_daw,
        track_count=len(spec.tracks),
        plugin_states=tuple(sorted(blobs.keys())),
        synced_files=synced,
        warnings=warnings,
        **report_fields(
            spec,
            f"{profile.label} .dawproject",
            out,
            warnings,
            external={i: e.name for i, e in external.items()},
        ),
    )
