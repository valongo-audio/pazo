---
name: mix
description: Gain staging, stereo placement, subtractive EQ, dynamics and an optional non-destructive Master Pass on a Pazo session (session.pazo.json), using portable .dawproject v1.0 stock DSP (EQ, Compressor, Gate, Limiter) plus the built-in spatial controls of Reza, Vital and Surge XT. Only works on a Pazo session.
---

# Mix — Portable `.dawproject` Mixing & Master Pass

Shape clarity, headroom, punch, stereo balance and optional master polish in an existing **Pazo session (`session.pazo.json`)**.

## Prerequisites

Call `doctor` and inspect `session.pazo.json` unless already done.

- **Offline `.dawproject` mix:** requires an existing `session.pazo.json` and its plugins; if missing, tell the user and stop (never mix blind offline).
- **Live DAW MCP mix (`reaper-mcp`):** do **not** require `session.pazo.json` or refuse behind *"never mix blind"*. State honestly you cannot hear live audio, measure first with `measure_tracks(start_time=0, end_time=<seconds>, spectrum=True)` + Master `measure_loudness`/`measure_spectrum` (explicit range required when Trado/Casal play live with no MIDI items), flag any `silent: true` track, adjust live volume/pan/EQ/comp/sidechain/limiter from those numbers, and re-measure. Without metering (Ableton/Bitwig), say so and mix from user feedback.

## Brief & Questions

Read the session (`daw`, `genre`, instrumentation, track roles, current mix) and confirm mix depth (rule 3) and Master Pass. Called by `pazo`, ask that agent (`pazo`'s intake rule governs). Called by a person, ask 1–3 closed questions (recommended first); state minor defaults in the summary.

## Hard Scope, Portability & User Control

1. Portable DSP only: `.dawproject` v1.0 stores exact parameters for 4 stock processors, which each DAW maps to its own on load: `eq` (`<Equalizer>`), `compressor` (`<Compressor>`), `limiter` (`<Limiter>`), `gate` (`<NoiseGate>`). Never assume DAW-specific plugins, and never pretend to pack third-party VST/CLAP FX or non-portable processors (multiband dynamics, tape/clipper saturation, stereo imagers).
2. No portable reverb, delay, chorus or saturation: never configure DAW stock Reverb/Delay/Chorus in `session.pazo.json`. Instead:
   - Reza: Space / Room and Drum Buss (`.rezakit` `<MASTER>` and per-voice `room_send`).
   - Vital: Reverb / Delay / Chorus / Distortion (`.vital` and Casal's `CC 74` Space lane).
   - Surge XT: Reverb 2 (`Send 1`), Delay (`Send 2`), Chorus / Ensemble / Phaser (`A2`), Drive (`A1`) (`.fxp` and Casal's `CC 74 → Macro 3` Space lane).
   - An extra DAW-side send reverb or delay: tell the user to load it manually on `FX 1` after opening the `.dawproject`.
3. Match the depth to the prompt and the arrangement:
   - Levels and pan only (no `insert_fx`) when the user will mix with their own plugins.
   - Minimal corrective pass: fix only real frequency overlap or stray peaks between instruments.
   - Full pass: calibrated gain staging, stereo staging, purposeful EQ and dynamics for the genre and instrumentation.
   Never insert flat or zero devices, or reflex high-pass filters and compression that hurt the instrument.
4. Leave about `-6 dBFS` of headroom into the Master bus before any mastering device; never push track faders to `+6 dB`.
5. Read `manifest.daw` instead of assuming a DAW, and say so if its compiler backend is not supported yet.

## Master Pass

The optional top-level `"master"` bus uses the same DSP (`eq`, `compressor`, `limiter`), non-destructively, adapted to the genre, dynamic range and intent.

1. Use the lightest fitting chain:
   - Clean headroom (`devices: []`): the user masters externally or with third-party plugins.
   - Safety limiter (`[limiter]`): transparent peak protection, no tonal or dynamic change.
   - Tonal polish + ceiling (`[eq, limiter]`): keeps wide macro-dynamics (orchestral, acoustic, ambient, jazz).
   - Full chain (`[eq, compressor, limiter]`): gentle bus cohesion, broad EQ, safe limiting.
2. Limits:
   - Mastering polishes a balanced mix; fix track problems on the tracks. Master EQ moves within `±2.0 dB`, bus compression `1.4..2.2:1` with `20–40 ms` attack, limiter drive `0.0..2.5 dB`.
   - A `limiter` is always last in `master.devices`, with `ceiling_db <= -0.3` (default `-1.0 dB`, never `0.0 dB`).
   - `master.volume_db` stays `0.0`; adjust gain inside the master devices, not on the fader.

## Deep References

Read before editing `insert_fx` or `master` (also `format_guide("mix")`):

- `references/MIXING-STOCK-FX.md`: `insert_fx` schema, instrument calibration levels, mixing principles.
- `references/MASTERING-STOCK-FX.md`: `master` schema, chain-depth heuristics, pre-handoff checks.

## Output Destination

Update the session's `session.pazo.json` in place (typically `~/Music/Pazo/<slug>/session.pazo.json`) and recompile its `<Title>.dawproject` in the same folder, or to the path the caller gives.

## Validation

1. Recompile with `build_dawproject(manifest_path=..., output_path=".../<Title>.dawproject", daw=<manifest.daw>)` (validates internally; call `validate_asset` only on error).
2. Pazo writes static parameters and renders no full-mix audio (`validate_audio` covers presets/kits only). Present the mix/master as a calibrated starting point to check on DAW meters (except when measured live via REAPER MCP), and summarize levels, pan, `insert_fx` and `master`.
