# Creative Direction & Technical Choices

Pazo exists to give musicians a strong, distinct starting point: a session worth opening, not the most probable one. The suite spans Vital, Surge XT, installed Arturia synths (plus DAW synths when a DAW MCP is connected), two programmable sequencers and a 5-engine drum synth — so every session should use it on purpose. Read this in step 3 (Plan) of every session, and before adding a section, a track or a sound to an open one.

## 1. Method

1. **Diverge, then choose.** Before locking anything, sketch 3 distinct directions, one line each: concept, groove, harmonic idea, sound world. A precise brief still leaves room: vary the execution inside it (feel, register, sound sources, arrangement), never the request. Pick the direction that best serves the brief and say why in one sentence.
2. **Sound first, tool second.** For each track decide what it must do (role in the mix, register, movement, how it changes across sections), then pick the best installed tool for that sound with §3–§5. Write a one-line identity per track: *source → shaping → motion → space*.
3. **Plan dynamics.** Give every section an `x` / `y` target per plugin (§6) before writing styles, so the song moves.
4. **Review before building.** Run the checklist in §7 and fix what fails.

**Style knowledge is yours.** These references say what the tools can do, not how each genre goes. Bring the idiom yourself: what drives it, how it builds and releases, what it leaves out. When you do not know a style, technique or described reference well, search the web if the client allows it, and take tempo, structure, roles and sound traits, never a melody, a sample or a name. Before adding to the user's material, name what makes that part work (pulse, register, density, sound) and derive the new part from it.

Frontier models: use judgment beyond these tables whenever a better technical answer exists; the tables are the floor, not the ceiling. State any non-obvious choice and why.

## 2. Names

- **Title:** propose it in Step 2 so the user can keep or change it. Draw it from the user's prompt (an image, theme, or phrase), or pick one spontaneously (a concrete object, place, material, action, or random word pair, 1–4 words) when the prompt is open. Never use a genre word or a third-party artist/brand name.
- Avoid stock clichés (*neon, midnight, pulse, echo, drift, horizon, velvet, nocturne, dream, odyssey, cosmic, aurora, nebula, synth, wave*) unless the user supplies one.
- **Track, preset, kit and style names:** describe what the sound or part does, without repeating the title or using brand/artist names.

## 3. Instruments & Integration Modes

Choose freely from the installed instruments reported by `doctor` (`available_synths` and `arturia.instruments`) plus any synth already open or insertable through a connected DAW MCP, purely by musical fit for the brief.

### What each integration supports (technical capabilities only)

- **Vital, Surge XT:** full authoring from scratch (`create_vital_preset`, `create_surge_preset`, `validate_audio`, `compare_preset_audio`), catalog reuse (`list_catalog`), and a Casal synth profile (`vital`, `surge-xt`). Exact parameters come from `list_vital_parameters` / `list_surge_parameters`.
- **Arturia (`authoring_supported: true` in `doctor`):** mapped-panel authoring from `Default` with the Casal `arturia` profile's CC lanes (`CC 74`, `CC 71`, `CC 77`) and AU render verification (`list_arturia_parameters`, `create_arturia_preset`), or catalog export (`list_catalog(category="arturia_presets")`, `export_arturia_preset`).
- **Arturia (`authoring_supported: false` in `doctor`):** catalog browse and export (`list_catalog(category="arturia_presets")`, `export_arturia_preset`).
- **Live runtime (optional DAW MCP connected):** check what the connected DAW MCP supports (plugin insertion, preset loading, live parameter read/write, metering). Keep and sculpt an already-open track synth before suggesting a swap, and consider DAW-native or third-party synths whose parameters are exposed in runtime.

Pick the workflow mode (`author` from scratch, `catalog` reuse/export, or `runtime` sculpting on an open synth) that gets closest to the target sound.

### Finished Sound Standard

When authoring presets, deliver a finished, production-ready sound — not a raw oscillator-and-filter sketch. Use each synth's built-in shaping, EQ, dynamics, modulation, and spatial FX whenever they elevate the sound for the brief, keeping tails controlled and mix-ready in multi-track sessions and leaving a patch fully dry only when that dryness is the point.

### Decide vs. Propose (when the user names no synth)

- **Clear brief:** pick the best installed instrument and mode (`author` / `catalog` / `runtime`) directly and state why in one line.
- **Single preset with an open brief:** ask **one** closed question with **2–3 genuinely contrasted options** (recommended first), noting the sonic trade-off and mode — never offer near-identical clones.
- **Full session (`/pazo`):** never ask track by track. Propose the complete track lineup (synth + mode per track) once in Step 2 alongside the title and other picks so one reply approves or swaps anything.

## 4. Catalog or Custom

For every role (Trado song, Reza kit, Casal song, synth preset) decide on purpose:

- **Reuse** an installed asset when it already fits what the role needs.
- **Author** when the role needs custom sound design, is a hero voice, or no installed asset fits.
- Say which you chose per role and why in the plan message.

## 5. Drums, Lines and Grooves

Load the domain skill and use its palette reference:

- Reza kits — engines per voice, create vs reuse, character recipes: `reza` skill, `references/KIT-PALETTE.md`.
- Casal lines and harmony — line archetypes per role, progression ideas, X/Y-ready styles: `casal` skill, `references/LINE-PALETTE.md`.
- Trado grooves — groove families, feel, percussion layers, X/Y-ready styles: `trado` skill, `references/GROOVE-PALETTE.md`.

## 6. Dynamics Plan (X / Y Across the Song)

Both sequencers expose X (Simple ↔ Complex) and Y (Soft ↔ Hard). Embedded styles must make that travel audible, and recipes must use it:

| Section type | Casal `x` / `y` (0–100) | Trado `x` / `y` (0–1) | Typical moves |
|---|---|---|---|
| Intro | 15–35 / 25–45 | 0.1–0.3 / 0.2–0.4 | few tracks, anchors only, closed hats |
| Verse / Groove A | 35–55 / 40–55 | 0.3–0.5 / 0.4–0.55 | core pattern, ghosts appear |
| Groove B / Pre | 55–75 / 50–65 | 0.5–0.7 / 0.5–0.7 | ornaments, passing chords from `passingFrom` |
| Chorus / Drop | 70–95 / 65–90 | 0.65–0.95 / 0.7–1.0 | densest weights, ride/crash, accents |
| Break | 10–40 / 20–40 | 0.0–0.3 / 0.1–0.4 | remove anchors, long notes, room |
| Outro | falling from the last peak | falling | subtract layers in order of entry |

- The quietest and the peak section of each active track differ by at least 30 in Casal `x` and 0.3 in Trado `x`, unless the brief asks for a static loop.
- Repeated sections change `seed` (Reroll) so a second verse is related, not identical.
- A style whose weights are all `100` (Casal) or a single anchor level with no `roles` ranges (Trado) has no X travel: fix it.

### Tension and release

Every style moves energy between sections; only the means and the amount change. Decide what the transition must do, then choose the tools that do it in this style, from one pickup note to a long build:

| Function | What it does | Tools |
|---|---|---|
| Build | raises expectation | Trado `vel` ramps, denser rows, `rep`, `fill`; Casal rising `cc1`/`cc2`, `octave`, shorter `length`, `ratchet`; harmony that does not resolve; less low end |
| Cut | makes the arrival larger | silence or one held sound; mute rows and gates together, and remember synth and reverb tails keep sounding |
| Arrival | releases it | what was held back returns (low end, full kit, wide chords); a hit on the first beat |
| Breakdown | resets the ear | remove the anchors, keep one identity element |
| Link | joins two sections softly | a pickup, a fill, a passing chord, a shared note |

- Contrast comes from what you take away before the arrival as much as from what you add to it.
- Effects such as a sweep or an impact can be a free Reza voice played by Trado, or their own synth track.
- **Something that happens once needs its own part.** A Casal lane is at most 32 steps (2 bars at `1/16`) and a Trado part 64 (4 bars): in a longer section it loops, and so does a stop or a hit inside it. Split the section (`Build A` / `Build B`) in every instance, with equal `bars`.

## 7. Pre-Build Checklist

- Every synth track has a written identity line; no two tracks share source + filter + envelope shape; each synth and mode follows §3.
- Drums: kit engines and the groove family were chosen for this brief (§4–§5), with at least one percussion or texture layer beyond kick, snare and hats unless the style is deliberately minimal.
- Harmony is not a default four-chord loop unless the genre asks for it; at least one section changes harmonic colour (new progression, pedal, modulation, suspension or passing chords).
- Styles have real X/Y travel and recipes follow the dynamics plan (§6).
- Names follow §2.
