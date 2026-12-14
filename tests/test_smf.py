"""Tests for the pure-Python Standard MIDI File reader and writer."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from pazo.smf import (
    MidiEvent,
    MidiSong,
    MidiTrack,
    SmfError,
    SmfNote,
    chase,
    events_seconds,
    notes_from_events,
    parse_smf,
    read_smf,
    rescale_tick,
    serialize_smf,
    slice_song,
    tempo_from_bpm,
    write_smf,
)


def _chunk(chunk_id: bytes, body: bytes) -> bytes:
    return chunk_id + struct.pack(">I", len(body)) + body


def _file(fmt: int, division: int, *tracks: bytes) -> bytes:
    header = _chunk(b"MThd", struct.pack(">HHH", fmt, len(tracks), division))
    return header + b"".join(_chunk(b"MTrk", t) for t in tracks)


_END = b"\x00\xff\x2f\x00"


class SmfReadTests(unittest.TestCase):
    def test_hand_built_file_with_running_status_and_metas(self) -> None:
        track = (
            b"\x00\xff\x03\x04Bass"
            b"\x00\xff\x51\x03\x07\xa1\x20"  # 120 BPM
            b"\x00\xff\x58\x04\x07\x03\x18\x08"  # 7/8
            b"\x00\xff\x06\x05Verse"
            b"\x00\x90\x24\x64"
            b"\x60\x24\x00"  # running status, velocity 0 = note-off
            b"\x00\xf0\x02\x7e\xf7"  # sysex skipped
            b"\x00\xc0\x05"  # one data byte
            b"\x81\x00\xb0\x01\x40"  # two-byte delta (128)
            b"\x00\xff\x2f\x00"
        )
        song = parse_smf(_file(0, 96, track))
        self.assertEqual((song.format, song.ppq), (0, 96))
        self.assertEqual(song.tracks[0].name, "Bass")
        self.assertEqual(song.tempos, [(0, 500_000)])
        self.assertEqual(song.time_signatures, [(0, 7, 8)])
        self.assertEqual(song.markers, [(0, "Verse")])
        self.assertEqual(
            song.tracks[0].events,
            [
                MidiEvent(0, 0x90, 36, 100),
                MidiEvent(96, 0x80, 36, 0),
                MidiEvent(96, 0xC0, 5),
                MidiEvent(224, 0xB0, 1, 64),
            ],
        )
        self.assertEqual(song.tracks[0].end_tick, 224)

    def test_unknown_chunks_are_skipped(self) -> None:
        data = _file(0, 96, _END)
        data = data[:14] + _chunk(b"XFIH", b"abc") + data[14:]
        self.assertEqual(len(parse_smf(data).tracks), 1)

    def test_rejects_unreadable_files(self) -> None:
        cases = {
            "not midi": b"RIFF" + bytes(20),
            "format 2": _file(2, 96, _END),
            "smpte": _file(0, 0xE728, _END),
            "missing track": _file(1, 96, _END)[:14],
            "truncated event": _file(0, 96, b"\x00\x90\x24"),
            "no running status": _file(0, 96, b"\x00\x24\x64" + _END),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(SmfError):
                parse_smf(data)


class SmfWriteTests(unittest.TestCase):
    def test_format_1_roundtrip(self) -> None:
        song = MidiSong(
            tracks=[
                MidiTrack("Drums", [MidiEvent(0, 0x99, 36, 100), MidiEvent(240, 0x89, 36, 0)], 3840),
                MidiTrack("Bajo ñ", [MidiEvent(100_000, 0xE0, 0, 64), MidiEvent(100_000, 0xD0, 90)], 100_000),
            ],
            tempos=[(0, tempo_from_bpm(128))],
            time_signatures=[(0, 4, 4)],
            markers=[(0, "Intro"), (3840, "Drop")],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = write_smf(Path(tmp) / "midi" / "song.mid", song, title="Sketch")
            self.assertEqual(list(path.parent.iterdir()), [path])  # no temporary left
            got = read_smf(path)
        self.assertEqual((got.format, got.ppq, len(got.tracks)), (1, 960, 3))
        self.assertEqual(got.tracks[0].name, "Sketch")
        self.assertEqual(got.tracks[0].events, [])
        self.assertEqual(got.tracks[1:], song.tracks)
        self.assertEqual(got.tempos, song.tempos)
        self.assertEqual(got.time_signatures, song.time_signatures)
        self.assertEqual(got.markers, song.markers)

    def test_format_0_orders_note_off_before_note_on(self) -> None:
        events = [MidiEvent(0, 0x90, 60, 90), MidiEvent(480, 0x90, 60, 80), MidiEvent(480, 0x80, 60, 0)]
        song = MidiSong(tracks=[MidiTrack("Lead", events, 960)], format=0)
        got = parse_smf(serialize_smf(song))
        self.assertEqual(got.format, 0)
        self.assertEqual([e.status for e in got.tracks[0].events], [0x90, 0x80, 0x90])
        self.assertEqual(got.tracks[0].end_tick, 960)
        with self.assertRaises(SmfError):
            serialize_smf(MidiSong(tracks=[MidiTrack(), MidiTrack()], format=0))

    def test_rescale_rounds_to_nearest(self) -> None:
        self.assertEqual(rescale_tick(1, 96, 960), 10)
        self.assertEqual(rescale_tick(1, 1920, 960), 1)  # half rounds up
        self.assertEqual(rescale_tick(960, 960, 480), 480)


class SmfPlayTests(unittest.TestCase):
    def test_notes_pair_first_in_first_out_and_close_hanging_notes(self) -> None:
        events = [
            MidiEvent(0, 0x90, 60, 90),
            MidiEvent(100, 0x90, 60, 80),
            MidiEvent(200, 0x80, 60, 0),
            MidiEvent(300, 0x80, 60, 0),
            MidiEvent(300, 0x81, 62, 0),  # stray note-off
            MidiEvent(400, 0x91, 64, 70),
        ]
        self.assertEqual(
            notes_from_events(events, end_tick=960),
            [SmfNote(0, 200, 0, 60, 90), SmfNote(100, 200, 0, 60, 80), SmfNote(400, 560, 1, 64, 70)],
        )

    def test_events_seconds_follows_tempo_change_mid_file(self) -> None:
        events = [MidiEvent(t, 0x90, 60, 90) for t in (0, 960, 1920, 2880)]
        song = MidiSong(
            tracks=[MidiTrack("x", events, 2880)],
            tempos=[(0, tempo_from_bpm(120)), (1920, tempo_from_bpm(60))],
        )
        self.assertEqual([round(e[0], 9) for e in events_seconds(song)], [0.0, 0.5, 1.0, 2.0])

    def test_events_seconds_defaults_to_120_bpm(self) -> None:
        song = MidiSong(tracks=[MidiTrack("x", [MidiEvent(960, 0x90, 60, 90)])])
        self.assertAlmostEqual(events_seconds(song)[0][0], 0.5)

    def test_chase_restores_controllers_bend_and_sounding_notes(self) -> None:
        events = [
            (0.0, 0x90, 48, 100),  # held across the window start
            (0.0, 0xB0, 1, 10),
            (0.1, 0xB0, 7, 99),  # not chased
            (0.2, 0xB0, 1, 50),
            (0.2, 0xB1, 74, 33),
            (0.3, 0xE0, 0, 80),
            (0.4, 0x90, 50, 90),
            (0.5, 0x80, 50, 0),  # already released
            (0.6, 0x90, 52, 70),
            (1.0, 0x80, 52, 0),  # released exactly at t: not chased
            (1.0, 0x90, 55, 60),  # starts at t: the window plays it
            (1.0, 0xB0, 64, 127),  # at t: the window plays it
        ]
        self.assertEqual(
            chase(events, 1.0),
            [(1.0, 0xB0, 1, 50), (1.0, 0xB1, 74, 33), (1.0, 0xE0, 0, 80), (1.0, 0x90, 48, 100)],
        )
        self.assertEqual(chase(events, 0.0), [])


class SliceSongTests(unittest.TestCase):
    def _song(self) -> MidiSong:
        events = [
            MidiEvent(0, 0xB0, 74, 20),
            MidiEvent(0, 0x90, 40, 80),  # held across the boundary at 3840
            MidiEvent(4000, 0x80, 40, 0),
            MidiEvent(3810, 0x90, 36, 100),  # pushed ahead of the bar line
            MidiEvent(3900, 0x80, 36, 0),
            MidiEvent(3840 + 100, 0xE0, 0, 96),
            MidiEvent(7600, 0x90, 38, 90),  # runs past the end of the song
            MidiEvent(7900, 0x80, 38, 0),
        ]
        return MidiSong(
            tracks=[MidiTrack("Bass", events, 7680)],
            tempos=[(0, 500_000)],
            time_signatures=[(0, 4, 4)],
        )

    def test_second_part_starts_at_zero_with_the_state_it_inherits(self) -> None:
        piece = slice_song(self._song(), 3840, 7680, name="Bass", lead_in=60)
        self.assertEqual((piece.format, piece.tracks[0].end_tick), (0, 3840))
        self.assertEqual((piece.tempos, piece.time_signatures), ([(0, 500_000)], [(0, 4, 4)]))
        events = piece.tracks[0].events
        self.assertEqual(
            notes_from_events(events),
            [SmfNote(0, 60, 0, 36, 100), SmfNote(3760, 80, 0, 38, 90)],
        )
        self.assertIn(MidiEvent(0, 0xB0, 74, 20), events)
        self.assertEqual(
            [e for e in events if e.kind == 0xE0],
            [MidiEvent(100, 0xE0, 0, 96), MidiEvent(3840, 0xE0, 0, 64)],
        )

    def test_first_part_cuts_held_notes_and_leaves_the_pushed_downbeat(self) -> None:
        piece = slice_song(self._song(), 0, 3840, lead_in=60)
        self.assertEqual(notes_from_events(piece.tracks[0].events), [SmfNote(0, 3840, 0, 40, 80)])


if __name__ == "__main__":
    unittest.main()
