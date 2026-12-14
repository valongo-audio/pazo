"""Pure codec between notes (ticks) and MorningDAW pattern cells (SPEC §10.9.2).

A cell is `{"t", "r", "inst", "vol", "note".."note16", "tm"}`: track column `t`,
row `r` from the clip start, up to 16 positional note columns holding MIDI note + 2,
and one `[col, nudge, gate, vel]` entry in `tm` per note, where `nudge` is the
position inside the row x 65536 and `gate` is the length in rows x 256.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

MAX_NOTE_COLUMNS = 16
NOTE_OFFSET = 2
NUDGE_PER_ROW = 65536
GATE_PER_ROW = 256
NOTE_KEYS: tuple[str, ...] = ("note",) + tuple(
    f"note{n}" for n in range(2, MAX_NOTE_COLUMNS + 1)
)


@dataclass(frozen=True)
class Note:
    """One note: `start` and `length` in ticks, MIDI `note` and `vel`."""

    start: float
    length: float
    note: int
    vel: int


def slice_notes(notes: Iterable[Note], start: float, end: float) -> list[Note]:
    """Return the notes starting in `[start, end)`, relative to `start` and cut at `end`.

    Notes still sounding from before `start` are not re-triggered.
    """
    return [
        Note(n.start - start, min(n.length, end - n.start), n.note, n.vel)
        for n in notes
        if start <= n.start < end
    ]


def notes_to_cells(
    notes: Iterable[Note],
    track_col: int,
    inst: int,
    ticks_per_row: float,
) -> tuple[list[dict[str, Any]], int]:
    """Encode clip-relative notes as cells of one track.

    Returns `(cells, dropped)`, with cells ordered by row and `dropped` counting the
    notes that found all 16 columns busy.
    """
    cells: dict[int, dict[str, Any]] = {}
    busy_until = [0.0] * MAX_NOTE_COLUMNS
    last_row = [-1] * MAX_NOTE_COLUMNS
    dropped = 0

    for n in sorted(notes, key=lambda n: (n.start, n.note)):
        row = int(n.start // ticks_per_row)
        # A cell holds one note per column, so a column is also taken for the whole row.
        col = next(
            (
                c
                for c in range(MAX_NOTE_COLUMNS)
                if busy_until[c] <= n.start and last_row[c] < row
            ),
            None,
        )
        if col is None:
            dropped += 1
            continue
        busy_until[col] = n.start + n.length
        last_row[col] = row

        remainder = n.start - row * ticks_per_row
        nudge = min(NUDGE_PER_ROW - 1, round(remainder * NUDGE_PER_ROW / ticks_per_row))
        # Rounded down so a stored note never runs into the next one of its column.
        gate = max(1, int(n.length * GATE_PER_ROW // ticks_per_row))
        vel = max(1, min(127, n.vel))

        cell = cells.setdefault(row, {"t": track_col, "r": row, "inst": inst, "tm": []})
        cell[NOTE_KEYS[col]] = n.note + NOTE_OFFSET
        cell["tm"].append([col, nudge, gate, vel])

    for cell in cells.values():
        cell["tm"].sort()
        cell["vol"] = cell["tm"][0][3]

    return [cells[row] for row in sorted(cells)], dropped


def cells_to_notes(cells: Iterable[dict[str, Any]], ticks_per_row: float) -> list[Note]:
    """Decode the cells of one clip into notes ordered by `(start, note)`.

    Ticks are left unrounded, so encoding the result gives the same cells. Cells
    without a note are skipped; a note without its `tm` entry raises `ValueError`.
    """
    notes: list[Note] = []
    for cell in cells:
        timing = {entry[0]: entry for entry in cell.get("tm", ())}
        for col, key in enumerate(NOTE_KEYS):
            if key not in cell:
                continue
            if col not in timing:
                raise ValueError(f"cell at row {cell.get('r')}: {key!r} has no 'tm' entry")
            _, nudge, gate, vel = timing[col]
            start = cell["r"] * ticks_per_row + nudge * ticks_per_row / NUDGE_PER_ROW
            length = gate * ticks_per_row / GATE_PER_ROW
            notes.append(Note(start, length, cell[key] - NOTE_OFFSET, vel))
    return sorted(notes, key=lambda n: (n.start, n.note))
