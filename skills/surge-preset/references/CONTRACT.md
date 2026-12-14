# Casal ↔ Surge XT Contract Reference

The contract only covers what must hold for a preset to plug into Casal and sit in a mix. It never prescribes a timbre: oscillator algorithms, FM, filters, waveshaper, envelopes, LFOs, FX and modulation targets are the sound designer's choice. Every custom `.fxp` preset must pass `validate_audio(items=[{"path": ..., "role": ...}])`.

## 1. Zero-Config MIDI Map (`mpeEnabled = 0`, Channel 1)

| MIDI Signal | Surge XT Routing | Source / Map | Requirement | Notes |
|---|---|---|---|---|
| `CC 1` (Mod Wheel) | `mod_wheel` | Source `6` | Active routing (`muted=0`, `|depth| > 1e-4`), any destination | Casal's **intensity** lane: route it to whatever makes this sound more intense. |
| `CC 74` | `Macro 3` via `customcontrol_map` | `<c p="2" v="74"/>` (Source `9`) | `Macro 3` actively wired, any destination | Casal's **character** lane. With `mpeEnabled = 0`, Surge XT's `Timbre` (29) ignores `CC 74`, so Pazo embeds `CC 74 → Macro 3` in `<dawExtraState><customcontrol_map>` (zero MIDI Learn). |
| `Pitch Bend` | `pitch_bend` | Source `5` | `a_pbrange_up = 2`, `a_pbrange_dn = 2` | `±2 st` slide. |
| `Velocity` | `velocity` + `a_vca_velsense` | Source `1` | Free | Must change the sound audibly somehow (level counts); keep `a_vca_velsense` negative for normal sensitivity. |

## 2. Enforced Conventions

- **Neutral start:** `create_surge_preset` opens on Scene A (`scene_active = 0`) with Osc 1 unmuted, no filter and no waveshaper.
- **Explicit sources:** every unmuted oscillator needs `oscN_type` set in the same call (or supply `wavetables={N: ...}`, which embeds a pure-math `vawt` `.wt` chunk and defaults `oscN_type` to `wavetable` or keeps explicit `window`); at least one oscillator, the noise generator or a ring modulator must be unmuted.
- **Embedded `.wt` wavetables:** valid `vawt` header (power-of-2 `wave_size` `2..4096`, `wave_count` `1..512`, `float32`/`int16`/`int15`), preserved end-to-end across `.fxp` and `.clap-preset`, with `<extraoscdata>` `wavetable_display_name` free of third-party brand names.
- **Macros:** Macros 1–4 carry free names (`macro_names`; defaults `Energy`, `Motion`, `Character`, `Texture`), each actively wired, all resting at `0.0`. Macros 5–8 are optional and must be wired whenever named.
- **FX rack conventions:** `Send 1` (`fx5`) = Reverb 2 (100% wet, fed by `send1`), `Send 2` (`fx6`) = Delay (100% wet, fed by `send2`), both silent until a send is raised; `Global 1` (`fx7`) = transparent soft-clip ceiling; `Global 2` (`fx8`) = Conditioner (`p4 = 0.0`, side low-cut `p8`). `A1`, `A2` and the other slots are free.
- **Metadata:** `author = "Valongo Audio"`, no third-party brand names, one-line `<meta comment>`.

## 3. Role Mix Hygiene

| Role | Functional rule (validated) | Defaults the role adds (overridable) |
|---|---|---|
| `bass` | Scene A width `a_pan2 <= 0.55` | `mono_st_fp`, `polylimit 4`, width `0.15`, `vca_velsense -10 dB`, low cut `28 Hz`, Conditioner side low-cut `140 Hz` |
| `melody` | — | `mono_fp`, `polylimit 4`, `vca_velsense -10 dB`, low cut `80 Hz` |
| `arpeggio` | — | `poly`, `polylimit 8`, portamento off, low cut `90 Hz` |
| `chords` | `a_polymode = 0` (Poly), `polylimit >= 4` | `poly`, `polylimit 16`, portamento off, low cut `110 Hz` |
| `pad` | `a_polymode = 0` (Poly), `polylimit >= 4` | `poly`, `polylimit 16`, portamento off, `vca_velsense -8 dB`, low cut `120 Hz` |

## 4. Real Audio Validation Pass Criteria (`validate_audio`)

Identical thresholds to Vital:
1. **Health:** active RMS in `[-18.0, -9.0] dBFS` (`[-24.0, -10.0]` for `chords`/`pad`, heard stacked), `peak < 0.98`, non-silent (`> -40 dBFS`).
2. **Velocity (`v = 60` vs `v = 115`), `CC 1` (`0` vs `127`) and `CC 74` (`0` vs `127`):** each must change the sound audibly — any of centroid `>= 5%`, `|Δ > 1 kHz| >= 1.0 dB`, level `>= 1.5 dB`, stereo `>= 0.03`, tail `>= 1.5 dB`, or pitch drift `>= 8 cents` — with `peak < 0.98`.
3. **Role checks:** 4-note chord at `v = 120` non-silent and `peak < 0.98` (`chords`/`pad`); `< 120 Hz` `S / (M + S) < 0.20` (`bass`).
