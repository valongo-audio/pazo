# Quick Mode

An opt-in shortcut for **one** `.vital` preset. In this mode only, it replaces the questions, validation and iteration steps of `SKILL.md`.

## When

- **Only on an explicit request:** a person asks for it (*quick*, *fast*, *just a preset*, *no validation*, in any language, e.g. *rápido*, *sin validar*), or a calling agent passes `mode=quick`.
- **Never** inside a `pazo` skill session, never for factory banks, and never when the caller asks for audio validation or `exit_code` 0.
- **In doubt, use the full flow.**

## What It Skips

- **Questions:** ask none; decide, and state your assumptions in one or two lines.
- **Lookups:** no `list_catalog`, `format_guide` or other `references/`.
- **Audio:** no render, no `validate_audio`.
- **Refinement:** no iterations and no reference matching (`compare_preset_audio`).

## What It Keeps

- `doctor`, only if not already checked in this conversation (stop if Vital is missing).
- The write-time contract check of `create_vital_preset` (free; no separate `validate_asset` call).
- Every Non-Negotiable Rule in `SKILL.md`.

## Cost

About **3 tool calls**: `doctor` (if needed), one `create_vital_preset`, and at most one fix if the write-time check fails (nothing was written then, so send the corrected `create_vital_preset`). To pass on the first try:

- Each enabled `osc_N_on` has a wavetable in `wavetables={"osc_N": ...}`: `saw`, `warm_saw`, `supersaw_bright`, `square`, `pulse`, `saw_pulse`, `triangle`, `sine`, `sub`, `organ`, `bell`, `vocal`, `pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped` or `noise`.
- An oscillator routed to a filter (`osc_N_destination` `0..2`) needs that `filter_N_on`; `3` goes to Effects.
- `modulations` (`source`, `destination`, `amount`) include `mod_wheel`, `slide` and `macro_control_1`..`macro_control_4`; name the four with `macro_names`.
- Maximums: `volume_db` `8`, `filter_N_resonance_pct` `100`, `filter_N_drive_db` `20`, `distortion_drive_db` `30` (higher values are clamped). `osc_N_unison_voices` added across the enabled oscillators: `16` for bass and melody, `12` arpeggio, `10` pad, `8` chords (more is rejected). Chords and pad need `polyphony` `4` or more (the default is `16`).

## Destination

The session folder in Output Destination of `SKILL.md`, or the path the caller gave. Pass `overwrite=false` so an existing preset is never replaced.

## Closing Line

Always say that audio was not checked:

> Saved `<path>`. Audio was **not** checked. Say *validate it* to run the full audio validation on this same file.

On *validate it*, call `validate_audio(items=[{"path": "<path>", "role": "<role>"}])` on that file and follow **Validation** in `SKILL.md`: fix only what fails with `edit_vital_preset`, without redesigning the sound.
