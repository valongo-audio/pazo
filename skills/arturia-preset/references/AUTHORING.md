# Arturia Preset Authoring Reference

Models, live expression and delivery notes for Pazo's Arturia integration on macOS and Windows (`format_guide("arturia")`). `.aupreset` and AU audio checks are macOS only.

## Models

All twenty are open to any sound they can make; the table says what is particular to each one, not what to use it for.

`list_arturia_parameters(instrument=...)` returns the controls that the installed version of a model has, and its expression map. Other versions can lack some: use what the list shows.

| Model | What it is | Controls worth knowing |
|---|---|---|
| `Mini V4` | 3-oscillator ladder monosynth | `drive`, `feedback`, `vintage` |
| `Jun-6 V` | DCO polysynth with BBD chorus | `chorus_mode` (`0` Off, `1/3` I, `2/3` II, `1` I+II), `pwm_mode`, `sub_level` |
| `Prophet-5 V` | dual-VCO polysynth | `osc1_sync`, `filter_keytrack`, `vintage` |
| `Jup-8 V4` | dual-VCO polysynth | `cross_mod`, `osc_sync`, `filter_slope`, `pan_spread` |
| `OP-Xa V` | wide dual-VCO polysynth | `spread`, `osc_stereo`, `filter_stereo`, `cross_mod` |
| `CS-80 V4` | two layers, each with high-pass and low-pass | `layer_mix`, `brilliance`, `filter1_attack_level`, ring modulator, chorus, tremolo |
| `KORG MS-20 V` | monosynth with resonant high-pass and low-pass | `hpf_resonance`, `filter_revision` |
| `Acid V` | acid bassline synth with sub and distortion | `accent`, `env_mod`, `distortion_type`, `sub_level` |
| `SEM V3` | 2 oscillators + sub, state-variable filter | `filter_mode` (LP/Notch/HP morph), `filter_bandpass` |
| `MiniFreak V` | two digital engines into an analog-style filter | `osc1_type`, `osc2_type`, then `wave`/`timbre`/`shape` per engine |
| `Solina V2` | string ensemble with bass and upper sections | one switch per section, `ensemble`, `resonator_mode` |
| `MiniBrute V` | Steiner-Parker filter, one oscillator with shapers | `ultrasaw`, `metalizer`, `brute_factor`, `filter_mode` |
| `Memory V` | 3 VCOs per voice, ladder filter | `osc_sync_1_3`, `unison_voices`, `drive`, `stereo_spread` |
| `Synthx V` | dual-DCO, multimode filter, 3-mode chorus | `osc1_ring_mod`, `filter_mode`, `chorus_mode` |
| `Jup-8000 V` | virtual analog: supersaw and feedback oscillators | `osc1_supersaw_detune`, `osc1_feedback_amount` |
| `SQ80 V` | 3 digital oscillators into an analog filter | `dco1_wave` (75 waves), `dco1_transwave_pos` |
| `Prophet-VS V` | 4-oscillator vector synth | `joystick_x`, `joystick_y`, `osc_a_wave` (96 waves) |
| `CZ V` | phase distortion | `osc1_dcw` and the DCW envelope take the place of a filter |
| `DX7 V` | 6-operator FM | `algorithm`, `feedback`; only operators 1 and 2 are exposed one by one |
| `Matrix-12 V2` | 12-voice analog with a 15-mode filter | `filter_mode`, `fm_amount`, `osc2_sync` |

Controls take normalized values in `[0.0, 1.0]`. A control with `intervals: N` is a switch with `N + 1` positions: position `k` is `k / N`, and `positions` names them in order. If `details.status` is `unavailable` (synth not installed, or its plug-in did not answer) there are no names or units: do not state which waveform or mode a position is as if it were checked.

## Built-in Effects

All twenty models have effects of their own, saved in the preset. `effects` in `list_arturia_parameters` gives the slots, the effects each can load and their settings.

1. `fx1_type` picks the effect by its position in `positions`. In `CS-80 V4` (16 intervals) `3/16` loads the tape echo.
2. Turn the slot on: `fx1_on: 1`. `CZ V` and `DX7 V` have `fx1_bypass` instead, where `0` is on. `Solina V2` has no switch.
3. Raise `fx1_mix`: many `Default` presets start at `0`. `Matrix-12 V2` has one mix per effect (`fx1_reverb_mix`).
4. Set the effect with `fx1_<effect>_<setting>` (`search="fx1_tape_echo"` shows units and positions). Where there is a `sync` switch, `time` or `rate` applies when it is free and `time_synced` or `rate_synced` when it is synced.

- `Jun-6 V` has a fixed chorus, delay and reverb: `chorus_mode`, `delay_*`, `reverb_*`.
- `MiniFreak V` has three knobs per slot, `fx1_time`, `fx1_intensity` and `fx1_amount`, whose meaning depends on the effect. `vocoder_ext` needs an audio input and is silent without one.
- `SEM V3`, `Synthx V`, `Memory V` and `Jup-8000 V` can run a slot as a send: with `fx1_send: 1`, `fx1_send_level` feeds it. In `Memory V` the first two slots start as sends, and the second with its level at `0`.
- `Solina V2` loads a phaser or chorus in slot 1 and an analog or digital delay in slot 2; its reverb is `reverb_mix` and `reverb_model`.
- `DX7 V`: `fx_bus1_mix` and `fx_bus2_mix` change nothing audible in `Default`'s routing; use `fx1_mix`.
- The dry/wet of a delay or reverb replaces the dry sound as it rises.

In `CS-80 V4` the filter envelopes do nothing until a level is set: `filter1_attack_level` is how far the attack opens the filter, `filter1_initial_level` where it starts from. Layer 2 has its own (`filter2_*`).

## Live Expression & Casal `arturia` Profile

Casal's `arturia` synth profile names three controllers, one per CC lane: `CC 74` (**Brightness**, `cc1`), `CC 71` (**Timbre**, `cc2`) and `CC 77` (**Movement**, `cc3`). Casal sends them when the song sets those `controller` values (`casal` skill, rule 6). `CC 1` (**Mod Wheel**) is the instrument's own wheel, outside the profile.

The `expression` map of `list_arturia_parameters` says what each one moves in the chosen model:

- `CC 74` and `CC 71` are wired in all but `DX7 V`: usually cutoff and resonance. In `CZ V` they move the DCW of line 1 and of line 2; `Default` plays line 1 only, so set `line_select` to `1/3` or `2/3` if the song uses `CC 71`. In `Solina V2` the filter shapes the bass section, so they answer on low notes only. `only` in the map states these conditions.
- `DX7 V` answers `CC 77` (vibrato depth) and `CC 1`; its own MIDI map assigns neither `CC 74` nor `CC 71`.
- `CC 77` is audible in `Mini V4`, `Jun-6 V`, `Jup-8 V4`, `CS-80 V4`, `KORG MS-20 V`, `SEM V3`, `MiniBrute V`, `Memory V`, `Synthx V`, `Prophet-VS V` and `DX7 V`. In the others it may move nothing audible, so put the movement on `CC 74` or `CC 71`.
- `CC 1` does nothing audible in `MiniFreak V`.
- Most of these synths ignore velocity in `Default`. `Solina V2` (`velocity_level`), `MiniBrute V`, `Synthx V` (`velocity_amount`) and `Jup-8000 V` (`amp_velocity`) have a control that makes the level follow it. `velocity_amount` in `Mini V4` and `KORG MS-20 V` may change nothing audible: check it.

## What Pazo Does With the State

- Authoring starts from the vendor's installed `Factory/Factory/Default` file, or from an earlier `"Valongo Audio"` `.vstpreset` via `source_path`.
- Editing a control also moves the macro mapped to it (`Macro 1` Brightness, `Macro 2` Timbre, and single-target `Macro 3`/`Macro 4`), so `CC 74` and `CC 71` keep working. Only conflicting secondary or multi-slot macro targets are cleared.
- From `Default`, Pazo wires expression that is silent at rest on `SEM V3` (`Macro 1`/`2`/`4` + Mod Wheel), `Jup-8000 V` (`Macro 1`/`2` → cutoff and resonance), `OP-Xa V` (Mod Wheel → filter) and `Prophet-5 V` (Mod Wheel → filter LFO).
- The file is reloaded in a fresh VST3 instance before it is published. On macOS with the matching Audio Unit, a test note (`C4`) also checks the requested parameters and a non-silent level. On Windows the audio is reported as not checked.

## Session Delivery

- Arturia's own browser does not import `.vstpreset`; the host's VST3 preset loader does. In AU hosts (Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU) use `.aupreset`: give `create_arturia_preset` an `output_path` ending in `.aupreset`, or convert with `export_aupreset`.
