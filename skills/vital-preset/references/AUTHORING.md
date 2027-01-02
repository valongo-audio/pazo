# Vital Empirical Authoring Reference

Verified parameter scales, traps, custom wavetable frames and the full synthesis palette of **Vital 1.x / 1.6.4**, for `create_vital_preset` and `edit_vital_preset`. The tables say what exists and how it behaves; none is a recommendation.

## 1. JSON Structure & 64-Slot Modulation Matrix

- `.vital` files are plain UTF-8 JSON with root metadata (`preset_name`, `preset_style`, `author: "Valongo Audio"`, single-line `comments`, `macro1..4`, `synth_version`, `tuning`) and `settings` (~776 numeric keys + `modulations`, `wavetables`, `lfos`, `sample`).
- `settings.modulations` has **64 slots** (`0..63`), each `{"source": "...", "destination": "..."}`.
- Each slot `i` (`0..63`) is controlled by 5 **1-indexed** parameters (`N = i + 1`, `1..64`):
  - `modulation_N_amount` (depth, typically `-1.0 .. +1.0`)
  - `modulation_N_bipolar` (`0.0` unipolar, `1.0` bipolar)
  - `modulation_N_bypass` (`0.0` active, `1.0` bypassed)
  - `modulation_N_power` (curve shape; see §2.4)
  - `modulation_N_stereo` (`0.0` mono, `1.0` L/R inverted)
- **The depth of a route is a destination too:** `{"source": "macro_control_1", "destination": "modulation_3_amount", "amount": 0.25}` sets how far slot 3 goes. Slots follow the order of your `modulations` list, and a route may start at `amount: 0`. The range is `-1..+1`, so `0.25` adds `0.5` of depth. `note` into `portamento_time` glides each voice by its register.
- Verified native sources: `env_1..6`, `lfo_1..8`, `random_1..4`, `macro_control_1..4`, `velocity`, `mod_wheel`, `slide`, `aftertouch`, `lift`, `pitch_wheel`, `note`, `note_in_octave`, `random`, `stereo`.

## 2. Empirical Rules, Formulas & Traps

### 2.1 Filters (`filter_1_*`, `filter_2_*`)

| `filter_1_model` | Model | Behaviour |
|---:|---|---|
| `0` | **Analog** | Clean multimode filter |
| `1` | **Dirty** | Same modes, saturating inside: reacts strongly to `drive` |
| `2` | **Ladder** | Ladder slope; loses more low end than Dirty as resonance rises |
| `3` | **Digital** | Clean and precise multimode filter |
| `4` | **Diode** | Diode ladder with a biting resonance |
| `5` | **Formant** | Vowels, set by `filter_1_formant_x` and `filter_1_formant_y` |
| `6` | **Comb** | Tuned resonator: the cutoff sets its pitch |
| `7` | **Phaser** | Several notches that move together |

- **`filter_1_style`** depends on the model:
  - Analog / Dirty / Ladder / Digital: `0` = **12 dB**, `1` = **24 dB**, `2` = Notch Blend, `3` = Notch Spread, `4` = B/P/N.
  - Diode: `0` Low Shelf, `1` Low Cut. Phaser: `0` Positive, `1` Negative. Formant: `0` AOIE, `1` AIUO.
  - Comb: `0` Low High Comb, `1` / `2` Low High Flange + / -, `3` Band Spread Comb, `4` / `5` Band Spread Flange + / -.
- **`filter_1_blend`**: `0.0` = **LP**, `1.0` = **BP**, `2.0` = **HP** (continuous).
- **MIDI semitone cutoff scale (`8..136`, shared by filters, EQ, delay, chorus, reverb pre-filters):** `f = 440 * 2^((cutoff - 69) / 12)` (or pass `_hz` suffixes to `pazo-mcp`):

| MIDI Semitones | `36` | `44` | `48` | `60` | `72` | `84` | `96` | `108` | `120` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Approx. Hz** | 65 | 104 | 131 | **262 (C4)** | 523 | 1047 | 2093 | 4186 | 8372 |

- **Keytracking (`filter_1_keytrack`):** `-1.0..+1.0`; at `1.0` the cutoff follows the note one to one, at `0` it stays put.
- **Filters are optional and start off:** cutoff does nothing until `filter_1_on = 1.0`.

### 2.2 Oscillator Routing

| `osc_N_destination` | Destination | Effect |
|---:|---|---|
| `0` | **Filter 1** | Through Filter 1 (must be on, or the oscillator is silent) |
| `1` | **Filter 2** | Through Filter 2 (must be on) |
| `2` | **Filter 1 + 2** | Parallel through both filters |
| `3` | **Effects** | Skips the filters, goes straight to the FX chain |
| `4` | **Direct Out** | Skips filters and FX |
| `5..13` | **Single FX** | Chorus, Compressor, Delay, Distortion, EQ, FX Filter, Flanger, Phaser, Reverb |

To chain Filter 1 → Filter 2 in series, set `filter_2_on = 1.0` and `filter_2_filter_input = 1.0`.

### 2.3 Envelopes (`t^0.25` Fourth-Root Scale)

Vital stores `env_N_attack`, `env_N_decay`, and `env_N_release` as the fourth root of seconds: `raw = t^0.25`, `t = raw^4` (or pass `_ms` / `_s` suffixes to `pazo-mcp`):

| Time | `0.5 ms` | `5 ms` | `10 ms` | `30 ms` | `100 ms` | `250 ms` | `500 ms` | `1 s` | `2 s` | `4 s` | `10 s` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Raw** | `0.150` | `0.266` | `0.316` | `0.416` | `0.562` | `0.707` | `0.841` | `1.000` | `1.189` | `1.414` | `1.778` |

`env_N_decay_power` and `env_N_release_power` default to `-2.0` (exponential); `0.0` is linear. `env_N_sustain` is linear `0.0..1.0`.

### 2.4 `modulation_N_power` Polarity & Cutoff Depth

- `modulation_N_power` bends a route: `< 0` moves little at first and most near the top of the source, `0.0` is linear, `> 0` moves early and flattens at the top. With velocity, a negative power keeps soft and medium notes close together and saves the change for accents.
- `velocity_track` (`-1.0..+1.0`) scales the amplitude **after** the filter, so it changes level and not brightness.
- `filter_1_cutoff` spans `128` semitones (`8..136`): `amount = 0.25` ≈ `+32 st` (~2.7 octaves); `amount = 0.36` ≈ `+46 st`.

### 2.5 Portamento (`log2(seconds)`)

- `duration_s = 2^portamento_time`: `-10.0` = off, `-4.5` ≈ `44 ms`, `-4.0` = `62.5 ms`, `-3.0` = `125 ms`, `-2.5` ≈ `177 ms`, `-2.0` = `250 ms`.
- `portamento_force = 0.0` glides only on overlapping legato notes; `1.0` glides always.
- `portamento_scale = 1.0` scales glide time with interval distance; a negative `portamento_slope` (e.g. `-1.5`) makes the glide exponential.

### 2.6 Random Sources, Unison, CPU & FX Enums

- **Random sources (`random_N_style`):** `0` Perlin, `1` S&H, `2` Sine Interp, `3` Lorenz. Unsynced (`random_N_sync = 0`), `random_N_frequency` is `log2(Hz)`: `-2.5` ≈ `0.18 Hz`. A slow one into `voice_tune` drifts the pitch; `amount = 0.01..0.02` is barely noticeable.
- **Unison detune (`osc_N_unison_detune`):** stored as `sqrt(%)`: `1.41` = 2%, `2.24` = 5%, `3.16` = 10%, `4.47` = 20%, `10` = 100%.
- **CPU:** the cost grows with notes held × unison voices × enabled oscillators, and `oversampling` (`0..3` = 1x, 2x, 4x, 8x) multiplies all of it. Nothing is limited; say so if a patch is heavy.
- **Neutral amounts:** a new patch starts `osc_N_distortion_amount` and `osc_N_spectral_morph_amount` at `0.5`, so choosing a type can already change the sound. Warp is neutral at `0.5` for Sync, Formant (nearly), Bend and Squeeze, and at `0` for Quantize, Pulse, FM and RM. Spectral morph is neutral at `0.5` for Formant Scale, Harmonic Stretch and Inharmonic Stretch, at `0` for Smear, Random Amplitudes, High Pass and Shepard Tone, and at `1` for Low Pass; Vocode always colours. Phase Disperse moves phases, not harmonic levels, and Spectral Time Skew does nothing on a one-frame table. Around `0.5` both directions are available: modulate up or down from there.
- **FX order (`effect_chain_order`):** one number holds the whole order. Number the effects `0` Chorus, `1` Compressor, `2` Delay, `3` Distortion, `4` EQ, `5` Filter, `6` Flanger, `7` Phaser, `8` Reverb, write your order as a list `o`, then start at `c = 0` and, for `i = 1..8`, do `c = c * (i + 1) + (how many of o[0..i-1] are greater than o[i])`. `0` is the order above, `5` moves the distortion to the end, `260650` moves the reverb to the front.
- **FX enums:** `distortion_type`: `0` Soft Clip, `1` Hard Clip, `2` Linear Fold, `3` Sine Fold, `4` Bit Crush, `5` Down Sample. `delay_style`: `0` Mono, `1` Stereo, `2` Ping Pong, `3` Mid Ping Pong.

### 2.7 Tempo Sync (LFOs, Delay, Chorus)

- `*_sync`: `0` free (Hz), `1` tempo, `2` dotted, `3` triplet, `4` keytrack (the rate follows the note). New patches start with the LFOs and the delay on `1`, so an `_hz` rate needs `*_sync = 0`.
- `*_tempo` (`lfo_N_tempo`, `delay_tempo`, `delay_aux_tempo`, `chorus_tempo`) takes the **index** of a note value, not the value:

| `0` | `1` | `2` | `3` | `4` | `5` | `6` | `7` | `8` | `9` | `10` | `11` | `12` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Freeze | 32/1 | 16/1 | 8/1 | 4/1 | 2/1 | 1/1 | 1/2 | 1/4 | 1/8 | 1/16 | 1/32 | 1/64 |

- **LFO mode (`lfo_N_sync_type`):** `0` Trigger, `1` Sync, `2` Envelope (one-shot), `3` Sustain Envelope, `4` Loop Point, `5` Loop Hold.
- **LFO shape:** LFOs 1–3 start as a sine and 4–8 as a triangle. `lfo_shapes={"lfo_1": ...}` (create and edit) redraws one:
  - a name: `sine`, `triangle`, `square`, `saw_up`, `saw_down`;
  - `{"steps": [1, 0, 0.5, 0]}`: 1–50 held levels over one cycle, a rhythm of its own with `lfo_N_sync = 1`;
  - `{"points": [[0, 0], [0.2, 1], [1, 0]], "curves": [0, -3], "smooth": false}`: up to 100 `[x, y]` corners, `y = 1` at the top; `curves` bends the segment after each point.

### 2.8 Exact Gain Formula (`volume`) & Level Calibration

`volume = (dB + 80)^2`, inverse `dB = sqrt(volume) - 80` (or pass `volume_db` to `pazo-mcp`):

| `volume` | Vital Gain | Relative to Init |
|---:|---:|---|
| `4621.3` | `-12.02 dB` | `-6.0 dB` |
| `5038.2` | `-9.02 dB` | `-3.0 dB` |
| `5473.0` | `-6.02 dB` | Init (0 dB ref.) |
| `5925.9` | `-3.02 dB` | `+3.0 dB` |
| `6400.0` | `0.00 dB` | `+6.02 dB` |

A setting or modulation target that Vital does not have is rejected with the closest names. Out-of-range values are clamped without a warning: `volume_db` tops at about `+8.1`, filter drive at `20` dB, distortion drive at `±30` dB.

`osc_N_level` is squared: `0.707` is `-6 dB`, `0.5` is `-12 dB`.

**Start at 0 in a new patch:** `chorus_dry_wet`, `delay_dry_wet`, `reverb_dry_wet` and `distortion_mix` (turning the effect on is not enough), and `osc_N_stereo_spread` (unison stays mono until you raise it).

**One-shot level change:** if `validate_audio` measures active RMS = `R` dBFS and you want `T` dBFS, compute `delta_db = T - R` and set `new_volume = (sqrt(current_volume) + delta_db)^2`.

### 2.9 Wavetables: Built-In and Custom

Each `Wave Source` keyframe holds exactly `2048` float32 samples at `position` `0..256` (`osc_N_wave_frame`). A table with several frames stays on one until something moves `osc_N_wave_frame`.

- **Built-in (pass the name):** single-frame `saw`, `warm_saw`, `supersaw_bright`, `square`, `triangle`, `sine`, `sub`, `noise`; two-frame `pulse`, `saw_pulse`, `organ`, `bell`, `vocal`; five/six-frame sweeps `pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped`.
- **Custom (pass a dict):** `{"name": "Hollow Glass", "frames": [frame, ...]}` with 1–64 frames, positions `0..256` (spread evenly when omitted). Each frame uses exactly one of:
  - `"harmonics": [[k, amp], [k, amp, phase], ...]` — additive partials (`k = 1..512`); odd-only, sparse, inverted or high-partial spectra all work.
  - `"pulse": duty` (`0.05..0.95`), `"formants": [c1, c2, ...]` (+ optional `"bandwidth"`), `"samples": [...]` (8–8192 points of one cycle), or `"shape": "<built-in name>"`.

## 3. Synthesis Palette

What Vital offers, in signal order. Any part can be left out.

| Area | Options |
|---|---|
| **Sources** | 3 wavetable oscillators (built-in or custom frames), `sample_on` (looped white noise; Pazo cannot load another sample), `osc_N_transpose` `-48..+48`, `osc_N_tune`, `osc_N_level`, `osc_N_pan`, `osc_N_phase` / `osc_N_random_phase` |
| **Warp** (`osc_N_distortion_type`) | `1` Sync, `2` Formant, `3` Quantize, `4` Bend, `5` Squeeze, `6` Pulse, `7`/`8` FM ← other osc, `9` FM ← sample, `10`/`11` RM ← other osc, `12` RM ← sample; depth `osc_N_distortion_amount` |
| **Spectral morph** (`osc_N_spectral_morph_type`) | `1` Vocode, `2` Formant Scale, `3` Harmonic Stretch, `4` Inharmonic Stretch, `5` Smear, `6` Random Amplitudes, `7` Low Pass, `8` High Pass, `9` Phase Disperse, `10` Shepard Tone, `11` Spectral Time Skew |
| **Unison** | `osc_N_unison_voices` `1..16`, `osc_N_unison_detune`, `osc_N_stack_style` (Octave, Power Chord, Major/Minor Chord, Harmonics…), `osc_N_frame_spread` |
| **Filters** | 2, in parallel or in series; 8 models (§2.1), styles, `blend` LP↔BP↔HP, `drive`, `keytrack`, Formant `x/y`, Comb `filter_1_blend_transpose` |
| **Modulation** | `env_2..6`, `lfo_1..8` (sync, one-shot via `lfo_N_sync_type`), `random_1..4`, `note`, `velocity`, `aftertouch`, `stereo`; curves via `modulation_N_power`. Menus (types, models, styles, destinations) cannot be modulated; `osc_N_unison_voices` can |
| **FX** | chorus, compressor, delay, distortion (6 types), EQ, filter_fx, flanger, phaser, reverb; in any order (§2.6) |

