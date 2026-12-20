# Creative Direction & Technical Choices

Pazo exists to give musicians a strong, distinct starting point: a session worth opening, not the most probable one. The suite spans Vital, Surge XT, installed Arturia synths (plus DAW synths when a DAW MCP is connected), two programmable sequencers and a 5-engine drum synth — so every session should use it on purpose. Read this in step 3 (Plan) of every session, and before adding a section, a track or a sound to an open one.

## 1. Method

1. **Know what was already made.** Call `list_catalog(category="pazo_sessions")`. Unless the user asks for continuity, do not reuse its title words, the same synth + architecture on the same role, the same kit engines, the same groove family or the same progression shape as the recent sessions.
2. **Diverge, then choose.** Before locking anything, sketch 3 directions that differ in kind, one line each: concept (an image, place or situation), groove family, harmonic idea, sound world. A precise brief still leaves room: vary the execution inside it (feel, register, sound sources, arrangement), never the request. Pick the direction that best serves the brief and sits furthest from history, and say why in one sentence.
3. **Sound first, tool second.** For each track decide what it must do (role in the mix, register, movement, how it changes across sections), then pick the best tool for that sound with §3–§5. Write a one-line identity per track: *source → shaping → motion → space*, e.g. "Karplus string pluck → no filter, west-coast fold on accents → `CC 1` opens fold → short spring reverb".
4. **Plan dynamics.** Give every section an `x` / `y` target per plugin (§6) before writing styles, so the song moves.
5. **Review before building.** Run the checklist in §7 and fix what fails.

**Style knowledge is yours.** These references say what the tools can do, not how each genre goes. Bring the idiom yourself: what drives it, how it builds and releases, what it leaves out. When you do not know a style, technique or described reference well, search the web if the client allows it, and take tempo, structure, roles and sound traits, never a melody, a sample or a name. Before adding to the user's material, name what makes that part work (pulse, register, density, sound) and derive the new part from it.

Frontier models: use judgment beyond these tables whenever a better technical answer exists; the tables are the floor, not the ceiling. State any non-obvious choice and why.

## 2. Names

- Title: a concrete image drawn from the chosen concept (an object, material, place, action, weather, or a phrase from the brief), 1–4 words. Never a genre word, never a word used by a recent session.
- Avoid stock words: *neon, midnight, pulse, echo, drift, horizon, velvet, nocturne, dream, odyssey, cosmic, aurora, nebula, synth, wave* (unless the user supplies one).
- Track, preset, kit and style names describe what the sound or part does ("Bowed Glass Pad", "Off-Beat Wood Stabs", "Clipped Dub Kit"), not a mood, and do not repeat the title.

## 3. Best Synth per Sound

Use your own musical judgment on the installed instruments reported by `doctor` (`available_synths` and `arturia.instruments`) plus any synth already open or insertable through a connected DAW MCP. Do not pigeonhole synths by role: the only hard role limit is polyphony (monosynths do not play polyphonic chords; any polyphonic synth can play bass, lead, arp, chords or pad). Rotate away from recent picks in `pazo_sessions`, and balance instruments by sound across tracks rather than reusing one synth for everything.

### Integration capabilities (choose by sound + workflow, not hierarchy)

- **Open synthesis (`Vital`, `Surge XT`):** full custom sound design from scratch (custom wavetables, free modulation, full FX, `validate_audio`, `compare_preset_audio`) and direct support in every DAW builder. Exact parameters come from `list_vital_parameters` / `list_surge_parameters`.
  - Non-obvious engine tools when authoring in Pazo: **Vital** has custom `harmonics` frames, `formant` filter, `spectral morph` (Vocode, Smear, Phase Disperse, Shepard Tone) and 16-voice unison; **Surge XT** has `string` (Karplus-Strong), `fm2`/`fm3`, `alias`, `twist`, `west_coast`/`fold` shapers, `nimbus` granular FX, `combulator`/`resonator`, and `tape`/`spring_reverb`/`rotary` FX.
- **Mapped-panel authoring + catalog (`Arturia` with `authoring_supported: true` in `doctor`):** author original `.vstpreset`/`.aupreset` patches from `Default` with Casal CC expression (`CC 74/71/77/1`) and AU render verification (`list_arturia_parameters`), or export from the local catalog (`list_catalog(category="arturia_presets")`).
- **Catalog export (`Arturia` with `authoring_supported: false` in `doctor`):** browse and export local catalog presets (`export_arturia_preset`) — a natural choice for acoustic, electromechanical, sampled, or complex factory timbres.
- **Live runtime (optional DAW MCP connected):** check what the connected DAW MCP supports (plugin insertion, preset loading, live parameter read/write, metering). Keep and sculpt an already-open track synth in runtime before suggesting a swap, and consider DAW-native or third-party synths whose parameters are exposed in runtime.

### Author vs. Reuse Catalog vs. Sculpt in Runtime

- **Sculpt in runtime (DAW MCP connected):** preferred when a synth is already open on the track, when iterating on a playing sound (*"darker"*, *"tighter decay"*), or to polish a loaded catalog/DAW preset against the live mix.
- **Reuse catalog (`list_catalog`):** default for acoustic, electromechanical or sampled sounds, supporting roles with a strong unused match, or complex factory textures that rely on internal modulation/FX outside a mapped panel.
- **Author from scratch:** default for custom sound design, hero voices and standalone presets. When an instrument supports both authoring and has a standout catalog preset for the brief, you may offer that choice.

### Decide vs. Propose (when the user names no synth)

- **Clear brief:** pick the best installed instrument and strategy (`author` / `catalog` / `runtime`) directly and state why in one line.
- **Single preset with an open brief:** ask **one** closed question with **2–3 genuinely contrasted options** (recommended first), noting the sonic trade-off and strategy — never offer near-identical clones.
- **Full session (`/pazo`):** never ask track by track. Propose the complete track lineup (synth + strategy per track) once in Step 2 alongside your other picks so one reply approves or swaps any track.

## 4. Catalog or Custom

For every role (Trado song, Reza kit, Casal song, synth preset) decide on purpose:

- **Reuse** an installed asset when it already does exactly what the role needs, the role is supporting, and `pazo_sessions` does not show it used recently.
- **Author** when the role is a hero voice, the brief has an unusual aesthetic, no installed asset fits the genre, or the fitting one was used recently.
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

- History: nothing from §1.1 repeated without a reason.
- Every synth track has a written identity line; no two tracks share source + filter + envelope shape; the synth per track follows §3.
- Drums: kit engines and the groove family were chosen for this brief (§4–§5), with at least one percussion or texture layer beyond kick, snare and hats unless the style is deliberately minimal.
- Harmony is not a default four-chord loop unless the genre asks for it; at least one section changes harmonic colour (new progression, pedal, modulation, suspension or passing chords).
- Styles have real X/Y travel and recipes follow the dynamics plan (§6).
- Names follow §2.
