# Surge XT Empirical Authoring Reference

Empirically verified parameter scales, modulation traps, gain-staging facts and the full synthesis palette for **Surge XT 1.3.x** (`<patch revision="22">`, compatible with `create_surge_preset` and `edit_surge_preset` in `pazo-mcp`).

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

A parameter or modulation target that Surge XT does not have is rejected with the closest names. Friendly names are clamped to Surge XT's range without a warning (`volume_db` tops at `+6`, `waveshaper_drive_db` at `48`, `oscN_unison` at `16`). Raw XML tags such as `a_vca_level` or `a_level_pfg` are written as given.

## 2. Empirical Surge XT Rules & Traps (Verified in Real CLAP Audio)

### 2.1 `a_vca_velsense` Sign
- **Negative dB (`-24 .. -3 dB`)** makes soft velocities (`v = 60`) quieter than loud notes (`v = 100..127`), the usual velocity response.
- **Positive dB** inverts it: `v = 60` sounds louder than `v = 100`.

### 2.2 `CC 74` With `mpeEnabled = 0`
- Surge XT's `Timbre` modsource (`29`) only responds to `CC 74` when MPE is enabled.
- Because the zero-config MIDI contract keeps `mpeEnabled = 0` (Channel 1), `create_surge_preset` embeds `<customcontrol_map><c p="2" v="74" /></customcontrol_map>` + `<customcontrol_chan_map><ch p="2" v="-1" /></customcontrol_chan_map>` in `<dawExtraState>` so **Channel 1 `CC 74` drives `Macro 3` (source `9`) directly with zero MIDI Learn**.
- Wire `macro3` to whatever changes the sound's character or space (FM depth, shape, fold, sends, resonance, width…) — anything wired to `Macro 3` responds automatically to `CC 74`.

### 2.3 Modulation Headroom Budgeting
- In Surge XT, modulation depths on `filter1_cutoff` are in **semitones** (`+12` = 1 octave, `+36` = 3 octaves). The same budgeting idea applies to any target (FM depth, shape, drive): leave room above the resting value so velocity and `CC 1` both stay audible.
- **Avoid saturating cutoff at `v = 100`:** at `v = 100` (`vel = 0.79`), a `velocity -> filter1_cutoff` depth of `+48 st` already adds `+38 st` (~3.2 octaves), leaving little high-frequency headroom for `CC 1` (`0 → 127`).
- **Opening a low-pass needs something to let through:** if the source has few partials above the resting cutoff, `CC 1 → cutoff` changes nothing and `validate_audio` fails that lane.
- **If you use a low-pass for this:** a resting cutoff a few octaves below the top, velocity at `+24 .. +30 st` and `mod_wheel` at `+44 .. +52 st` keeps both responses audible.

### 2.4 Gain Staging & Conditioner
- Surge XT's raw scene output sits naturally quieter than Vital (~10 dB lower at init); `a_vca_level`, `a_level_pfg` and `volume_db` set its level.
- **Conditioner auto-makeup trap:** setting Conditioner threshold (`p4`) deeply negative (e.g. `-10 dB`) triggers auto-makeup gain that can spike note-on transients above `1.0` before its envelope catches up; `p4 = 0.0` avoids it.
- **Avoid excessive `a_level_pfg` (`> 10 dB`)** before `waveshaper`, which generates static bright harmonics even when Filter 1 is closed and flattens velocity/CC 1 spectral travel.

### 2.5 Verified Modsource IDs
`1` = Velocity, `2` = Keytrack, `5` = Pitch Bend, `6` = Mod Wheel (`CC 1`), `7..14` = Macro 1..8 (`9` = Macro 3, which receives `CC 74`), `15` = Amp EG, `16` = Filter EG, `17..22` = Voice LFO 1..6, `23` = Scene LFO 1, `29` = Timbre (MPE only), `30` = Release Velocity. `lfo1..3` and `slfo1` have names; pass voice LFO 4–6 as numbers (`20..22`).
- **Scene vs. global destinations:** voice-only sources (`velocity`, `keytrack`, `amp_eg`, `filter_eg`, `lfo1..6`, `timbre`, `release_velocity`) must target Scene A/B parameters (`a_*`/`b_*`, e.g. `scene_volume` / `a_volume`, never global `volume` or `fx*_p*`); global/FX parameters only accept global/scene sources (`mod_wheel`, `macro1..8`, `slfo1`, `pitch_bend`).

## 3. Surge XT Sonic Palette (Choosing Algorithms)

- **Oscillators (`oscN_type`):** each type gives `oscN_param0..6` its own meaning, range and options; read `oscillator_params` in `list_surge_parameters` (FM ratios, `twist` engines, `string` exciters…). `fm2`, `fm3`, `string` and `twist` have no unison (`oscN_unison` is rejected). `Low Cut` and `High Cut` are off until you set them.
  - `classic` — versatile analog saw/pulse with PWM and unison
  - `modern` — crisp band-limited saw/pulse/triangle blend
  - `fm2` / `fm3` — clean, tactile 2- and 3-operator FM (electric keys, bells, glassy arps, metallic plucks)
  - `string` — Karplus-Strong physical plucked/bowed string modeling
  - `twist` — macro oscillator (chord, harmonic, modal, West Coast wavefold textures)
  - `sine` — clean sub layer, FM carrier, or shaped sine (`param0`, 28 shapes)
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
- **Clean defaults:** Passing `wavetables={1: ...}` defaults `osc1_type` to `"wavetable"` (or keeps explicit `"window"`), sets `<extraoscdata>` `wavetable_display_name` (avoiding `"(Patch Wavetable)"`), enables smooth frame interpolation (`extend_range="1"` on `a_oscN_param0`), and clears Classic's `0.5` skew/saturate defaults. The controls of both types are in `oscillator_params`.
- **Optional Additional Content:** Users can optionally install Surge XT's community Additional Content packs across macOS, Linux, and Windows via `pazo install-surge-content` or `pazo setup --surge-extra-content` (`list_catalog(category="surge_wavetables")` discovers them when present). Pazo never depends on them.
- **Scene FM & mixer:** `fm_routing` (`1` = 2>1, `2` = 3>2>1, `3` = 2>1<3) with `fm_depth`; ring modulators `ring12`/`ring23` (`*_mute = 0`); noise generator (`noise_mute = 0`, `noise_color`); `filter_config` (serial/dual/stereo/ring/wide) and `feedback`.
- **Filters (`filter1_type`):**
  - `vintage_ladder` — warm, weighty 24 dB analog bass & lead saturation
  - `obxd12` / `obxd24` — silky, musical poly synth brass, chords, and pads
  - `k35_lp` — gritty, punchy MS-style resonant bite
  - `diode` — liquid acid squelch and aggressive resonance
  - `lp24` / `lp12` — clean modern low-pass
  - `comb_pos` / `comb_neg` — physical resonant body & metallic shimmer
  - `hp12`/`hp24`, `bp12`/`bp24`, `notch12`, `lp_warp`/`hp_warp`, `k35_hp`, `legacy_ladder`, `tripole`, `sample_hold` — or no filter at all
- **Waveshapers (`waveshaper_type`):** `soft` (warm tanh glue), `ojd` (tube/pedal warmth), `asym` (even-harmonic grit), `medium`, `hard`, `sine`, `digital`, `fuzz`, `fold` / `double_fold` / `west_coast` (harmonic folding).

