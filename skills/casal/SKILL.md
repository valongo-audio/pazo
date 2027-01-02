---
name: casal
description: "Author, customize and validate Casal (.casalsong) polyrhythmic harmonic and melodic songs: shared chord progressions, register separation, embedded voicings/strums/styles and MIDI for any instrument (Vital, Surge XT and Arturia control lanes). Use to compose custom bass, chords, arpeggios, melodies or pads for Casal or Pazo sessions."
---

# Casal — Harmonic & Polyrhythmic Song Authoring

Compose portable **`.casalsong`** files for **Casal**: up to 32 shared `parts` × 16 `tracks`, each track running explicit polyrhythmic lanes (17 per pattern, 1–32 steps each) or embedded styles via `recipe`.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: `Casal VST3` (missing: give `doctor`'s fix hint and stop). It drives any instrument, so a missing synth is no reason to stop.
- Reuse first (`list_catalog`: `casal_songs`, `casal_styles`): embed a fitting style.
- The track: the wiring depends on the DAW. Before inserting Casal or its instrument with a DAW MCP, call `format_guide("live")` and follow its line for the open DAW.

## Brief & Questions

Get key/scale, tempo, `parts` + `bars`, progressions, tracks/roles, target synths and mood. Under `pazo`, ask `pazo` (`pazo`'s intake rule applies). Standalone: ask 1–3 closed questions (recommended first) and state minor defaults. Use the requested scale or say if missing.

## Musical & Structural Rules

1. Styles or explicit patterns, per track and part. A style keeps X/Y and Reroll live for the user:
   - Embedded `track.styles` (`gate.weights` for X, `variants` for Reroll, inline `voicing`/`strum`/`passing`) driven by `recipe: {"style": "<id>", "seed": 1, "x": 0..100, "y": 0..100}`; explicit patterns play exactly what you write.
   - `recipe` expands first; explicit pattern keys override it. A silent part is `{}` without `recipe`.
2. One `rate` per part: `chord.stepsPerChord` counts steps at each track's own `rate`, so all tracks without `ownHarmony: true` must share the part's `rate`, or one hears chords at half or double speed.
3. Registers, computed:
   - Let `R` be the key root's offset from the nearest C (`C=0 … F=5`, `F#=-6 … B=-1`). Scale degree `d` sounds at `MIDI = 48 + R + 12 * (octave - 2) + scale_semitones(d)` (default `octave = 2`, C3 = 60).
   - Chord tracks (`voice.mode = "chord"`) voice inside `registerLow..registerHigh` (default `48..72`).
   - A mono line plays as written with the default register. Any other `registerLow`/`registerHigh` folds each note into it by octaves; the `octave` and `transpose` lanes move it after that.
4. Song Mode:
   - Every top-level `"parts"` entry has `"bars"` (`1..64`), matching Trado.
   - **A new section does not restart its chords or lanes.** Steps count from bar 1 of the song. A section starts on its first chord only if the bars before it are a multiple of its chord cycle (`sum(cell.steps or stepsPerChord)`, in bars): after a 4-bar intro, an 8-bar cycle starts on its fifth bar. Order or size the sections, or rotate the `cells`, so it lands where you want; the same goes for lanes longer than a bar.
   - A lane holds at most 32 steps (2 bars at `1/16`, 4 bars at `1/8`). A 4-bar melody at `1/16` needs `rate: "1/8"` (if eighths suffice) or two 2-bar parts (`Verse A` + `Verse B`).
5. No external IDs except factory qualities and scales:
   - `voicing`, `strum` and `passing` are inline objects (`{"name": ..., ...}`) inside `voice` or the track's `styles`, never factory IDs.
   - Every `recipe.style` names an `id` in the same track's `styles`.
   - Never write a top-level `"data"` key; Casal rejects it.
6. Synth MIDI:
   - Any track name works; with bass, chords, arp, lead or pad in it, Casal recognises the role.
   - Set `synth_profile` over Link to the synth after Casal; each gives `±2 st` pitch-bend slide on Channel 1 and names its lanes' controllers:
     - `"vital"`: cc1 `1` Brightness, cc2 `74` Space.
     - `"surge-xt"`: cc1 `1` Intensity, cc2 `74` Character.
     - `"arturia"`: cc1 `74` Brightness, cc2 `71` Timbre, cc3 `77` Movement.
   - A `cc1..cc3` lane (`"controller"` + `"on": true`) sends that controller; on a preset you did not author it turns a panel knob. The synths ignore `CC 65` and `CC 5`.
   - `slide` (mono only) glides by pitch bend, so it reaches `bendRange` semitones (`1..24`, default `2`) and jumps the rest. `bendRange` (`settings.slide` of the track) must equal the synth's own range: `2` in most Pazo presets, and their `warnings` say when it is not. A song file sets it; over Link only the user can, in **Settings → Pitch bend range**. `bend` and `slide` share the pitch wheel: use one per note.

## Musical Craft

The music is yours and the brief's; Casal only has to be able to play it. `references/LINE-PALETTE.md` shows how musical ideas map to Casal's lanes.

## Deep References

Read before authoring (also `format_guide("casal")`):

- `references/SONG-SCHEMA.md`: `.casalsong` schema, the 17 lanes with ranges and neutrals, a multi-track example.
- `references/BLOCKS-AND-STYLES.md`: the 22 factory chord qualities, copy-ready `voicing`/`strum`/`passing`, custom `qualities`/`progressions`, track `styles`.
- `references/LINE-PALETTE.md`: how harmony, rhythm and X/Y ideas map to Casal's lanes.

## Output Destination

- `~/Music/Pazo/<slug>/` or the user's path: songs `<slug>.casalsong`, styles `<id>.style`.
- When done, if it is reusable, ask **once** whether to keep it in Casal (not if already asked for; `pazo` asks for its whole session): `save_to_library` (a style adds `folder="<genre>"`; `.style`, `.json` also loads), then relay its `next`.

## Validation

1. Write strict UTF-8 JSON (`format: "casal-song"`, `version: 1`).
2. Run `validate_asset` (or `pazo validate <file.casalsong>`) and fix every error until `valid: true`.
3. `validate_audio` does not apply to `.casalsong` (MIDI only); paired Vital/Surge XT presets go through it.

## Live Editing

Edit open Casal over Link: `read_live_session()` (`track`, `song_mode`, `synth_profile`), `read_live_part` if needed, `apply_live_edit` (`<part>/recipe`, `styles/<id>`, `track/name`, `song_mode`, `synth_profile`); a whole song goes by file, `{"id", "path", "track"}`. Pair with Trado by position; sync `track/name`/`synth_profile`/`song_mode` and harmony/bars/register when adding tracks via DAW MCP; never tweak Casal FX params via DAW MCP. Write notes in Casal, not in DAW MIDI clips, unless the user asks for clips; if Link fails, stop and report. See `format_guide("live")`.

**Operate the DAW or plug-in UI only when the user asks** (Computer Use, `osascript`, Accessibility clicks or keystrokes), never on your own initiative, and never touch transport on your own: use Link, files, or a DAW MCP first; if a step seems to need a click, check the DAW MCP's tools first; if none can, ask in one short sentence: the user does it, or asks you to do it on screen (*Reload* in the open style browser is such a step).
