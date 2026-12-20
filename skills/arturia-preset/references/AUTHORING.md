# Arturia Preset Authoring Reference

Detailed parameter reference and delivery notes for Pazo's experimental macOS Arturia integration (`format_guide("arturia")`).

## Verified Models & Controls

All controls take finite normalized values in `[0.0, 1.0]`. Controls with `intervals: N` snap to discrete steps `k / N` for `k in 0..N`. Always confirm the installed version via `doctor` (`authoring_supported: true`) and fetch the live list via `list_arturia_parameters(instrument=...)`.

### Mini V4 (`4.0.4.6366`, 29 controls)

Classic 3-oscillator monosynth for punchy analog bass, leads, and warm saturation.

- **Oscillators & Drive:** `osc1_waveform`, `osc2_waveform`, `osc3_waveform` (`intervals: 5`), `osc1_range`, `osc2_range`, `osc3_range` (`intervals: 5`), `osc2_detune`, `osc3_detune`, `osc1_level`, `osc2_level`, `osc3_level`, `noise_level`, `drive`, `feedback`.
- **Filter, Envelopes & Expression:** `cutoff`, `resonance`, `filter_env_amount`, `filter_attack`, `filter_decay`, `filter_sustain`, `attack`, `decay`, `sustain`, `glide`, `vintage`, `velocity_amount`, `lfo_rate`, `lfo_amp`, `volume`.

### Jun-6 V (`1.6.6.6366`, 27 controls)

Polyphonic DCO synth with iconic stereo BBD chorus for chords, pads, arpeggios, and punchy synth bass.

- **DCO & Voice:** `volume`, `unison` (`intervals: 1`), `unison_detune`, `voice_detune`, `glide`, `dco_lfo_amount`, `pulse_width`, `pwm_mode` (`intervals: 2`), `square`, `saw`, `sub` (`intervals: 1`), `sub_level`, `noise_level`.
- **Filter, Env & FX:** `cutoff`, `resonance`, `filter_env_amount`, `filter_lfo_amount`, `filter_keytrack`, `hpf_cutoff`, `attack`, `decay`, `sustain`, `release`, `lfo_rate`, `chorus_mode` (`intervals: 3`: `0`=Off, `1/3`=I, `2/3`=II, `1`=I+II), `delay_mix`, `reverb_mix`.

### Prophet-5 V (`1.3.5.6366`, 33 controls)

Dual-VCO polyphonic analog synth for brassy chords, warm pads, sync leads, and plucks.

- **Oscillators & Voice:** `osc1_freq`, `osc2_freq` (`intervals: 60`), `osc2_fine`, `osc1_pulse_width`, `osc2_pulse_width`, `osc1_saw`, `osc1_square`, `osc1_sync`, `osc2_saw`, `osc2_triangle`, `osc2_square` (`intervals: 1`), `osc1_level`, `osc2_level`, `noise_level`, `unison` (`intervals: 1`), `unison_detune`, `legato` (`intervals: 1`), `glide`, `vintage`, `volume`.
- **Filter, Envelopes & LFO:** `cutoff`, `resonance`, `filter_keytrack` (`intervals: 1`), `filter_env_amount`, `filter_attack`, `filter_decay`, `filter_sustain`, `filter_release`, `attack`, `decay`, `sustain`, `release`, `lfo_rate`.

### Jup-8 V4 (`4.6.4.6366`, 32 controls)

Iconic dual-VCO Roland polyphonic synth for lush pads, bright brass, cross-mod bells, and stereo arps.

- **Oscillators & Mod:** `osc1_coarse` (`intervals: 3`), `osc2_coarse` (`intervals: 36`), `osc2_fine`, `osc_sync` (`intervals: 2`), `pulse_width`, `cross_mod`, `osc1_waveform`, `osc2_waveform` (`intervals: 3`), `osc_mix`, `lfo_rate`, `lfo_waveform` (`intervals: 3`).
- **Filters, Envelopes & Voice:** `hpf_cutoff`, `cutoff`, `resonance`, `filter_slope` (`intervals: 1`), `filter_env_amount`, `filter_lfo_amount`, `filter_keytrack`, `filter_attack`, `filter_decay`, `filter_sustain`, `filter_release`, `attack`, `decay`, `sustain`, `release`, `volume`, `unison_detune`, `pan_spread`, `glide`, `glide_on` (`intervals: 1`), `voice_assign` (`intervals: 3`).

### OP-Xa V (`1.7.4.6366`, 28 controls)

Classic Oberheim-style wide polyphonic analog synth for 80s brass, cinematic pads, and stereo synth keys.

- **Oscillators & Stereo:** `volume`, `osc1_freq` (`intervals: 4`), `osc2_freq` (`intervals: 60`), `osc2_detune`, `pulse_width`, `cross_mod`, `osc1_level`, `osc2_level`, `noise_level`, `spread`, `voice_detune`, `filter_stereo`, `osc_stereo`.
- **Filter, Envelopes, LFO & FX:** `cutoff`, `resonance`, `filter_env_amount`, `filter_attack`, `filter_decay`, `filter_sustain`, `filter_release`, `attack`, `decay`, `sustain`, `release`, `lfo_rate`, `fx1_mix`, `fx2_mix`, `fx3_mix`.

### CS-80 V4 (`4.3.4.6366`, 45 controls)

Expressive dual-layer analog synth with parallel HPF/LPF filters, sine add, ring modulator, and chorus/tremolo.

- **Dual Layers (1 & 2):** `vco1_pw`, `vco1_pwm`, `vco1_square`, `vco1_tri`, `vco1_saw` (`intervals: 1`), `vco1_noise`, plus `vco2_*`; `hpf1_cutoff`, `cutoff`, `resonance`, `hpf2_cutoff`, `cutoff2`, `resonance2`; `filter1_attack/decay/release`; `vca1_sine`, `vca1_level`, `vca2_sine`, `vca2_level`; `attack/decay/sustain/release` and `attack2/decay2/sustain2/release2`.
- **Global & Expression:** `detune`, `layer_mix`, `brilliance`, `global_resonance`, `ring_mod_speed`, `ring_mod_depth`, `glide`, `chorus_speed`, `chorus_depth`, `chorus` (`intervals: 1`), `tremolo` (`intervals: 1`), `volume`.

### KORG MS-20 V (`1.3.4.6366`, 28 controls)

Gritty semi-modular dual-filter monosynth (resonant HPF + LPF) for aggressive basses, screaming leads, and industrial plucks.

- **Oscillators & MG:** `osc1_waveform`, `osc1_scale`, `osc2_waveform`, `osc2_scale` (`intervals: 3`), `osc1_pulse_width`, `osc1_level`, `osc2_pitch`, `osc2_level`, `osc_sync` (`intervals: 1`), `mg_waveform`, `mg_rate`, `glide`, `volume`.
- **Dual Filters & Envelopes:** `cutoff`, `resonance`, `hpf_cutoff`, `hpf_resonance`, `hpf_mod_amount`, `lpf_mod_amount`, `filter_revision` (`intervals: 1`), `velocity_amount`, `eg1_attack`, `eg1_release`, `hold`, `attack`, `decay`, `sustain`, `release`.

### Acid V (`1.1.5.6367`, 23 controls)

Classic TB-303 acid bassline synth with sub-oscillator, bass boost, and distortion stage.

- **Core 303 & Sub:** `waveform`, `pitch` (`intervals: 24`), `fine`, `pulse_width`, `cutoff`, `cutoff_range`, `resonance`, `env_mod`, `decay`, `accent`, `accent_attack`, `bass_boost`, `sub_octave`, `sub_waveform` (`intervals: 2`), `sub_level`.
- **Modulation & Drive:** `vibrato_amount`, `vibrato_rate`, `drive`, `distortion_type` (`intervals: 13`), `distortion_mix`, `noise_level`, `clipping`, `volume`.

### SEM V3 (`3.0.1.6366`, 35 controls)

Oberheim SEM 2-oscillator + sub synth with continuous state-variable LP/Notch/HP/BP filter.

- **Oscillators, Sub & Unison:** `osc1_coarse`, `osc1_fine`, `osc1_pulse_width`, `osc1_waveform`, `osc1_level`, `osc2_coarse`, `osc2_fine`, `osc2_pulse_width`, `osc2_waveform`, `osc2_level`, `osc2_sync` (`intervals: 1`), `sub_waveform`, `sub_range` (`intervals: 2`), `sub_noise_mix`, `sub_level`, `unison` (`intervals: 1`), `unison_detune`, `unison_spread`.
- **State-Variable Filter, Envelopes & Output:** `cutoff`, `resonance`, `filter_mod_amount`, `filter_keytrack`, `filter_mode`, `filter_bandpass` (`intervals: 1`), `attack`, `decay`, `sustain`, `filter_attack`, `filter_decay`, `filter_sustain`, `drive`, `vintage`, `lfo_rate`, `glide`, `volume`.

### MiniFreak V (`5.1.2.6282`, 26 controls)

Hybrid dual-engine digital/analog synth for modern plucks, basses, and evolving textures.

- **Dual Engines & Voice:** `osc1_coarse`, `osc1_type` (`intervals: 23`), `osc1_wave`, `osc1_timbre`, `osc1_shape`, `osc1_level`, `osc2_coarse`, `osc2_type` (`intervals: 29`), `osc2_wave`, `osc2_timbre`, `osc2_shape`, `osc2_level`, `glide`, `unison_spread`, `volume`.
- **Filter, Envelope & LFOs:** `cutoff`, `resonance`, `filter_env_amount`, `attack`, `decay`, `sustain`, `release`, `lfo1_wave`, `lfo2_wave` (`intervals: 8`), `lfo1_rate`, `lfo2_rate`.

## Live Expression & Casal `arturia` Profile

Casal's `arturia` synth profile sends `CC 74` (**Brightness**, `cc1` lane), `CC 71` (**Timbre**, `cc2` lane), `CC 77` (**Movement**, `cc3` lane), and `CC 1` (**Mod Wheel**). Call `list_arturia_parameters(instrument=...)` to inspect the live `expression` map for the chosen model:

| Model | `CC 74` (Brightness) | `CC 71` (Timbre) | `CC 77` (Movement) | `CC 1` (Mod Wheel) |
|---|---|---|---|---|
| `Mini V4` | Cutoff (Macro 1 synced) | Resonance (Macro 2 synced) | Mod mix (Macro 4) | Mod mix / vibrato |
| `Jun-6 V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | DCO LFO amount | DCO LFO vibrato |
| `Prophet-5 V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | Wheel mod mix | Filter LFO sweep (wired) |
| `Jup-8 V4` | Brightness macro | Timbre macro | Movement macro | VCO/VCF LFO mod |
| `OP-Xa V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | LFO rate | Filter cutoff sweep (wired) |
| `CS-80 V4` | Brilliance (direct + Macro 1 synced) | Global resonance (direct + Macro 2 synced) | Sub-osc / LFO mod | Expressive mod |
| `KORG MS-20 V` | LP cutoff | LP resonance | Filter mod depth | Wheel / vibrato |
| `Acid V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | Direct CC 77 / Macro 4 | Vibrato / mod |
| `SEM V3` | VCF cutoff (Macro 1 wired) | VCF resonance (Macro 2 wired) | LP/Notch/HP morph (Macro 4 wired) | VCF cutoff sweep (wired) |
| `MiniFreak V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | Direct CC 77 / Macro 4 | Vibrato / mod matrix |

## State Verification, Catalog Export & Audio Checks

- Authoring starts from the vendor's installed `Factory/Factory/Default` init file (or a prior `"Valongo Audio"` `.vstpreset` via `source_path`), never from third-party presets.
- Primary performance macros (`Macro 1` Brightness and `Macro 2` Timbre, plus single-target `Macro 3`/`Macro 4`) are kept mapped and linearly synced to the edited control value so `CC 74` / `CC 71` keep working on `Mini V4` and KeyLab/MiniLab MIDI configs; only conflicting secondary or multi-slot macro targets are cleared. On create from `Default`, Pazo also wires zero-at-rest live expression on `SEM V3` (`Macro 1`/`2`/`4` + Mod Wheel), `OP-Xa V` (`ModWheel -> Filter Frequency`), and `Prophet-5 V` (`FilterWheelModSwitch`).
- An isolated VST3 subprocess applies `IComponent::setState`, `IEditController::setComponentState`, and `IEditController::setState`, writes both `Comp` and `Cont` chunks into a standard `.vstpreset`, and reloads that packed `.vstpreset` in a fresh VST3 instance before publishing the file.
- `export_arturia_preset` exports any visible indexed preset from the local Arturia catalog (for any installed macOS Arturia instrument) into a verified `.vstpreset` outside `/Library/Arturia`, keeping original vendor/user metadata untouched (`license_status: "unchecked"`).
- When the matching Audio Unit component is installed on macOS, `create_arturia_preset` renders a test note (`C4`, MIDI 60) and checks every requested AU parameter address plus finite, non-silent RMS/peak levels.

## Session Delivery & Current Limits

- **Bitwig `.dawproject` (experimental):** pass `manifest_instrument` (`{"plugin": "<Model>", "state": "<path>.vstpreset"}`) on a `chain: "casal"` track with `casal.synth_profile: "arturia"`. On macOS, Pazo resolves Arturia VST3 class IDs automatically via cached factory inspection without needing REAPER's plugin scan file.
- **Standalone load:** the generated `.vstpreset` can be loaded via a compatible host's standard VST3 preset loader.
- **Pending capabilities (state honestly):** verified in-DAW playback acceptance, saved external state in MorningDAW/REAPER, native Arturia browser registration, runtime Program Change switching, non-macOS platforms, and additional Arturia models or versions.
