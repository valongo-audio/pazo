# Surge XT Empirical Authoring Reference

Empirically verified parameter scales, modulation traps, gain-staging rules, the full synthesis palette, frequency rules for the mix for **Surge XT 1.3.x** (`<patch revision="22">`, compatible with `create_surge_preset` and `edit_surge_preset` in `pazo-mcp`).

## 1. Verified Display-Unit & Raw XML Parameter Scales

| Parameter Family | Surge XT Internal Representation | Friendly Suffix in `params={}` |
|---|---|---|
| Filter cutoff / Low cut | Semitones relative to `440 Hz`: `12 * log2(hz / 440)` (`0 = 440 Hz`, `-24 = 110 Hz`, `-12 = 220 Hz`) | `_hz` (e.g. `filter1_cutoff_hz: 320`) |
| Envelopes & Portamento | `log2(seconds)` (`-8 = 3.9 ms / off`, `0 = 1.0 s`, `1 = 2.0 s`) | `_ms` or `_s` (e.g. `amp_release_ms: 260`) |
| LFO Rates | `log2(Hz)` (`0 = 1.0 Hz`, `1 = 2.0 Hz`, `-2 = 0.25 Hz`) | `_hz` (e.g. `lfo1_rate_hz: 5.4`) |
| Master Volume, VCA Level, PFG, Waveshaper Drive | Direct dB (`volume`, `a_vca_level`, `a_level_pfg`, `a_ws_drive`) | `_db` (e.g. `volume_db: 4.0`) |
| VCA Velocity Sensitivity (`a_vca_velsense`) | **Negative dB** for natural response (`gain_dB = (1 - vel) * velsense`) | `vca_velsense_db: -10.0` |
| Osc / Scene / Send Levels | Cubic amplitude (`gain = raw^3`, `raw = 10^(dB/60)`) | `_db` (e.g. `osc2_level_db: -4.0`) or raw `0..1` |
| Resonance, Sustain, Drift | Normalized `0.0 .. 1.0` | `_pct` (e.g. `filter1_resonance_pct: 18`) |

## 2. Empirical Surge XT Rules & Traps (Verified in Real CLAP Audio)

### 2.1 `a_vca_velsense` Sign Trap (Critical)
- **Negative dB (`-24 .. -3 dB`)** makes soft velocities (`v = 60`) quieter than loud notes (`v = 100..127`), which is standard musical velocity sensitivity.
- **Positive dB** is inverted (makes `v = 60` louder than `v = 100`). Always keep `a_vca_velsense` negative!

### 2.2 `CC 74` With `mpeEnabled = 0`
- Surge XT's `Timbre` modsource (`29`) only responds to `CC 74` when MPE is enabled.
- Because the zero-config MIDI contract keeps `mpeEnabled = 0` (Channel 1), `create_surge_preset` embeds `<customcontrol_map><c p="2" v="74" /></customcontrol_map>` + `<customcontrol_chan_map><ch p="2" v="-1" /></customcontrol_chan_map>` in `<dawExtraState>` so **Channel 1 `CC 74` drives `Macro 3` (source `9`) directly with zero MIDI Learn**.
- Wire `macro3` to whatever changes the sound's character or space (FM depth, shape, fold, sends, resonance, width…) — anything wired to `Macro 3` responds automatically to `CC 74`.

### 2.3 Modulation Headroom Budgeting
- In Surge XT, modulation depths on `filter1_cutoff` are in **semitones** (`+12` = 1 octave, `+36` = 3 octaves). The same budgeting idea applies to any target (FM depth, shape, drive): leave room above the resting value so velocity and `CC 1` both stay audible.
- **Avoid saturating cutoff at `v = 100`:** at `v = 100` (`vel = 0.79`), a `velocity -> filter1_cutoff` depth of `+48 st` already adds `+38 st` (~3.2 octaves), leaving little high-frequency headroom for `CC 1` (`0 → 127`).
- **If you use a low-pass for this:** a resting cutoff a few octaves below the top, velocity at `+24 .. +30 st` and `mod_wheel` at `+44 .. +52 st` keeps both responses audible.

### 2.4 Gain Staging, Conditioner & Safe 4-Note Chord Ceilings
- Surge XT's raw scene output sits naturally quieter than Vital (~10 dB lower at init), so use `a_vca_level` (`+10..+12 dB`), `a_level_pfg` and `volume_db` to land inside the `validate_audio` window (`-18..-9 dBFS`, `-24..-10` for chords/pad).
- **Conditioner (`g2`, `fx8`) auto-makeup trap:** setting Conditioner threshold (`p4`) deeply negative (e.g. `-10 dB`) triggers auto-makeup gain that can spike note-on transients above `1.0` before its envelope catches up. Keep `p4 = 0.0` (preserving its clean side low-cut `p8`) and place a transparent **Soft-Clip safety ceiling** on `Global 1` (`g1`, `fx7`: `distortion` with `p0=0, p1=0, p2=0, p10=0`) so even 4-note chords at `v = 120` stay smoothly below `peak = 0.98` without pumping.
- **Avoid excessive `a_level_pfg` (`> 10 dB`)** before `waveshaper`, which generates static bright harmonics even when Filter 1 is closed and flattens velocity/CC 1 spectral travel.

### 2.5 Verified Modsource IDs
`1` = Velocity, `2` = Keytrack, `5` = Pitch Bend, `6` = Mod Wheel (`CC 1`), `7..14` = Macro 1..8 (`9` = Macro 3, which receives `CC 74`), `15` = Amp EG, `16` = Filter EG, `17..19` = Voice LFO 1..3, `23` = Scene LFO 1, `29` = Timbre (MPE only), `30` = Release Velocity.

## 3. Surge XT Sonic Palette (Choosing Algorithms)

- **Oscillators (`oscN_type`):**
  - `classic` — versatile analog saw/pulse with PWM and unison
  - `modern` — crisp band-limited saw/pulse/triangle blend
  - `fm2` / `fm3` — clean, tactile 2- and 3-operator FM (electric keys, bells, glassy arps, metallic plucks)
  - `string` — Karplus-Strong physical plucked/bowed string modeling
  - `twist` — macro oscillator (chord, harmonic, modal, West Coast wavefold textures)
  - `sine` — clean sub layer, FM carrier, or shaped sine (`param0`)
  - `wavetable` / `window` — full custom wavetable synthesis using original mathematical `.wt` tables embedded directly inside the `.fxp` (see §3.1)
  - `alias` / `sh_noise` — digital/lo-fi bit-crunch and pitched sample-and-hold noise bursts

### 3.1 Synthesized Embedded `.wt` Wavetables (`wavetable` & `window` Oscillators)

`create_surge_preset` and `edit_surge_preset` synthesize 100 % original Surge XT `.wt` (`vawt`) wavetables purely from math and embed them directly in the `sub3` chunk (preserved in `.fxp` and `.clap-preset`), with ergonomic parity with Vital:

- **19 built-in names:** `saw`, `warm_saw`, `supersaw_bright`, `square`, `pulse`, `saw_pulse`, `triangle`, `sine`, `sub`, `organ`, `bell`, `vocal`, `pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped`, `noise`.
- **Custom wavetable spec:**
  ```json
  {
    "1": {
      "name": "Hollow Glass",
      "frame_size": 2048,
      "sample_format": "float32",
      "morph_frames": 12,
      "frames": [
        {"harmonics": [[1, 1.0], [3, 0.35], [5, 0.12]]},
        {"formants": [3.0, 9.0], "bandwidth": 2.0},
        {"pulse": 0.25},
        {"samples": [0.0, 0.7, 1.0, 0.7, 0.0, -0.7, -1.0, -0.7]},
        {"shape": "warm_saw"}
      ]
    }
  }
  ```
- **Clean defaults & parameter mapping:** Passing `wavetables={1: ...}` defaults `osc1_type` to `"wavetable"` (or keeps explicit `"window"`), sets `<extraoscdata>` `wavetable_display_name` (avoiding `"(Patch Wavetable)"`), enables smooth frame interpolation (`extend_range="1"` on `a_oscN_param0`), and clears Classic's `0.5` skew/saturate defaults:
  - `wavetable`: `param0` = Morph (`0..1`), `param1` = Skew Vertical, `param2` = Saturate, `param3` = Formant, `param4` = Skew Horizontal, `param5` = Unison Detune, `unison` (`param6`) = Voices.
  - `window`: `param0` = Morph (`0..1`), `param1` = Formant, `param2` = Window Shape (`0..8`: Triangle, Cosine, Blend1–3, Ramp, Sine, Square, Saw), `param3` = Low Cut, `param4` = High Cut, `param5` = Unison Detune, `unison` = Voices.
- **Optional Additional Content:** Users can optionally install Surge XT's community Additional Content packs across macOS, Linux, and Windows via `pazo install-surge-content` or `pazo setup --surge-extra-content` (`list_catalog(category="surge_wavetables")` discovers them when present). Pazo never depends on them.
- **Scene FM & mixer:** `fm_routing` (`1` = 2>1, `2` = 3>2>1, `3` = 2>1<3) with `fm_depth`; ring modulators `ring12`/`ring23` (`*_mute = 0`); noise generator (`noise_mute = 0`, `noise_color`); `filter_config` (serial/dual/stereo/ring/wide) and `feedback`.
- **Filters (`filter1_type`):**
  - `vintage_ladder` — warm, weighty 24 dB analog bass & lead saturation
  - `obxd12` / `obxd24` — silky, musical poly synth brass, chords, and pads
  - `k35_lp` — gritty, punchy MS-style resonant bite
  - `diode` — liquid acid squelch and aggressive resonance
  - `lp24` / `lp12` — clean modern low-pass
  - `comb_pos` / `comb_neg` — physical resonant body & metallic shimmer
  - `hp12`/`hp24`, `bp12`/`bp24`, `notch12`, `lp_warp`/`hp_warp`, `tripole`, `sample_hold` — or no filter at all
- **Waveshapers (`waveshaper_type`):** `soft` (warm tanh glue), `ojd` (tube/pedal warmth), `asym` (even-harmonic grit), `sine`, `digital`, `fuzz`, `fold` / `double_fold` / `west_coast` (harmonic folding).

## 4. Frequency Rules for the Mix (the only defaults roles add)

| Role | What the role guarantees | Rules of thumb |
|---|---|---|
| `bass` | `mono_st_fp`, Scene width `0.15` (max `0.55`), low cut `28 Hz`, Conditioner side low-cut `140 Hz` | Keep `< 120 Hz` mono; keep reverb/delay sends low or filtered |
| `melody` | `mono_fp`, low cut `80 Hz` | Room above the bass; vibrato and glide are free choices |
| `arpeggio` | poly (8), low cut `90 Hz` | Short tails keep repeated notes clear |
| `chords` | poly (16, min 4), low cut `110 Hz` | Mind the 4-note chord headroom; leave `200–500 Hz` room if the bass is busy there |
| `pad` | poly (16, min 4), low cut `120 Hz` | Keep its weight above the bass and below the lead's presence band |

Every role also gets the silent send FX (Reverb 2 on `Send 1`, Delay on `Send 2`) and the safety chain (`Global 1` soft clip, `Global 2` Conditioner). Everything else — source, filter, waveshaper, envelope, motion, space — is the sound designer's call.
