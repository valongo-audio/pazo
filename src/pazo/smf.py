"""Pure-Python Standard MIDI File reader and writer (SPEC §11.3).

Reads formats 0 and 1 with a ticks-per-quarter division. Channel messages stay in
their track; tempo, time signature and markers are collected for the whole file.
A note-on with velocity 0 is read as a note-off.
"""

from __future__ import annotations

import os
import struct
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PPQ = 960
DEFAULT_TEMPO_US = 500_000  # 120 BPM
CHASED_CONTROLLERS = (1, 64, 74)

NOTE_OFF = 0x80
NOTE_ON = 0x90
CONTROL_CHANGE = 0xB0
PITCH_BEND = 0xE0
_ONE_DATA_BYTE = (0xC0, 0xD0)

_META_TRACK_NAME = 0x03
_META_MARKER = 0x06
_META_END_OF_TRACK = 0x2F
_META_TEMPO = 0x51
_META_TIME_SIGNATURE = 0x58


class SmfError(ValueError):
    """Raised for a file that is not a readable Standard MIDI File."""


@dataclass(frozen=True)
class MidiEvent:
    """A channel message at an absolute tick. `data2` is 0 for one-byte messages."""

    tick: int
    status: int
    data1: int
    data2: int = 0

    @property
    def kind(self) -> int:
        return self.status & 0xF0

    @property
    def channel(self) -> int:
        return self.status & 0x0F


@dataclass
class MidiTrack:
    name: str = ""
    events: list[MidiEvent] = field(default_factory=list)
    end_tick: int = 0


@dataclass
class MidiSong:
    """A parsed (or to be written) SMF.

    `tempos` holds `(tick, microseconds_per_quarter)`, `time_signatures` holds
    `(tick, numerator, denominator)` and `markers` holds `(tick, text)`.
    """

    ppq: int = DEFAULT_PPQ
    tracks: list[MidiTrack] = field(default_factory=list)
    tempos: list[tuple[int, int]] = field(default_factory=list)
    time_signatures: list[tuple[int, int, int]] = field(default_factory=list)
    markers: list[tuple[int, str]] = field(default_factory=list)
    format: int = 1

    def events(self) -> list[MidiEvent]:
        """All channel messages of all tracks in playing order."""
        return _ordered(e for track in self.tracks for e in track.events)


@dataclass(frozen=True)
class SmfNote:
    start: int
    length: int
    channel: int
    note: int
    vel: int


def tempo_from_bpm(bpm: float) -> int:
    return round(60_000_000 / bpm)


def rescale_tick(tick: int, from_ppq: int, to_ppq: int) -> int:
    return (tick * to_ppq * 2 + from_ppq) // (from_ppq * 2)


def _order_key(event: MidiEvent) -> tuple[int, int]:
    # At one tick: note-offs, then controllers, then note-ons.
    rank = 0 if event.kind == NOTE_OFF else 2 if event.kind == NOTE_ON else 1
    return event.tick, rank


def _ordered(events: Iterable[MidiEvent]) -> list[MidiEvent]:
    return sorted(events, key=_order_key)


# --- Reading -----------------------------------------------------------------


def _read_varlen(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    for _ in range(4):
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos
    raise SmfError("variable-length quantity longer than 4 bytes")


def _read_track(data: bytes, song: MidiSong) -> MidiTrack:
    track = MidiTrack()
    pos = 0
    tick = 0
    running: int | None = None
    while pos < len(data):
        delta, pos = _read_varlen(data, pos)
        tick += delta
        byte = data[pos]

        if byte == 0xFF:
            kind = data[pos + 1]
            length, pos = _read_varlen(data, pos + 2)
            payload = data[pos : pos + length]
            if len(payload) != length:
                raise SmfError("truncated meta event")
            pos += length
            running = None
            if kind == _META_END_OF_TRACK:
                break
            if kind == _META_TRACK_NAME and not track.name:
                track.name = payload.decode("utf-8", "replace")
            elif kind == _META_MARKER:
                song.markers.append((tick, payload.decode("utf-8", "replace")))
            elif kind == _META_TEMPO and length == 3:
                song.tempos.append((tick, int.from_bytes(payload, "big")))
            elif kind == _META_TIME_SIGNATURE and length >= 2:
                song.time_signatures.append((tick, payload[0], 1 << payload[1]))
            continue

        if byte in (0xF0, 0xF7):
            length, pos = _read_varlen(data, pos + 1)
            pos += length
            running = None
            continue

        if byte & 0x80:
            if byte >= 0xF0:
                raise SmfError(f"unexpected status byte 0x{byte:02X}")
            running = byte
            pos += 1
        if running is None:
            raise SmfError("data byte without a running status")

        status = running
        data1 = data[pos]
        pos += 1
        data2 = 0
        if status & 0xF0 not in _ONE_DATA_BYTE:
            data2 = data[pos]
            pos += 1
        if data1 > 127 or data2 > 127:
            raise SmfError("data byte out of range")
        if status & 0xF0 == NOTE_ON and data2 == 0:
            status = NOTE_OFF | (status & 0x0F)
        track.events.append(MidiEvent(tick, status, data1, data2))

    track.end_tick = tick
    return track


def parse_smf(data: bytes) -> MidiSong:
    if len(data) < 14 or data[:4] != b"MThd":
        raise SmfError("missing MThd header")
    header_len, fmt, num_tracks, division = struct.unpack_from(">IHHH", data, 4)
    if fmt not in (0, 1):
        raise SmfError(f"unsupported SMF format {fmt}")
    if division & 0x8000 or division == 0:
        raise SmfError("only ticks-per-quarter divisions are supported")

    song = MidiSong(ppq=division, format=fmt)
    pos = 8 + header_len
    try:
        while pos + 8 <= len(data) and len(song.tracks) < num_tracks:
            chunk_id = data[pos : pos + 4]
            (length,) = struct.unpack_from(">I", data, pos + 4)
            chunk = data[pos + 8 : pos + 8 + length]
            if len(chunk) != length:
                raise SmfError("truncated chunk")
            pos += 8 + length
            if chunk_id == b"MTrk":
                song.tracks.append(_read_track(chunk, song))
    except IndexError as exc:
        raise SmfError("truncated track data") from exc

    if len(song.tracks) != num_tracks:
        raise SmfError(f"header declares {num_tracks} tracks, found {len(song.tracks)}")
    song.tempos.sort(key=lambda t: t[0])
    song.time_signatures.sort(key=lambda t: t[0])
    song.markers.sort(key=lambda t: t[0])
    return song


def read_smf(path: str | Path) -> MidiSong:
    return parse_smf(Path(path).read_bytes())


# --- Writing -----------------------------------------------------------------


def _varlen(value: int) -> bytes:
    if not 0 <= value <= 0x0FFFFFFF:
        raise SmfError(f"delta time out of range: {value}")
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(out))


def _meta(kind: int, payload: bytes) -> bytes:
    return bytes((0xFF, kind)) + _varlen(len(payload)) + payload


def _conductor_messages(song: MidiSong) -> list[tuple[int, bytes]]:
    messages = [(tick, _meta(_META_TEMPO, us.to_bytes(3, "big"))) for tick, us in song.tempos]
    messages += [
        (tick, _meta(_META_TIME_SIGNATURE, bytes((num, den.bit_length() - 1, 24, 8))))
        for tick, num, den in song.time_signatures
    ]
    messages += [(tick, _meta(_META_MARKER, text.encode("utf-8"))) for tick, text in song.markers]
    return sorted(messages, key=lambda m: m[0])


def _channel_messages(events: Iterable[MidiEvent]) -> list[tuple[int, bytes]]:
    messages = []
    for e in _ordered(events):
        size = 2 if e.kind in _ONE_DATA_BYTE else 3
        messages.append((e.tick, bytes((e.status, e.data1, e.data2))[:size]))
    return messages


def _track_chunk(name: str, messages: Sequence[tuple[int, bytes]], end_tick: int) -> bytes:
    body = bytearray()
    if name:
        body += _varlen(0) + _meta(_META_TRACK_NAME, name.encode("utf-8"))
    last = 0
    # Stable by tick: metas given first stay ahead of the notes of the same tick.
    for tick, message in sorted(messages, key=lambda m: m[0]):
        body += _varlen(tick - last) + message
        last = tick
    body += _varlen(max(0, end_tick - last)) + _meta(_META_END_OF_TRACK, b"")
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def serialize_smf(song: MidiSong, *, title: str = "") -> bytes:
    """Serialize `song` as format 0 or as format 1 with a conductor track.

    Format 1 puts `title`, tempos, time signatures and markers in the conductor
    and writes one named track per `song.tracks`. Format 0 takes one track.
    """
    conductor = _conductor_messages(song)
    end = max((t.end_tick for t in song.tracks), default=0)
    if song.format == 0:
        if len(song.tracks) != 1:
            raise SmfError("format 0 takes exactly one track")
        track = song.tracks[0]
        chunks = [_track_chunk(track.name or title, conductor + _channel_messages(track.events), end)]
    elif song.format == 1:
        chunks = [_track_chunk(title, conductor, end)]
        chunks += [
            _track_chunk(t.name, _channel_messages(t.events), t.end_tick) for t in song.tracks
        ]
    else:
        raise SmfError(f"unsupported SMF format {song.format}")
    header = b"MThd" + struct.pack(">IHHH", 6, song.format, len(chunks), song.ppq)
    return header + b"".join(chunks)


def write_smf(path: str | Path, song: MidiSong, *, title: str = "") -> Path:
    """Write `song` atomically (temporary file in the same folder, then rename)."""
    out = Path(path)
    data = serialize_smf(song, title=title)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=out.name, suffix=".tmp", dir=out.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, out)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return out


# --- Playing -----------------------------------------------------------------


def notes_from_events(events: Iterable[MidiEvent], end_tick: int = 0) -> list[SmfNote]:
    """Pair note-ons with note-offs (first in, first out per channel and key).

    A note without a note-off lasts until the later of `end_tick` and the last event.
    """
    ordered = _ordered(events)
    last = max([end_tick] + [e.tick for e in ordered])
    sounding: dict[tuple[int, int], list[MidiEvent]] = {}
    notes: list[SmfNote] = []

    def close(on: MidiEvent, tick: int) -> None:
        notes.append(SmfNote(on.tick, tick - on.tick, on.channel, on.data1, on.data2))

    for e in ordered:
        if e.kind == NOTE_ON:
            sounding.setdefault((e.channel, e.data1), []).append(e)
        elif e.kind == NOTE_OFF:
            pending = sounding.get((e.channel, e.data1))
            if pending:
                close(pending.pop(0), e.tick)
    for pending in sounding.values():
        for on in pending:
            close(on, last)
    return sorted(notes, key=lambda n: (n.start, n.note, n.channel))


def events_seconds(song: MidiSong) -> list[tuple[float, int, int, int]]:
    """All channel messages as `(t_s, b0, b1, b2)`, following the tempo map."""
    tempos = list(song.tempos)
    result = []
    anchor_tick, anchor_s, tempo = 0, 0.0, DEFAULT_TEMPO_US
    index = 0
    for e in song.events():
        while index < len(tempos) and tempos[index][0] <= e.tick:
            tick, next_tempo = tempos[index]
            anchor_s += (tick - anchor_tick) * tempo / (song.ppq * 1e6)
            anchor_tick, tempo = tick, next_tempo
            index += 1
        t_s = anchor_s + (e.tick - anchor_tick) * tempo / (song.ppq * 1e6)
        result.append((t_s, e.status, e.data1, e.data2))
    return result


def chase(
    events: Sequence[tuple[float, int, int, int]],
    t: float,
) -> list[tuple[float, int, int, int]]:
    """Messages that rebuild at `t` the state left by the events before it.

    Per channel: the last CC 1, 64 and 74 and the last pitch bend, then a note-on
    for every note still sounding. A note released exactly at `t` is not sounding.
    """
    controllers: dict[tuple[int, int], int] = {}
    bends: dict[int, tuple[int, int]] = {}
    sounding: dict[tuple[int, int], list[int]] = {}
    for time_s, status, data1, data2 in events:
        kind, channel = status & 0xF0, status & 0x0F
        released = kind == NOTE_OFF or (kind == NOTE_ON and data2 == 0)
        if time_s > t or (time_s == t and not released):
            continue
        if released:
            if sounding.get((channel, data1)):
                sounding[(channel, data1)].pop(0)
        elif kind == NOTE_ON:
            sounding.setdefault((channel, data1), []).append(data2)
        elif kind == CONTROL_CHANGE and data1 in CHASED_CONTROLLERS:
            controllers[(channel, data1)] = data2
        elif kind == PITCH_BEND:
            bends[channel] = (data1, data2)

    chased = [(t, CONTROL_CHANGE | ch, cc, value) for (ch, cc), value in sorted(controllers.items())]
    chased += [(t, PITCH_BEND | ch, lsb, msb) for ch, (lsb, msb) in sorted(bends.items())]
    chased += [
        (t, NOTE_ON | ch, key, vels[-1]) for (ch, key), vels in sorted(sounding.items()) if vels
    ]
    return chased


# --- Cropping ----------------------------------------------------------------


def _in_force(changes: Sequence[tuple], tick: int) -> list[tuple]:
    """The change in force at `tick` (moved to 0) from a tick-ordered list."""
    before = [c for c in changes if c[0] <= tick]
    return [(0, *before[-1][1:])] if before else []


def slice_song(song: MidiSong, start: int, end: int, *, name: str = "", lead_in: int = 0) -> MidiSong:
    """The window `[start, end)` of `song` as a format 0 song that starts at tick 0.

    A note belongs to the window where it starts and is cut at its end; a note held
    from before is not struck again. A groove can push a downbeat just ahead of the
    bar line, so a note up to `lead_in - 1` ticks before an inner boundary belongs to
    the window after it, at its start. Controllers and pitch bend set before `start`
    are restated at tick 0, and a bend, sustain or portamento left on is released.
    """
    events = song.events()
    song_end = max((t.end_tick for t in song.tracks), default=0)
    first = start - lead_in if start > 0 else start
    last = end - lead_in if end < song_end else end
    length = end - start
    out: list[MidiEvent] = []

    state: dict[tuple[int, int, int], MidiEvent] = {}
    for e in events:
        if e.tick < start and e.kind in (CONTROL_CHANGE, PITCH_BEND):
            state[(e.status, e.kind, e.data1 if e.kind == CONTROL_CHANGE else 0)] = e
    out += [MidiEvent(0, e.status, e.data1, e.data2) for _, e in sorted(state.items())]

    for note in notes_from_events(events, song_end):
        if not first <= note.start < last:
            continue
        on = max(0, note.start - start)
        off = max(on + 1, min(note.start + note.length, end) - start)
        out.append(MidiEvent(on, NOTE_ON | note.channel, note.note, note.vel))
        out.append(MidiEvent(off, NOTE_OFF | note.channel, note.note, 0))
    out += [
        MidiEvent(e.tick - start, e.status, e.data1, e.data2)
        for e in events
        if start <= e.tick < end and e.kind not in (NOTE_ON, NOTE_OFF)
    ]

    left: dict[tuple[int, int], MidiEvent] = {}
    for e in sorted(out, key=lambda e: e.tick):
        if e.kind == PITCH_BEND:
            left[(e.status, -1)] = e
        elif e.kind == CONTROL_CHANGE and e.data1 in (64, 65):
            left[(e.status, e.data1)] = e
    for (status, controller), e in sorted(left.items()):
        if controller < 0 and (e.data1, e.data2) != (0, 64):
            out.append(MidiEvent(length, status, 0, 64))
        elif controller >= 0 and e.data2 >= 64:
            out.append(MidiEvent(length, status, controller, 0))

    return MidiSong(
        ppq=song.ppq,
        tracks=[MidiTrack(name, _ordered(out), length)],
        tempos=_in_force(song.tempos, start),
        time_signatures=_in_force(song.time_signatures, start),
        format=0,
    )
