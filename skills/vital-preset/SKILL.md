---
name: vital-preset
description: "Open-ended sound design, reference matching and audio validation of original Vital (.vital) synth presets: any timbre the brief calls for, with zero-config MIDI expression and audio checks. Works on its own or delegated by Pazo."
---

# Vital Preset Authoring

Design original `.vital` presets from scratch with `pazo-mcp` (`create_vital_preset`, `edit_vital_preset`, `describe_vital_preset`, `list_vital_parameters`, `validate_asset`, `validate_audio`, `compare_preset_audio`), standalone or for Pazo, with no external repository. The whole synth is yours: the tools reject only what cannot work and warn about the rest.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: Vital (`"vital"` in `doctor().available_synths`). If it is missing, tell the user with `doctor`'s fix hint and stop.
- Recommended: `Vital AU` on macOS (offline audio checks in `validate_audio` and `compare_preset_audio`), and `Vital Casal Bank` to reuse factory presets via `list_catalog(category="vital_presets")`.

## Brief & Questions

A short musical description is enough. Infer the character from the request and its context, and decide the rest yourself. Use genre, tempo, note range or references only when supplied or useful to the brief. Ask one focused question only if an ambiguity would materially change the result. State assumptions in the summary.

## Three Modes

In every mode, decide the output path and what each sound is first, then author all patches in parallel with `create_vital_preset` and validate them together.

### Mode 1 — From a Musical Description

1. To reuse an installed preset, check `list_catalog(category="vital_presets")`; for sound design, start from scratch. If another installed synth clearly suits the sound better, say so first.
2. `list_vital_parameters()` gives the unit suffixes (`_hz`, `_ms`, `_s`, `_pct`, `_db`), the built-in wavetables, the custom frame spec, and the warp, spectral-morph, filter and FX options. `prefix` or `search` narrows the parameter list.
3. Author with `create_vital_preset(output_path=..., preset_name=..., role=..., comments=..., params=..., wavetables=..., lfo_shapes=..., modulations=..., macro_names=...)`.

### Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it. Read `references/REFERENCE-MATCHING.md` and follow it.

### Mode 3 — For a `.casalsong`

1. Read its `name`, `bpm`, `key`, `description`/`tags`/`energy`, and each track's `name`, `voice` and actual MIDI note range.
2. Make one preset per track: a track has one synth for the whole song. Take `role` from how the track plays (`Bass` → `bass`, `Arp` → `arpeggio`, `Lead` → `melody`…), and the sound from the music.
3. Design for the notes and lanes the song really has: its note range, its velocities, each `cc1..cc3` lane that is on (its `controller` must move something in the preset) and its `bendRange`.

## Designing the Sound

Every parameter is open. Before the first call, decide what this sound is: what makes it, how it starts, what it does while held, how it ends, what happens between notes, and how it answers the player. Then choose the synth's means for that idea, not the ones you used last: a patch with the skeleton of your previous one needs a reason in the brief.

- `role` only sets how the instrument plays (voices, legato, velocity to level), and you can override it. It never implies a waveform, filter, envelope or effect. A drone, a percussion or an effect takes the role that plays like it.
- Lists and tables here, in the references and in `list_vital_parameters` say what exists, never what is recommended.
- Use as much or as little as the idea needs. One dry, static, mono oscillator can be a finished sound; so can a patch with every slot in use.
- Measure, compare with the brief and refine: the first version is rarely the best one.

## MIDI & Macros

- Casal plays Vital on one channel with notes, velocity, pitch bend and CC lanes. Its `vital` profile sends `CC 1` and `CC 74`, which Vital reads as `mod_wheel` and `slide` with no MIDI Learn. Casal labels them Brightness and Space; the preset decides what they do.
- Route both by default when someone will play or sequence the preset: they are its two hands-on controls. Leave out one that would add nothing to this sound, and say so.
- Macros: none to four (`macro_control_N`), for what a user would want to turn. Name each in `macro_names`. They rest at `0.0` unless you set a value.
- `pitch_bend_range` is `2` by default, which every Casal profile expects. Another range suits wide slides or dives, and then the Casal track needs the same one: `settings.slide.bendRange` in a song file, or, over Link, the user sets **Settings → Pitch bend range** in Casal.
- Vital ignores `CC 65`/`CC 5`. For glide use `portamento_time` with overlapping notes, or pitch bend.

## What the Tools Check

- **Rejected, because it cannot work:** no sound source; an oscillator sent to a filter that is off; an enabled oscillator without a wavetable chosen in the call (a built-in name or `{"name", "frames"}`); a parameter, source or destination Vital does not have; MPE on; another author or a third-party brand.
- **`warnings`, because it may be what you want:** `CC 1` or `CC 74` that moves nothing, a macro routed without a name or named without a route, a pitch bend range other than `2`, a chord or pad role with fewer than four voices. Fix it or mention it; never add a route only to silence a warning.
- **Start of a new patch:** oscillators, filters and effects are off. Env 1 is hard-wired to amplitude; everything else is free.

## Output Destination

- `~/Music/Pazo/<slug>/presets/`, or the exact directory the user or caller gives.
- When done, if it is reusable, ask **once** whether to keep it in Vital (not if already asked for; `pazo` asks for its whole session): `save_to_library` (`folder="<Role>"`), then relay its `next`.
- If the user wants a host preset, convert the finished file: `export_vstpreset` (VST3, any OS) or `export_aupreset` (Audio Unit, macOS).

## Validation

- Validate all authored presets in one `validate_audio(items=[{"path": "...", "role": "<role>"}, ...])` call, so Vital AU is reused across the batch. `validate_asset` is the static check, for hand edits.
- Only silence fails: fix it with `edit_vital_preset` and validate again until `status == "passed"`. `responses` says whether velocity, `CC 1` and `CC 74` change anything audible; if the song or the brief counts on one that does not, fix that too.
- Level, peaks, stereo width and `held_note` (spectral movement in a three-second note, with natural phases) are data for judging the patch against the brief, not targets.
- If it returns `status == "unavailable"`, tell the user that static checks passed but audio was not checked, with the returned `reason`.
- You do not hear audio: never claim how a preset sounds. Report output paths, remaining warnings and only measured metrics from `validate_audio` and `compare_preset_audio`, and leave the listening verdict to the user.

## Non-Negotiable Rules

1. Synthesize from scratch: never read, edit or copy third-party presets under `~/Music/Vital/Presets/`, and never copy third-party `wave_data`.
2. Set `"author": "Valongo Audio"`. No third-party synth, brand, artist or album names in filenames, `preset_name`, `preset_style` or `comments`. `comments` is one line on the sound and its controls.
3. Say up front what in the request Vital or Casal cannot do; never work around it silently.

## Deep References

Read before authoring or troubleshooting (also `format_guide("vital")`):

- `references/AUTHORING.md`: Vital's scales and formulas, routing, modulation slots, tempo sync, wavetable frames, and everything the synth offers.
- `references/CONTRACT.md`: MIDI map, what is rejected or warned about, role defaults, audio measurements.
- `references/QUICK-MODE.md` only when Quick Mode applies; `references/REFERENCE-MATCHING.md` only when the brief gives a reference or names a hardware family.

## Live Editing

For a requested edit of an open Vital, discover a connected MCP's actual parameter access, capture the current values, apply and read back the requested change. Keep disk preset authoring in Pazo and use its validation. If live access is unavailable, edit the original preset with Pazo and tell the user to reload it. See Pazo's `references/LIVE-EDITING.md` for live state, undo and saving.

## Quick Mode

An opt-in shortcut for a single asset. It applies only on an explicit request (*quick*, *fast*, *rápido*, *sin validar*, or a calling agent passing `mode=quick`); never inside a `pazo` skill session, never for factory banks, and never when audio validation is asked.

Read `references/QUICK-MODE.md` and follow it; it replaces the questions, validation and iteration steps above.
