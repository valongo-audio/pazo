# Arturia Preset Authoring Reference

Models, live expression and delivery notes for Pazo's Arturia integration on macOS and Windows (`format_guide("arturia")`). `.aupreset` and AU audio checks are macOS only.

## Verified Models

`list_arturia_parameters(instrument=...)` returns a model's controls, verified version and expression map; `doctor` says whether the installed version is supported (`authoring_supported: true`). This table helps choose the model:

| Model | What it is | Controls worth knowing |
|---|---|---|
| `Mini V4` | 3-oscillator ladder monosynth | `drive`, `feedback`, `vintage` |
| `Jun-6 V` | DCO polysynth with BBD chorus | `chorus_mode` (`0` Off, `1/3` I, `2/3` II, `1` I+II), `pwm_mode`, `sub_level` |
| `Prophet-5 V` | dual-VCO polysynth | `osc1_sync`, `filter_keytrack`, `vintage` |
| `Jup-8 V4` | dual-VCO polysynth | `cross_mod`, `osc_sync`, `filter_slope`, `pan_spread` |
| `OP-Xa V` | wide dual-VCO polysynth | `spread`, `osc_stereo`, `filter_stereo`, `cross_mod` |
| `CS-80 V4` | two layers, each with high-pass and low-pass | `layer_mix`, `brilliance`, ring modulator, chorus, tremolo |
| `KORG MS-20 V` | monosynth with resonant high-pass and low-pass | `hpf_resonance`, `filter_revision` |
| `Acid V` | acid bassline synth with sub and distortion | `accent`, `env_mod`, `distortion_type`, `sub_level` |
| `SEM V3` | 2 oscillators + sub, state-variable filter | `filter_mode` (LP/Notch/HP morph), `filter_bandpass` |
| `MiniFreak V` | two digital engines into an analog-style filter | `osc1_type`, `osc2_type`, then `wave`/`timbre`/`shape` per engine |
| `Solina V2` | string ensemble with bass and upper sections | one switch per section, `ensemble`, `resonator_mode` |
| `MiniBrute V` | Steiner-Parker filter, one oscillator with shapers | `ultrasaw`, `metalizer`, `brute_factor`, `filter_mode` |
| `Memory V` | 3 VCOs per voice, ladder filter | `osc_sync_1_3`, `unison_voices`, `drive`, `stereo_spread` |
| `Synthx V` | dual-DCO, multimode filter, 3-mode chorus | `osc1_ring_mod`, `filter_mode`, `chorus_mode` |
| `Jup-8000 V` | virtual analog: supersaw and feedback oscillators | `osc1_supersaw_detune`, `osc1_feedback_amount`, 4 FX slots |
| `SQ80 V` | 3 digital oscillators into an analog filter | `dco1_wave` (75 waves), `dco1_transwave_pos` |
| `Prophet-VS V` | 4-oscillator vector synth | `joystick_x`, `joystick_y`, `osc_a_wave` (96 waves) |
| `CZ V` | phase distortion | `osc1_dcw` and the DCW envelope take the place of a filter |
| `DX7 V` | 6-operator FM | `algorithm`, `feedback`; only operators 1 and 2 are exposed one by one |
| `Matrix-12 V2` | 12-voice analog with a 15-mode filter | `filter_mode`, `fm_amount`, `osc2_sync` |

Controls take normalized values in `[0.0, 1.0]`. A control with `intervals: N` is a switch with `N + 1` positions: position `k` is `k / N`. The tool does not name the positions; except for `chorus_mode` above, do not state which waveform or mode a position is as if it were checked.

## Live Expression & Casal `arturia` Profile

Casal's `arturia` synth profile names three controllers, one per CC lane: `CC 74` (**Brightness**, `cc1`), `CC 71` (**Timbre**, `cc2`) and `CC 77` (**Movement**, `cc3`). Casal sends them when the song sets those `controller` values (`casal` skill, rule 6). `CC 1` (**Mod Wheel**) is the instrument's own wheel, outside the profile.

The `expression` map of `list_arturia_parameters` says what each one moves in the chosen model:

- `CC 74` and `CC 71` are wired in all twenty: usually cutoff and resonance (`CZ V` and `DX7 V`, which have no main filter, use DCW or operator macros).
- `CC 77` has `wired: true` only in `Mini V4`, `Jun-6 V`, `Jup-8 V4`, `CS-80 V4`, `KORG MS-20 V` and `SEM V3`. In the others it may move nothing audible, so put the movement on `CC 74` or `CC 71`.
- `CC 1` is not confirmed in `MiniFreak V` and `Acid V`.

## What Pazo Does With the State

- Authoring starts from the vendor's installed `Factory/Factory/Default` file, or from an earlier `"Valongo Audio"` `.vstpreset` via `source_path`.
- Editing a control also moves the macro mapped to it (`Macro 1` Brightness, `Macro 2` Timbre, and single-target `Macro 3`/`Macro 4`), so `CC 74` and `CC 71` keep working. Only conflicting secondary or multi-slot macro targets are cleared.
- From `Default`, Pazo wires expression that is silent at rest on `SEM V3` (`Macro 1`/`2`/`4` + Mod Wheel), `OP-Xa V` (Mod Wheel → filter) and `Prophet-5 V` (Mod Wheel → filter LFO).
- The file is reloaded in a fresh VST3 instance before it is published. On macOS with the matching Audio Unit, a test note (`C4`) also checks the requested parameters and a non-silent level. On Windows the audio is reported as not checked.

## Session Delivery

- Arturia's own browser does not import `.vstpreset`; the host's VST3 preset loader does. In AU hosts (Logic, Ableton AU, LUNA, Studio Pro AU, REAPER AU) use `.aupreset`: give `create_arturia_preset` an `output_path` ending in `.aupreset`, or convert with `export_aupreset`.
