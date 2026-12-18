# Reza Kit Palette

Reza is a 16-voice drum synthesizer with 5 engines that can be mixed per voice, a SCULPT layer (color, filter, snap, exciter), per-voice gear and channel strip, and a master bus with drive modes, room and Kit Key. A kit is a sound-design decision, not a default. Exact attributes are in `KIT-AND-VOICE-SCHEMA.md`.

## 1. Reuse or Create

- **Reuse** an installed kit (`list_catalog(category="reza_kits")`) when it already matches the genre's machine idiom, drums are a supporting role, and it was not used in a recent session.
- **Customize** an installed kit (copy, then change engines, tuning, SCULPT and master) when it is close but the brief asks for a different character.
- **Create** when drums are a hero element, the aesthetic is unusual (industrial, organic, lo-fi, cinematic, hybrid), or the groove needs voices the installed kits lack (tuned toms, conga, cowbell, layered kicks).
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

Mix engines inside one kit: a CLUB kick A with a WARM kick B layered under drops, a PCM snare with a CLUB clap, SNAP hats over REZA percussion.

## 3. Character Recipes

| Character | Engines | SCULPT and gear | Master |
|---|---|---|---|
| Clean club | CLUB kick/clap/hats, WARM kick B | `snap` 15–30 on kick | `glue` 20–35, `room_duck` 20–50 |
| Distorted trap / drill | WARM long kick B tuned to key, CLUB hats with rolls | kick `drive` 40–70, `Sub` color | `Crunch`, `boom` 10–25 |
| Industrial / EBM | CLUB + REZA | `Metal` or `Bits` color, high `drive`, `excite` 30–60 | `Hard` drive mode, short room |
| Lo-fi / dusty | SNAP + PCM | `Bits` color 20–40, LP `filter` on hats, `snap` low | `tilt` negative, `humanize` 40–60 |
| Organic / acoustic-ish | REZA body kick and toms, CLUB snare | `gear_body_noise` up on snare, LP sculpt on toms | `snare_buzz` 15–30, `room_size` 40–55, `humanize` 35–55 |
| Dub / roomy | WARM kick, REZA toms tuned to chord tones | long tom decays | `room_size` 60–85, `room_return` 40–60, `damp` high |
| Minimal / micro | SNAP + REZA clicks | short decays, `snap` 40–70 for clicky transients | `transients` positive, dry |
| Electro / zap | WARM + REZA `Rise` | `snap` 55–90 (electro zap range) | `Crunch`, tight room |
| Cinematic | REZA low toms, CLUB crash | `Fold` color on toms, long decays | `boom` 20–40, big room |
| Afro / latin | WARM conga and cowbell, PCM rim, REZA shaker | tune `perc` and `cowbell` to chord tones | warm room, `humanize` 30–50 |

## 4. Use the Whole Kit

- All 16 slots are playable from Trado: `kick_sub` (Kick B), `snare_alt` (Snare B), `rim`, `perc` (Conga), `cowbell`, `shaker`, three toms, ride and crash. Design the voices the groove will use, and leave the rest musical, never silent junk.
- Tonal slots follow `kit_key`: offset `tune` on toms, conga, cowbell and rim to chord tones (`+3`/`+4`, `+5`, `+7`, `+10` semitones) so fills and percussion sound in key.
- Give Kick A and Kick B, and Snare A and Snare B, clearly different jobs (main vs layer, accent vs ghost), so Trado's Y and role swaps change the sound, not just the level.
