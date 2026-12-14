# Casal `.casalsong` Schema Reference (Version 1)

Casal validates strictly: unknown keys, out-of-range integers, or unresolved quality/style IDs reject the entire file.

## 1. Top-Level Song Object

| Key | Type | Required | Constraints / Meaning |
|---|---|---|---|
| `format` | string | **yes** | Must be `"casal-song"`. |
| `version` | int | **yes** | Must be `1`. |
| `name` | string | no | Song title (always include). |
| `bpm` | int | no | `30..300` (metadata; host sets tempo). |
| `use` | string | no | One tag: `background`, `live`, `dance`, `rehearsal`, `video`, `game`, `workout`, `ceremony`, `party`, `study`, `commercial`. |
| `energy` | int | no | `1..5` (1 calm .. 5 intense). |
| `tags` | string[] | no | Up to 8 lowercase tags. |
| `description` | string | no | Short summary. |
| `key` | object | no | `{"root": "<ROOT>", "scale": "<SCALE>"}`. Applies to every part unless overridden per part. |
| `qualities` | object[] | no | Custom chord qualities (optional; factory 22 need no copy). |
| `progressions` | object[] | no | Only for optional `parts[].alternatives`. |
| `parts` | object[] | no | 1–32 shared song sections (`name`, `bars`, `key`, `chord`, `alternatives`). |
| `tracks` | object[] | **yes*** | 1–16 tracks (`name`, `styles`, `patterns`, `active`, `ownHarmony`, `settings`, `voiceLock`). (*Single-track shorthand may omit `tracks` and put `patterns` at root.) |

### Valid Roots & Scales (Exact Strings)

- **`root` (12):** `"C"`, `"C#"`, `"D"`, `"D#"`, `"E"`, `"F"`, `"F#"`, `"G"`, `"G#"`, `"A"`, `"A#"` *(use sharps, e.g. `"A#"` for Bb, `"D#"` for Eb, `"F#"` for Gb)*, `"B"`.
- **`scale` (14):** `"Major"`, `"Natural minor"`, `"Harmonic minor"`, `"Melodic minor"`, `"Dorian"`, `"Phrygian"`, `"Lydian"`, `"Mixolydian"`, `"Locrian"`, `"Major pentatonic"`, `"Minor pentatonic"`, `"Blues"`, `"Whole tone"`, `"Chromatic"`.

## 2. Shared `parts[i]` Object

| Key | Type | Meaning |
|---|---|---|
| `name` | string | Up to 32 chars (`"Intro"`, `"Verse"`, `"Chorus"`, `"Break"`, `"Outro"`). |
| `bars` | int | `1..64`. Exact bar length in Song Mode (must match Trado's `parts[i].bars`). |
| `key` | object | Optional per-part modulation (`{"root": "...", "scale": "..."}`). |
| `chord` | object | Shared progression for all tracks with `ownHarmony: false` (see §3). |
| `alternatives` | string[] | Optional up to 8 IDs from top-level `progressions`. |

## 3. Chord Lane Object (`parts[i].chord` or `pattern.chord`)

```json
{
  "harmonize": "diatonic",
  "shape": "maj",
  "stepsPerChord": 16,
  "cells": [
    { "degree": 0, "quality": "auto" },
    { "degree": 4, "quality": "auto" },
    { "degree": 5, "quality": "auto" },
    { "degree": 3, "quality": "auto", "steps": 16 }
  ]
}
```

- `harmonize`: `"diatonic"` (default; `"auto"` picks the scale's diatonic triad) or `"fixedShape"` (parallel chords using `shape`, e.g. dub techno).
- `shape`: any of the 22 factory quality IDs (or custom quality ID).
- `stepsPerChord`: `1..64` (default `16` = 1 bar of `1/16`; `8` = 1 bar of `1/8`).
- `cells`: 1–64 objects:
  - `degree`: `0..11` (scale degree: `0` = I/i, `1` = II/ii, `2` = III/iii, `3` = IV/iv, `4` = V/v, `5` = VI/vi, `6` = VII/vii).
  - `quality`: `"auto"` or any of the 22 factory quality IDs (`maj`, `min`, `m7`, `maj7`, `7`, `sus4`, etc.).
  - `steps`: optional `1..64` override for this chord cell's duration.

## 4. Track & Pattern Objects

Track object:
- `name` (required, unique), `ownHarmony` (`false` default), `active` (`1..32`, 1-based), `styles` (array of embedded style objects), `settings` (`{"advance": "clock"|"midi-notes"|"reset-notes", "slide": {"mode": "pitch-bend"|"portamento", "bendRange": 2, "portamento": 40}}`), `voiceLock` (optional), `patterns` (1–32 pattern objects; `{}` = silent part).

Pattern object (`track.patterns[i]`, every key optional):
- `name`: part name override (up to 32 chars)
- `recipe`: `{"style": "<id in track.styles>", "seed": 1, "x": 50, "y": 50}` (`x`, `y` in `0..100`) — applied first; any explicit pattern keys override it.
- `rate`: `"1/4"`, `"1/8"`, `"1/16"` (default), `"1/32"`, `"1/8T"`, `"1/16T"`
- `swing`: `50..75` (`50` = straight)
- `humanizeTime`: `0..20` ms (0–3 electronic, 4–12 acoustic/live)
- `humanizeVelocity`: `0..30` spread (NOT a velocity value!)
- `velocity`: `1..127` base velocity when `velocity` lane is off
- `seed`: `0..2147483647`
- `pitchA`, `pitchB`: `"chord"` (chord-tone index: `0` = root, `1` = 3rd, `2` = 5th, wraps up octaves) or `"scale"` (scale degree `0..24`)
- `voice`: `{"mode": "mono"|"chord", "voicing": {block}, "registerLow": 0..126, "registerHigh": 1..127, "voiceLeading": true|false, "strum": {block}|"none", "passing": {block}|"none"}`
- `lanes`: object mapping lane names to lane objects (see §5).

## 5. All 17 Lanes (`pattern.lanes.<name>`)

Each lane object:
```json
{
  "length": 16,
  "on": true,
  "controller": 1,
  "direction": "forward",
  "rotate": 0,
  "rate": "x1",
  "steps": [60, 72, 84, 96]
}
```
- `length`: `1..32` (default `16`). Length `1` acts as a constant across every step (great for `octave`, `length`, or static CC).
- `on`: `true`/`false`. The first four lanes (`gate`, `pitchA`, `probAB`, `pitchB`) are always on. For other lanes, set `"on": true` on explicit patterns. Style lanes supplied by a recipe are enabled by default.
- `controller`: `0..127`, **required on `cc1`, `cc2`, `cc3`** (without `controller`, a CC lane sends nothing! Use `1` for the synth's intensity lane, `74` for its character lane).
- `direction`: `"forward"` (default), `"reverse"`, `"pingpong"`, `"random"`.
- `rotate`: `-31..31`.
- `rate` (mod lanes only: `pitchA`, `probAB`, `pitchB`, `octave`, `transpose`, `velocity`, `offset`, `cc1..cc3`): `"/4"`, `"/2"`, `"x1"` (default), `"x2"`, `"x4"`.

| Lane | Value Range | Neutral | Notes |
|---|---|---|---|
| `gate` | `0..1` | `0` | `1` = play note, `0` = rest. |
| `pitchA`, `pitchB` | `0..24` | `0` | Scale degree (`"scale"`) or chord-tone index (`"chord"`). |
| `probAB` | `0..100` | `0` | % chance to pick `pitchB` over `pitchA`. |
| `hold` | `0..1` | `0` | `1` = tie into next step (**next step MUST also have `gate=1` and same pitch** for a held note!). |
| `slide` | `0..1` | `0` | `1` = tie + glide to next pitch (mono voice only, no `ratchet`). |
| `length` | `5..100` | `80` | Note gate % of step (`25..40` staccato/pluck, `90..100` legato/pad). |
| `ratchet` | `1..8` | `1` | Sub-step repeats. |
| `chance` | `0..100` | `100` | % probability step plays. |
| `octave` | `0..4` | `2` | `0`=-2 oct, `1`=-1 oct, `2`=0, `3`=+1 oct, `4`=+2 oct. |
| `transpose` | `0..48` | `24` | Semitone shift: `value - 24` (`23`=-1 st, `24`=0, `25`=+1 st, `36`=+12 st). |
| `velocity` | `1..127` | `100` | Absolute MIDI velocity per step. |
| `offset` | `0..126` | `63` | Timing shift in ms: `value - 63` (`55`=-8 ms early, `73`=+10 ms late). |
| `bend` | `0..126` | `63` | Pitch bend (`63`=center; `±2` st with Vital profile). Do not combine with `slide`. |
| `cc1`, `cc2`, `cc3` | `0..127` | `0` | Must specify `"controller": <0..127>` and `"on": true`. |

### Pitch check for a requested scale

Write down the target pitch classes separately from Casal's playback mode. For a scale Casal lacks, use Chromatic in the song or shared part key, with explicit semitone offsets in a scale-mode pitch lane. The shared key sets the playback mode for the part. For double harmonic major, use offsets 0, 1, 4, 5, 7, 8, 11 from the root.

To keep existing tracks in Phrygian while writing a double harmonic major line, pair each explicit scale degree with a matching `transpose` step: `25` for zero-based degrees 2 and 6 modulo 7, `24` otherwise. Give the two lanes the same length, rate and direction. Override both in the pattern after recipe expansion, so Y can still shape the groove and dynamics. Recipe Y may change a pitch degree while leaving a paired transpose step unchanged. Check passing notes and both pitch branches whenever they are used.

When exporting MIDI, compare the rendered note-on pitch classes with the requested set, including any required degrees. `build_session_bundle` reports `tracks[].pitch_classes` (C=0). Apply this check to pitched tracks. When rendered MIDI is unavailable, check the authored degrees and shifts and report how the scale was checked.

## 6. Worked Multi-Track Example (Embedded Styles + Recipes + CC Wiring)

A schema demo of how styles, recipes and CC lanes fit together, not a template: take line shapes, harmony and X/Y design from `LINE-PALETTE.md`.

```json
{
  "format": "casal-song", "version": 1, "name": "Warm Piano Sketch", "bpm": 74, "use": "live", "energy": 2,
  "tags": ["pop", "ballad", "piano"], "key": { "root": "C", "scale": "Major" },
  "parts": [
    { "name": "Verse", "bars": 8, "chord": { "harmonize": "diatonic", "stepsPerChord": 8,
      "cells": [{ "degree": 0, "quality": "maj" }, { "degree": 4, "quality": "maj" }, { "degree": 5, "quality": "min" }, { "degree": 3, "quality": "maj" }] } },
    { "name": "Chorus", "bars": 8, "chord": { "harmonize": "diatonic", "stepsPerChord": 8,
      "cells": [{ "degree": 5, "quality": "min" }, { "degree": 4, "quality": "maj" }, { "degree": 3, "quality": "maj" }, { "degree": 0, "quality": "maj" }] } }
  ],
  "tracks": [
    {
      "name": "Bass", "active": 1,
      "styles": [{
        "id": "warm-ballad-bass", "name": "Warm Ballad Bass", "rate": "1/8", "kind": "bass", "energy": 2, "tags": ["ballad", "bass"],
        "variants": [
          { "name": "Root pulse", "voice": "mono", "pitchA": "chord", "lanes": {
            "gate": { "length": 8, "steps": [1,1,1,1,1,1,1,1], "weights": [100,60,85,45,95,55,40,80] },
            "hold": { "length": 8, "steps": [1,1,0,0,1,0,0,0] }, "pitchA": { "length": 8, "steps": [0,0,0,0,0,0,0,2] },
            "octave": { "length": 1, "steps": [1] }, "velocity": { "length": 4, "steps": [94,78,86,74] },
            "cc1": { "length": 4, "rate": "/2", "steps": [42,48,52,46] }, "cc2": { "length": 4, "rate": "/4", "steps": [26,28,30,28] }
          }},
          { "name": "Fifth walk", "voice": "mono", "pitchA": "chord", "lanes": {
            "gate": { "length": 8, "steps": [1,1,1,1,1,1,1,1], "weights": [100,50,80,40,95,65,55,85] },
            "hold": { "length": 8, "steps": [1,0,1,0,1,0,0,0] }, "pitchA": { "length": 8, "steps": [0,0,0,0,2,2,0,2] },
            "octave": { "length": 1, "steps": [1] }, "velocity": { "length": 4, "steps": [96,80,90,78] },
            "cc1": { "length": 4, "rate": "/2", "steps": [50,56,62,54] }, "cc2": { "length": 4, "rate": "/4", "steps": [28,32,34,30] }
          }}
        ]
      }],
      "patterns": [
        { "recipe": { "style": "warm-ballad-bass", "seed": 1, "x": 45, "y": 48 }, "humanizeTime": 5, "humanizeVelocity": 6,
          "lanes": { "cc1": { "controller": 1 }, "cc2": { "controller": 74 } } },
        { "recipe": { "style": "warm-ballad-bass", "seed": 2, "x": 85, "y": 64 }, "humanizeTime": 5, "humanizeVelocity": 6,
          "lanes": { "cc1": { "controller": 1 }, "cc2": { "controller": 74 } } }
      ]
    },
    {
      "name": "Chords", "active": 1,
      "styles": [{
        "id": "warm-piano-comp", "name": "Warm Piano Comp", "rate": "1/8", "kind": "chords", "energy": 2, "tags": ["ballad", "chords"],
        "voice": "chord", "pitchA": "chord",
        "voicing": { "name": "Triad", "indices": [0, 1, 2] },
        "strum": { "name": "Piano roll", "order": "up", "offsetsMs": [0,12,24,36], "velocity": [-4,-2,0,2] },
        "passing": { "name": "Diatonic below", "steps": 1, "degrees": -1, "quality": "auto", "chance": 100 },
        "passingFrom": 65, "voiceLeading": true,
        "lanes": {
          "gate":     { "length": 8, "steps": [1,1,1,1,1,1,1,1], "weights": [100,40,80,35,95,45,70,50] },
          "hold":     { "length": 8, "steps": [1,0,1,0,1,0,0,0] },
          "length":   { "length": 1, "steps": [92] },
          "velocity": { "length": 8, "steps": [86,72,78,70,84,72,76,70] },
          "cc1":      { "length": 4, "rate": "/2", "steps": [38,48,56,44] },
          "cc2":      { "length": 4, "rate": "/4", "steps": [54,58,62,56] }
        }
      }],
      "patterns": [
        { "recipe": { "style": "warm-piano-comp", "seed": 1, "x": 50, "y": 46 }, "humanizeTime": 7, "humanizeVelocity": 8,
          "voice": { "registerLow": 52, "registerHigh": 64 },
          "lanes": { "cc1": { "controller": 1 }, "cc2": { "controller": 74 } } },
        { "recipe": { "style": "warm-piano-comp", "seed": 1, "x": 80, "y": 68 }, "humanizeTime": 6, "humanizeVelocity": 8,
          "voice": { "voicing": { "name": "Open triad", "indices": [0, 2, 4] }, "registerLow": 52, "registerHigh": 64 },
          "lanes": { "cc1": { "controller": 1, "length": 4, "on": true, "rate": "/2", "steps": [65,78,90,76] }, "cc2": { "controller": 74 } } }
      ]
    }
  ]
}
```
