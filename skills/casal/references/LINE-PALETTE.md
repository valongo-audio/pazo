# Casal Line & Harmony Palette

Casal is a full polyrhythmic sequencer: 17 lanes per pattern with their own lengths, rates, directions and rotations, per-track harmony, voicings, strums, passing chords and live X/Y. Use that range on purpose. Pick ideas below that fit the brief, combine them, or go beyond them; never default to the same line shape for every song. Schema details are in `SONG-SCHEMA.md` and `BLOCKS-AND-STYLES.md`.

## 1. Harmony Ideas (Beyond the Four-Chord Loop)

Degrees are 0-based scale degrees (`0` = I/i … `6` = VII). `quality: "auto"` keeps the chord diatonic; set a quality to borrow (a major `V` in minor, a `sus4` before resolving).

| Idea | Cells (degree / quality) | Fits | Notes |
|---|---|---|---|
| Two-chord modal vamp | Dorian `0 m7`, `3 7` | funk, house, jazz-funk | the major IV is the Dorian colour |
| Phrygian tension | Phrygian `0 min`, `1 maj` | techno, metal, flamenco, dark trap | half-step pull between i and bII |
| Mixolydian rock | Mixolydian `0 maj`, `6 maj`, `3 maj` | rock, anthemic pop, country | bVII instead of V |
| Descending lament | Harmonic minor `0 min`, `6 maj`, `5 maj`, `4 maj` | flamenco, cinematic, latin, metal | Andalusian cadence |
| Jazz turnaround | Major `5 m7`, `1 m7`, `4 7`, `0 maj7` | jazz, neo-soul, lounge | add `Rootless ninth` voicing |
| Pedal point | any changes over a bass track with `ownHarmony: true` and a static root | techno, ambient, post-rock | tension without new chords |
| Parallel shape | `harmonize: "fixedShape"`, `shape: "m9"` or `"m11"`, moving degrees | dub techno, deep house, ambient | same chord quality slides with the root |
| Suspended ambiguity | `sus2` / `sus4` / `7sus4` on the strong chords | ambient, trance, post-rock | resolve only in the climax |
| Minor-major lift | verse in Natural minor, chorus with per-part `key` in the relative major or up a whole step | pop, EDM, rock | per-part `key` modulates without new files |
| 12-bar blues | `0 7` (4 bars), `3 7` (2), `0 7` (2), `4 7` (1), `3 7` (1), `0 7` (1), `4 7` (1) via cell `steps` | blues, rock'n'roll, soul | the 12-bar cycle needs 12- or 24-bar sections |
| Static drone | one cell, `stepsPerChord: 64`, movement from voicing, `octave` and CC lanes | minimal, ambient, drone | the line, not the harmony, carries the song |

Change harmonic colour at least once per song when the genre allows: a new progression for the chorus, a pedal under the break, passing chords at high `y` (`passingFrom`), a suspension before the drop, or a modulation for the last chorus. Offer `alternatives` (up to 8 progression IDs) so the musician can swap progressions live.

## 2. Rhythm Tools

- `rate`: `1/4`, `1/8`, `1/16`, `1/32` and triplets `1/8T`, `1/16T` (triplet arps over straight drums create pull).
- Polymeter: a `gate` of 16 with a `pitchA` of 3, 5 or 7 steps (or `velocity` of 12) makes a line that re-phrases itself every bar.
- `direction` (`forward`, `reverse`, `pingpong`, `random`) and `rotate` (`-31..31`) re-order a lane without rewriting it; mod-lane `rate` (`/4`, `/2`, `x2`, `x4`) slows or speeds a lane against the gate.
- `ratchet` (`2–4`) for rolls and bounces; `chance` and `probAB` for living variation; `offset` for push and lay-back; pattern `swing` for shuffle.
- `slide` (mono only) for acid and legato leads; `bend` (±2 st) for scoops and falls; `length` lane for staccato vs legato contrast.

- A lane loops inside its part (32 steps = 2 bars at `1/16`): a stop, pickup or hit meant to happen once goes in its own part.

## 3. Line Archetypes by Role

Each archetype names the lanes that make it. Mix them across sections (an off-beat bass in the verse, a syncopated one in the chorus).

### Bass

- **Root pulse:** `1/8`, `pitchA: "chord"` root, velocity arc; grounded pop/rock.
- **Octave bounce:** `octave` lane `[1,2]`, or with triads `pitchA` `[0,0,3,0]` (on a triad, chord index 3 is the root an octave up); disco, synth-pop.
- **Off-beat:** gate only on off-eighths, short `length` (30–45); house, garage.
- **Tresillo / 3-3-2:** 16-step gate `1001001000100000`; reggaeton, afro, trap, funk.
- **Acid:** `1/16`, `slide` on 2–4 steps, `probAB` to an octave or the fifth, convex velocity accents (`105–120`), `cc1` sweep; acid, electro.
- **Walking:** `1/4` or `1/8`, `pitchA: "scale"` steps toward the next chord root, `passing` from below; jazz, swing, blues.
- **Sub pedal:** long `hold` on the root over changing chords (`ownHarmony: true`), ghost `ratchet` notes at low velocity; techno, dubstep, cinematic.
- **One-drop space:** rests on the downbeat, notes on beats 2–4 with long `length`; reggae, dub.
- **Slap and ghost:** `1/16`, ghosts at velocity 40–60 with `length` 20–30, octave pops; funk, disco.
- **Arpeggiated bass:** chord indices `0-1-2-1` at `1/16`; italo, synthwave, EBM.

### Chords

- **Bloom pad:** whole-chord holds, `Pad bloom` strum, slow `cc2` rise.
- **Off-beat stabs:** gate on off-eighths, `length` 25–40; house, ska, reggae skank (with `Fast up` strum).
- **3-over-4 comp:** 12-step gate over 16-step parts (or `1/8T`) so accents cycle; deep house, afro house, UK garage.
- **Strummed guitar:** `Guitar down-stroke` / `Alternate` strums, `Guitar barre` voicing, 8th or 16th gate with weights for ghost strums.
- **Rootless jazz comp:** `Rootless ninth` or `Shell` voicing, syncopated short hits, `passing` with `Secondary dominant`.
- **Gated trance:** 16th gate, `chance` 70–90 on weak steps, `cc1` swelling into the drop.
- **Broken piano:** `voice.mode: "chord"` with `Piano roll` strum and varied `length`; ballads, neo-soul.
- **Dub chord:** single short stab per bar on the off-beat with `fixedShape` m7/m9; pair with a long delay in the synth.

### Arp

- **Up / down / pingpong:** chord indices `0,1,2,3` with `direction` `forward`, `reverse` or `pingpong`.
- **Polymetric arp:** 16-step gate, `pitchA` of 3, 5 or 7 steps, `octave` lane of 2 steps at `/2`.
- **Random sparkle:** `direction: "random"` on `pitchA`, `probAB` to a high chord tone, low `chance` on off-steps.
- **Triplet roll:** `1/16T` over straight drums, `ratchet` on the last step of the bar.
- **Scale run:** `pitchA: "scale"` stepwise runs that restart each chord; trance, game music.

### Melody / Lead

- **Motif and answer:** two `variants` (Reroll) or `probAB` between a motif and its answer; keep 60–70 % repetition so the hook sticks.
- **Long-note lead:** few notes, long `length`, `bend` scoops into strong beats, `cc1` vibrato swell.
- **Pentatonic riff:** `Minor pentatonic` or `Blues` scale degrees at `1/16`, slides between neighbours; rock, funk, blues.
- **Call and response:** melody rests while the arp or chords answer, alternating every 2 bars.
- **Counter-line:** `ownHarmony: true` track with its own `chord` lane moving against the shared harmony.

### Pad

- **Slow swell:** whole-bar `hold`, `cc1` at `/4` over 8 bars, `cc2` polymetric (7 or 12 steps).
- **Pulsing pad:** 8th gate with high weights only on downbeats so X adds the pulse.
- **Register drift:** `octave` lane changing per section (Macro), `Open` or `Spread` voicings.

## 4. Styles With Real X / Y Travel

- Weights in at least three tiers: `100` anchors (the line still makes sense alone), `75–90` secondary hits, `35–65` ornaments. Almost every style needs all three.
- Give 2–4 `variants` that share the anchors and differ in ornaments, register or rhythm, so Reroll gives musically related options.
- Y should change more than loudness: use `probB` to bring in alternate notes, `passingFrom` to add passing chords, and velocity ranges that let accents open the synth's velocity mapping.
- Drive repeated parts from recipes whose `x` / `y` follow the session's dynamics plan; the quietest and peak sections of a track differ by at least 30 in `x`.
