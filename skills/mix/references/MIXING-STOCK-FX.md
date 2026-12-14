# Pazo Mixing Reference (Gain Staging & Portable `.dawproject` FX)

## 1. Exact `insert_fx` JSON Schema

Every track supports `"insert_fx": [ ... ]` (placed directly after the instrument inside `<Devices>`). Each device uses a portable `.dawproject` v1.0 XML processor tag mapped by the target DAW to its native stock device:

### `eq` (`<Equalizer>`)
```json
{
  "type": "eq",
  "name": "Track EQ",
  "enabled": true,
  "input_gain_db": 0.0,
  "output_gain_db": 0.0,
  "bands": [
    { "type": "highPass", "freq": 120.0, "q": 0.707, "order": 2 },
    { "type": "bell", "freq": 320.0, "gain_db": -2.0, "q": 1.3 },
    { "type": "highShelf", "freq": 7500.0, "gain_db": 1.0, "q": 0.707 }
  ]
}
```
- Band `type`: `highPass` (`hpf`), `lowPass` (`lpf`), `bandPass`, `lowShelf`, `highShelf`, `bell`, `notch`.
- `freq`: `20..20000` Hz; `gain_db`: `-24..24` dB; `q`: `0.1..16.0`; `order`: `1..8` (`2` = 12 dB/oct, `4` = 24 dB/oct).

### `compressor` (`<Compressor>`)
```json
{
  "type": "compressor",
  "name": "Track Compressor",
  "enabled": true,
  "threshold_db": -15.0,
  "ratio": 3.0,
  "attack_ms": 18.0,
  "release_ms": 110.0,
  "input_gain_db": 0.0,
  "output_gain_db": 1.0,
  "auto_makeup": false
}
```
- `ratio`: musical ratio `R:1` (`1.0..100.0`; Pazo converts automatically to the target DAW's scale).
- `attack_ms`: `0.2..200.0` ms; `release_ms`: `10.0..2000.0` ms; `threshold_db`: `-60..0` dB.
- Prefer `auto_makeup: false` + explicit `output_gain_db` so gain staging stays predictable.

### `gate` (`<NoiseGate>`) & `limiter` (`<Limiter>`)
```json
{ "type": "gate", "name": "Gate", "threshold_db": -42.0, "range_db": -36.0, "attack_ms": 1.0, "release_ms": 55.0 }
{ "type": "limiter", "name": "Peak Limiter", "ceiling_db": -3.0, "input_gain_db": 0.0, "release_ms": 80.0 }
```

## 2. Pazo Instrument Output Calibration & Headroom

Use these real Pazo instrument output levels when setting `volume_db`:
- **Vital & Surge XT presets** (Casal ↔ synth v1 compliant): calibrated around **`-14..-12 dBFS` RMS**.
- **Reza drum kits**: peak cleanly **below `-0.5 dBFS`**.
- **Pre-master target:** Aim for roughly **`-6 dBFS` combined peak** on the Master bus before any mastering device.

Scale track faders from the **musical hierarchy of the style**, not a fixed genre template:
- In rhythm-forward styles, drums and bass anchor the top of the balance while harmonic/ambient layers sit further back.
- In melody-, harmony-, or ensemble-led styles (e.g. orchestral, acoustic, jazz, ambient, ballad), leads, strings, or keys may sit in front while percussion plays a supporting role (or is absent altogether).
- When many simultaneous polyphonic tracks play together, pull individual faders down proportionally so the summed bus maintains headroom.

## 3. Genre-Agnostic Mixing Principles

Apply engineering principles to the **actual instruments present** rather than copying fixed genre recipes:

1. **Context-dependent frequency separation (`eq`):**
   - Only high-pass or carve a track when it actually competes with another instrument occupying that band.
   - If a bass and kick anchor the sub/low register, gently clearing sub/low-mid buildup on upper harmonic layers prevents mud; if there is **no** bass/kick (or a piano/cello/pad carries the low foundation), preserve its natural low-end weight.
   - Prefer gentle subtractive cuts (`-1.5..-3.0 dB`) to unmask competing mid/presence bands before boosting.
2. **Stereo placement (`pan`):**
   - Keep foundational sub/low-frequency energy near center (`pan: 0.50`) for mono translation and low-end stability.
   - Stage mid and high instruments left/right (`0.0` = hard L, `0.5` = center, `1.0` = hard R) in a way that fits the aesthetic — wide counter-balanced synth layers, ensemble seating, intimate narrow stereo, or asymmetric focus.
3. **Purposeful dynamics (`compressor`, `gate`, `limiter`):**
   - Add compression only where a track needs transient control, sustain evenness, or cohesion — never out of habit.
   - Match attack/release to the instrument's envelope: slower attacks preserve percussive snap and pluck definition; gentler ratios or no compression preserve acoustic/orchestral expression.
4. **Depth via balance & instrument ambience:**
   - Build front-to-back depth using relative level, gentle high-frequency softening on background layers, and Reza/Vital/Surge XT's internal room/reverb/delay controls (`CC 74` Space lane) rather than over-EQing every channel.
