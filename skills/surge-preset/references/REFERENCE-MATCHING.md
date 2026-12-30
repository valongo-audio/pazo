# Reference Matching

Read this when the brief gives a reference (a WAV, a locally installed AU synth, or a hardware family). It holds Mode 2 of `SKILL.md`.

## Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it:

1. **Reference WAV:** inspect and compare directly via `compare_preset_audio(reference_wav=..., preset_path=..., note=..., vel=..., dur_s=...)`.
2. **Local AU synth (optional, macOS only, through `pazo au-render`):** render 1–2 short reference notes of the installed AU synth into a temporary directory outside any git repository (`/tmp` or `~/Music/Pazo/.tmp/baselines/`) and compare with `compare_preset_audio` (on macOS: `pazo au-render <kind> <preset> <out.wav> --note N --vel V`, or another AU plugin's own CLI if available). On Linux/Windows, do not look for repo scripts — work from a user-supplied WAV or the described hardware-family synthesis DNA instead.
3. **Hardware-family description:** translate the classic synthesis topology (analog filters, VCO/DCO character, FM/physical attack, chorus/ensemble signature) using the table at the end of this file (synthesis palette and scales in `references/AUTHORING.md`) without using third-party brand names anywhere in filenames or metadata.

## Working With References

- Aim for recognizable family character, not a clone.
- Work one acoustic hypothesis at a time from the `compare_preset_audio` metrics (spectral bands, centroid, ADSR envelope, stereo width), and stop when they stop pointing at something audible. The distance is a guide, not a score: a lower decimal does not mean a better patch, so parameter sweeps rarely pay.
- **Keep temporary WAVs outside any git repository** (use your OS temp directory — e.g. `/tmp` on macOS/Linux or `%TEMP%` on Windows — or a non-repo scratch directory). Never embed or sample third-party audio inside a preset.

## Hardware-Family Synthesis DNA in Surge XT

Use these measured topologies only when the brief names a classic hardware family; they are reference targets, not defaults for original sound design (never put third-party brand names in preset filenames or metadata).

| Sonic Family | Oscillators | Filter & Drive | Envelope & Modulation | FX Rack |
|---|---|---|---|---|
| **Classic 3-VCO Mono Ladder Bass** | `osc1` `classic` saw (`unison=1`) + `osc2` `classic` sub (`-1 oct`, `-3 dB`) + `osc3` `classic` (`pitch +0.07`, `-6 dB`), `width 0.0` | `vintage_ladder`, low `res 15%`, `soft` waveshaper `drive 5..8 dB`, `keytrack 0.55` | Fast `amp_attack_ms 4`, tight `amp_release_ms 50`, punchy `filter_decay_ms 200`, `drift 8%` | Dry core, `G1` Soft-Clip, `G2` Conditioner (`side_lowcut 140 Hz`) |
| **Single-DCO BBD-Chorus Poly** | `osc1` `classic` saw/pulse (`unison=1`, `width 0.2`) + `osc2` `classic` square sub (`-1 oct`, `-10 dB`) | `obxd24` (`cutoff 300 Hz`, `res 25%`, `keytrack 0.55`), `lowcut_hz 115` | Warm steady amp/filter contour; `LFO 2` subtle PWM on `osc1_param1` | `A2` `chorus` (or `ensemble`) drives stereo width + `S1` `reverb2` |
| **Dual-VCO Analog Brass / Poly-Mod** | `osc1` `classic` saw (`unison=1`) + `osc2` `classic` (`pitch -0.08`, `unison=1`), narrow core `width 0.3` | `vintage_ladder` or `k35_lp`, `keytrack 0.75`, `ojd` waveshaper `drive 4 dB` | `drift 14%`, `LFO 2` subtle cutoff drift, crisp filter EG attack | `S2` ping-pong `delay` + controlled `S1` `reverb2` |
| **Tactile FM Keys / Bells** | `osc1` `fm2` (`osc1_param1` `2` or `3`, `osc1_param0` `0.2`) + `osc2` `sine` body (`0 oct`, `-4 dB`) | `obxd12` or `lp12`, `cutoff 450 Hz`, `keytrack 0.65` | Percussive `amp_decay_ms 450`, `vel → osc1_param0` (FM bite on accents) + `vel → filter1_cutoff` | `A2` `chorus` + `S1` `reverb2` + `S2` `delay` |
| **Resonant Diode Acid Bass** | `osc1` `classic` saw/square (`unison=1`, `width 0.0`) | `diode`, high `res 65..78%`, `ojd` waveshaper `drive 6..9 dB`, `keytrack 0.45` | `mono_st_fp`, `porta 70..95 ms`, snappy `filter_decay_ms 140`, `filter_sustain 0`, strong `vel → cutoff` + `vel → res` | Pure mono core, `S2` high-passed `delay` driven by `Space` (`CC 74`) |
