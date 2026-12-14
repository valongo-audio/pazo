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
- The write-time contract check of `create_surge_preset` (free; no separate `validate_asset` call).
- Every Non-Negotiable Rule in `SKILL.md`, and the safe levels below.

## Safe Levels

These caps replace the render. Never go past them in Quick Mode (a brief that needs more, such as screaming acid resonance, belongs to the full flow). Keep `a_vca_level` at `+10 dB` or less and leave the `fx7` soft-clip and `fx8` Conditioner as they come.

| Role | `volume_db` (max) | Unison voices, all oscs (max) | Filter resonance (max) | Waveshaper drive (max) |
|---|---:|---:|---:|---:|
| `bass` | `-4` | `16` | `25%` | `8 dB` |
| `chords` | `-4` | `8` | `25%` | `4 dB` |
| `arpeggio` | `-4` | `12` | `25%` | `4 dB` |
| `melody` | `-4` | `16` | `25%` | `4 dB` |
| `pad` | `-4` | `10` | `25%` | `4 dB` |

## Cost

About **3 tool calls**: `doctor` (if needed), one `create_surge_preset`, and at most one fix if the write-time check fails (nothing was written then, so send the corrected `create_surge_preset`). To pass on the first try:

- Each unmuted oscillator has `oscN_type` (`classic`, `modern`, `wavetable`, `window`, `fm2`, `fm3`, `string`, `twist`, `alias`, `sh_noise`, `sine`) or an entry in `wavetables={N: ...}` (e.g. `{1: "formant_sweep"}`).
- `modulations` (`source`, `destination`, `depth`) include `mod_wheel` and `macro1`..`macro4`; name the four with `macro_names` (`macro3` is what `CC 74` drives).
- Capped keys: `volume_db`, `a_vca_level`, `oscN_unison`, `filterN_resonance_pct`, `waveshaper_drive_db`.

## Destination

The **Standalone default** in Output Destination of `SKILL.md` (Surge XT's user patches folder), or the path the caller gave. Pass `overwrite=false` so an existing patch is never replaced.

## Closing Line

Always say that audio was not checked:

> Saved `<path>`. Audio was **not** checked. Say *validate it* to run the full audio validation on this same file.

On *validate it*, call `validate_audio(items=[{"path": "<path>", "role": "<role>"}])` on that file and follow **Validation** in `SKILL.md`: fix only what fails with `edit_surge_preset`, without redesigning the sound.
