# Casal ↔ Vital Contract Reference

How Casal reaches a Vital preset, what the tools reject, what they only point out, and what the audio check measures. None of it prescribes a timbre.

## 1. MIDI Map (`mpe_enabled = 0`, Channel 1)

| MIDI signal | Vital source | Notes |
|---|---|---|
| Velocity | `velocity`, and `velocity_track` for level | Every Casal note carries one. |
| `CC 1` | `mod_wheel` | First lane of Casal's `vital` profile. Any destination. |
| `CC 74` | `slide` | Second lane. Any destination. Works with `mpe_enabled = 0`. |
| Pitch bend | `pitch_bend_range` (`0..48`, default `2`); also the `pitch_wheel` source | Casal's `slide` and `bend` lanes. |
| `CC 65` / `CC 5` | none | Vital ignores them: glide with `portamento_time` and overlapping notes, or with pitch bend. |

- Any other CC needs Vital's own MIDI Learn.
- Casal's bend range is a whole number, `1..24`, and has to equal the preset's. A song file carries it in `tracks[].settings.slide.bendRange`. A Link edit does not change it, and setting `synth_profile` puts it back to `2`: for another value, the user sets **Settings → Pitch bend range** in Casal.

## 2. Rejected

- No source: at least one oscillator or `sample_on`.
- An enabled oscillator sent to a filter that is off (`osc_N_destination` `0`, `1`, `2`): it would be silent. Destinations `3` (Effects), `4` (Direct Out) and `5..13` (one effect) need no filter.
- An enabled oscillator with no wavetable chosen in the same `create_vital_preset` call.
- `mpe_enabled` other than `0`: Casal plays one channel.
- `author` other than `"Valongo Audio"`, or a third-party brand in the metadata or the filename.

## 3. Warnings

`create_vital_preset`, `edit_vital_preset`, `validate_asset` and `validate_audio` return them in `warnings`. Each may be the design's choice:

- `CC 1` or `CC 74` moves nothing: a Casal lane on it would do nothing.
- A macro is routed without a name, or named without a route.
- The pitch bend range is not `2`: the Casal track needs the same one.
- A `chords` or `pad` role has `polyphony` under `4`.

## 4. Role Defaults

They only set how the instrument plays, and `params` overrides any of them.

| Role | `polyphony` | `legato` | `velocity_track` | Portamento |
|---|---:|---:|---:|---|
| `bass`, `melody` | `1` | `1` | `0.3` | untouched |
| `arpeggio` | `8` | `0` | `0.3` | off |
| `chords` | `16` | `0` | `0.35` | off |
| `pad` | `16` | `0` | `0.25` | off |

All roles start at `volume = 6400` (0 dB). The role also decides the test note and chord of `validate_audio`.

## 5. What `validate_audio` Measures

1. **Fails on silence only** (`<= -40 dBFS`): at `v = 100`, at `v = 60`, and a 4-note chord at `v = 120` for `chords` and `pad`.
2. **`responses`:** velocity (`60` vs `115`), `CC 1` and `CC 74` (`0` vs `127`) are `audible` when any of these changes: centroid `>= 5%`, level above 1 kHz `>= 1.0 dB`, level `>= 1.5 dB`, stereo `>= 0.03`, tail `>= 1.5 dB`, pitch `>= 8 cents`. One that is not becomes a warning.
3. **Data:** active RMS, peaks, centroid, stereo width, the bass `< 120 Hz` stereo ratio and `held_note`. Level and stereo image are set by the design and the DAW, never by this check.
