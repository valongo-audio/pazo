# Quick Mode

An opt-in shortcut for **one** `.fxp` preset. In this mode only, it replaces the questions, validation and iteration steps of `SKILL.md`.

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

- `doctor`, only if not already checked in this conversation (stop if Surge XT is missing).
- The write-time check of `create_surge_preset` (free; no separate `validate_asset` call).
- Every Non-Negotiable Rule in `SKILL.md`.

## Cost

About **3 tool calls**: `doctor` (if needed), one `create_surge_preset`, and at most one fix if the write-time check fails (nothing was written then, so send the corrected `create_surge_preset`). To pass on the first try:

- Each unmuted oscillator has `oscN_type` (`classic`, `modern`, `wavetable`, `window`, `fm2`, `fm3`, `string`, `twist`, `alias`, `sh_noise`, `sine`) or an entry in `wavetables={N: ...}` (e.g. `{1: "formant_sweep"}`).
- `velocity`, envelopes and `lfo1..6` modulate scene parameters, never `volume` or an FX parameter.
- Not required, but `warnings` mentions them: `mod_wheel` (`CC 1`) and `macro3` (`CC 74`) routed somewhere, and a name in `macro_names` for each macro you route.
- Maximums: `volume_db` `6`, `oscN_unison` `16`, `filterN_resonance_pct` `100`, `waveshaper_drive_db` `48` (higher values are clamped).

## Destination

The session folder in Output Destination of `SKILL.md`, or the path the caller gave. An existing patch is never replaced unless you pass `overwrite=true`.

## Closing Line

Always say that audio was not checked:

> Saved `<path>`. Audio was **not** checked. Say *validate it* to run the full audio validation on this same file.

On *validate it*, call `validate_audio(items=[{"path": "<path>", "role": "<role>"}])` on that file and follow **Validation** in `SKILL.md`: fix only what fails with `edit_surge_preset`, without redesigning the sound.
