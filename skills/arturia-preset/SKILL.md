---
name: arturia-preset
description: "Design and validate original .vstpreset / .aupreset patches for twenty verified Arturia V Collection synths on macOS and Windows (.aupreset: macOS), browse the read-only Arturia catalog, and export catalog presets."
---

# Arturia Preset Authoring

Design original `.vstpreset` (macOS, Windows) or `.aupreset` (macOS) patches from Arturia's neutral `Default` init templates, or export indexed catalog presets with `pazo-mcp` (`list_catalog`, `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset`, `export_aupreset`), standalone or for a Pazo session.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required for authoring: macOS or Windows and one of the twenty verified Arturia VST3 models reported with `authoring_supported: true` in `doctor().arturia.instruments` (see `references/AUTHORING.md` for the full list).
- macOS only: the matching Audio Unit (`.component`, recommended) for offline AU parameter and audible-render checks during creation, and `.aupreset` export. On Windows, report the audio as not checked.
- Catalog-only instruments (`authoring_supported: false` in `doctor`) can be queried via `list_catalog(category="arturia_presets")` / `list_catalog(category="arturia_instruments")` and exported to `.vstpreset` (or `.aupreset` on macOS) via `export_arturia_preset`, never authored from scratch.

## Brief & Questions

Clarify before authoring if the prompt leaves these open:

- Target instrument from `doctor` (and any connected DAW MCP), chosen by musical fit and whether authoring (`authoring_supported: true`), catalog export, or live runtime sculpting (only when the user asks to change an open synth) serves the sound best. If the brief is open, propose 2–3 genuinely contrasted options (recommended first), noting the sonic trade-off and mode.
- Role (`bass`, `chords`, `arpeggio`, `melody`, `pad`), genre, tempo, character (3–4 concrete adjectives), envelope shape, and destination.
- Called by another agent (such as `pazo`): ask that agent; inside `/pazo`, Pazo's intake rule governs user questions.
- Called by a person: ask one round of 1–3 closed questions with a recommended pick first. Minor defaults (filename, descriptive preset name) need no question; state them in the summary.

## Authoring Workflow

Read `references/AUTHORING.md` (or `format_guide("arturia")`) for per-synth control summaries, discrete interval values, and DAW delivery notes.

1. Call `list_arturia_parameters(instrument=...)` to inspect the exact normalized controls (`0.0` to `1.0`), discrete `intervals` (`index / intervals`), and the verified `expression` map: `CC 74` Brightness, `CC 71` Timbre and `CC 77` Movement for Casal's `arturia` synth profile (`cc1`..`cc3`), plus the instrument's `CC 1` Mod Wheel.
2. Start from the installed `Default` init template and shape a patch that sounds finished, not like a raw sketch, with the controls and built-in FX the synth exposes; which ones is the brief's call. Never read or copy third-party presets as authoring input.
3. Call `create_arturia_preset(instrument, output_path, preset_name, params)` with an original descriptive name (no third-party artist, song or brand names; author is stamped as `"Valongo Audio"`).
4. To refine an earlier Pazo Arturia preset, pass `source_path` pointing to that `.vstpreset` and either a new `output_path` or `overwrite=true`. Editing third-party presets is rejected.
5. To reuse an existing preset from the local Arturia catalog without modifying it, call `export_arturia_preset(instrument, output_path, preset_id=...)` (or `preset_name` / `preset_path`). Original vendor/user metadata is preserved untouched; exported presets cannot be passed to `create_arturia_preset(..., source_path=...)`. Existing factory, catalog or user presets are already designed: leave them as they are, and change something only when the music or the mix needs it or the user asks.
6. Call `describe_arturia_preset(instrument, preset_path)` whenever you need to inspect metadata, class ID, and current parameter values of an existing `.vstpreset`.

## Output Destination

Write `.aupreset` (preferred for macOS AU hosts: Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU) or `.vstpreset` (the only format on Windows) to `~/Music/Pazo/<slug>/presets/` or the user's path. Never write inside `/Library/Arturia` or `C:\ProgramData\Arturia`. Existing files require `overwrite=true`.

## Validation

1. `create_arturia_preset` keeps primary macros (`Macro 1` / `CC 74`, `Macro 2` / `CC 71`) synced, wires zero-at-rest default expression where needed (`SEM V3`, `OP-Xa V`, `Prophet-5 V`), reloads `Comp`+`Cont` in an isolated VST3 host (and reloads `.aupreset` in a fresh AU when exporting `.aupreset`), and runs an AU render check if installed.
2. `export_arturia_preset` reloads state in a fresh host before writing.
3. Report verified `parameters` and `audio` metrics (`rms`, `peak`, `parameters_verified`), or explicitly **"audio not checked"** with the reason.
4. **Live editing & macOS AU:** With an optional DAW MCP, when the user asks to change the sound of the open Arturia synth, prefer **live parameter sculpting** (read params first) or offer swapping the synth, rather than regenerating offline files; otherwise propose the change in one line and wait for the OK. Use the connected MCP’s documented preset operations and verify the loaded preset. For AU hosts, prefer `.aupreset` (`export_aupreset`) over `.vstpreset`, which Arturia's own browser rejects.
