# Casal Techniques

How musical ideas map to Casal's lanes. The ideas are yours; this lists the means. Schema details are in `SONG-SCHEMA.md` and `BLOCKS-AND-STYLES.md`.

## 1. Harmony

- Degrees are 0-based (`0` = I/i … `6` = VII). `quality: "auto"` keeps a chord diatonic; set a quality to borrow (a major `V` in minor, a `sus4`), including from the `chromatic` scale.
- Cell `steps` give chords different lengths (a 12-bar form). Where a section enters its cycle: `SKILL.md` rule 4.
- `ownHarmony: true` gives a track its own `chord` lane: a pedal under moving chords, or a counter-line.
- `harmonize: "fixedShape"` with a `shape` (`"m9"`, `"m11"`…) slides one chord shape with the root.
- A per-part `key` modulates without a new file.
- `passing` with `passingFrom` adds passing chords as Y rises; `alternatives` (up to 8 progression IDs) lets the musician swap progressions live.
- On a triad, chord index `3` is the root an octave up.

## 2. Rhythm and Phrasing

- `rate`: `1/4`, `1/8`, `1/16`, `1/32`, triplets `1/8T`, `1/16T`.
- Lanes have their own lengths (1–32 steps): a 16-step `gate` against a 3-, 5- or 7-step `pitchA` re-phrases itself every bar.
- `direction` (`forward`, `reverse`, `pingpong`, `random`) and `rotate` (`-31..31`) re-order a lane; a mod-lane `rate` (`/4`, `/2`, `x2`, `x4`) runs it slower or faster than the gate.
- `ratchet` (up to `8`) repeats a step; `chance` and `probAB` vary it; `offset` pushes or lays back; pattern `swing` shuffles.
- `velocity`, `length` and `octave` lanes shape a line per step.
- `slide` (mono only) glides; `bend` scoops and falls. In chord voice, the `pitchA` lane picks the inversion.
- `cc1..cc3` lanes send the controllers the synth profile names (`SKILL.md` rule 6).
- A lane loops inside its part (32 steps = 2 bars at `1/16`): a stop, pickup or hit meant to happen once goes in its own part.

## 3. How X and Y Work

- X (Simple ↔ Complex): a step plays when `gate.weights + x >= 100`. A style whose weights are all `100` does not change with X.
- Y (Soft ↔ Hard): scales `velocity` (`0.5×`–`1.5×`), changes some weak `pitchA` notes, scales `probAB` via `probB`, and enables `passing` from `passingFrom`.
- `variants` are what Reroll picks from with `seed`; variants that share their anchors stay related.
- Recipes set `x`, `y` and `seed` per part.
