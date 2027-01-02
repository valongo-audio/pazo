# Surge XT Empirical Authoring Reference

Verified parameter scales, traps and the full synthesis palette of **Surge XT 1.3.4 and 1.4.2**. The tables say what exists and how it behaves; none is a recommendation. The common scales below apply to the portable authoring revision 22 and the 1.4.2 revision 32. `list_surge_parameters()` is authoritative for the detected target.

## Surge XT version-specific synthesis

- **Version selection:** `doctor().surge` lists each installed CLAP, VST3 and AU version and the common `authoring_profile`. Creation defaults to this profile. `list_surge_parameters(target_version="1.3.4")` and `create_surge_preset(target_version="1.3.4", ...)` explicitly select the portable format. Use `"1.4.2"` for a confirmed recipient. Existing presets keep their own revision on edit, including presets saved natively by Surge. A newer preset requires a compatible AU for real audio validation.
- **Filters (1.4.2):** `xpander` (subtypes 0–14), `fast_svf` (0–8) and the Cascade SVF models. `vintage_ladder` gains Type 3 and Type 3 Compensated (subtypes 4 and 5). `list_surge_parameters().filter_subtypes` gives names in numerical order. Select the model and applicable subtype together.
- **Wavetable engine (1.4.2):** new patches default to corrected Morph playback. For an explicitly legacy sound use `osc1_param0: {"value": 0.4, "legacy_mode": true}`. On 1.3.4 use scalar controls and embedded mathematical `.wt` frames. A custom 1.4.2 wavetable can include `lua_script` alongside the authored `frames`; the source is embedded for regeneration with Surge's native Wavetable Script Editor. Pazo renders the supplied frames and does not execute Lua wavetable code.
- **Modern oscillator (1.4.2):** `osc1_param0: {"value": 0.7, "enabled": true}`, `osc1_param1: {"value": 0.0, "enabled": false}`, `osc1_param2: {"value": 0.2, "third_wave": "sine", "sub_octaves": 2, "enabled": true}`. The third wave can be `triangle`, `square` or `sine`; `sub_octaves` is 0, 1 or 2. Use scalar values for the portable profile. The corrected Sine shape list includes 28–31 for the legacy TX waveforms.
- **Effects (1.4.2):** `fx={"a1": {"type": "floaty_delay", "params": {"p10": 0.2}}}` gives a floating delay with the version's native defaults. `fx={"g1": {"type": "convolution", "params": {"p8": 0.2}, "ir": {"name": "Small Hall", "decay_s": 0.8, "duration_s": 0.8, "seed": 13, "stereo": true}}}` embeds an original mathematical IR. Alternatively provide normalized `left` and optional `right` sample arrays and `sample_rate`. No factory IR is needed. Call `list_surge_parameters(effect="floaty_delay")` or `list_surge_parameters(effect="convolution")` for names, raw ranges and units. Preserve existing native IRs and snapshots when editing/exporting. A new IR can be inserted or replaced in a Pazo-authored binary block; native compressed blocks can be edited in place for FX parameter changes and need Surge's editor for IR replacement.
- **Formula (both profiles):** `formulae={"lfo3": "function process(state) state.output = math.sin(state.phase * 6.28318530718) return state end"}` assigns an original plain-text Lua Formula. Use `lfo1..6` for voice slots and `slfo1..6` for scene slots. Set the selected LFO's magnitude intentionally when it controls Formula amplitude. Modulation routes accept zero-based `source_index`; the portable profile has 8 outputs and the 1.4.2 profile has 16. Use an array in `state.output` for multiple outputs. Keep scripts mathematical, sandbox-compatible and self-contained. Only use 1.4-specific state fields when targeting 1.4.2.
- Re-render affected presets on the installed version. 1.4.2 repairs modulation in the Waveshaper effect and regressions in Neuron and Phaser, so older rendered audio may differ.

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
- **Negative dB** makes soft notes quieter than loud ones. `0` ignores velocity.
- **Positive dB** inverts it: `v = 60` sounds louder than `v = 100`.

### 2.2 `CC 74`, Macros & MPE
- The `timbre` source (`29`) answers `CC 74` only with MPE on, and Pazo's presets keep `mpeEnabled = 0` because Casal plays one channel. So `create_surge_preset` writes a `customcontrol_map` that puts **`CC 74` on `macro3`** with no MIDI Learn.
- Surge XT's own map puts the other macros on `CC 41` (1), `42` (2), `44` (4), `45` (5), `46` (6), `47` (7) and `48` (8).

### 2.3 Modulation Depth
- Depths use the target's own scale: on `filter1_cutoff` they are **semitones** (`+12` = 1 octave).
- Everything routed to one target adds up. Once the sum passes the end of its range, the next lane changes nothing: `velocity → filter1_cutoff` at `+48 st` already adds `+38 st` at `v = 100`.
- A filter that opens is heard only if the source has partials above the resting cutoff.

### 2.4 Gain Staging & Conditioner
- A new patch comes out about 10 dB below a new Vital one; `a_vca_level`, `a_level_pfg` and `volume_db` set its level.
- **Conditioner auto-makeup trap:** setting Conditioner threshold (`p4`) deeply negative (e.g. `-10 dB`) triggers auto-makeup gain that can spike note-on transients above `1.0` before its envelope catches up; `p4 = 0.0` avoids it.
- `a_level_pfg` above about `10 dB` into the waveshaper adds constant bright harmonics, even with Filter 1 closed, so cutoff movement is heard less.

### 2.5 Verified Modsource IDs
`1` = Velocity, `2` = Keytrack, `5` = Pitch Bend, `6` = Mod Wheel (`CC 1`), `7..14` = Macro 1..8 (`9` = Macro 3, which receives `CC 74`), `15` = Amp EG, `16` = Filter EG, `17..22` = Voice LFO 1..6 (`lfo1..6`), `23..28` = Scene LFO 1..6 (`slfo1..6`), `29` = Timbre (MPE only), `30` = Release Velocity.
- **Scene vs. global destinations:** voice-only sources (`velocity`, `keytrack`, `amp_eg`, `filter_eg`, `lfo1..6`, `timbre`, `release_velocity`) must target Scene A/B parameters (`a_*`/`b_*`, e.g. `scene_volume` / `a_volume`, never global `volume` or `fx*_p*`); global/FX parameters only accept global/scene sources (`mod_wheel`, `macro1..8`, `slfo1..6`, `pitch_bend`).

### 2.6 Two Scenes
- `scene_mode`: `0` Single (Scene A), `1` Key Split (Scene B from `split_key` up), `2` Dual (both on every note), `3` Channel Split (by MIDI channel; Casal uses only one).
- Scene B takes every scene control, unit suffix and option name with `b_` in front, in `params` and as a modulation destination: `b_osc1_type`, `b_filter1_cutoff_hz`, `b_amp_attack_ms`, `b_send1`. In `wavetables` its oscillators are `"b_osc1"`..`"b_osc3"`.
- It starts like Scene A: Osc 1 unmuted, no filter, the role's play mode. In Dual each note uses a voice in each scene, so the cost doubles.

### 2.7 FX Slots
- `fx={"a1": {"type": "...", "params": {...}}}`. Sixteen slots: `a1`..`a4` are inserts of Scene A, `b1`..`b4` of Scene B, `s1`..`s4` are fed by `send1`..`send4` of each scene, and `g1`..`g4` work on the whole sound.
- Any slot takes any effect or none. A new patch has Reverb 2 in `s1` and a delay in `s2`, both fully wet and silent until a send rises.

## 3. Synthesis Palette

What each scene offers. Any part can be left out.

- **Oscillators (`oscN_type`):** each type gives `oscN_param0..6` its own meaning, range and options; read `oscillator_params` in `list_surge_parameters` (FM ratios, `twist` engines, `string` exciters…). `fm2`, `fm3`, `string` and `twist` have no unison (`oscN_unison` is rejected). `Low Cut` and `High Cut` are off until you set them.
  - `classic`: pulse, saw and dual saw in one shape control, with width, sub, sync and unison
  - `modern`: alias-free saw, pulse and a third wave, mixed freely
  - `fm2` / `fm3`: FM with 2 or 3 operators
  - `string`: plucked or bowed physical model with a choice of exciters
  - `twist`: macro oscillator with many engines (FM, chords, wavefolding, modal, speech, drums…)
  - `sine`: sine with many shapes (`param0`) and feedback
  - `wavetable` / `window`: built-in or your own mathematical tables, embedded in the `.fxp` (§3.1)
  - `alias`: deliberately aliased digital waves; `sh_noise`: pitched sample-and-hold noise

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
- **Filter topology:** Serial/Dual/Ring can sum stereo to mono in the filter block. Stereo (5) and Wide (7) preserve stereo through the block. `filter_config` sets it (role defaults in `CONTRACT.md` §4). FX can add stereo after the filter block.
- **Modulation amplitude:** newly authored LFOs start at magnitude 1; a routed ordinary LFO in an old patch may have zero magnitude. `validate_audio` flags this base value without treating it as a failure (magnitude can itself be modulated). Formula modulators have independent behavior.
- **FX parameters:** use `list_surge_parameters(effect="delay", target_version="1.3.4")` or the detected profile. Bounds are raw XML values for active slots, before extend-range, tempo sync and deactivation options. `p7` in Delay is detune in units of 100 cents (0.06 = 6 cents), not raw cents.
- **Scene FM & mixer:** `fm_routing` (`1` = 2>1, `2` = 3>2>1, `3` = 2>1<3) with `fm_depth`; ring modulators `ring12`/`ring23` (`*_mute = 0`); noise generator (`noise_mute = 0`, `noise_color`); `filter_config` (serial/dual/stereo/ring/wide) and `feedback`.
- **Filters (`filter1_type`, `filter2_type`), or none:**
  - Low-pass: `lp12`, `lp24`, `legacy_ladder`, `vintage_ladder`, `obxd12`, `obxd24`, `k35_lp`, `diode`, `cascade_svf_lp`. The ladders, `k35_lp`, `diode` and `obxd*` model analog circuits, and each resonates and saturates in its own way; `lp*` and the SVF are clean.
  - Other shapes: `hp12`, `hp24`, `k35_hp`, `bp12`, `bp24`, `notch12`, `tripole`, `lp_warp`/`hp_warp` (nonlinear), `comb_pos`/`comb_neg` (tuned resonators), `sample_hold` (rate reduction), and the rest of `filter_types`.
- **Waveshapers (`waveshaper_type`), or none:** `soft`, `medium`, `hard` (symmetric saturation, rising), `asym` (even harmonics), `ojd` (guitar-pedal model), `fuzz`, `sine`, `digital`, and `fold`, `double_fold`, `west_coast` (wavefolders).
