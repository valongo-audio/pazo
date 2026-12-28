# Arturia Preset Authoring Reference

Detailed parameter reference and delivery notes for Pazo's Arturia integration on macOS and Windows (`format_guide("arturia")`). `.aupreset` and AU audio checks are macOS only.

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

### Solina V2 (`2.13.4.6366`, 40 controls)

Divide-down string ensemble with bass/upper sections, resonator, ensemble chorus, and FX.

- **Sections & Ensemble:** `poly_mode` (`intervals: 1`), `contrabass`/`cello`/`viola`/`violin`/`trumpet`/`horn`/`humana` (`intervals: 1`), `bass_sustain`, `bass_volume`, `sustain`, `upper_volume`, `crescendo`, `ensemble`/`ensemble_stereo` (`intervals: 1`), `resonator_mode` (`intervals: 3`).
- **Filter, Mod & FX:** `cutoff`, `resonance`, `filter_mod_amount`, `filter_env_amount`, `filter_attack`, `filter_release`, `lfo_delay`, `lfo_fade`, `lfo_waveform` (`intervals: 4`), `lfo_rate`, `vibrato`, `tremolo`, `mod_amount`, `velocity_level`/`velocity_brightness`, `aftertouch_level`/`aftertouch_brightness`, `fx1_type`/`fx2_type` (`intervals: 1`), `fx1_mix`, `fx2_mix`, `reverb_mix`, `reverb_model` (`intervals: 23`), `volume`.

### MiniBrute V (`1.0.6.6366`, 43 controls)

Steiner-Parker filter analog synth with UltraSaw, Metalizer, sub-oscillator, and Brute Factor feedback.

- **Oscillators & Shapers:** `sub_waveform`/`sub_range` (`intervals: 1`), `ultrasaw`, `ultrasaw_rate`, `pulse_width`, `pw_env_amount`, `metalizer`, `metalizer_env_amount`, `sub_level`, `saw_level`, `square_level`, `triangle_level`, `noise_level`.
- **Filter, Envelopes & LFO:** `cutoff`, `resonance`, `brute_factor`, `filter_env_amount`, `filter_keytrack`, `filter_mode` (`intervals: 3`), `filter_velocity_amount`, `filter_attack/decay/sustain/release`, `velocity_amount`, `attack/decay/sustain/release`, `lfo_rate_type` (`intervals: 2`), `lfo_rate`, `lfo_waveform` (`intervals: 5`), `lfo_pw_metalizer/pitch/cutoff/amp`, `unison` (`intervals: 1`), `unison_detune`, `vintage`, `fine`, `glide`, `mod_wheel_amount`, `volume`.

### Memory V (`1.0.0.8646`, 52 controls)

3-VCO-per-voice polyphonic ladder-filter synth with unison, stereo spread, sync, and drive.

- **3 VCOs & Sync:** `osc1..3_octave` (`intervals: 3`), `osc1..3_square/saw/triangle` (`intervals: 1`), `osc1..3_pw`, `osc1..3_level`, `osc2_freq`, `osc3_freq`, `osc_sync_1_3`/`osc_sync_2_1` (`intervals: 1`), `noise_level`, `osc_volume`.
- **Filter, Envelopes & Voice:** `cutoff`, `resonance`, `filter_env_amount`, `drive`, `filter_lfo_amount` (`intervals: 1`), `filter_keytrack`, `filter_12db` (`intervals: 1`), `lfo_waveform`, `lfo_rate`, `lfo_amount`, `modwheel_lfo_amount`, `attack/decay/sustain/release`, `filter_attack/decay/sustain/release`, `glide`, `glide_legato` (`intervals: 1`), `unison` (`intervals: 1`), `unison_detune`, `unison_voices` (`intervals: 4`), `stereo_spread`, `pan`, `vintage`, `volume`.

### Synthx V (`1.0.7.6366`, 41 controls)

Dual-DCO analog synth with multimode filter, ring mod, sync, and classic 3-mode BBD chorus.

- **Oscillators & Voice:** `osc1..2_octave` (`intervals: 4`), `osc1..2_transpose`, `osc1..2_waveform` (`intervals: 4`), `osc1..2_ring_mod` (`intervals: 1`), `osc_sync` (`intervals: 1`), `osc1..2_pulse_width`, `osc1..2_level`, `noise_type` (`intervals: 1`), `noise_level`, `unison` (`intervals: 1`), `unison_detune`, `glide`, `pan_spread`, `layer_volume`, `vintage`, `volume`.
- **Filter, Envelopes, LFO & Chorus:** `cutoff`, `resonance`, `filter_env_amount`, `filter_keytrack`, `filter_mode` (`intervals: 4`), `filter_attack/decay/sustain/release`, `filter_velocity`, `attack/decay/sustain/release`, `velocity_amount`, `lfo_rate`, `lfo_waveform` (`intervals: 4`), `master_lfo_rate`, `chorus_mode` (`intervals: 3`).

### Jup-8000 V (`1.0.1.6366`, 65 controls)

Virtual-analog supersaw / feedback-oscillator synth with dual LFOs, tone EQ, and 4 FX slots.

- **Oscillators & Mod:** `osc1_octave` (`intervals: 4`), `osc1_coarse` (`intervals: 48`), `osc1_waveform` (`intervals: 6`), `osc1_supersaw_detune/mix`, `osc1_noise_cutoff/resonance`, `osc1_feedback_harmonics/amount`, `osc1_pulse_width/pwm_depth/saw_shape/tri_shape`, `osc2_coarse` (`intervals: 96`), `osc2_fine`, `osc2_waveform` (`intervals: 2`), `osc2_pulse_width/pwm_depth`, `osc_mix`, `osc_sync`/`ring_mod` (`intervals: 1`), `cross_mod`, `mod_dest` (`intervals: 2`), `mod_lfo_depth`, `mod_env_depth/attack/decay`.
- **Filter, Amp, LFO & FX:** `filter_type` (`intervals: 2`), `filter_slope` (`intervals: 1`), `cutoff`, `resonance`, `filter_keytrack/env_amount/lfo_amount/velocity`, `filter_attack/decay/sustain/release`, `amp_level/lfo_amount/velocity`, `attack/decay/sustain/release`, `lfo_waveform` (`intervals: 3`), `lfo_rate`, `lfo2_rate/depth`, `lfo2_dest` (`intervals: 2`), `bass`, `treble`, `glide`, `glide_on` (`intervals: 1`), `pan`, `fx1..4_mix`, `fx1..4_bypass` (`intervals: 1`), `volume`.

### SQ80 V (`1.6.5.6366`, 50 controls)

Cross-wave hybrid 3-DCO digital oscillator + analog CEM filter synth with transwave morphing.

- **3 DCOs & Waves:** `dco1..3_octave` (`intervals: 6`), `dco1..3_semi` (`intervals: 24`), `dco1..3_fine`, `dco1..3_wave` (`intervals: 74`), `dco1..3_transwave_pos`, `dco1..3_on` (`intervals: 1`), `dco1..3_level`, `dco_sync` (`intervals: 1`), `dco2_am`.
- **Filter, Envelopes & Voice:** `cutoff`, `resonance`, `filter_keytrack`, `filter_mod_amount`, `dca4_level`, `pan`, `env1_attack/decay/release` (`intervals: 63`), `env1_sustain`, `attack/decay/release` (`intervals: 63`), `sustain`, `lfo1..2_wave` (`intervals: 5`), `lfo1..2_rate/amp`, `glide`, `mono`/`unison` (`intervals: 1`), `unison_detune`, `bus1_level`, `bus2_level`, `volume`.

### Prophet-VS V (`1.3.4.6366`, 43 controls)

4-oscillator vector synthesis instrument with X/Y joystick morphing, analog filter, chorus, and 3 FX slots.

- **4 Vector Oscillators:** `osc_a..d_coarse` (`intervals: 48`), `osc_a..d_fine`, `osc_a..d_wave` (`intervals: 95`), `joystick_x`, `joystick_y`.
- **Filter, Envelopes, LFO & FX:** `cutoff`, `resonance`, `filter_env_amount`, `filter_attack/decay/sustain/release`, `attack/decay/sustain/release`, `lfo1..2_wave` (`intervals: 5`), `lfo1..2_rate/amp`, `pan_spread`, `glide`, `legato`/`unison`/`chorus` (`intervals: 1`), `unison_detune` (`intervals: 6`), `chorus_depth/rate`, `fx1..3_mix`, `volume`.

### CZ V (`1.9.4.6366`, 46 controls)

Phase-distortion digital synth with dual lines, DCW/pitch/amp envelopes, and dual LFO + vibrato.

- **Phase Distortion Lines:** `master_tune` (`intervals: 200`), `octave` (`intervals: 4`), `line_select` (`intervals: 3`), `mod_mode` (`intervals: 2`), `mod_amount`, `polyphony` (`intervals: 1`), `unison_detune` (`intervals: 100`), `glide` (`intervals: 99`), `osc1..2_wave_a/b` (`intervals: 8`), `osc1..2_dcw/level/pan`, `osc2_octave` (`intervals: 6`), `osc2_semi` (`intervals: 22`), `osc2_fine` (`intervals: 120`), `noise_level/color`.
- **Envelopes & Mod:** `dcw_env_depth`/`pitch_env_depth` (`intervals: 200`), `dcw_attack/decay/sustain/release`, `pitch_attack/decay/sustain/release`, `attack/decay/sustain/release`, `lfo1..2_waveform` (`intervals: 5`), `lfo1..2_rate`, `vibrato_waveform` (`intervals: 6`), `vibrato_rate/depth/delay` (`intervals: 99`), `volume`.

### DX7 V (`1.13.4.6366`, 44 controls)

6-operator FM synth with algorithm/feedback control, op1/op2 shaping + filters, FX mixes, and 4 macros.

- **Global & Operators:** `algorithm` (`intervals: 31`), `feedback`, `dac_resolution`/`poly_mode`/`glide_on` (`intervals: 1`), `unison_detune`, `glide` (`intervals: 99`), `lfo_waveform` (`intervals: 5`), `lfo_rate/pmd/amd` (`intervals: 99`), `op1..2_waveform` (`intervals: 24`), `op1..2_coarse` (`intervals: 65`), `op1..2_fine`, `op1..2_detune` (`intervals: 30`), `op1..2_level` (`intervals: 99`), `op1..2_feedback/cutoff/resonance`, `op1..2_eg_mode` (`intervals: 2`), `op1..2_attack/decay/sustain/release`.
- **FX & Macros:** `fx1_mix`, `fx2_mix`, `macro1..4`, `volume`.

### Matrix-12 V2 (`2.13.4.6366`, 39 controls, sparse archive)

12-voice analog synth with 15-mode filter, FM, sync, and dual LFOs.

- **Oscillators & Voice:** `osc1..2_freq` (`intervals: 63`), `osc1..2_detune/pulse_width/level`, `osc1..2_pulse/saw/tri/noise` (`intervals: 1`), `osc2_sync` (`intervals: 1`), `fm_amount`, `glide`, `fine`, `vibrato_speed/amp`, `volume`.
- **Filter, Envelopes & LFOs:** `cutoff`, `resonance`, `filter_mode` (`intervals: 14`), `filter_keytrack` (`intervals: 1`), `env1_attack/decay/sustain/release`, `attack/decay/sustain/release`, `lfo1..2_rate`, `lfo1..2_waveform` (`intervals: 6`).

## Live Expression & Casal `arturia` Profile

Casal's `arturia` synth profile names three controllers, one per CC lane: `CC 74` (**Brightness**, `cc1`), `CC 71` (**Timbre**, `cc2`) and `CC 77` (**Movement**, `cc3`). Casal sends them when the song sets those `controller` values (`casal` skill, rule 6). `CC 1` (**Mod Wheel**) is the instrument's own wheel, outside the profile. Call `list_arturia_parameters(instrument=...)` to inspect the live `expression` map for the chosen model:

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
| `Solina V2` | VCF cutoff (direct + Macro 1 synced) | VCF resonance (direct + Macro 2 synced) | LFO / ensemble mod (Macro 4) | Vibrato / filter mod |
| `MiniBrute V` | Cutoff (direct + Macro 1 synced) | Resonance (direct + Macro 2 synced) | Direct CC 77 / Macro 4 | LFO / pitch / filter mod |
| `Memory V` | VCF cutoff (direct + Macro 1 synced) | VCF emphasis / res (Macro 2 synced) | LFO mod amount (Macro 4) | LFO mod amount |
| `Synthx V` | Layer A filter freq (Macro 1 synced) | Layer A filter res (Macro 2 synced) | Direct CC 77 / Macro 4 | LFO modulation |
| `Jup-8000 V` | Filter cutoff (direct + Macro 1 synced) | Filter resonance (direct + Macro 2 synced) | Direct CC 77 / Macro 4 | LFO1 / modulation |
| `SQ80 V` | CEM filter cutoff (Macro 1 synced) | CEM filter res (Macro 2 synced) | Direct CC 77 / Macro 4 | LFO / vibrato mod |
| `Prophet-VS V` | Filter cutoff (direct + Macro 1 synced) | Filter resonance (direct + Macro 2 synced) | Direct CC 77 / Macro 4 | LFO / vector mod |
| `CZ V` | Osc 1 DCW / brightness (Macro 1) | Phase distortion / mod (Macro 2) | Direct CC 77 / Macro 4 | Vibrato / LFO mod |
| `DX7 V` | Macro 1 / operator brightness | Macro 2 / FM timbre & feedback | Direct CC 77 / Macro 4 | LFO pitch/amp mod |
| `Matrix-12 V2` | Voice 1 filter freq (Macro 1 synced) | Voice 1 filter res (Macro 2 synced) | Direct CC 77 / Macro 4 | Vibrato / mod matrix |

## State Verification, Catalog Export & Audio Checks

- Authoring starts from the vendor's installed `Factory/Factory/Default` init file (or a prior `"Valongo Audio"` `.vstpreset` via `source_path`), never from third-party presets.
- Primary performance macros (`Macro 1` Brightness and `Macro 2` Timbre, plus single-target `Macro 3`/`Macro 4`) are kept mapped and linearly synced to the edited control value so `CC 74` / `CC 71` keep working on `Mini V4` and KeyLab/MiniLab MIDI configs; only conflicting secondary or multi-slot macro targets are cleared. On create from `Default`, Pazo also wires zero-at-rest live expression on `SEM V3` (`Macro 1`/`2`/`4` + Mod Wheel), `OP-Xa V` (`ModWheel -> Filter Frequency`), and `Prophet-5 V` (`FilterWheelModSwitch`).
- An isolated VST3 subprocess applies `IComponent::setState`, `IEditController::setComponentState`, and `IEditController::setState`, writes both `Comp` and `Cont` chunks into a standard `.vstpreset`, and reloads that packed `.vstpreset` in a fresh VST3 instance before publishing the file.
- `export_arturia_preset` exports any visible indexed preset from the local Arturia catalog (for any installed Arturia instrument) into a verified `.vstpreset` (or `.aupreset` on macOS) outside `/Library/Arturia` and `C:\ProgramData\Arturia`, keeping original vendor/user metadata untouched.
- When the matching Audio Unit component is installed on macOS, `create_arturia_preset` renders a test note (`C4`, MIDI 60) and checks every requested AU parameter address plus finite, non-silent RMS/peak levels. On Windows the state is verified by reload and the audio is reported as not checked.

## Session Delivery & Notes

- **macOS AU hosts (Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU):** prefer `.aupreset` (`create_arturia_preset(..., output_path="...aupreset")` or `export_aupreset`).
- **Standalone load & runtime:** `.vstpreset` files load via compatible hosts' standard VST3 preset loader (Arturia's own browser does not import `.vstpreset`). With an optional DAW MCP connected, when the user asks to reshape the open Arturia instance, live parameter sculpting is preferred; otherwise propose the change in one line and wait for the OK.
