---
name: arturia-preset
description: "Design and validate original .vstpreset / .aupreset patches for twenty verified Arturia V Collection synths on macOS and Windows (.aupreset: macOS), browse the read-only Arturia catalog, and export catalog presets."
---

# Arturia Preset Authoring

Design original `.vstpreset` (macOS, Windows) or `.aupreset` (macOS) patches from Arturia's neutral `Default` init templates, or export indexed catalog presets with `pazo-mcp` (`list_catalog`, `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `validate_audio`, `export_arturia_preset`, `export_aupreset`), standalone or for a Pazo session.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required for authoring: macOS or Windows and one of the twenty supported Arturia VST3 models, in any version, reported with `authoring_supported: true` in `doctor().arturia.instruments` (listed in `references/AUTHORING.md`).
- macOS only: the matching Audio Unit (`.component`, recommended) for the offline audio checks of `create_arturia_preset` and `validate_audio`, and `.aupreset` export. On Windows, report the audio as not checked.
- Catalog-only instruments (`authoring_supported: false` in `doctor`) can be queried via `list_catalog(category="arturia_presets")` / `list_catalog(category="arturia_instruments")` and exported to `.vstpreset` (or `.aupreset` on macOS) via `export_arturia_preset`, never authored from scratch.

## Brief & Questions

A short musical description is enough. Infer the character from the request and its context, and decide the rest yourself. Pick the instrument by musical fit among all the ones `doctor` shows as ready, not by habit or by its most famous sound, and say why in one line. Ask one focused question only if an ambiguity would materially change the result. State assumptions in the summary.

## Authoring Workflow

Read `references/AUTHORING.md` (or `format_guide("arturia")`) to choose the model and for what each CC moves, interval values and DAW delivery.

1. Call `list_arturia_parameters(instrument=...)`. The installed plug-in says what each control means: `positions` names a switch's positions in order (position `k` is the value `k / intervals`), `display` is what it shows at 0, 0.25, 0.5, 0.75 and 1 in `unit`, `default` is the starting value. Choose real values (a cutoff in Hz, an attack in seconds) and interpolate between the shown points; scales are often curved. `search` narrows the list. `effects` is the synth's own effect rack: what each slot can load and how to set it. `expression` says what `CC 74`, `CC 71`, `CC 77` (Casal's `arturia` profile, `cc1`..`cc3`) and `CC 1` move.
2. Decide what this sound is before choosing values: what makes it, how it starts, what it does while held, how it ends, what happens between notes, and how it answers the player. Then shape the neutral `Default` into it. Every control in the list is open, `role` never implies a waveform, filter or envelope, and a patch with the skeleton of your previous one needs a reason in the brief. Dry, static and mono are as valid as layered and moving. The synth's own effects are in `references/AUTHORING.md`. Never read or copy third-party presets as authoring input.
3. Call `create_arturia_preset(instrument, output_path, preset_name, params)` with an original descriptive name (no third-party artist, song or brand names; author is stamped as `"Valongo Audio"`).
4. To refine an earlier Pazo Arturia preset, pass `source_path` pointing to that `.vstpreset` and either a new `output_path` or `overwrite=true`. Editing third-party presets is rejected.
5. To reuse an existing preset from the local Arturia catalog without modifying it, call `export_arturia_preset(instrument, output_path, preset_id=...)` (or `preset_name` / `preset_path`). Original vendor/user metadata is preserved untouched; exported presets cannot be passed to `create_arturia_preset(..., source_path=...)`. Leave existing factory, catalog or user presets as they are unless the user asks for a change.
6. Call `describe_arturia_preset(instrument, preset_path)` whenever you need to inspect metadata, class ID, and current parameter values of an existing `.vstpreset`.

## Output Destination

Write `.aupreset` (preferred for macOS AU hosts: Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU) or `.vstpreset` (the only format on Windows) to `~/Music/Pazo/<slug>/presets/` or the user's path. Never write inside `/Library/Arturia` or `C:\ProgramData\Arturia`. Existing files require `overwrite=true`.

## Validation

1. `create_arturia_preset` reloads the file in a fresh plug-in and, with the Audio Unit installed, checks the parameters and that a note sounds. `warnings` names effect settings that cannot be heard: fix them.
2. Then run `validate_audio(items=[{"path": ..., "role": ...}])` on every new preset (macOS; `role`, one of `bass`, `chords`, `arpeggio`, `melody`, `pad`, picks the test notes). Only silence fails: fix it with `source_path` and validate again. `responses` says whether velocity and each CC change anything audible, and `warnings` names the ones that do not: act on those the song or the brief counts on. `held_note` and the other measurements are data for judging the patch against the brief and refining it, not targets.
3. Report the measured values, or explicitly **"audio not checked"** with the reason. You do not hear audio: never claim how a preset sounds.
4. **Live editing & macOS AU:** With an optional DAW MCP, when the user asks to change the sound of the open Arturia synth, prefer **live parameter sculpting** (read params first) or offer swapping the synth, rather than regenerating offline files; otherwise propose the change in one line and wait for the OK. Use the connected MCP’s documented preset operations and verify the loaded preset. For AU hosts, prefer `.aupreset` (`export_aupreset`) over `.vstpreset`, which Arturia's own browser rejects.
