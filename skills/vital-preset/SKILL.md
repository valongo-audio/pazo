---
name: vital-preset
description: "Open-ended sound design, reference matching and audio validation of original Vital (.vital) synth presets: any timbre the brief calls for, with zero-config MIDI expression and mix-hygiene checks. Works on its own or delegated by Pazo."
---

# Vital Preset Authoring

Design original `.vital` presets from scratch with `pazo-mcp` (`create_vital_preset`, `edit_vital_preset`, `describe_vital_preset`, `list_vital_parameters`, `validate_asset`, `validate_audio`, `compare_preset_audio`), standalone or for Pazo, with no external repository. The sound is yours to invent; validation checks only integration and mix health.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: Vital (`"vital"` in `doctor().available_synths`). If it is missing, tell the user with `doctor`'s fix hint and stop.
- Recommended: `Vital AU` on macOS (offline audio checks in `validate_audio` and `compare_preset_audio`), and `Vital Casal Bank` to reuse factory presets via `list_catalog(category="vital_presets")`.

## Brief & Questions

Before any parameter or file, get from the request:

- Role: `bass`, `chords`, `arpeggio`, `melody` or `pad`.
- Genre and tempo (envelope timing, delay feel, filter bite).
- Character: 3–4 concrete adjectives (*warm, woody, resonant, intimate*, not *nice*).
- Movement over a note and a phrase, from the brief, not habit.
- Dynamics: what soft notes and accents do (level, timbre, attack, or nothing).
- Space & finish: built-in FX character/space (fully dry only when the style calls for it).
- Reference: none, a WAV path, a local AU synth (only on macOS, through `pazo au-render`), or a described hardware family.
- Destination and count (one patch, a pack, or one per `.casalsong` track).

If role, character, or description-vs-reference is unclear, clarify before writing files. Called by another agent (such as `pazo`), ask that agent: it holds the session context, and inside `/pazo` Pazo's intake rule governs user questions. Called by a person, ask one round of 1–3 closed questions, each with a recommended option. Minor defaults (destination folder, filename, preset name) need no question; state them in the summary.

## Three Modes

In every mode, pick the output path and each patch's identity first, then author all patches in parallel with `create_vital_preset` and validate them together.

### Mode 1 — From a Musical Description

1. Check `list_catalog(category="vital_presets")` only when reusing an installed preset makes sense; for custom sound design, start from scratch.
2. Decide each sound's identity: its source (wavetable motion, FM/RM between oscillators, sync, formant/spectral warps, noise, stacked harmonics, custom frames…), whether it needs a filter and which model (Analog, Dirty, Ladder, Digital, Diode, Formant, Comb, Phaser), and its envelope. In a set, every track gets a clearly different architecture unless the brief asks otherwise. If another installed synth clearly suits the sound better, say so first.
3. `list_vital_parameters()` lists unit suffixes (`_hz`, `_ms`, `_s`, `_pct`, `_db`), the built-in wavetables, the custom frame spec, and every warp, spectral-morph, filter and FX option.
4. Author with `create_vital_preset(output_path=..., preset_name=..., role=..., comments=..., params=..., wavetables=..., modulations=..., macro_names=...)`. Enable the oscillators you want and shape a finished patch using the filters and built-in FX that elevate the sound.

### Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it. Read `references/REFERENCE-MATCHING.md` and follow it, including its iteration rules.

### Mode 3 — For a `.casalsong`

1. Read its `name`, `bpm`, `key`, `description`/`tags`/`energy`, and each track's `name`, `voice` and actual MIDI note range.
2. Make one preset per track, not per part. Take the role from name and voice (`Bass` → `bass`, `Chords` → `chords`, `Arp` → `arpeggio`, `Melody`/`Lead` → `melody`, `Pad` → `pad`) and state any ambiguous call.
3. Fit pitch range and low-end hygiene to the track's note range, and make `CC 1`, `CC 74`, velocity and `±2 st` pitch bend do something musical where the song uses them.

## Quality Bar

Valid is not enough. An excellent preset:

- Sounds full, finished and production-ready at rest (`CC 1 = 0`, `CC 74 = 0`, Macros at `0.0`) — not a raw oscillator-and-filter sketch: use Vital's built-in shaping, EQ, dynamics, modulation and spatial FX whenever they serve the brief (controlled tails in multi-track sessions; dry only when that is the point).
- Follows from the brief: source, filter (or none), envelope and space fit the genre, character and role.
- Has clear `CC 1` and `CC 74` travel with `peak < 0.98` throughout: `CC 1` adds intensity; `CC 74` changes character or space.
- Responds to velocity as the part needs: timbre, level, attack, or deliberately nothing.
- Names each Macro for what it audibly does.
- Uses Vital's synthesis and FX depth when it helps (wavetable motion, custom frames, warp/FM/RM, spectral morph, filter models, modulation curves, full FX rack).
- Is mix-ready: mono low end on `bass`, high-pass `~80–130 Hz` on poly roles, controlled FX tails, resting RMS inside the `validate_audio` window.

## Synth Strengths & UI Organization

Every parameter is open. `create_vital_preset` / `edit_vital_preset` enforce only these conventions (details in `references/CONTRACT.md`):

- Silent start: oscillators, filters and FX all off. The role adds only mix hygiene (polyphony, legato, `velocity_track`, poly high-pass EQ, filtered reverb/delay sends on bass).
- Every enabled oscillator needs a wavetable chosen in the call: a built-in name or custom `{"name", "frames"}`.
- Macros 1–4: four macros, each named in `macro_names` and with an active modulation to something audible (the tool rejects either missing), resting at `0.0`.
- Any routing destination (filters, Effects, Direct Out, single FX), except an enabled oscillator into a disabled filter: that is silent, so it is rejected.
- Env 1 is hard-wired to amplitude; every other envelope, LFO and random source is free.
- `comments`: one line on the sound and what each Macro does.

## Output Destination

- Always `~/Music/Pazo/<slug>/presets/`, unless the caller passes an exact directory (a factory or custom bank).
- When done, if it is reusable, ask **once** whether to keep it in Vital (not if already asked for; `pazo` asks for its whole session): `save_to_library` (`folder="<Role>"`), then relay its `next`.
- If the user wants a host preset, convert the finished file: `export_vstpreset` (VST3, any OS) or `export_aupreset` (Audio Unit, macOS).

## Validation

- Use `validate_asset` for static schema and author checks after hand edits. Always validate all authored presets in one `validate_audio(items=[{"path": "...", "role": "<role>"}, ...])` call, so Vital AU is reused across the batch.
- Fix only failing presets (RMS, peak, bass `< 120 Hz` mono ratio, velocity, `CC 1` or `CC 74` delta, 4-note chord peak) with `edit_vital_preset`, and re-run `validate_audio` on those until `status == "passed"`.
- If `validate_audio` returns `status == "unavailable"`, tell the user that static checks passed but audio was not checked, with the returned `reason`.
- You do not hear audio: never claim how a preset sounds. Report output paths and only measured metrics from `validate_audio` and `compare_preset_audio` (RMS, peak, centroid/band/stereo/tail deltas, distance terms) and leave the listening verdict to the user.

## Non-Negotiable Rules

1. Synthesize from scratch: never read, edit or copy third-party presets under `~/Music/Vital/Presets/`, and never copy third-party `wave_data`.
2. Set `"author": "Valongo Audio"`. No third-party synth, brand, artist or album names in filenames, `preset_name`, `preset_style` or `comments`.
3. Zero-config MIDI (`mpe_enabled = 0`): Channel 1 only; `pitch_bend_range = 2.0` (`±2 st`); active `mod_wheel` (`CC 1`, Casal's intensity lane) and `slide` (`CC 74`, Casal's character lane) modulations, routed wherever suits the sound.
4. Vital ignores `CC 65`/`CC 5` portamento. State any conflict with the request up front; never work around it silently.

## Deep References

Read before authoring or troubleshooting (also `format_guide("vital")`):

- `references/CONTRACT.md`: Casal ↔ Vital MIDI contract, enforced conventions, role mix hygiene, CPU budget, audio thresholds.
- `references/AUTHORING.md`: empirical Vital formulas (`t^0.25` envelopes, `(dB + 80)^2` volume, `log2(s)` portamento, `modulation_N_power < 0` polarity), the synthesis palette (warp/FM/RM, spectral morph, stacks, filter models, custom wavetable frames), mix frequency rules.
- `references/QUICK-MODE.md` only when Quick Mode applies; `references/REFERENCE-MATCHING.md` only when the brief gives a reference or names a hardware family (it holds the hardware-family DNA tables).

## Live Editing

With an optional DAW MCP connected, prefer **live VST3 parameter sculpting** on an already-open Vital (read params first) over writing disk files when tweaking live. Live tweaks edit plugin memory only; `create_vital_preset`/`edit_vital_preset` writes `.vital` to disk without hot-reloading. Prefer `pazo-mcp` over standalone third-party synth MCPs so Casal's MIDI contract and `validate_audio` stay enforced.

## Quick Mode

An opt-in shortcut for a single asset. It applies only on an explicit request (*quick*, *fast*, *rápido*, *sin validar*, or a calling agent passing `mode=quick`); never inside a `pazo` skill session, never for factory banks, and never when audio validation is asked.

Read `references/QUICK-MODE.md` and follow it; it replaces the questions, validation and iteration steps above.
