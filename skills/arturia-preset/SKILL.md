---
name: arturia-preset
description: "Design and validate original VST3 presets (.vstpreset) for ten verified Arturia V Collection synths, browse the read-only Arturia catalog, and export catalog presets to verified .vstpreset files."
---

# Arturia Preset Authoring

**Experimental.** Do not offer `.vstpreset`/`.aupreset` authoring as a verified DAW/browser load path: native Arturia browser import, DAW loading and runtime Program Change are unverified; offline validation does not establish DAW compatibility. (Live tweaks to exposed VST3 params of an open Arturia synth via an optional DAW MCP are separate — see Validation §5.)

Design original `.vstpreset` patches from Arturia's neutral `Default` init templates or export indexed catalog presets with `pazo-mcp` (`list_catalog`, `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset`), standalone or for a Bitwig Pazo session.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required for authoring: macOS and one of the ten verified Arturia VST3 versions (`Mini V4`, `Jun-6 V`, `Prophet-5 V`, `Jup-8 V4`, `OP-Xa V`, `CS-80 V4`, `KORG MS-20 V`, `Acid V`, `SEM V3`, `MiniFreak V`) reported with `authoring_supported: true` in `doctor().arturia.instruments`.
- Recommended: the matching Audio Unit (`.component`) for offline AU parameter and audible-render checks during creation.
- Catalog-only instruments (including Pigments or unverified versions) can be queried via `list_catalog(category="arturia_presets")` / `list_catalog(category="arturia_instruments")` and exported to `.vstpreset` via `export_arturia_preset`, never authored. Catalog discovery and export do not check license or Viewer status.

## Brief & Questions

Clarify before authoring if the prompt leaves these open:

- Target instrument among installed `authoring_supported` models (or exporting a catalog preset). When unspecified, call `select_synth` and ask if `needs_user_choice` is true.
- Role (`bass`, `chords`, `arpeggio`, `melody`, `pad`), genre, tempo, character (3–4 concrete adjectives), envelope shape, and destination.
- Called by another agent (such as `pazo`): ask that agent; inside `/pazo`, Pazo's intake rule governs user questions.
- Called by a person: ask one round of 1–3 closed questions with a recommended pick first. Minor defaults (filename, descriptive preset name) need no question; state them in the summary.

## Authoring Workflow

Read `references/AUTHORING.md` (or `format_guide("arturia")`) for per-synth control summaries, discrete interval values, and DAW delivery notes.

1. Call `list_arturia_parameters(instrument=...)` to inspect the exact normalized controls (`0.0` to `1.0`), discrete `intervals` (`index / intervals`), and the verified `expression` map (`CC 74` Brightness, `CC 71` Timbre, `CC 77` Movement, `CC 1` Mod Wheel) for Casal's `arturia` synth profile.
2. Shape oscillator mix/waveforms, filter cutoff/resonance/envelope, modulation, chorus/FX, and amp envelope for the musical role starting from the installed `Default` init template. Never read or copy third-party presets as authoring input.
3. Call `create_arturia_preset(instrument, output_path, preset_name, params)` with an original descriptive name (no third-party artist, song or brand names; author is stamped as `"Valongo Audio"`).
4. To refine an earlier Pazo Arturia preset, pass `source_path` pointing to that `.vstpreset` and either a new `output_path` or `overwrite=true`. Editing third-party presets is rejected.
5. To reuse an existing preset from the local Arturia catalog without modifying it, call `export_arturia_preset(instrument, output_path, preset_id=...)` (or `preset_name` / `preset_path`). Original vendor/user metadata is preserved untouched; exported presets cannot be passed to `create_arturia_preset(..., source_path=...)`.
6. Call `describe_arturia_preset(instrument, preset_path)` whenever you need to inspect metadata, class ID, and current parameter values of an existing `.vstpreset`.

## Output Destination

Write `.aupreset` (preferred for macOS AU hosts: Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU) or `.vstpreset` to `~/Music/Pazo/<slug>/presets/` or the user's path. Never write inside `/Library/Arturia`. Existing files require `overwrite=true`.

## Validation

1. `create_arturia_preset` keeps primary macros (`Macro 1` / `CC 74`, `Macro 2` / `CC 71`) synced, wires zero-at-rest default expression where needed (`SEM V3`, `OP-Xa V`, `Prophet-5 V`), reloads `Comp`+`Cont` in an isolated VST3 host (and reloads `.aupreset` in a fresh AU when exporting `.aupreset`), and runs an AU render check if installed.
2. `export_arturia_preset` reloads state in a fresh host before writing and reports `license_status: "unchecked"`.
3. Report verified `parameters` and `audio` metrics (`rms`, `peak`, `parameters_verified`), or explicitly **"audio not checked"** with the reason.
4. For an experimental Bitwig session, place `manifest_instrument` on a `chain: "casal"` track with `casal.synth_profile: "arturia"`. State honestly that DAW playback, Arturia browser import, and runtime Program Change are unverified.
5. **Live editing & macOS AU:** With an optional DAW MCP (`reaper-mcp`, `ableton-mcp`, `wigai`), prefer **live VST3 parameter sculpting** on the open Arturia synth (read params first) — especially when the user dislikes the sound — or offer swapping the synth, rather than only suggesting manual browser presets. Never pass Arturia browser preset names to REAPER's `set_fx_preset`. For AU hosts, prefer `.aupreset` (`export_aupreset`) over `.vstpreset`, which Arturia's browser rejects.
