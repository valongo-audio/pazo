# Casal ↔ Vital Contract Reference

The contract only covers what must hold for a preset to plug into Casal and sit in a mix. It never prescribes a timbre: sources, filters, envelopes, LFOs, FX and modulation targets are the sound designer's choice. Every custom `.vital` preset must pass `validate_audio(items=[{"path": ..., "role": ...}])`.

## 1. Zero-Config MIDI Map (`mpe_enabled = 0`, Channel 1)

| MIDI Signal | Vital Mod Source | Requirement | Notes |
|---|---|---|---|
| `CC 1` (Mod Wheel) | `mod_wheel` | Active modulation (`amount != 0`), any destination | Casal's **intensity** lane: route it to whatever makes this sound more intense (FM index, fold, frame, cutoff, drive, vibrato, unison, level…). |
| `CC 74` (Slide) | `slide` | Active modulation (`amount != 0`), any destination | Casal's **character** lane: route it to whatever changes the sound's character or space (warp, formant, resonance, width, tails…). Works with `mpe_enabled = 0`. |
| `Pitch Bend` | `pitch_bend_range = 2.0` | Exactly `2.0` | `±2 st` slide. |
| `Velocity` | `velocity` + `velocity_track` | Free | Must change the sound audibly somehow (level counts); see §4. |
| `CC 65` / `CC 5` | *(ignored by Vital)* | Unsupported | Never rely on MIDI portamento CCs; use legato overlap or pitch bend. |

## 2. Enforced Conventions

- **Silent, neutral start:** `create_vital_preset` turns every oscillator, filter and FX off. Enable what the sound needs.
- **Explicit sources:** every enabled oscillator gets a wavetable in the same call (built-in name or custom `{"name", "frames"}` spec). At least one oscillator or `sample_on` must be active.
- **Macros:** `macro1`..`macro4` carry free, non-empty names (`macro_names`; defaults `Energy`, `Motion`, `Character`, `Texture`), each with an active `macro_control_N` modulation, all resting at `0.0`.
- **No silent routing:** an enabled oscillator routed to `0`/`1`/`2` needs that filter on. Destinations `3` (Effects), `4` (Direct Out) and `5..13` (single FX) are all valid.
- **Metadata:** `author = "Valongo Audio"`, no third-party brand names, one-line `comments`.

## 3. Role Mix Hygiene & CPU Budget

| Role | Functional rule (validated) | Defaults the role adds (overridable) | Unison budget (sum of enabled oscs) |
|---|---|---|---:|
| `bass` | `osc_N_stereo_spread <= 0.35` when unison > 1 and transpose <= 0; reverb `pre_low_cutoff >= 45`, delay `filter_cutoff >= 55` when on | `polyphony 1`, `legato 1`, `velocity_track 0.3` | `16` |
| `melody` | — | `polyphony 1`, `legato 1`, EQ high-pass `40` (~82 Hz) | `16` |
| `arpeggio` | — | `polyphony 8`, EQ high-pass `42` (~92 Hz) | `12` |
| `chords` | `polyphony >= 4` | `polyphony 16`, EQ high-pass `45` (~110 Hz) | `8` |
| `pad` | `polyphony >= 4` | `polyphony 16`, EQ high-pass `46` (~117 Hz) | `10` |

All roles: `oversampling <= 1`. Neutral `volume = 6400` (0 dB); level is set by the sound designer against §4.

## 4. Real Audio Validation Pass Criteria (`validate_audio`)

1. **Health:** active RMS in `[-18.0, -9.0] dBFS` (`[-24.0, -10.0]` for `chords`/`pad`, heard stacked), `peak < 0.98`, non-silent (`> -40 dBFS`).
2. **Velocity (`v = 60` vs `v = 115`), `CC 1` (`0` vs `127`) and `CC 74` (`0` vs `127`):** each must change the sound audibly — any of centroid `>= 5%`, `|Δ > 1 kHz| >= 1.0 dB`, level `>= 1.5 dB`, stereo `>= 0.03`, tail `>= 1.5 dB`, or pitch drift `>= 8 cents` — with `peak < 0.98`.
3. **Role checks:** 4-note chord at `v = 120` non-silent and `peak < 0.98` (`chords`/`pad`); `< 120 Hz` `S / (M + S) < 0.20` (`bass`).
