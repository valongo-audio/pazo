---
name: casal
description: "Author, customize and validate Casal (.casalsong) polyrhythmic harmonic and melodic songs: shared chord progressions, register separation, embedded voicings/strums/styles and MIDI for any instrument (Vital / Surge XT control lanes). Use to compose custom bass, chords, arpeggios, melodies or pads for Casal or Pazo sessions."
---

# Casal — Harmonic & Polyrhythmic Song Authoring

Compose portable **`.casalsong`** files for **Casal**: up to 32 shared `parts` × 16 `tracks`, each track running explicit polyrhythmic lanes (17 per pattern, 1–32 steps each) or embedded styles via `recipe`.

## Prerequisites

Call `doctor` first, once per conversation.

- Required: `Casal VST3` (missing: give `doctor`'s fix hint and stop). It drives ANY instrument; Vital and Surge XT are optional, never stop for them.
- Recommended: `Casal Songs` (`Casal/songs`) to reuse installed songs via `list_catalog`.

## Brief & Questions

First get the brief: key and scale, tempo, sections (`parts` and `bars`), chord progression(s), tracks and roles, target instrument(s) (any), and rhythmic/dynamic mood.

- Called by another agent (such as `pazo`): ask that agent for any missing field that changes the result. Inside `/pazo`, Pazo's intake rule governs user questions.
- Called by a person: if tracks/roles, key/mood or structure is missing, ask 1–3 closed questions in one round, each with a recommended option.
- Minor defaults (filename, default folder, seeds) need no question; state them in the summary.
- Scale: the asked one or an existing one; if the asked one doesn't exist, say so.

## Musical & Structural Rules

1. Prefer embedded styles (live X/Y and Reroll):
   - Give each active track 1–2 `track.styles` (`gate.weights` for X, 2–4 `variants` for Reroll, `octave`, inline `voicing`/`strum`/`passing`, baseline `cc1`/`cc2`) and drive repeating parts with `recipe: {"style": "<id>", "seed": 1, "x": 0..100, "y": 0..100}`.
   - `recipe` expands first; explicit pattern keys override it. Leave silent rest parts as `{}` without `recipe`; use manual patterns only for stops or through-composed solos.
2. One `rate` per part: `chord.stepsPerChord` counts steps at each track's own `rate`, so all tracks without `ownHarmony: true` must share the part's `rate`, or one hears chords at half or double speed.
3. Compute MIDI registers; lines never collide:
   - Let `R` be the key root's semitones above C (`C=0, C#=1, D=2, D#=3, E=4, F=5, F#=6, G=7, G#=8, A=9, A#=10, B=11`).
   - Scale degree `d` sounds at `MIDI = 48 + R + 12 * (octave - 2) + scale_semitones(d)` (default `octave = 2`, C3 = 60).
   - Bass: `MIDI 28..48`, never above 48. `octave = 0` for roots `E..B` (`24 + R`: E=28, A=33, Bb=34), `octave = 1` for `C..D#` (`36 + R`: C=36, D=38).
   - Chords / Pad (`voice.mode = "chord"`): `registerLow = B + 8` (`B` = the bass's highest note), `registerHigh = registerLow + 12`, so drop voicings clear the bass. A track named `"Chords"` never plays single notes.
   - Melody / Arp: clear `registerHigh`, at most `96`.
4. Song Mode and chord cycles:
   - Every top-level `"parts"` entry has `"bars"` (`1..64`), matching Trado.
   - Each part's chord cycle (`sum(cell.steps or stepsPerChord)`, in bars) divides the section's `bars` (a 4-bar cycle in 4-, 8- or 16-bar sections), so no section starts mid-progression.
   - A lane holds at most 32 steps (2 bars at `1/16`, 4 bars at `1/8`). A 4-bar melody at `1/16` needs `rate: "1/8"` (if eighths suffice) or two 2-bar parts (`Verse A` + `Verse B`).
5. No external IDs except factory qualities and scales:
   - `voicing`, `strum` and `passing` are inline objects (`{"name": ..., ...}`) inside `voice` or the track's `styles`, never factory IDs.
   - Every `recipe.style` names an `id` in the same track's `styles`.
   - Never write a top-level `"data"` key; Casal rejects it.
6. Synth MIDI (Vital or Surge XT):
   - Name tracks `Bass`, `Chords`, `Arp`, `Melody` or `Pad` so roles map onto either synth.
   - `synth_profile`: `"vital"` (`CC 1 · Brightness`, `CC 74 · Space`) or `"surge-xt"` (`CC 1 · Intensity`, `CC 74 · Character`); Pazo sets it from the chain (`casal_vital` / `casal_surge`). Both share one Channel 1 contract: `±2 st` pitch-bend slide, `Velocity`, `CC 1` intensity, `CC 74` character.
   - Wire `"lanes": {"cc1": {"controller": 1}, "cc2": {"controller": 74}}` with `"on": true` so intensity and character breathe. Never emit `CC 65` or `CC 5`.
   - Velocity is never flat. Targets: Bass `76..100` (accents `105..120`), Chords/Arp/Melody `66..102`, Pad `44..77`.
   - `slide` (`1`) only on mono lines (`Bass` / `Melody`) with `bendRange: 2`; `bend` within `±2` semitones; never `bend` and `slide` on the same note.

## Musical Craft

Apply in proportion to the genre; stay minimal or hypnotic if the prompt asks. Choose harmony (also `chromatic` chords), line archetypes per role and X/Y-ready styles from `references/LINE-PALETTE.md` for this brief, never one line shape by habit; give every style weights in three tiers (`100`, `75..90`, `35..65`) and drive sections with recipes whose `x`/`y` follow the song's energy.

1. Micro (step): `velocity` arcs (accents, ghosts), varied `length` (staccato, legato), subtle `offset`, `chance` or `probAB`.
2. Meso (2–8 bars): if the style wants movement, never hold `cc1`/`cc2` at a static `length: 1` over 8–24 bars. Use slow lanes (`rate: "/2"` or `"/4"`; `32 steps × /4 = 8 bars` per part) on `cc1`, `cc2` and `velocity`, and polymetric lengths (a 7-, 12- or 15-step `velocity`/`cc1`/`probAB` lane over a 16-step `gate`).
3. Macro (song): grow and subtract density, register (`octave`/voicings), `velocity` ceiling, `cc1` and `cc2` across A/B halves and climaxes; in 1–4 bar transitions use rising `cc1` sweeps (`rate: "/4"`), dominant/suspended turnarounds or rests before a downbeat drop.

## Deep References

Read before authoring (also `format_guide("casal")`):

- `references/SONG-SCHEMA.md`: `.casalsong` schema, the 17 lanes with ranges and neutrals, a multi-track example.
- `references/BLOCKS-AND-STYLES.md`: the 22 factory chord qualities, copy-ready `voicing`/`strum`/`passing`, custom `qualities`/`progressions`, track `styles`.
- `references/LINE-PALETTE.md`: harmony ideas, rhythm tools, line archetypes per role, styles with real X/Y travel.

## Output Destination

- Standalone default: `<valongo_app_support_dir>/Casal/songs/<slug>.casalsong` (macOS: `~/Library/Application Support/Valongo Audio/Casal/songs/`; lowercase `songs`).
- Standalone styles: `<valongo_app_support_dir>/Casal/styles/<slug>.style` (`.style` or `.json`).
- Delegated by `pazo`: `~/Music/Pazo/<slug>/`, referenced in `session.pazo.json`.

## Validation

1. Write strict UTF-8 JSON (`format: "casal-song"`, `version: 1`).
2. Run `validate_asset` (or `pazo validate <file.casalsong>`) and fix every error until `valid: true`.
3. `validate_audio` does not apply to `.casalsong` (MIDI only); paired Vital/Surge XT presets go through it.

## Live Editing

To change an open Casal instance over Link: `read_live_session()` (views, no *Save*), `read_live_part` only if needed, `apply_live_edit` with `ops` on the view's paths (`<part>/recipe`, `styles/<id>`); `payload` only for a whole new song. Pair with Trado by part position. Follow `format_guide("live")`.

**Never operate the DAW or plug-in UI** (Computer Use, `osascript`, Accessibility, transport): use Link or files; if a click is needed (*Reload*, BPM, preset, plug-in), ask in one sentence.
