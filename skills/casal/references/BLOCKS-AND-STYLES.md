# Casal Chord Qualities, Inline Blocks & Embedded Styles Reference

## 1. The 22 Factory Chord Qualities (Valid `quality` / `shape` IDs)

These are the **only** built-in IDs a `.casalsong` may reference directly:

| Category | IDs |
|---|---|
| Triads & suspended | `maj`, `min`, `dim`, `aug`, `sus2`, `sus4`, `power` |
| Sixths & sevenths | `6`, `m6`, `7`, `maj7`, `m7`, `mmaj7`, `m7b5`, `dim7`, `7sus4` |
| Extensions | `add9`, `madd9`, `9`, `maj9`, `m9`, `m11` |

Custom chord qualities (optional, top-level `"qualities"` array):
```json
{ "id": "maj13", "name": "Major thirteenth", "suffix": "maj13", "intervals": [0, 4, 7, 11, 14, 21] }
```
(`intervals`: 2–8 ascending semitones starting at `0`, max `36`.)

## 2. Copy-Ready Inline `voicing` Blocks

Always embed the full object inside `pattern.voice.voicing` or `style.voicing` (never a string ID):

- `{"name": "Triad", "indices": [0, 1, 2]}`
- `{"name": "Closed", "indices": [0, 1, 2, 3]}`
- `{"name": "Drop 2", "indices": [-2, 0, 1, 3]}`
- `{"name": "Drop 3", "indices": [-3, 0, 2, 3]}`
- `{"name": "Drop 2 and 4", "indices": [-4, -2, 1, 3]}`
- `{"name": "Open", "indices": [0, 2, 4, 6]}`
- `{"name": "Open triad", "indices": [0, 2, 4]}`
- `{"name": "Power (root, fifth, octave)", "indices": [0, 2, 3]}`
- `{"name": "Spread", "indices": [-3, 0, 2, 4, 5]}`
- `{"name": "Shell (root and top)", "indices": [0, 3]}`
- `{"name": "Root and fifth", "indices": [0, 2]}`
- `{"name": "Bass and triad", "indices": [-3, 1, 2, 3]}`
- `{"name": "Rootless / first inversion", "indices": [1, 2, 3]}`
- `{"name": "Rootless ninth (3-5-7-9)", "indices": [1, 2, 3, 4]}`
- `{"name": "Second inversion", "indices": [2, 3, 4]}`
- `{"name": "Guitar barre (six strings)", "indices": [0, 2, 3, 4, 5, 6]}`

## 3. Copy-Ready Inline `strum` Blocks

Embed inside `pattern.voice.strum` or `style.strum` (or `"none"` to disable):
- `order`: `"up"` (lowest note first), `"down"` (highest first), `"alternate"`, `"random"`.
- `offsetsMs`: up to 8 delays (`0..250` ms); `velocity`: up to 8 offsets (`-64..64`).

- `{"name": "Human, tight", "order": "random", "offsetsMs": [0, 3, 6, 9, 12, 15, 18, 21], "velocity": [2, 1, 0, -1, -1, 0, 1, 2]}`
- `{"name": "Piano roll (soft, bass first)", "order": "up", "offsetsMs": [0, 12, 24, 36, 48, 60, 72, 84], "velocity": [-4, -2, 0, 2, 3, 4, 5, 6]}`
- `{"name": "Guitar down-stroke, natural", "order": "up", "offsetsMs": [0, 12, 22, 30, 36, 40, 43, 45], "velocity": [8, 5, 3, 1, 0, -1, -2, -2]}`
- `{"name": "Alternate (bass first on beat)", "order": "alternate", "offsetsMs": [0, 14, 28, 42, 56, 70, 84, 98], "velocity": [6, 3, 0, 0, 0, 0, 0, 0]}`
- `{"name": "Fast up (bass first)", "order": "up", "offsetsMs": [0, 8, 16, 24, 32, 40, 48, 56], "velocity": [-8, -4, 0, 2, 4, 6, 8, 8]}`
- `{"name": "Slow down (top first)", "order": "down", "offsetsMs": [0, 30, 60, 90, 120, 150, 180, 210], "velocity": [10, 6, 3, 0, 0, 0, 0, 0]}`
- `{"name": "Pad bloom (slow swell)", "order": "up", "offsetsMs": [0, 100, 200, 250, 250, 250, 250, 250], "velocity": [-10, -6, -2, 2, 6, 10, 14, 18]}`
- `{"name": "Harp (bass first)", "order": "up", "offsetsMs": [0, 55, 110, 165, 220, 250, 250, 250], "velocity": [0, 0, 0, 0, 0, 0, 0, 0]}`

## 4. Copy-Ready Inline `passing` Blocks

Played in the final `steps` (`1..8`) before the next chord, shifted from the next chord by **either** `degrees` (`-12..12`) **or** `semitones` (`-12..12`) — never both:

- `{"name": "Secondary dominant", "steps": 1, "semitones": 7, "quality": "7", "chance": 100}`
- `{"name": "Dominant pickup (sometimes)", "steps": 2, "semitones": 7, "quality": "7", "chance": 50}`
- `{"name": "Chromatic from above", "steps": 1, "semitones": 1, "quality": "same", "chance": 100}`
- `{"name": "Chromatic from below", "steps": 1, "semitones": -1, "quality": "same", "chance": 100}`
- `{"name": "Diatonic from below", "steps": 1, "degrees": -1, "quality": "auto", "chance": 100}`
- `{"name": "Suspension before chord", "steps": 1, "semitones": 0, "quality": "sus4", "chance": 100}`
- `{"name": "Backdoor dominant (bVII7)", "steps": 2, "semitones": -2, "quality": "7", "chance": 60}`

## 5. Embedded Track Styles (`track.styles[]`)

Author **1–2 embedded styles per active track** so sections stay compact and the user gets live **X/Y pad** (`x`: Simple ↔ Complex, `y`: Soft ↔ Hard) and **Reroll** (`seed` picks among `variants`; see `SONG-SCHEMA.md` §6 for a complete multi-track example):

- **XOR:** Define **either** `lanes` (single pattern) **or** `variants` (`1..16` pattern objects chosen by `recipe.seed`), never both.
- **`gate.weights` (`0..100`):** Controls **X (Simple ↔ Complex)** — step plays when `weight + x >= 100` (`100` = fixed anchor; tied `hold` steps move together). Use `100` anchors, `75..90` secondary hits, `35..65` ornaments.
- **Y (Soft ↔ Hard):** Scales `velocity` (`0.5×`–`1.5×`), nudges weak `pitchA` notes, scales `probAB` via `probB: [lo, hi]`, and enables `passing` when `y >= passingFrom` (default `50`).
- **Preserve register & CCs:** Moving X/Y turns off optional lanes absent from the style while keeping `ccNumbers` and `registerLow`/`registerHigh`. Put `octave` and baseline `cc1`/`cc2` (without `on`/`controller`) in the style, and set the profile's controllers on each active recipe pattern (`"lanes": {"cc1": {"controller": 1}, "cc2": {"controller": 74}}` for Vital and Surge XT; SKILL.md rule 6), plus optional sweep overrides.
- **Metadata:** `tags` ≤ 8 lowercase `[a-z0-9-]` words (`1..24` chars); `description` ≤ 300 chars; `energy` `1..5`; `kind` in `chords|arpeggio|bass|melody|pad`. Never put `key`, `scale`, `progressions`, `figures`, or `chord` in a style.
- **Character tags:** the browser files a style under *Character* only by its `tags`: include one of these (label word/word): Sustained sustain/sustained; Stabs stabs/chops; Offbeat offbeat/skank; Syncopated syncopated/anticipation; Driving driving/pulse; Sparse sparse/space; Busy sixteenths/fast; Rolling rolling/roll; Swing swing/shuffle; Triplets triplets/triplet; Polyrhythm polyrhythm/three-over-four; Picked pick/picked; Walking walking/root-fifth; Riff riff/hook; Repeated repeated/hypnotic; Octaves octave/octaves; Waltz waltz/three-four; Soft soft/gentle; Warm warm/round; Bright bright/shimmer; Dark dark/minor; Heavy heavy/power; Epic epic/anthem; Evolving evolving/delay.
