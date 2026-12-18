"""Offline session bundle (SPEC §11). Implemented so far: the MIDI stage.

Trado and Casal tracks are played by the native `pazo-midi` helper from the same
plugin state Pazo embeds in the DAW project; tracks with `midi_clips` are written
by Pazo itself. Nothing is written unless every helper call succeeds.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .builders import (
    CasalBuildOptions,
    TradoBuildOptions,
    apply_casal_arrangement,
    apply_trado_arrangement,
    build_casal_state_xml,
    build_trado_state_xml,
)
from .link import pazo_midi_binary, probe_native_helper
from .manifest import SessionManifest, TrackSpec, load_manifest
from .native_check import check_song_natively
from .smf import (
    DEFAULT_PPQ,
    NOTE_OFF,
    NOTE_ON,
    MidiEvent,
    MidiSong,
    MidiTrack,
    SmfError,
    read_smf,
    rescale_tick,
    slice_song,
    tempo_from_bpm,
    write_smf,
)

HELPER_CHAINS = ("trado", "casal", "casal_vital", "casal_surge")
HELPER_TIMEOUT_S = 300.0
MIDI_EXPORT_FIX = "Run `pazo doctor` and check the 'pazo-midi MIDI Export' entry."

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_UNSAFE_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
# The names `_part_filename` gives: a rerun removes only files of this shape from `midi/parts/`.
_PART_FILE_RE = re.compile(r".+ - .+ - \d{2,}( .+)? \(\d+b\)\.mid")


class BundleError(RuntimeError):
    """A bundle failure with a stable `code` and the CLI exit code of SPEC §11.5."""

    def __init__(self, code: str, message: str, exit_code: int) -> None:
        self.code = code
        self.exit_code = exit_code
        super().__init__(message)


@dataclass(frozen=True)
class TrackMidi:
    index: int  # 1-based manifest position
    name: str
    chain: str
    path: Path | None
    renderer: str  # "pazo-midi", "clips" or "none"
    skipped_reason: str | None = None
    pitch_classes: tuple[int, ...] | None = None  # C = 0, None when no file was exported


@dataclass(frozen=True)
class MidiStage:
    out_dir: Path
    tracks: tuple[TrackMidi, ...]
    song_path: Path
    report: dict[str, Any]
    warnings: tuple[str, ...]


def _slugify(name: str) -> str:
    return _SLUG_RE.sub("-", name.strip().lower()).strip("-") or "track"


def ticks_per_bar(manifest: SessionManifest, ppq: int) -> int:
    signature = manifest.time_signature
    return ppq * 4 * signature.numerator // signature.denominator


def sequencer_state_xml(track: TrackSpec, manifest: SessionManifest) -> str:
    """The Trado/Casal state XML embedded in the project, with the arrangement applied."""
    if track.trado is not None:
        trado = track.trado
        song: Any = (
            apply_trado_arrangement(trado.song, manifest.arrangement)
            if manifest.arrangement
            else trado.song
        )
        return build_trado_state_xml(
            song,
            kit_source=trado.kit,
            options=TradoBuildOptions(
                link_send=trado.link_send,
                song_mode=trado.song_mode,
                active=trado.active,
                channel=trado.channel,
                sync=trado.sync,
            ),
        )
    casal = track.casal
    assert casal is not None, "helper chains carry a trado or casal block"
    song = (
        apply_casal_arrangement(casal.song, manifest.arrangement)
        if manifest.arrangement
        else casal.song
    )
    return build_casal_state_xml(
        song,
        CasalBuildOptions(
            track=casal.track,
            role=track.role,
            synth_profile=casal.synth_profile,
            link=casal.link,
            song_mode=casal.song_mode,
            follow_trado=casal.follow_trado,
            active=casal.active,
            own_harmony=casal.own_harmony,
        ),
    )


def _run_helper(binary: Path, args: list[str], track_name: str) -> dict[str, Any]:
    """Call `pazo-midi` and return its JSON object; `stderr` is never parsed."""
    try:
        proc = subprocess.run(
            [str(binary), *args],
            capture_output=True,
            text=True,
            timeout=HELPER_TIMEOUT_S,
            check=False,
        )
        reply = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise BundleError(
            "midi_export_failed", f"pazo-midi failed on track '{track_name}': {exc}", 4
        ) from exc
    if proc.returncode != 0 or not isinstance(reply, dict) or reply.get("status") != "ok":
        reply = reply if isinstance(reply, dict) else {}
        raise BundleError(
            "midi_export_failed",
            f"pazo-midi failed on track '{track_name}' (exit {proc.returncode}, "
            f"{reply.get('code', 'no code')}): {reply.get('message', 'no message')}",
            4,
        )
    return reply


def _song_rejection(track: TrackSpec, env: dict[str, str] | None) -> BundleError | None:
    """The plugin's own reason when it refuses the track's source song (SPEC §11.5)."""
    if track.trado is not None:
        plugin, song = "trado", track.trado.song
    elif track.casal is not None:
        plugin, song = "casal", track.casal.song
    else:
        return None
    check = check_song_natively(song, plugin, env=env)
    if check.status != "rejected":
        return None
    return BundleError(
        "invalid_song",
        f"{plugin.title()} rejects the song of track '{track.name}' ({song}): {check.message}. "
        "Fix the song, check it with validate_asset, then build again.",
        4,
    )


def _clips_song(track: TrackSpec, manifest: SessionManifest) -> MidiSong:
    """Format 0 SMF of a track's `midi_clips`; times are in quarter-note beats."""
    events: list[MidiEvent] = []
    end = 0
    for clip in track.midi_clips:
        clip_end = round((clip.time + clip.duration) * DEFAULT_PPQ)
        end = max(end, clip_end)
        for note in clip.notes:
            start = round((clip.time + note.time) * DEFAULT_PPQ)
            if start >= clip_end:
                continue
            stop = round((clip.time + note.time + note.duration) * DEFAULT_PPQ)
            stop = max(start + 1, min(stop, clip_end))
            velocity = max(1, min(127, round(note.velocity * 127)))
            events.append(MidiEvent(start, NOTE_ON | note.channel, note.key, velocity))
            events.append(MidiEvent(stop, NOTE_OFF | note.channel, note.key, 0))
    return MidiSong(
        tracks=[MidiTrack(track.name, events, end)],
        tempos=[(0, tempo_from_bpm(manifest.tempo))],
        time_signatures=[
            (0, manifest.time_signature.numerator, manifest.time_signature.denominator)
        ],
        format=0,
    )


def _merged_track(name: str, source: MidiSong) -> MidiTrack:
    events = [
        MidiEvent(rescale_tick(e.tick, source.ppq, DEFAULT_PPQ), e.status, e.data1, e.data2)
        for e in source.events()
    ]
    end = max((t.end_tick for t in source.tracks), default=0)
    return MidiTrack(name, events, rescale_tick(end, source.ppq, DEFAULT_PPQ))


def _sections(
    manifest: SessionManifest,
    info_parts: list[dict[str, Any]],
) -> list[tuple[str, int]]:
    """`(name, bars)` of the arrangement, else of the parts `pazo-midi info` reports."""
    if manifest.arrangement:
        return [(s.name, s.bars) for s in manifest.arrangement]
    return [(str(p.get("name", "")), int(p.get("bars", 0))) for p in info_parts]


def _safe_name(text: str) -> str:
    return _UNSAFE_NAME_RE.sub("-", text).strip(" .")[:60]


def _part_filename(song: str, track: str, number: int, part: str, bars: int) -> str:
    label = f"{number:02d} {_safe_name(part)}".rstrip()
    return f"{_safe_name(song) or 'Song'} - {_safe_name(track) or 'Track'} - {label} ({bars}b).mid"


def _part_files(
    manifest: SessionManifest,
    merged: list[MidiTrack],
    sections: list[tuple[str, int]],
) -> list[tuple[dict[str, Any], MidiSong]]:
    """One SMF per track and section with notes, with its `bundle.json` entry."""
    bar = ticks_per_bar(manifest, DEFAULT_PPQ)
    tempos = [(0, tempo_from_bpm(manifest.tempo))]
    signature = manifest.time_signature
    names = [_safe_name(t.name).lower() for t in merged]
    files: list[tuple[dict[str, Any], MidiSong]] = []
    for index, track in enumerate(merged, start=1):
        label = track.name
        if names.count(names[index - 1]) > 1:
            label = f"{label} [{index}]"
        whole = MidiSong(
            tracks=[track],
            tempos=tempos,
            time_signatures=[(0, signature.numerator, signature.denominator)],
        )
        start = 0
        for number, (part, bars) in enumerate(sections, start=1):
            piece = slice_song(
                whole, start, start + bars * bar, name=track.name, lead_in=DEFAULT_PPQ // 16
            )
            start += bars * bar
            if not any(e.kind == NOTE_ON for e in piece.tracks[0].events):
                continue
            filename = _part_filename(manifest.title, label, number, part, bars)
            entry = {
                "track": index,
                "part": number,
                "name": part,
                "bars": bars,
                "midi": f"midi/parts/{filename}",
            }
            files.append((entry, piece))
    return files


def _section_markers(
    manifest: SessionManifest,
    sections: list[tuple[str, int]],
) -> list[tuple[int, str]]:
    bar = ticks_per_bar(manifest, DEFAULT_PPQ)
    markers, tick = [], 0
    for name, bars in sections:
        markers.append((tick, name))
        tick += bars * bar
    return markers


def render_session_midi(
    manifest: SessionManifest,
    out_dir: str | Path,
    *,
    require_all: bool = False,
    write_report: bool = True,
    env: dict[str, str] | None = None,
) -> MidiStage:
    """Write `midi/NN-<slug>.mid`, `midi/song.mid`, `midi/parts/` and `bundle.json`.

    Without `pazo-midi`, Trado/Casal tracks are skipped; `require_all` turns that
    into an error. A failing helper call is always an error, and writes nothing.
    """
    started = time.monotonic()
    out = Path(out_dir).expanduser().resolve()
    helper_tracks = [t for t in manifest.tracks if t.chain in HELPER_CHAINS]
    binary = pazo_midi_binary(env=env)
    available, reason = probe_native_helper(binary) if helper_tracks else (False, "")

    def unavailable() -> BundleError:
        names = ", ".join(f"'{t.name}'" for t in helper_tracks)
        return BundleError(
            "midi_export_unavailable",
            f"MIDI export of track(s) {names} needs pazo-midi: {reason} {MIDI_EXPORT_FIX}",
            3,
        )

    if helper_tracks and not available and require_all:
        raise unavailable()
    renderable = [
        t
        for t in manifest.tracks
        if (available if t.chain in HELPER_CHAINS else bool(t.midi_clips))
    ]
    if not renderable:
        if helper_tracks:
            raise unavailable()
        raise BundleError("nothing_to_render", "No track has MIDI to export.", 3)

    midi_dir = out / "midi"
    midi_dir.mkdir(parents=True, exist_ok=True)
    tracks: list[TrackMidi] = []
    merged: list[MidiTrack] = []
    warnings: list[str] = []
    info_parts: list[dict[str, Any]] = []
    signature = f"{manifest.time_signature.numerator}/{manifest.time_signature.denominator}"

    with tempfile.TemporaryDirectory(prefix=".midi-", dir=midi_dir) as tmp:
        staging = Path(tmp)
        pending: list[Path] = []
        for index, track in enumerate(manifest.tracks, start=1):
            filename = f"{index:02d}-{_slugify(track.name)}.mid"
            staged = staging / filename
            renderer, skipped = "none", None
            if track.chain in HELPER_CHAINS:
                if not available:
                    skipped = f"pazo-midi unavailable: {reason}"
                else:
                    state = staging / f"{index:02d}.xml"
                    state.write_text(sequencer_state_xml(track, manifest), encoding="utf-8")
                    try:
                        _run_helper(
                            binary,
                            [
                                "render",
                                "--state",
                                str(state),
                                "--out",
                                str(staged),
                                "--bpm",
                                f"{manifest.tempo:g}",
                                "--time-sig",
                                signature,
                            ],
                            track.name,
                        )
                    except BundleError as exc:
                        rejection = _song_rejection(track, env)
                        if rejection is None:
                            raise
                        raise rejection from exc
                    if not manifest.arrangement and not info_parts:
                        info = _run_helper(
                            binary,
                            ["info", "--state", str(state), "--time-sig", signature],
                            track.name,
                        )
                        info_parts = [p for p in info.get("parts", []) if isinstance(p, dict)]
                    renderer = "pazo-midi"
            elif track.midi_clips:
                write_smf(staged, _clips_song(track, manifest))
                renderer = "clips"
            else:
                skipped = "no midi_clips"

            pitch_classes = None
            if renderer == "none":
                merged.append(MidiTrack(track.name))
                warnings.append(f"Track '{track.name}' has no MIDI file: {skipped}")
            else:
                try:
                    midi_track = _merged_track(track.name, read_smf(staged))
                except (OSError, SmfError) as exc:
                    raise BundleError(
                        "midi_export_failed",
                        f"Unreadable MIDI for track '{track.name}': {exc}",
                        4,
                    ) from exc
                merged.append(midi_track)
                pitch_classes = tuple(sorted({
                    event.data1 % 12 for event in midi_track.events
                    if event.kind == 0x90 and event.data2 > 0
                }))
                pending.append(staged)
            tracks.append(
                TrackMidi(
                    index,
                    track.name,
                    track.chain,
                    midi_dir / filename if renderer != "none" else None,
                    renderer,
                    skipped,
                    pitch_classes,
                )
            )

        sections = _sections(manifest, info_parts)
        song = MidiSong(
            tracks=merged,
            tempos=[(0, tempo_from_bpm(manifest.tempo))],
            time_signatures=[
                (0, manifest.time_signature.numerator, manifest.time_signature.denominator)
            ],
            markers=_section_markers(manifest, sections),
        )
        write_smf(staging / "song.mid", song, title=manifest.title)
        pending.append(staging / "song.mid")
        parts = _part_files(manifest, merged, sections)
        for entry, piece in parts:
            write_smf(staging / "parts" / Path(entry["midi"]).name, piece)
        for staged in pending:
            os.replace(staged, midi_dir / staged.name)

        parts_dir = midi_dir / "parts"
        written = {Path(entry["midi"]).name for entry, _ in parts}
        if parts:
            parts_dir.mkdir(exist_ok=True)
        for filename in written:
            os.replace(staging / "parts" / filename, parts_dir / filename)
        if parts_dir.is_dir():
            for old in parts_dir.iterdir():
                if old.name not in written and _PART_FILE_RE.fullmatch(old.name):
                    old.unlink()

    bars = sum(s.bars for s in manifest.arrangement) or math.ceil(
        max((t.end_tick for t in merged), default=0) / ticks_per_bar(manifest, DEFAULT_PPQ)
    )
    # Whole PPQ first: ticks_per_bar(manifest, 1) floors 7/8 to 3 beats.
    seconds_per_bar = ticks_per_bar(manifest, DEFAULT_PPQ) / DEFAULT_PPQ * 60.0 / manifest.tempo
    report: dict[str, Any] = {
        "schema": 1,
        "mode": "midi",
        "window": {
            "start_bar": 1,
            "bars": bars,
            "start_s": 0.0,
            "end_s": round(bars * seconds_per_bar, 6),
        },
        "tracks": [
            {
                "index": t.index,
                "name": t.name,
                "chain": t.chain,
                "midi": t.path.relative_to(out).as_posix() if t.path else None,
                "stem": None,
                "renderer": t.renderer,
                "skipped_reason": t.skipped_reason,
                "pitch_classes": list(t.pitch_classes) if t.pitch_classes is not None else None,
            }
            for t in tracks
        ],
        "parts": [entry for entry, _ in parts],
        "preview": None,
        "not_applied": ["insert_fx", "sends"],
        "warnings": warnings,
        "timings_s": {"midi": round(time.monotonic() - started, 3)},
    }
    if write_report:
        tmp_report = out / "bundle.json.tmp"
        tmp_report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(tmp_report, out / "bundle.json")

    return MidiStage(out, tuple(tracks), midi_dir / "song.mid", report, tuple(warnings))


def build_session_bundle(
    manifest_or_path: SessionManifest | str | Path,
    *,
    mode: str = "midi",
    out_dir: str | Path | None = None,
) -> MidiStage:
    """Build the bundle of a session; `out_dir` defaults to the manifest's folder."""
    if mode != "midi":
        raise BundleError("usage", f"Mode {mode!r} is not implemented yet; use 'midi'.", 2)
    if isinstance(manifest_or_path, SessionManifest):
        manifest = manifest_or_path
        default_dir = manifest.base_dir or Path.cwd()
    else:
        path = Path(manifest_or_path).expanduser().resolve()
        manifest = load_manifest(path, validate_paths=True)
        default_dir = path.parent
    return render_session_midi(manifest, out_dir if out_dir is not None else default_dir)
