---
name: surge-preset
description: "Open-ended sound design, reference matching and audio validation of original Surge XT (.fxp) synth presets: any timbre the brief calls for, with zero-config MIDI expression and audio checks. Works on its own or delegated by Pazo."
---

# Surge XT Preset Authoring

Design original `.fxp` presets from scratch with `pazo-mcp` (`create_surge_preset`, `edit_surge_preset`, `describe_surge_preset`, `list_surge_parameters`, `validate_asset`, `validate_audio`, `compare_preset_audio`), standalone or for Pazo. The whole synth is yours: the tools reject only what cannot work and warn about the rest.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: Surge XT (`"surge"` in `doctor().available_synths`); if missing, give `doctor`'s fix hint and stop.
- **Version:** `doctor().surge` and `list_surge_parameters()` select it automatically (1.3.4/revision 22 for unknown or mixed installs, 1.4.2/revision 32 when supported). Pass `target_version` for a recipient with another one. An edit keeps the preset's own (`describe_surge_preset().patch_revision`).
- Recommended: `Surge XT AU` on macOS for offline `validate_audio`/`compare_preset_audio` (Linux/Windows report `status: "unavailable"`; static checks still run), and `Surge XT User Patches` for the catalog.
- Optional: Additional Content (`list_catalog(category="surge_wavetables")`, installed with `pazo install-surge-content`); built-in wavetables work without it.

## Brief & Questions

A short musical description is enough. Infer the character from the request and its context, and decide the rest yourself. Use genre, tempo, note range or references only when supplied or useful to the brief. Ask one focused question only if an ambiguity would materially change the result. State assumptions in the summary.

## Three Modes

In every mode, decide the output path and what each sound is first, then author all patches in parallel with `create_surge_preset` and validate them together.

### Mode 1 — From a Musical Description

1. To reuse something installed, check `list_catalog(category="surge_presets")` or `"surge_wavetables"`; for sound design, start from scratch. If another installed synth clearly suits the sound better, say so first.
2. `list_surge_parameters()` gives the unit suffixes (`_hz`, `_ms`, `_s`, `_pct`, `_db`), the oscillator, filter, waveshaper and FX types, what each oscillator's `oscN_param0..6` mean, and the `.wt` and IR specs. `effect="reverb2"` lists one effect's controls with raw units; `search` narrows the rest.
3. Author with `create_surge_preset(output_path=..., preset_name=..., role=..., comments=..., params=..., wavetables=..., fx=..., modulations=..., formulae=..., macro_names=...)`. `formulae` are original Lua modulators.

### Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it. Read `references/REFERENCE-MATCHING.md` and follow it.

### Mode 3 — For a `.casalsong`

1. Read its `name`, `bpm`, `key`, `description`/`tags`/`energy`, and each track's `name`, `voice` and actual MIDI note range.
2. Make one preset per track: a track has one synth for the whole song. Take `role` from how the track plays (`Bass` → `bass`, `Arp` → `arpeggio`, `Lead` → `melody`…), and the sound from the music.
3. Design for the notes and lanes the song really has: its note range, its velocities, each `cc1..cc3` lane that is on (its `controller` must move something in the preset) and its `bendRange`.

## Designing the Sound

Every parameter is open. Before the first call, decide what this sound is: what makes it, how it starts, what it does while held, how it ends, what happens between notes, and how it answers the player. Then choose the synth's means for that idea, not the ones you used last: a patch with the skeleton of your previous one needs a reason in the brief.

- `role` only sets how the instrument plays (mono or poly, voices, velocity to level, initial `filter_config`), and you can override it. It never implies an oscillator, filter, envelope or effect. A drone, a percussion or an effect takes the role that plays like it.
- Lists and tables here, in the references and in `list_surge_parameters` say what exists, never what is recommended.
- There are two scenes, each with its own oscillators, filters, envelopes, LFOs and insert effects. `scene_mode` `2` layers them, `1` splits the keyboard at `split_key`. Scene B takes the same names with `b_` in front (`b_osc1_type`, `b_filter1_cutoff_hz`).
- Use as much or as little as the idea needs. One dry, static, mono oscillator can be a finished sound; so can two full scenes.
- Measure, compare with the brief and refine: the first version is rarely the best one.

## MIDI & Macros

- Casal plays Surge XT on one channel with notes, velocity, pitch bend and CC lanes. Its `surge-xt` profile sends `CC 1`, which is `mod_wheel`, and `CC 74`, which Pazo maps to `macro3` inside the preset (no MIDI Learn). Casal labels them Intensity and Character; the preset decides what they do.
- Route both by default when someone will play or sequence the preset: they are its two hands-on controls. Leave out one that would add nothing to this sound, and say so.
- Macros: none to eight (`macroN`), for what a user would want to turn. Name each in `macro_names`. They rest at `0.0`. Macros 1, 2 and 4–8 answer `CC 41`, `42` and `44`–`48`, so any Casal CC lane can move one.
- `pitch_bend_range` is `2` by default, which every Casal profile expects. Another range suits wide slides or dives, and then the Casal track needs the same one: `settings.slide.bendRange` in a song file, or, over Link, the user sets **Settings → Pitch bend range** in Casal.
- Do not route `timbre`: it answers `CC 74` only with MPE on, and Casal plays one channel.

## What the Tools Check

- **Rejected, because it cannot work:** no oscillator, noise or ring modulator unmuted in a scene that plays; an unmuted oscillator without `oscN_type` or `wavetables={N: ...}` in the call; a per-voice source (velocity, envelopes, `lfo1..6`) on a global or FX parameter, which crashes Surge XT; a name Surge XT does not have; MPE on; another author or a third-party brand.
- **`warnings`, because it may be what you want:** `CC 1` or `CC 74` that moves nothing, a macro routed without a name or named without a route, a pitch bend range other than `2`, a chord or pad role that is mono or has fewer than four voices, a routed LFO at zero magnitude. Fix it or mention it; never add a route only to silence a warning.
- **Start of a new patch:** Scene A plays with Osc 1 unmuted and no filter or waveshaper. `s1` holds a reverb and `s2` a delay, silent until `send1`/`send2` rise; any slot takes any effect.

## Output Destination

- `~/Music/Pazo/<slug>/presets/`, or the exact directory the user or caller gives.
- When done, if it is reusable, ask **once** whether to keep it in Surge XT (not if already asked for; `pazo` asks for its whole session): `save_to_library` (`folder="<Role>"`), then relay its `next`.
- For a host preset, convert the finished file: `export_vstpreset` (VST3, any OS) or `export_aupreset` (AU, macOS).

## Validation

- Validate all authored presets in one `validate_audio(items=[{"path": "...", "role": "<role>"}, ...])` call, so Surge XT AU is reused across the batch. `validate_asset` is the static check, for hand edits.
- Only silence fails: fix it with `edit_surge_preset` and validate again until `status == "passed"`. `responses` says whether velocity, `CC 1` and `CC 74` change anything audible; if the song or the brief counts on one that does not, fix that too.
- Level, peaks, stereo width and `held_note` (spectral movement in a three-second note, with natural phases) are data for judging the patch against the brief, not targets.
- If it returns `status == "unavailable"`, tell the user that static checks passed but audio was not checked, with the returned `reason`.
- You do not hear audio: never claim how a preset sounds. Report output paths, remaining warnings and only measured metrics from `validate_audio` and `compare_preset_audio`, and leave the listening verdict to the user.

## Non-Negotiable Rules

1. Synthesize from scratch: never read, edit or copy factory or third-party Surge XT libraries (`patches_factory/`, `patches_3rdparty/`).
2. Set `author="Valongo Audio"`. No third-party synth, brand, artist or album names in filenames, `preset_name`, `category`, `comments`. `comments` is one line on the sound and its controls.
3. Say up front what in the request Surge XT or Casal cannot do; never work around it silently.

## Deep References

Read before authoring or troubleshooting (also `format_guide("surge")`):

- `references/AUTHORING.md`: scales, traps, modulation sources, the second scene, FX slots, wavetables, version differences, and everything the synth offers.
- `references/CONTRACT.md`: MIDI map, what is rejected or warned about, role defaults, audio measurements.
- `references/QUICK-MODE.md` only when Quick Mode applies; `references/REFERENCE-MATCHING.md` only when the brief gives a reference or names a hardware family.

## Live Editing

For a requested edit of an open Surge XT, discover a connected MCP's actual parameter access, capture the current values, apply and read back the requested change. Keep disk preset authoring in Pazo and use its validation. If live access is unavailable, edit the original preset with Pazo and tell the user to reload it. See Pazo's `references/LIVE-EDITING.md` for live state, undo and saving.

## Quick Mode

Opt-in shortcut for a single asset, only on explicit request (*quick*, *fast*, *rápido*, *sin validar*, or `mode=quick`); never inside a `pazo` skill session, factory banks, or when audio validation is asked. Read `references/QUICK-MODE.md`; it replaces the questions, validation and iteration steps above.
