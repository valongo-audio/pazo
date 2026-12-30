# Trado `.tradosong` Schema Reference (Schema v1)

Trado uses strict JSON validation: unknown keys or out-of-range numbers reject the entire file.

## 1. Top-Level Song Object

| Key | Type | Required | Constraints / Meaning |
|---|---|---|---|
| `schema` | int | **yes** | Must be `1`. |
| `type` | string | **yes** | Must be `"song"`. |
| `name` | string | **yes** | 1–48 UTF-8 bytes, no control chars. |
| `description` | string | no | Short summary (~150–180 chars) including tempo and structure. |
| `use` | string | no | One tag `^[a-z0-9-]{1,24}$` (e.g. `dance`, `live`, `background`, `study`, `party`). |
| `energy` | int | no | `1..5` (1 calm, 3 medium, 5 intense). |
| `bpm` | int | no | `30..300` (informational metadata; host controls playback tempo). |
| `tags` | string[] | no | Max 12 unique tags, each `^[a-z0-9-]{1,24}$`. |
| `styles` | style[] | no | Embedded Drummer styles referenced by `parts[].recipe.style` (see `STYLE-AUTHORING.md`). Omit if no part uses a recipe. |
| `instruments` | object[] | no | Per-instrument loop length, rotation, direction, rate, swing and offset (below). |
| `parts` | part[] | **yes** | 1–32 parts in song order. |

### Per-instrument settings (`instruments`, optional)

`[{"instrument": "hat", "tracklen": 12, "rot": 2}]` — one entry per instrument (a role, or `name:<row name>`), applied in every part. Omitted keys follow the part.

| Key | Values | Musical use |
|---|---|---|
| `tracklen` | `1..64` steps | Own loop length: polymeter (12 or 14 steps over a 16-step part). |
| `rot` | `0..63` steps | Rotates the row: displaced or interlocking layers. |
| `dir` | `0` forward, `1` backward, `2` ping-pong, `3` random | Evolving percussion. |
| `rate` | `"1/4"`, `"1/8"`, `"1/16"`, `"1/32"`, `"1/8T"`, `"1/16T"`, `"1/32T"` | Triplets or double time on one row. |
| `swing` | `50..75` | Own swing. |
| `offset` | `-63..63` ms | Push or lay back one instrument. |
| `len` | `10..100` % | Note length. |
| `level` | `0..150` % | Velocity scale. |
| `choke` | `0..8` | Choke group (`0` none). |
| `lock` | `0`/`1` | Keeps Trado's generators off the row. |

## 2. Part Object (`parts[i]`)

Every part requires `length` and **at least one** of `recipe` or `rows`:

| Key | Type | Required | Constraints / Meaning |
|---|---|---|---|
| `name` | string | no | Up to 24 UTF-8 bytes (e.g. `"Intro"`, `"Verse 1"`, `"Drop"`), shown in the song bar. |
| `length` | int | **yes** | `1..64` steps. With `recipe`: `16`, `32` or `64` (1, 2 or 4 bars of 4/4 at 1/16). Other meters use `rows`. |
| `bars` | int | no | `1..64`. How many bars this part plays in Song Mode. Set it: it is the section's length. |
| `recipe` | object | cond. | Drummer generator settings (see §3). With `rows` too, the rows are what plays and the recipe stays ready for the pad. |
| `rows` | row[] | cond. | Manual step rows (0–32 rows; `[]` = silent break). See §4. |
| `groove` | object | no | Per-part groove settings (see §5). A style's `suggested` groove is not applied to songs. |
| `fillsWheel` | number | no | Position of the *Fills* wheel; it wins over `recipe.fill`: `0` none, up to `0.33` beat, up to `0.66` half, above that bar. |
| `locks` | string[] | no | Instruments the Drummer does not rewrite. |

## 3. Recipe Object (`parts[i].recipe`)

| Key | Type | Default | Constraints / Meaning |
|---|---|---|---|
| `style` | string | **required** | Must match an `id` in top-level `styles` (`^[a-z0-9_-]{1,64}$`). |
| `x` | number | style start | `0.0..1.0` complexity (simple → busy). |
| `y` | number | style start | `0.0..1.0` intensity (soft → hard). |
| `pieces` | string[] | all in style | Subset of the 9 pieces: `kick`, `snare`, `clap`, `rim`, `hihat`, `ride`, `crash`, `toms`, `perc`. Only list pieces the style defines. |
| `ways` | object | `{}` | Map of piece name → number in `[-0.5, 0.5]` offsetting that piece's complexity from `x` (e.g. `{"hihat": 0.25, "kick": -0.2}`). |
| `seed` | int \| string | `1` | Deterministic seed: `0..9007199254740991` as a number, or up to `18446744073709551615` as a digit string. It draws the style's alternatives and ghosts, so a new seed varies a repeated section. |
| `fill` | string | `"none"` | `"none"`, `"beat"`, `"half"`, or `"bar"`. Requires `length` 32 or 64 and fills in the style. |

## 4. Manual Row Object (`parts[i].rows[j]`)

All fields except `instrument` are optional strings:

| Key | Format | Meaning |
|---|---|---|
| `instrument` | string (**required**) | One of the 21 roles below, or `name:<row name>` for a row of the note map. Unique per part. |
| `steps` | `[01]{0,64}` | 1 char per step (`1` = hit, `0` = rest). Steps 1, 5, 9, 13 are the four beats of a 4/4 bar at 1/16. |
| `vel` | space-separated ints `1..127` | One per step starting at step 1, **including empty steps** (may stop early; remaining steps default to `100`). |
| `chance` | space-separated ints `0..100` | Probability per step (default `100`). |
| `rep` | space-separated ints `1..4` | Repeats/rolls per step (default `1`). |
| `acc` | `[01]{0,64}` | Accent bitmask (uses `groove.accent_velocity`). |
| `flam` | `[01]{0,64}` | Flam grace-note bitmask. |
| `cond` | space-separated ints `0..11` | Lap condition per step (table below; default `0`). |
| `ofs` | space-separated ints `-63..63` | Timing offset in ms per step (negative = push/early, positive = laid-back/late). |
| `clk` | `[01]{0,64}` | Locked cells: the Drummer and Generate do not rewrite them. |

**Lap conditions (`cond`).** The step plays only on some laps of its track:

| Value | Plays on | Value | Plays on |
|---|---|---|---|
| `0` | every lap | `6`..`9` | lap 1, 2, 3 or 4 of every 4 |
| `1`, `2` | lap 1 or 2 of every 2 | `10` | the first lap only |
| `3`..`5` | lap 1, 2 or 3 of every 3 | `11` | every lap except the first |

Laps, like steps, count from bar 1 of the song, not from the part's entry: `10` stays silent in a part that enters later. Use a one-time hit there as a separate part.

### All 21 Instrument Roles & Default Reza 16-Row Mapping

| Trado Role(s) | Reza Slot | MIDI Note | Piece Group |
|---|---|---|---|
| `kick` | 0 · Kick A | 36 (C1) | `kick` |
| `kick_sub` | 8 · Kick B | 35 (B0) | `kick` |
| `snare` | 1 · Snare A | 38 (D1) | `snare` |
| `snare_alt` | 9 · Snare B | 40 (E1) | `snare` |
| `rim` | 6 · Rimshot | 37 (C#1) | `rim` |
| `clap`, `clap_room`, `clap_click` | 2 · Clap | 39 (D#1) | `clap` |
| `hat` | 3 · Closed Hat | 42 (F#1) | `hihat` |
| `hat_open` | 4 · Open Hat | 46 (A#1) | `hihat` |
| `shaker` | 14 · Shaker | 70 (A#3) | `hihat` |
| `tom6`, `tom5` | 5 · Low Tom | 45 (A1) | `toms` |
| `tom3`, `tom4` | 15 · Mid Tom | 47 (B1) | `toms` |
| `tom2`, `tom1` | 10 · High Tom | 48 (C2) | `toms` |
| `perc` | 11 · Conga | 63 (D#3) | `perc` |
| `cowbell` | 12 · Cowbell | 56 (G#2) | `perc` |
| `crash` | 7 · Crash | 49 (C#2) | `crash` |
| `ride` | 13 · Ride | 51 (D#2) | `ride` |

## 5. Groove Object (`parts[i].groove`)

| Key | Range / Enum | Default | Meaning |
|---|---|---|---|
| `swing` | int `50..75` | `50` | Delays every 2nd step of `rate`: `50` straight, `66` a triplet shuffle. |
| `humanize_velocity` | int `0..30` | `0` | Random velocity spread, ±. |
| `humanize_timing_ms` | int `0..20` | `0` | Random delay of `0` to this many ms. |
| `accent_velocity` | int `1..127` | `127` | Velocity of steps with `acc="1"`. |
| `beat_emphasis` | int `0..20` | `0` | Extra velocity on the quarters, and half of it on the eighths between them. |
| `note_length` | int `10..100` | `50` | Gate length % of step. |
| `flam_ms` | int `5..50` | `25` | Grace-note spacing in ms. |
| `rate` | `"1/4"`, `"1/8"`, `"1/16"`, `"1/32"`, `"1/8T"`, `"1/16T"`, `"1/32T"` | `"1/16"` | Use `"1/8"` for swung 8th-note grooves (a jazz ride, a slow ballad). |

## 6. Minimal Complete Manual + Recipe Song Example

```json
{
  "schema": 1,
  "type": "song",
  "name": "Club Pulse 124",
  "description": "4-part house drum arrangement at 124 BPM: sparse intro, swung groove, kickless break, and full drop.",
  "use": "dance",
  "energy": 4,
  "bpm": 124,
  "tags": ["house", "club", "four-on-the-floor"],
  "parts": [
    {
      "name": "Intro",
      "length": 16,
      "bars": 8,
      "groove": { "swing": 55, "humanize_velocity": 3, "humanize_timing_ms": 1, "rate": "1/16" },
      "rows": [
        { "instrument": "kick",     "steps": "1000100010001000", "vel": "112 1 1 1 108 1 1 1 112 1 1 1 108" },
        { "instrument": "hat",      "steps": "0010001000100010", "vel": "1 1 68 1 1 1 72 1 1 1 68 1 1 1 74" }
      ]
    },
    {
      "name": "Groove",
      "length": 32,
      "bars": 16,
      "groove": { "swing": 56, "humanize_velocity": 4, "humanize_timing_ms": 2, "rate": "1/16" },
      "rows": [
        { "instrument": "kick",     "steps": "10001000100010001000100010001000", "vel": "116 1 1 1 112 1 1 1 116 1 1 1 112" },
        { "instrument": "clap",     "steps": "00001000000010000000100000001000", "vel": "1 1 1 1 104 1 1 1 1 1 1 1 106" },
        { "instrument": "hat_open", "steps": "00100010001000100010001000100010", "vel": "1 1 88 1 1 1 92 1 1 1 88 1 1 1 94" },
        { "instrument": "shaker",   "steps": "11011101110111011101110111011101", "vel": "55 42 1 48 58 42 1 50" }
      ]
    },
    {
      "name": "Break",
      "length": 16,
      "bars": 8,
      "groove": { "swing": 56, "humanize_velocity": 4, "humanize_timing_ms": 2, "rate": "1/16" },
      "rows": [
        { "instrument": "clap",     "steps": "0000100000001000", "vel": "1 1 1 1 90 1 1 1 1 1 1 1 94" },
        { "instrument": "shaker",   "steps": "1111111111111111", "vel": "50 38 46 38 52 38 46 38" }
      ]
    },
    {
      "name": "Drop",
      "length": 32,
      "bars": 16,
      "groove": { "swing": 56, "humanize_velocity": 5, "humanize_timing_ms": 2, "rate": "1/16" },
      "rows": [
        { "instrument": "crash",    "steps": "10000000000000000000000000000000", "vel": "106" },
        { "instrument": "kick",     "steps": "10001000100010001000100010001010", "vel": "120 1 1 1 116 1 1 1 120 1 1 1 116 1 1 1 120 1 1 1 116 1 1 1 120 1 1 1 116 1 88" },
        { "instrument": "clap",     "steps": "00001000000010000000100000001000", "vel": "1 1 1 1 110 1 1 1 1 1 1 1 112" },
        { "instrument": "hat_open", "steps": "00100010001000100010001000100010", "vel": "1 1 94 1 1 1 98 1 1 1 94 1 1 1 100" },
        { "instrument": "hat",      "steps": "10011001100110011001100110011001", "vel": "66 1 1 54 68 1 1 54" }
      ]
    }
  ]
}
```
