# Casal ↔ Surge XT Contract Reference

How Casal reaches a Surge XT preset, what the tools reject, what they only point out, and what the audio check measures. None of it prescribes a timbre.

## 1. MIDI Map (`mpeEnabled = 0`, Channel 1)

| MIDI signal | Surge XT source | Notes |
|---|---|---|
| Velocity | `velocity`, and `vca_velsense_db` for level | Every Casal note carries one. |
| `CC 1` | `mod_wheel` | First lane of Casal's `surge-xt` profile. Any destination. |
| `CC 74` | `macro3` | Second lane. Any destination. Pazo writes the map into the preset (`customcontrol_map`). |
| `CC 41`, `42`, `44`, `45`, `46`, `47`, `48` | `macro1`, `2`, `4`, `5`, `6`, `7`, `8` | Surge XT's own map: a Casal lane set to one of these controllers moves that macro. |
| Pitch bend | `pitch_bend_range` (`0..24`, default `2`, both ways and both scenes); also the `pitch_bend` source | Casal's `slide` and `bend` lanes. |

- `timbre` answers `CC 74` only with MPE on, so it does nothing here.
- Casal's bend range is a whole number, `1..24`, and has to equal the preset's. A song file carries it in `tracks[].settings.slide.bendRange`. A Link edit does not change it, and setting `synth_profile` puts it back to `2`: for another value, the user sets **Settings → Pitch bend range** in Casal.

## 2. Rejected

- No source in a scene that plays: an oscillator, the noise generator or a ring modulator has to be unmuted.
- An unmuted oscillator, in a scene that plays, with neither `oscN_type` nor `wavetables={N: ...}` in the same `create_surge_preset` call.
- A per-voice source on a global or FX parameter (`AUTHORING.md` §2.5): Surge XT crashes.
- A malformed `.wt`: `wave_size` is a power of 2 in `2..4096`, `wave_count` `1..512`, samples `float32`, `int16` or `int15`.
- `mpeEnabled` other than `0`: Casal plays one channel.
- `author` other than `"Valongo Audio"`, or a third-party brand in the metadata, a wavetable name or the filename.

## 3. Warnings

`create_surge_preset`, `edit_surge_preset`, `validate_asset` and `validate_audio` return them in `warnings`. Each may be the design's choice:

- `CC 1` or `CC 74` moves nothing: a Casal lane on it would do nothing.
- A macro is routed without a name, or named without a route.
- The pitch bend range is not `2`: the Casal track needs the same one.
- A `chords` or `pad` role is mono or has `polylimit` under `4`.
- A routed LFO has magnitude `0` (something may modulate the magnitude).

## 4. Role Defaults

They only set how the instrument plays, in both scenes, and `params` overrides any of them.

| Role | `playmode` | `polylimit` | `vca_velsense_db` | `filter_config` | Portamento |
|---|---|---:|---:|---|---|
| `bass` | `mono_st_fp` | `4` | `-10` | Serial 1 | untouched |
| `melody` | `mono_fp` | `4` | `-10` | Serial 1 | untouched |
| `arpeggio` | `poly` | `8` | `-10` | Wide | off |
| `chords` | `poly` | `16` | `-10` | Wide | off |
| `pad` | `poly` | `16` | `-8` | Wide | off |

The role also decides the test note and chord of `validate_audio`.

## 5. What `validate_audio` Measures

1. **Fails on silence only** (`<= -40 dBFS`): at `v = 100`, at `v = 60`, and a 4-note chord at `v = 120` for `chords` and `pad`.
2. **`responses`:** velocity (`60` vs `115`), `CC 1` and `CC 74` (`0` vs `127`) are `audible` when any of these changes: centroid `>= 5%`, level above 1 kHz `>= 1.0 dB`, level `>= 1.5 dB`, stereo `>= 0.03`, tail `>= 1.5 dB`, pitch `>= 8 cents`. One that is not becomes a warning.
3. **Data:** active RMS, peaks, centroid, stereo width, the bass `< 120 Hz` stereo ratio and `held_note`. Level and stereo image are set by the design and the DAW, never by this check.
