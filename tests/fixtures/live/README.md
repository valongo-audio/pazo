# Live snapshot fixtures

Anonymized Link snapshots for testing two Casal instances, one Trado instance and one Reza instance with transport stopped. The files cover both the JSON and XML envelopes.

## JSON envelope (Casal, Trado)

`id`, `kind`, `gen`, `edit_rev`, `track`, `song_name`, `active_part`, `song_mode`, `playing`, `payload`.

## Casal

- Payload: `format`, `version`, `parts` (the song's 2 parts: `name`, `bars`, `chord`, `key`), `tracks` (1: `name`, `active`, `settings`, `patterns` x32). Part N uses `tracks[0].patterns[N-1]`.
- `tracks[0].active` follows the playing part in song mode without moving `edit_rev` (1 in these fixtures, 2 while part 2 plays), so it is not a user edit.
- Pattern: `root`, `scale`, `rate`, `swing`, `humanizeTime`, `humanizeVelocity`, `velocity`, `seed`, `pitchA`, `pitchB`, `voice`, `lanes`.
- Patterns 3-32 are identical within an instance. Scalars are not the same across instances (empty `root` is `C` in Bass, `A` in Chords); the empty `lanes` are identical in both.
- Every lane has `length` 16, `on`, `direction` `forward`, `rotate` 0 and 32 `steps`. Lanes with `rate` `x1`: `pitchA`, `probAB`, `pitchB`, `octave`, `transpose`, `velocity`, `offset`, `bend`, `cc1`, `cc2`, `cc3`.

| Lane | Empty `on` | Empty step |
|---|---|---|
| `gate`, `pitchA`, `probAB`, `pitchB` | true | 0 |
| `hold`, `slide`, `cc1`, `cc2`, `cc3` | false | 0 |
| `length`, `velocity`, `chance` | false | 80, 100, 100 |
| `ratchet` | false | 1 |
| `octave`, `transpose` | false | 2, 24 |
| `offset`, `bend` | false | 63 |

## Trado

- Payload: `type` `song`, `schema` 1, `name`, `parts` (2: `name`, `length`, `bars`, `groove`, `rows`).
- Only used instruments have a row; the snapshot holds no empty row.
- Row: `instrument`, then 64 steps each in `steps`, `acc`, `flam` (one character per step) and `vel`, `rep`, `chance`, `cond` (space-separated).
- Empty row, from the defaults of steps without a hit: `steps`, `acc`, `flam` all `0`; `vel` 100, `rep` 1, `chance` 100, `cond` 0.

## Reza

`<PAZO_LIVE gen id kind edit_rev track song_name playing>` wrapping one `<REZA version="16">` with `<GLOBAL midiChannel kitName ccvoice/>`, `<MASTER>` (21 attributes) and 16 `<VOICE index="0".."15">` (55 attributes each). No `active_part` or `song_mode` in the wrapper.
