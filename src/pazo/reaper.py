"""Pure-Python REAPER (.rpp) project writer and validator for Pazo.

Empirically verified against REAPER 7.86 (OSX64-clang) and `reaper-vstplugins64.ini`:
- Same-track `<FXCHAIN>` passes MIDI sequentially (`Trado` alone, `Casal -> Vital/Surge XT`)
  with zero manual MIDI bus wiring.
- Each `<VST ...>` block wraps the exact VST3 `Comp` chunk produced by
  `unpack_vst3_preset_raw(build_*_vstpreset(...))[1]` inside 3 base64-encoded binary blobs:
  * Blob 0: routing & size header (`hash32`, `0xfeed5eee`, input/output pin bitmasks, `len(blob1)`, `1`, `flags`).
  * Blob 1: 16-byte envelope around `comp_chunk` (`len(comp_chunk)`, `1`, `comp_chunk`, `0`, `0`).
  * Blob 2: 6-byte zero trailer (`AAAAAAAA`).
"""

from __future__ import annotations

import base64
import os
import re
import struct
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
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
from .dawproject import BuildResult, _collect_section_markers
from .manifest import (
    SessionManifest,
    TrackSpec,
    MidiClipSpec,
    inspect_manifest_warnings,
    load_manifest,
)
from .paths import normalize_platform
from .external_plugins import ExternalInstrument, resolve_track_instruments
from .presets import prepare_session_presets
from .state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_VST3_ID,
    unpack_vst3_preset_raw,
)

REAPER_VST3_MAGIC = 0xFEED5EEE
REAPER_B64_WRAP = 128
REAPER_VERSION_STRING = "7.86/OSX64-clang"
REAPER_DEFAULT_PEAKCOL = 16576
_REAPER_TRAILER_BYTES = b"\x00" * 6
REAPER_MIDI_PPQ = 960
_MIDI_EVENT_RE = re.compile(r"^E \d+ [0-9a-fA-F]{2} [0-9a-fA-F]{2} [0-9a-fA-F]{2}$")

_REAPER_INI_LINE_RE = re.compile(
    r"^\s*([^=\r\n]+?)\s*=\s*[^,\r\n]+,(\d+)\{([0-9A-Fa-f]{32})\}?(?:,(.*))?$"
)
_VST_HEADER_ID_RE = re.compile(r"(\d+)\{([0-9A-Fa-f]{32})\}")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_REAPER_PLUGIN_ORDER = ("trado", "reza", "casal", "vital", "surge", "external")

_EXPECTED_COMP_PREFIXES: dict[str, tuple[bytes, ...]] = {
    TRADO_VST3_ID: (b"<TRADO", b"<?xml"),
    REZA_VST3_ID: (b"<REZA", b"<?xml"),
    CASAL_VST3_ID: (b"VC2!",),
    VITAL_VST3_ID: (b"VstW",),
    SURGE_XT_VST3_ID: (b"sub3",),
}
_ALL_VALID_COMP_PREFIXES: tuple[bytes, ...] = (b"<TRADO", b"<REZA", b"VC2!", b"VstW", b"sub3")


class ReaperValidationError(ValueError):
    """Raised when a generated or inspected REAPER .rpp project fails integrity checks."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid REAPER .rpp project ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


@dataclass(frozen=True)
class ReaperPluginSpec:
    """Verified REAPER VST3 plugin descriptor for `<VST ...>` serialization."""

    key: str
    display_name: str
    filename: str
    hash32: int
    class_id: str
    num_in: int
    num_out: int
    flags: int


DEFAULT_REAPER_PLUGINS: dict[str, ReaperPluginSpec] = {
    "trado": ReaperPluginSpec(
        key="trado",
        display_name="VST3: Trado (Valongo Audio)",
        filename="Trado.vst3",
        hash32=381999647,
        class_id=TRADO_VST3_ID,
        num_in=2,
        num_out=2,
        flags=0x0000FFFF,
    ),
    "reza": ReaperPluginSpec(
        key="reza",
        display_name="VST3i: Reza (Valongo Audio)",
        filename="Reza.vst3",
        hash32=181677688,
        class_id=REZA_VST3_ID,
        num_in=0,
        num_out=2,
        flags=0,
    ),
    "casal": ReaperPluginSpec(
        key="casal",
        display_name="VST3: Casal (Valongo Audio)",
        filename="Casal.vst3",
        hash32=1029959283,
        class_id=CASAL_VST3_ID,
        num_in=2,
        num_out=2,
        flags=0x0000FFFF,
    ),
    "vital": ReaperPluginSpec(
        key="vital",
        display_name="VST3i: Vital (Vital Audio)",
        filename="Vital.vst3",
        hash32=1854596000,
        class_id=VITAL_VST3_ID,
        num_in=0,
        num_out=2,
        flags=0x0000FFFF,
    ),
    "surge": ReaperPluginSpec(
        key="surge",
        display_name="VST3i: Surge XT (Surge Synth Team) (2->6ch)",
        filename="Surge_XT.vst3",
        hash32=661331015,
        class_id=SURGE_XT_VST3_ID,
        num_in=2,
        num_out=6,
        flags=0x0000FFFF,
    ),
}


def default_reaper_ini_path(
    home: Path | None = None,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    """Return the platform-standard REAPER `reaper-vstplugins64.ini` path."""
    resolved_home = (home or Path.home()).expanduser()
    source = env if env is not None else os.environ
    plat = normalize_platform(platform_name)
    if plat == "darwin":
        return resolved_home / "Library/Application Support/REAPER/reaper-vstplugins64.ini"
    if plat == "win32":
        appdata = source.get("APPDATA", "").strip()
        base = Path(appdata).expanduser() if appdata else (resolved_home / "AppData/Roaming")
        return base / "REAPER/reaper-vstplugins64.ini"
    xdg = source.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else (resolved_home / ".config")
    return base / "REAPER/reaper-vstplugins64.ini"


def parse_reaper_vstplugins_ini(ini_path: str | Path) -> dict[str, tuple[str, int]]:
    """Parse `reaper-vstplugins64.ini` and return `{CLASS_ID_UPPER: (filename, hash32)}`."""
    p = Path(ini_path).expanduser()
    if not p.is_file():
        return {}
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}

    found: dict[str, tuple[str, int]] = {}
    for line in text.splitlines():
        m = _REAPER_INI_LINE_RE.match(line)
        if not m:
            continue
        filename = m.group(1).strip()
        hash32 = int(m.group(2))
        class_id = m.group(3).upper()
        found[class_id] = (filename, hash32)
    return found


def resolve_reaper_plugin_specs(
    reaper_ini_path: str | Path | None = None,
) -> dict[str, ReaperPluginSpec]:
    """Return REAPER plugin specs updated from `reaper-vstplugins64.ini` when available."""
    ini_path = Path(reaper_ini_path).expanduser() if reaper_ini_path is not None else default_reaper_ini_path()
    ini_entries = parse_reaper_vstplugins_ini(ini_path)
    if not ini_entries:
        return dict(DEFAULT_REAPER_PLUGINS)

    resolved: dict[str, ReaperPluginSpec] = {}
    for key, spec in DEFAULT_REAPER_PLUGINS.items():
        hit = ini_entries.get(spec.class_id.upper())
        if hit is not None:
            filename, hash32 = hit
            resolved[key] = replace(spec, filename=filename, hash32=hash32)
        else:
            resolved[key] = spec
    return resolved


def _b64_wrap(data: bytes, width: int = REAPER_B64_WRAP) -> list[str]:
    encoded = base64.b64encode(data).decode("ascii")
    if not encoded:
        return []
    return [encoded[i : i + width] for i in range(0, len(encoded), width)]


def pack_reaper_vst3_blobs(
    spec: ReaperPluginSpec,
    comp_chunk: bytes,
) -> tuple[list[str], list[str], list[str]]:
    """Pack a VST3 `Comp` chunk into REAPER's 3 base64-wrapped `<VST ...>` blobs."""
    if not isinstance(comp_chunk, (bytes, bytearray)):
        raise TypeError("comp_chunk must be bytes")
    comp_bytes = bytes(comp_chunk)

    blob1 = struct.pack("<II", len(comp_bytes), 1) + comp_bytes + struct.pack("<II", 0, 0)

    b0_parts: list[bytes] = [
        struct.pack("<III", spec.hash32 & 0xFFFFFFFF, REAPER_VST3_MAGIC, spec.num_in),
    ]
    for i in range(spec.num_in):
        b0_parts.append(struct.pack("<Q", 1 << i))
    b0_parts.append(struct.pack("<I", spec.num_out))
    for i in range(spec.num_out):
        b0_parts.append(struct.pack("<Q", 1 << i))
    b0_parts.append(struct.pack("<III", len(blob1), 1, spec.flags & 0xFFFFFFFF))
    blob0 = b"".join(b0_parts)

    blob2 = _REAPER_TRAILER_BYTES
    return _b64_wrap(blob0), _b64_wrap(blob1), _b64_wrap(blob2)


def _decode_b64_blob(blob: str | Sequence[str], label: str) -> bytes:
    if isinstance(blob, str):
        joined = "".join(blob.split())
    else:
        joined = "".join(str(line).strip() for line in blob)
    if not joined:
        raise ValueError(f"{label} is empty")
    try:
        return base64.b64decode(joined, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{label} is not valid base64: {exc}") from exc


def unpack_reaper_vst3_blobs(
    b64_blobs: Sequence[str | Sequence[str]],
) -> tuple[int, int, int, bytes]:
    """Unpack REAPER's 3 `<VST ...>` base64 blobs into `(hash32, num_in, num_out, comp_chunk)`."""
    if len(b64_blobs) != 3:
        raise ValueError(f"Expected 3 base64 blobs, got {len(b64_blobs)}")

    blob0 = _decode_b64_blob(b64_blobs[0], "Blob 0")
    blob1 = _decode_b64_blob(b64_blobs[1], "Blob 1")
    blob2 = _decode_b64_blob(b64_blobs[2], "Blob 2")

    if len(blob0) < 28:
        raise ValueError(f"Blob 0 too short ({len(blob0)} bytes)")

    hash32, magic, num_in = struct.unpack_from("<III", blob0, 0)
    if magic != REAPER_VST3_MAGIC:
        raise ValueError(f"Invalid REAPER VST3 magic 0x{magic:08x} (expected 0x{REAPER_VST3_MAGIC:08x})")
    if num_in > 64:
        raise ValueError(f"Unreasonable num_in={num_in} in Blob 0")

    pos = 12 + num_in * 8
    if pos + 4 > len(blob0):
        raise ValueError("Truncated Blob 0 before num_out")
    (num_out,) = struct.unpack_from("<I", blob0, pos)
    if num_out > 64:
        raise ValueError(f"Unreasonable num_out={num_out} in Blob 0")
    pos += 4 + num_out * 8
    if pos + 12 != len(blob0):
        raise ValueError(f"Blob 0 size mismatch (expected {pos + 12} bytes, got {len(blob0)})")

    expected_blob1_len, blob0_ver, _flags = struct.unpack_from("<III", blob0, pos)
    if blob0_ver != 1:
        raise ValueError(f"Unexpected Blob 0 version {blob0_ver} (expected 1)")
    if expected_blob1_len != len(blob1):
        raise ValueError(
            f"Blob 1 length mismatch: Blob 0 declares {expected_blob1_len} bytes, got {len(blob1)}"
        )

    if len(blob1) < 16:
        raise ValueError(f"Blob 1 too short ({len(blob1)} bytes)")
    comp_len, present = struct.unpack_from("<II", blob1, 0)
    if present != 1:
        raise ValueError(f"Unexpected Blob 1 present flag {present} (expected 1)")
    if 8 + comp_len + 8 != len(blob1):
        raise ValueError(
            f"Blob 1 comp_chunk length mismatch: declares {comp_len} bytes, "
            f"expected total {16 + comp_len}, got {len(blob1)}"
        )
    comp_chunk = blob1[8 : 8 + comp_len]

    if len(blob2) != 6:
        raise ValueError(f"Blob 2 trailer must be 6 bytes, got {len(blob2)}")

    return hash32, num_in, num_out, comp_chunk


def _rpp_token(text: str) -> str:
    """A file name as one RPP token: quoted when it holds spaces."""
    return f'"{_escape_rpp_str(text)}"' if (" " in text or '"' in text) else text


def _escape_rpp_str(text: str) -> str:
    return text.replace('"', "'").replace("\r", " ").replace("\n", " ")


def _reaper_pan(normalized_pan: float) -> float:
    return max(-1.0, min(1.0, (float(normalized_pan) - 0.5) * 2.0))


def _hex_to_reaper_color(hex_color: str) -> int:
    s = hex_color.strip()
    if len(s) == 7 and s.startswith("#"):
        try:
            r = int(s[1:3], 16)
            g = int(s[3:5], 16)
            b = int(s[5:7], 16)
            return 0x01000000 | (b << 16) | (g << 8) | r
        except ValueError:
            pass
    return 0


def _slugify(title: str) -> str:
    slug = _SLUG_RE.sub("-", title.strip().lower()).strip("-")
    return slug or "session"


def _new_rpp_guid() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def _build_track_vst3_chunks(
    track: TrackSpec,
    manifest: SessionManifest,
    plugin_specs: dict[str, ReaperPluginSpec],
    external: ExternalInstrument | None = None,
) -> list[tuple[ReaperPluginSpec, bytes]]:
    """Build ordered `(ReaperPluginSpec, comp_chunk)` pairs for one track's `<FXCHAIN>`.

    The musician's own instrument (`external`) comes last with an empty chunk: REAPER loads it
    from its scanned file name and hash and the plugin starts with its own defaults.
    """
    by_kind: dict[str, tuple[ReaperPluginSpec, bytes]] = {}

    if external is not None and external.reaper_ready:
        by_kind["external"] = (
            ReaperPluginSpec(
                key="external",
                display_name=f"VST3i: {external.reaper_label}",
                filename=str(external.filename),
                hash32=int(external.hash32 or 0),
                class_id=external.class_id,
                num_in=0,
                num_out=2,
                flags=0,
            ),
            b"",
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
        by_kind["trado"] = (plugin_specs["trado"], comp)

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
        by_kind["reza"] = (plugin_specs["reza"], comp)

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
        by_kind["casal"] = (plugin_specs["casal"], comp)

    if track.vital is not None:
        _, blob = build_vital_vstpreset(
            track.vital.preset,
            role=track.vital.role or (track.role if track.role != "other" else None),
            allow_factory_casal_author=True,
            stamp_author="Valongo Audio",
        )
        _, comp = unpack_vst3_preset_raw(blob)
        by_kind["vital"] = (plugin_specs["vital"], comp)

    if track.surge is not None:
        _, blob = build_surge_vstpreset(
            track.surge.preset,
            role=track.surge.role or (track.role if track.role != "other" else None),
            stamp_author="Valongo Audio",
        )
        _, comp = unpack_vst3_preset_raw(blob)
        by_kind["surge"] = (plugin_specs["surge"], comp)

    return [by_kind[k] for k in _REAPER_PLUGIN_ORDER if k in by_kind]


def _fmt_seconds(value: float) -> str:
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return text or "0"


def _midi_item_lines(clip: MidiClipSpec, manifest: SessionManifest, indent: str) -> list[str]:
    """One REAPER `<ITEM>` with a `<SOURCE MIDI` holding a clip's notes (SPEC 10.8.1)."""
    tempo = float(manifest.tempo)
    sec_per_beat = 60.0 / tempo
    clip_end = max(1, round(clip.duration * REAPER_MIDI_PPQ))
    # (tick, offs before ons at one tick, status, data1, data2)
    events: list[tuple[int, int, int, int, int]] = []
    for note in clip.notes:
        start = round(note.time * REAPER_MIDI_PPQ)
        if start >= clip_end:
            continue
        stop = max(start + 1, min(round((note.time + note.duration) * REAPER_MIDI_PPQ), clip_end))
        velocity = max(1, min(127, round(note.velocity * 127)))
        events.append((start, 1, 0x90 | note.channel, note.key, velocity))
        events.append((stop, 0, 0x80 | note.channel, note.key, 0))
    events.sort()

    lines = [
        f"{indent}<ITEM",
        f"{indent}  POSITION {_fmt_seconds(clip.time * sec_per_beat)}",
        f"{indent}  LENGTH {_fmt_seconds(clip.duration * sec_per_beat)}",
        f"{indent}  LOOP 0",
        f'{indent}  NAME "{_escape_rpp_str(clip.name)}"',
        f"{indent}  IGUID {_new_rpp_guid()}",
        f"{indent}  <SOURCE MIDI",
        f"{indent}    HASDATA 1 {REAPER_MIDI_PPQ} QN",
    ]
    last = 0
    for tick, _, status, data1, data2 in events:
        lines.append(f"{indent}    E {tick - last} {status:02x} {data1:02x} {data2:02x}")
        last = tick
    lines.append(f"{indent}    E {clip_end - last} b0 7b 00")
    signature = manifest.time_signature
    lines.append(f"{indent}    IGNTEMPO 0 {tempo:g} {signature.numerator} {signature.denominator}")
    lines.append(f"{indent}    GUID {_new_rpp_guid()}")
    lines.append(f"{indent}  >")
    lines.append(f"{indent}>")
    return lines


def _render_rpp_text(
    manifest: SessionManifest,
    plugin_specs: dict[str, ReaperPluginSpec],
    external: dict[int, ExternalInstrument] | None = None,
) -> tuple[str, list[str]]:
    """Serialize a `SessionManifest` into REAPER `.rpp` text and return `(text, plugin_state_labels)`."""
    ts = int(time.time())
    tempo_str = f"{manifest.tempo:g}"
    ts_num = manifest.time_signature.numerator
    ts_den = manifest.time_signature.denominator
    master_vol = float(manifest.master.volume)
    master_pan = _reaper_pan(manifest.master.pan)
    master_mute = 1 if manifest.master.mute else 0

    lines: list[str] = [
        f'<REAPER_PROJECT 0.1 "{REAPER_VERSION_STRING}" {ts}',
        "  RIPPLE 0",
        "  GROUPOVERRIDE 0 0 0",
        "  AUTOXFADE 129",
        "  ENVATTACH 3",
        "  POOLEDENVATTACH 0",
        "  MIXERUIFLAGS 11 48",
        "  PEAKGAIN 1",
        "  FEEDBACK 0",
        "  PANLAW 1",
        "  PROJOFFS 0 0 0",
        "  MAXPROJLEN 0 600",
        "  GRID 3199 8 1 8 1 0 0 0",
        "  TIMEMODE 1 5 -1 30 0 0 -1",
        "  VIDEO_CONFIG 0 0 256",
        "  PANMODE 3",
        "  CURSOR 0",
        "  ZOOM 100 0 0",
        "  VZOOMEX 6 0",
        "  USE_REC_CFG 0",
        "  RECMODE 1",
        "  SMPTESYNC 0 30 100 40 1000 300 0 0 1 0 0",
        "  LOOP 0",
        "  LOOPGRAN 0 4",
        '  RECORD_PATH "" ""',
        f"  TEMPO {tempo_str} {ts_num} {ts_den} 0",
        "  PLAYRATE 1 0 0.25 4",
        "  SELECTION 0 0",
        "  SELECTION2 0 0",
        "  MASTERAUTOMODE 0",
        "  MASTERTRACKHEIGHT 0 0",
        f"  MASTERPEAKCOL {REAPER_DEFAULT_PEAKCOL}",
        f"  MASTERMUTESOLO {master_mute}",
        "  MASTERTRACKVIEW 0 0.6667 0.5 0.5 -1 -1 -1 0 0 0 -1 -1 0",
        "  MASTERHWOUT 0 0 1 0 0 0 0 -1",
        "  MASTER_NCH 2 2",
        f"  MASTER_VOLUME {master_vol:.6f} {master_pan:.6f} -1 -1 1",
    ]

    # Timeline cue markers (seconds from beats, BPM, and time signature)
    section_markers = _collect_section_markers(manifest)
    sec_per_beat = 60.0 / float(manifest.tempo)
    for idx, (m_name, m_beats, m_color) in enumerate(section_markers, start=1):
        t_sec = m_beats * sec_per_beat
        color_int = _hex_to_reaper_color(m_color)
        lines.append(f'  MARKER {idx} {t_sec:.6f} "{_escape_rpp_str(m_name)}" 0 {color_int} 1 R')

    plugin_state_labels: list[str] = []

    for track_index, track in enumerate(manifest.tracks):
        tr_guid = _new_rpp_guid()
        tr_vol = float(track.volume)
        tr_pan = _reaper_pan(track.pan)
        tr_mute = 1 if track.mute else 0
        tr_solo = 1 if track.solo else 0
        tr_color = _hex_to_reaper_color(track.color) or REAPER_DEFAULT_PEAKCOL

        vst_entries = _build_track_vst3_chunks(
            track, manifest, plugin_specs, (external or {}).get(track_index)
        )

        lines.append(f"  <TRACK {tr_guid}")
        lines.append(f'    NAME "{_escape_rpp_str(track.name)}"')
        lines.append(f"    PEAKCOL {tr_color}")
        lines.append("    BEAT -1")
        lines.append("    AUTOMODE 0")
        lines.append(f"    VOLPAN {tr_vol:.6f} {tr_pan:.6f} -1 -1 1")
        lines.append(f"    MUTESOLO {tr_mute} {tr_solo} 0")
        lines.append("    IPHASE 0")
        lines.append("    PLAYOFFS 0 1")
        lines.append("    ISBUS 0 0")
        lines.append("    BUSCOMP 0 0 0 0 0")
        lines.append("    SHOWINMIX 1 0.6667 0.5 1 0.5 -1 -1 -1")
        lines.append("    SEL 0")
        lines.append("    REC 0 0 1 0 0 0 0 0")
        lines.append("    VU 2")
        lines.append("    TRACKHEIGHT 0 0 0 0 0 0 0")
        lines.append("    INQ 0 0 0 0.5 100 0 0 100")
        lines.append("    NCHAN 2")
        lines.append("    FX 1")
        lines.append(f"    TRACKID {tr_guid}")
        lines.append("    PERF 0")
        lines.append("    MIDIOUT -1")
        lines.append("    MAINSEND 1 0")

        if vst_entries:
            lines.append("    <FXCHAIN")
            lines.append("      WNDRECT 0 0 0 0")
            lines.append("      SHOW 0")
            lines.append("      LASTSEL 0")
            lines.append("      DOCKED 0")
            for spec, comp_chunk in vst_entries:
                blob0_lines, blob1_lines, blob2_lines = (
                    ([], [], []) if spec.key == "external" else pack_reaper_vst3_blobs(spec, comp_chunk)
                )
                fx_guid = _new_rpp_guid()
                lines.append("      BYPASS 0 0 0")
                lines.append(
                    f'      <VST "{_escape_rpp_str(spec.display_name)}" {_rpp_token(spec.filename)} '
                    f'0 "" {spec.hash32}{{{spec.class_id}}} ""'
                )
                for b_line in blob0_lines:
                    lines.append(f"        {b_line}")
                for b_line in blob1_lines:
                    lines.append(f"        {b_line}")
                for b_line in blob2_lines:
                    lines.append(f"        {b_line}")
                lines.append("      >")
                lines.append("      FLOATPOS 0 0 0 0")
                lines.append(f"      FXID {fx_guid}")
                lines.append("      WAK 0 0")
                plugin_state_labels.append(f"{track.name}:{spec.key}")
            lines.append("    >")

        for clip in track.midi_clips:
            lines.extend(_midi_item_lines(clip, manifest, "    "))

        lines.append("  >")

    lines.append(">")
    return "\n".join(lines) + "\n", plugin_state_labels


def _split_vst_body_into_three_blobs(body_lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Split base64 lines inside a `<VST ...>` block into `(blob0, blob1, blob2)`."""
    if len(body_lines) < 3:
        raise ValueError(f"Expected at least 3 base64 lines inside <VST> block, got {len(body_lines)}")

    blob0_lines: list[str] = []
    idx = 0
    # Blob 0 terminates on the first line shorter than 128 chars or ending with '='.
    # Leave at least 2 lines for Blob 1 and Blob 2.
    while idx < len(body_lines) - 2:
        ln = body_lines[idx]
        blob0_lines.append(ln)
        idx += 1
        if len(ln) < REAPER_B64_WRAP or ln.endswith("="):
            break

    if not blob0_lines:
        raise ValueError("Missing Blob 0 in <VST> block")

    blob2_lines = [body_lines[-1]]
    blob1_lines = body_lines[idx:-1]
    if not blob1_lines:
        raise ValueError("Missing Blob 1 in <VST> block")
    return blob0_lines, blob1_lines, blob2_lines


def validate_reaper_project(path: str | Path) -> list[str]:
    """Validate a REAPER `.rpp` project file for structure, tempo, tracks, and VST3 blobs."""
    errors: list[str] = []
    p = Path(path).expanduser()
    if not p.is_file():
        return [f"REAPER project file not found: {p}"]

    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"Failed to read REAPER project file: {exc}"]

    raw_lines = text.splitlines()
    non_empty = [ln.strip() for ln in raw_lines if ln.strip()]
    if not non_empty:
        return ["REAPER project file is empty"]

    if not non_empty[0].startswith("<REAPER_PROJECT "):
        errors.append(f"Missing '<REAPER_PROJECT' header (got {non_empty[0]!r})")

    stack: list[str] = []
    has_tempo = False
    track_count = 0
    vst_index = 0

    in_vst = False
    vst_header = ""
    vst_body: list[str] = []
    item: dict[str, Any] | None = None
    item_index = 0

    for line_no, raw_line in enumerate(raw_lines, start=1):
        s = raw_line.strip()
        if not s:
            continue

        if in_vst:
            if s == ">":
                if stack and stack[-1] == "VST":
                    stack.pop()
                else:
                    errors.append(f"Line {line_no}: unexpected '>' closing <VST> block")
                vst_index += 1
                _validate_vst_block(vst_index, vst_header, vst_body, errors)
                in_vst = False
                vst_header = ""
                vst_body = []
                continue
            if s.startswith("<"):
                errors.append(f"Line {line_no}: unexpected nested block {s!r} inside <VST>")
                continue
            vst_body.append(s)
            continue

        if s.startswith("<"):
            tag = s[1:].split(None, 1)[0] if len(s) > 1 else ""
            stack.append(tag)
            if tag == "TRACK":
                track_count += 1
            elif tag == "VST":
                in_vst = True
                vst_header = s
                vst_body = []
            elif tag == "ITEM":
                item_index += 1
                item = {"index": item_index, "position": None, "length": None, "sources": 0, "hasdata": False}
            elif tag == "SOURCE" and item is not None:
                item["sources"] += 1
                item["midi"] = s.split()[1:2] == ["MIDI"]
            continue

        if s == ">":
            if not stack:
                errors.append(f"Line {line_no}: unmatched closing '>'")
            else:
                closed = stack.pop()
                if closed == "ITEM" and item is not None:
                    _validate_item(item, errors)
                    item = None
            continue

        if item is not None and stack and stack[-1] == "ITEM":
            key, _, value = s.partition(" ")
            if key in ("POSITION", "LENGTH"):
                try:
                    item[key.lower()] = float(value)
                except ValueError:
                    errors.append(f"Line {line_no}: non-numeric {key} {value!r}")
            continue

        if item is not None and stack and stack[-1] == "SOURCE" and item.get("midi"):
            if s.startswith("HASDATA"):
                parts = s.split()
                if len(parts) >= 3 and parts[1] == "1" and parts[2].isdigit() and int(parts[2]) > 0:
                    item["hasdata"] = True
                else:
                    errors.append(f"Line {line_no}: malformed HASDATA line {s!r}")
            elif s.startswith("E ") and not _MIDI_EVENT_RE.match(s):
                errors.append(f"Line {line_no}: malformed MIDI event {s!r}")
            continue

        if len(stack) == 1 and stack[0] == "REAPER_PROJECT" and s.startswith("TEMPO "):
            parts = s.split()
            if len(parts) < 4:
                errors.append(f"Line {line_no}: malformed TEMPO line {s!r}")
            else:
                try:
                    bpm = float(parts[1])
                    ts_num = int(parts[2])
                    ts_den = int(parts[3])
                    if bpm <= 0 or ts_num <= 0 or ts_den <= 0:
                        errors.append(f"Line {line_no}: TEMPO values must be positive ({s!r})")
                    else:
                        has_tempo = True
                except ValueError:
                    errors.append(f"Line {line_no}: non-numeric TEMPO values ({s!r})")

    if in_vst:
        errors.append("Unclosed <VST> block at end of file")
    if stack:
        errors.append(f"Unbalanced RPP blocks; unclosed tag(s): {stack}")
    if not has_tempo:
        errors.append("Missing valid project-level TEMPO line")
    if track_count < 1:
        errors.append("REAPER project must contain at least one <TRACK> block")

    return errors


def _validate_item(item: dict[str, Any], errors: list[str]) -> None:
    prefix = f"<ITEM #{item['index']}>"
    if item["position"] is None or item["position"] < 0:
        errors.append(f"{prefix}: POSITION must be a number >= 0")
    if item["length"] is None or item["length"] <= 0:
        errors.append(f"{prefix}: LENGTH must be a number > 0")
    if item["sources"] != 1 or not item.get("midi"):
        errors.append(f"{prefix}: expected exactly one <SOURCE MIDI")
    elif not item["hasdata"]:
        errors.append(f"{prefix}: <SOURCE MIDI has no valid HASDATA line")


def _validate_vst_block(index: int, header: str, body_lines: list[str], errors: list[str]) -> None:
    prefix = f"<VST #{index}>"
    m = _VST_HEADER_ID_RE.search(header)
    if not m:
        errors.append(f"{prefix}: missing '<hash32>{{<CLASS_ID>}}' token in header {header!r}")
        return
    hdr_hash32 = int(m.group(1))
    class_id = m.group(2).upper()

    if not body_lines and class_id not in _EXPECTED_COMP_PREFIXES:
        return  # the musician's own instrument: referenced without a state

    try:
        b0, b1, b2 = _split_vst_body_into_three_blobs(body_lines)
        blob_hash32, _num_in, _num_out, comp_chunk = unpack_reaper_vst3_blobs((b0, b1, b2))
    except ValueError as exc:
        errors.append(f"{prefix}: {exc}")
        return

    if blob_hash32 != hdr_hash32:
        errors.append(
            f"{prefix}: Blob 0 hash32 ({blob_hash32}) does not match header hash32 ({hdr_hash32})"
        )

    expected_prefixes = _EXPECTED_COMP_PREFIXES.get(class_id, _ALL_VALID_COMP_PREFIXES)
    if not any(comp_chunk.startswith(pfx) for pfx in expected_prefixes):
        head_preview = comp_chunk[:16]
        errors.append(
            f"{prefix}: invalid inner comp_chunk header {head_preview!r} for class_id {class_id}"
        )


def build_reaper_project(
    manifest_or_path: SessionManifest | str | Path,
    output_path: str | Path | None = None,
    *,
    sync_presets: bool = True,
    sync_vstpresets: bool = False,
    reaper_ini_path: str | Path | None = None,
) -> BuildResult:
    """Compile a Pazo `SessionManifest` (or manifest path) into a validated REAPER `.rpp` project."""
    if isinstance(manifest_or_path, SessionManifest):
        spec = manifest_or_path
        manifest_dir = spec.base_dir or Path.cwd()
    else:
        mpath = Path(manifest_or_path).expanduser().resolve()
        spec = load_manifest(mpath, validate_paths=True)
        manifest_dir = mpath.parent

    if output_path is None:
        out = (manifest_dir / f"{_slugify(spec.title)}.rpp").resolve()
    else:
        out = Path(output_path).expanduser().resolve()

    plugin_specs = resolve_reaper_plugin_specs(reaper_ini_path=reaper_ini_path)
    external, external_warnings = resolve_track_instruments(
        spec, reaper_ini_path=reaper_ini_path, need_reaper_data=True
    )
    rpp_text, plugin_state_labels = _render_rpp_text(spec, plugin_specs, external)

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_suffix(out.suffix + ".tmp")
    tmp_out.write_text(rpp_text, encoding="utf-8")

    errors = validate_reaper_project(tmp_out)
    if errors:
        tmp_out.unlink(missing_ok=True)
        raise ReaperValidationError(errors)

    tmp_out.replace(out)

    synced: tuple[Path, ...] = ()
    sync_warnings: tuple[str, ...] = ()
    if sync_presets or sync_vstpresets:
        prepared = prepare_session_presets(spec, include_vstpresets=sync_vstpresets)
        synced = prepared.written_files
        sync_warnings = prepared.warnings

    warnings = (
        tuple(inspect_manifest_warnings(spec))
        + tuple(external_warnings)
        + sync_warnings
    )

    return BuildResult(
        output_path=out,
        daw="reaper",
        track_count=len(spec.tracks),
        plugin_states=tuple(plugin_state_labels),
        synced_files=synced,
        warnings=warnings,
        **report_fields(
            spec,
            "REAPER project",
            out,
            warnings,
            external={i: e.name for i, e in external.items()},
        ),
    )
