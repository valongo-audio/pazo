# Pazo Mastering Reference (Portable `.dawproject` Master Bus)

## 1. Exact `master` JSON Schema in `session.pazo.json`

`master.devices` accepts any ordered subset of `.dawproject` v1.0 portable stock DSP devices (`eq`, `compressor`, `limiter`, `gate`), which the target DAW maps to its own native stock processors on load:

```json
"master": {
  "volume_db": 0.0,
  "pan": 0.5,
  "mute": false,
  "devices": [
    {
      "type": "eq",
      "name": "Master EQ",
      "bands": [
        { "type": "highPass", "freq": 28.0, "q": 0.707, "order": 2 },
        { "type": "bell", "freq": 280.0, "gain_db": -0.8, "q": 0.9 },
        { "type": "highShelf", "freq": 10000.0, "gain_db": 0.8, "q": 0.707 }
      ]
    },
    {
      "type": "compressor",
      "name": "Master Glue",
      "threshold_db": -14.0,
      "ratio": 2.0,
      "attack_ms": 25.0,
      "release_ms": 180.0,
      "output_gain_db": 0.5,
      "auto_makeup": false
    },
    {
      "type": "limiter",
      "name": "Master Limiter",
      "ceiling_db": -1.0,
      "input_gain_db": 1.5,
      "release_ms": 140.0
    }
  ]
}
```

Parameter ranges & units:
- **`eq`**: `bands[].type` in `highPass`, `lowPass`, `bandPass`, `lowShelf`, `highShelf`, `bell`, `notch`; `freq`: `20..20000` Hz; `gain_db`: `-24..24` dB; `q`: `0.1..16.0`; `order`: `1..8`; optional `input_gain_db` / `output_gain_db`.
- **`compressor`**: `threshold_db`: `-60..0` dB; `ratio`: musical `R:1` (`1.0..100.0`; Pazo handles unit conversion); `attack_ms`: `0.2..200.0`; `release_ms`: `10..2000.0`; `input_gain_db` / `output_gain_db`: `-20..20`; prefer `auto_makeup: false` for predictable headroom.
- **`limiter`**: `ceiling_db`: `-36..0` dB; `input_gain_db`: `-36..36` dB; `release_ms`: `10..10000.0`.

## 2. Genre-Agnostic Mastering Principles

Do NOT force a single template onto every genre. Derive chain depth and parameter choices from the actual musical style, instrumentation, dynamic range, and user brief:

1. **Choose the appropriate chain depth:**
   - **None (`devices: []`):** Best when the user intends to master externally or with third-party plugins (e.g. multiband, analog emulation, specialized limiters).
   - **Safety limiter only (`[limiter]`):** Transparent peak ceiling (`input_gain_db: 0.0`, `ceiling_db: -1.0`) when preserving raw mix dynamics matters most.
   - **EQ + Limiter (`[eq, limiter]`):** Preserves wide macro-dynamics (e.g. orchestral, acoustic, ambient, jazz, experimental) while gently shaping tonal tilt and protecting the output ceiling.
   - **EQ + Bus Compressor + Limiter (`[eq, compressor, limiter]`):** Useful when the genre benefits from subtle stereo bus cohesion and controlled loudness.
2. **Master EQ (gentle, broad shaping):**
   - Use wide Qs and small moves (typically within `±2.0 dB`). If a specific instrument sounds muddy or harsh, fix it on that track in `mix` rather than carving deeply on the master bus.
   - A gentle subsonic `highPass` (`20–32 Hz`, order 2) removes inaudible DC/rumble only when low-end instruments could accumulate subsonic buildup; avoid steep or high cutoffs that thin deep bass or pipe-organ/cinematic lows.
3. **Bus Compression (only when the style benefits from glue):**
   - Low ratios (`~1.4..2.2:1`) with slower attack (`20–40 ms`) let drum/plucked transients pass cleanly while gluing sustain together; adjust release to breathe naturally with the track's tempo and groove.
   - Skip bus compression altogether when the arrangement relies on dramatic quiet-to-loud swings or delicate acoustic nuance.
4. **Limiting (conservative starting drive):**
   - Keep `limiter` last with `ceiling_db <= -0.3` (default `-1.0 dB` for inter-sample peak safety).
   - Keep `input_gain_db` modest (`0.0..2.5 dB`) so the mix never arrives crushed; the user can fine-tune final loudness against real DAW meters.

## 3. Safety Checks Before Handoff

1. `master.volume_db` is `0.0` (unity).
2. If a `limiter` is present, it is the **last** device in `master.devices` with `ceiling_db <= -0.3` (default `-1.0`).
3. No redundant flat/zero devices were added just to fill a template.
4. Remind the user to check the master meters in their DAW on playback and adjust gain reduction and final loudness to taste.
