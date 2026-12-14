# Reference Matching

Read this when the brief gives a reference (a WAV, a locally installed AU synth, or a hardware family). It holds Mode 2 of `SKILL.md` and the iteration rules.

## Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it:

1. **Reference WAV:** inspect and compare directly via `compare_preset_audio(reference_wav=..., preset_path=..., note=..., vel=..., dur_s=...)`.
2. **Local AU synth (optional, macOS only, through `pazo au-render`):** render 1–2 short reference notes of the installed AU synth into a temporary directory outside any git repository (`/tmp` or `~/Music/Pazo/.tmp/baselines/`) and compare with `compare_preset_audio` (on macOS: `pazo au-render <kind> <preset> <out.wav> --note N --vel V`, or another AU plugin's own CLI if available). Outside macOS, do not look for repo scripts — work from a user-supplied WAV or the described hardware-family synthesis DNA instead.
3. **Hardware-family description:** translate the classic synthesis topology (oscillator architecture, filter slope/saturation, envelope contour, modulation/chorus signature) using the table at the end of this file (synthesis palette and scales in `references/AUTHORING.md`) without using third-party brand names anywhere in filenames or metadata.

## Working With References

- **Aim for recognizable family character, never millimeter cloning.**
- **Maximum 2–3 iterations per preset:** formulate one clear acoustic hypothesis per pass using `compare_preset_audio` metrics (spectral bands, centroid, ADSR envelope, stereo width) and adjust purposefully — **never** run automated optimizers, grid sweeps, or chase fractional distance decimals.
- **Keep temporary WAVs outside any git repository** (use `/tmp` or a non-repo scratch directory). Never embed or sample third-party audio inside a preset.

## Hardware-Family Synthesis DNA (Brand-Free Topologies)

Use these measured topologies only when the brief names a classic hardware family; they are reference targets, not defaults for original sound design (never put third-party brand names in preset filenames or metadata):

| Sonic Family | Oscillators & Core | Filter & Saturation | Envelope & Signature Modulation | Stereo / FX & Mix |
|---|---|---|---|---|
| **Classic 3-VCO Mono Ladder Bass** | 3 strictly **mono** VCOs (`unison=1, spread=0`): main saw (`0 st`) + sub (`-12 st`, `0.50..0.65`) + 3rd (`0` or `+12 st`, fine `tune ±0.06..0.08`) for solid `C1–E1` weight | **Dirty 24 dB** (`model=1, style=1`), `drive 6..9`, low resonance (`0.12..0.22`) to preserve sub, `keytrack 0.55..0.70` | Fast attack (`env_2_attack ≈ 0.14`), punchy filter decay to low sustain (`0.10..0.20`, `env_2 → cutoff 0.38..0.44`); firm VCA (`env_1_sustain >= 0.90`, rel `25..55 ms`) | Dead mono core (`< 120 Hz` `S/(M+S) < 0.05`); subtle `random_1 → voice_tune` drift |
| **Single-DCO BBD-Chorus Poly** | Focused mono DCO core (`unison=1` on keys, `1..2` narrow on pads, `spread <= 0.25`): `osc_1` saw + `osc_2` pulse/PWM (`lfo_2 → wave_frame`) + `osc_3` gentle square sub (`-12 st`, `0.15..0.24`) | **24 dB/oct** (`style=1`, Analog or Dirty `drive 2..3.5`), `res 0.24..0.34`, `keytrack 0.55..0.65` | Warm, steady contour; BBD-style chorus drives width and motion instead of heavy unison | **Chorus makes the width** (`M/S ~ 0.34..0.44`): `chorus_dry_wet 0.40..0.50`, `chorus_cutoff 54..60` (BBD high roll-off); bus HPF `eq_low_mode=1` (`45..48`) |
| **Dual-VCO Analog Poly-Mod** | 2 focused mono/narrow VCOs (`unison=1, spread <= 0.15`, `osc_2` at `0 st` detuned `±0.07..0.10` rather than shrill `+12`) | **Dirty 24 dB** (`model=1, style=1`), high `keytrack` (`0.72..0.85`), moderate `drive` (`3.5..5.5`) for fundamental body + 1–4 kHz bite without fizz | Multi-destination analog slop (`random_1 → voice_tune`, `random_2` S&H → `filter_1_cutoff 0.03..0.05`); short `env_3` (`40..80 ms`) → `osc_1_wave_frame` or `filter_1_drive` for attack snap | Focused dry core; width delegated to ping-pong delay + controlled reverb (`M/S ~ 0.28..0.35`) |
| **Mono VCO + Sub Punch Bass** | **1 VCO + dominant `-12 st` square sub**, strictly mono (`unison=1, spread=0, random_phase=0`): `osc_1` saw/pulse (`0.65..0.72`) + `osc_2` square sub (`0.75..0.85`) putting ~75–87% energy `< 120 Hz` | **Dirty 24 dB** (`model=1, style=1`), `res 0.28..0.36`, `drive 3..4`, `keytrack ~0.60` | Immediate punch: click-free instant `env_1` attack, short release (`90..120 ms`); fast exponential `env_2` pluck (`decay_power ≈ -3.2`, `sustain = 0`) settling onto clean sub | Pure mono (`< 120 Hz` `M/S = 0.000`); crisp legato glide (`portamento_time ≈ -4.2`, ~55 ms) |
| **Resonant Diode Acid Bass** | **1 mono VCO** (`unison=1, spread=0, random_phase=0`) morphing saw ↔ hollow square via `osc_1_wave_frame` | **Diode** (`model=4`), high resonance (`0.68..0.80`), `drive 5..7`, `keytrack 0.40..0.45` + post-filter Soft Clip (`distortion_filter_order = 2`) | Strong convex accent (`velocity` `power = -1.2` → `filter_1_cutoff`, `resonance`, `distortion_drive`, and negative `env_2_decay`); `env_2_decay_power ≈ -4.5`, `sustain = 0`; exponential legato slide (`porta_force=0, porta_time ≈ -3.4, porta_slope = -2.5`) | Pure mono core; `CC 74` opens resonance, saw↔square morph, and high-passed delay (`delay_filter_cutoff >= 60`) |
