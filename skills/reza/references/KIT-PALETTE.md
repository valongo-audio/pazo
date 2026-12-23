# Reza Kit Palette

Reza is a 16-voice drum synthesizer with 5 engines that can be mixed per voice, a SCULPT layer (color, filter, snap, exciter), per-voice gear and channel strip, and a master bus with drive modes, room and Kit Key. Exact attributes are in `KIT-AND-VOICE-SCHEMA.md`.

## 1. Reuse or Create

- **Reuse** an installed kit (`list_catalog(category="reza_kits")`) as it is.
- **Customize** a copy: change engines, tuning, SCULPT and master.
- **Create** a kit from scratch.
- Say which and why.

## 2. Engines by Target Sound

| Engine (`model`) | Reach for it when you want | Strong voices | Shape it with |
|---|---|---|---|
| `0` CLUB | club punch, bright crack, metallic air | tight kick, clap, snare, hats, ride, crash | `punch` and `gear_pitch_depth` for the kick click; `sculpt_snap` for attack |
| `1` WARM | deep boom, soft round body, electro snap | long tuned kick, snappy snare, 4-burst clap, cowbell, square-bank hats | long `decay` on Kick B as a tuned sub; `drive` + master `Crunch` for distorted trap kicks |
| `2` PCM | dry 8-bit PCM crack, 80s character | snare, clap, toms, cowbell, cymbals | `tune` shifts the sample clock; `decay` shapes the VCA |
| `3` SNAP | lean, tight, high-tuned, minimal (the WARM circuits, higher and shorter) | lean kick, crisp hats and cymbals | short decays, high `tone`; pairs with Bits color for lo-fi |
| `4` REZA | anything the classic engines cannot: tonal and designed drums | sine/tri/saw body kicks and toms, zaps, rising FX, noise snares, tuned noise percussion | `syn_wave`, `syn_mod` (`Drop`, `Rise`, `Sine`, `Random`), `syn_noise_filter` + `syn_noise_reso`, `syn_noise_gate` |

REZA ideas: a sine-body kick with long `Drop` for a clean sub; a `Rise` zap on `rim` for electro and trap FX; `Random` mod with gated BP noise for glitch percussion; a saw-body tom with high resonance noise for tribal drums; BP noise with high `syn_noise_reso` tuned to the key as a pitched shaker or wood block.

Engines mix freely per voice inside one kit.

## 3. The Whole Kit

- All 16 slots are playable from Trado: `kick_sub` (Kick B), `snare_alt` (Snare B), `rim`, `perc` (Conga), `cowbell`, `shaker`, three toms, ride and crash.
- `validate_audio` fails a kit with a silent unmuted voice: give every slot a sound or mute it.
- Tonal slots follow the Kit Key: a `tune` offset on toms, conga, cowbell or rim puts them on chord tones (`+3`/`+4`, `+5`, `+7`, `+10` semitones).
