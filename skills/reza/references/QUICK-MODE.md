# Quick Mode

An opt-in shortcut for **one** `.rezavoice` or **one** `.rezakit`. In this mode only, it replaces the questions, validation and iteration steps of `SKILL.md`.

## When

- **Only on an explicit request:** a person asks for it (*quick*, *fast*, *just a voice / a kit*, *no validation*, in any language, e.g. *rápido*, *sin validar*), or a calling agent passes `mode=quick`.
- **Never** inside a `pazo` skill session, never for factory banks, and never when the caller asks for audio validation or `exit_code` 0.
- **In doubt, use the full flow.**

## What It Skips

- **Questions:** ask none; decide, and state your assumptions in one or two lines.
- **Lookups:** no `list_catalog`, `format_guide` or other `references/`.
- **Audio:** no render, no `validate_audio`.
- **Refinement:** no iterations and no reference matching.

## What It Keeps

- `doctor`, only if not already checked in this conversation (stop if Reza VST3 is missing).
- `validate_asset` on the written file (Reza has no create tool, so this is its contract check).
- The Core Sound-Design Rules in `SKILL.md`, and the safe levels below.

## Safe Levels

These caps replace the render. Never go past them in Quick Mode. Reza has no unison control.

| Family (slots) | `vol` (max, kits) | `drive` (max) | Resonance: `sculpt_filt_reso`, `syn_noise_reso` (max) |
|---|---:|---:|---:|
| Kicks (`0`, `8`) | `0.5 dB` | `28` | `20` |
| Snares, clap, rim (`1`, `2`, `6`, `9`) | `0 dB` | `6` | `20` |
| Hats, cymbals, shaker (`3`, `4`, `7`, `13`, `14`) | `-1 dB` | `0` | `20` |
| Toms, conga, cowbell (`5`, `10`, `11`, `12`, `15`) | `0 dB` | `0` | `20` |
| `<MASTER>` bus | `master_vol` `0` | `master_drive` `20` | keep `master_clip="1"`, `master_glue` <= `28`, `master_boom` <= `12` |

## Cost

About **3 tool calls**: `doctor` (if needed), one file write, one `validate_asset`; at most one edit (then re-run `validate_asset`) if it fails. Start from these neutral templates; `model`, `tune`, `decay`, `tone`, `punch`, `filter`, `pan` and `room_send` are yours.

Kit: `<REZA version="16">` holding `<GLOBAL midiChannel="0" kitName="..." ccvoice="0"/>`, then `<MASTER>`, then 16 `<VOICE>` with `index` `0..15`, `midiNote` in order `36 38 39 42 46 45 37 49 35 40 48 63 56 51 70 47`, and `chokeGroup="1"` only on `3` and `4`:

```xml
<MASTER master_glue="28" master_drive="20" master_drive_mode="0" master_transients="12" master_boom="12" master_tilt="0" master_mix="100" master_clip="1" master_vol="0" master_humanize="22" master_room_size="40" master_room_damp="48" master_room_hpf="200" master_room_return="30" master_room_duck="0" master_snare_buzz="0" master_macro_decay="0" master_macro_tone="0" master_macro_punch="0" master_macro_tune="0" master_macro_tune_scope="1"/>
<VOICE index="0" midiNote="36" chokeGroup="0" outputBus="0" samplePath="" tune="0" decay="50" tone="50" punch="50" drive="0" filter="0" vol="0" pan="0" mute="0" solo="0" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" humanize="20" gear_pitch_depth="100" gear_pitch_time="100" gear_body_noise="0" gear_vel_curve="0" room_send="0" sample_filter="0" sample_reverse="0" sample_phase_invert="0" sample_chromatic="0" sample_chromatic_range="12" eq_hpf="20" eq_low="0" eq_mid="0" eq_mid_freq="1000" eq_high="0" comp_thresh="0" comp_ratio="4" comp_makeup="0" comp_mode="0" sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="0" sculpt_snap_freq="400" sculpt_excite_amt="0" sculpt_excite_focus="1400" syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0" model="0"/>
```

Single voice:

```xml
<REZA_VOICE version="5" name="Voice Name" sourceVoice="0">
<SYNTH model="0" tune="0" decay="50" tone="50" punch="50" drive="0" filter="0" syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0"/>
<GEAR humanize="20" gear_pitch_depth="100" gear_pitch_time="100" gear_body_noise="0" gear_vel_curve="0"/>
<SCULPT sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="0" sculpt_snap_freq="400" sculpt_excite_amt="0" sculpt_excite_focus="1400"/>
<SAMPLE samplePath="" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" sample_filter="0" sample_reverse="0" sample_phase_invert="0" sample_chromatic="0" sample_chromatic_range="12"/>
</REZA_VOICE>
```

## Destination

The **Standalone default** in Output Destination of `SKILL.md` (Reza's user `Kits` / `Voices` folder), or the path the caller gave; never replace an existing file. With only `write_workspace_file`, use `~/Music/Pazo/` and say so.

## Closing Line

Always say that audio was not checked:

> Saved `<path>`. Audio was **not** checked. Say *validate it* to run the full audio validation on this same file.

On *validate it*, call `validate_audio(items=[{"path": "<path>", "kit_key": "<optional tonic>"}])` on that file and follow **Validation** in `SKILL.md`: fix only what fails, without redesigning the kit or voice.
