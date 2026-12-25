# Creative Direction & Technical Choices

Read this in step 3 (Plan) of every session, and before adding a section, a track or a sound to an open one. It says who decides and what each tool can do, not how music should go.

## 1. Who Decides

- Every creative choice is explained by the music (what the part needs, what the other tracks do, how it sits in the mix) or by what the user asked. A tool being available is never a reason to use it: nothing goes in by habit, by template, or only to make something move.
- The user's request wins over anything in these references. Where the brief is silent, decide yourself; never change what it asks.
- Style knowledge is yours. These references describe the tools, not genres. When you do not know a style, technique or described reference well, search the web if the client allows it, and take tempo, structure, roles and sound traits, never a melody, a sample or a name. Before adding to the user's material, name what makes it work and derive the new part from it.
- The user validates the result: state each non-obvious pick and why, so they can change it.

## 2. Names

- Propose the title in step 2 so the user can keep or change it: from the prompt, or your own when the prompt is open.
- No third-party artist, album, song or brand names anywhere: title, slug, files, tracks, presets, kits, styles, metadata.
- Track, preset, kit and style names say what the part or sound does.

## 3. Instruments & Integration Modes

Choose freely from the installed instruments reported by `doctor` (`available_synths` and `arturia.instruments`) plus any synth already open or insertable through a connected DAW MCP, by musical fit for the brief.

### What each integration supports

- **Vital, Surge XT:** full authoring from scratch (`create_vital_preset`, `create_surge_preset`, `validate_audio`, `compare_preset_audio`), catalog reuse (`list_catalog`), and a Casal synth profile (`vital`, `surge-xt`). Exact parameters come from `list_vital_parameters` / `list_surge_parameters`.
- **Arturia (`authoring_supported: true` in `doctor`):** mapped-panel authoring from `Default` (`list_arturia_parameters`, `create_arturia_preset`) with AU render verification and the Casal `arturia` profile, or catalog export (`list_catalog(category="arturia_presets")`, `export_arturia_preset`).
- **Arturia (`authoring_supported: false` in `doctor`):** catalog browse and export (`list_catalog(category="arturia_presets")`, `export_arturia_preset`).
- **Live runtime (optional DAW MCP connected):** check what the connected DAW MCP supports (plugin insertion, preset loading, live parameter read/write, metering). When the user asks for a different sound on an already-open track synth, sculpt it before suggesting a swap, and consider DAW-native or third-party synths whose parameters are exposed in runtime.

Pick the workflow mode (`author` from scratch, `catalog` reuse/export, or `runtime` sculpting on an open synth, when the user asks to change it) that gets closest to the target sound.

### Sound & Mix

- A preset authored from scratch sounds finished at rest, not like a raw sketch. Which shaping, modulation and effects get it there is the brief's call; dry is a valid answer.
- A factory, catalog or user preset is already designed: use it as loaded. Change a parameter or add an effect when the user asks; when the music or the mix seems to need one, propose it in one line and wait for the OK. Send a control lane only when the music needs it.
- **When in doubt, listen or measure before deciding.** If you can analyze audio, render it. First choice: the connected DAW MCP's export or bounce tools that neither move the transport nor overwrite files (many have one; check yours), which give a track or the mix in context; recording, or anything that plays the transport, only with the user's OK. Second: `pazo au-render` (macOS; Vital, Surge XT, Reza), a preset's notes on their own, measured with `validate_audio` or `compare_preset_audio`. Measuring is yours to start; what it shows is reported or proposed, never applied unasked. Report only what you rendered and measured. If you cannot, say so and ask the user to listen: their ear has the last word.

### Decide vs. Propose (when the user names no synth)

- **Clear brief:** pick the instrument and mode directly and state why in one line.
- **Single preset with an open brief:** ask **one** closed question with 2–3 contrasted options (recommended first), noting the sonic trade-off and mode.
- **Full session (`/pazo`):** never ask track by track. Propose the whole lineup (synth + mode per track) once in step 2, with the title and other picks, so one reply approves or swaps anything.

## 4. Catalog or Custom

For every role (Trado song, Reza kit, Casal song, synth preset) decide whether an installed asset already fits or the role needs authoring, and say which and why in the plan.

## 5. Domain References

- Reza: `reza` skill, `references/KIT-PALETTE.md` (what each engine and the kit can do).
- Casal: `casal` skill, `references/LINE-PALETTE.md` (how musical ideas map to Casal lanes).
- Trado: `trado` skill, `references/GROOVE-PALETTE.md` (how grooves map to Trado styles).

## 6. Sections, X / Y and Transitions

- Both sequencers expose X (Simple ↔ Complex) and Y (Soft ↔ Hard): Casal `x` / `y` `0–100`, Trado `0–1`. Recipes set them per part; how much a song travels is the music's call.
- X changes something only if the style gives it room: weight tiers in Casal, several `anchor` levels and `roles` ranges in Trado. A style with one level does not respond to X.
- A new `seed` on a repeated section rerolls it: related, not identical.
- **Something that happens once needs its own part.** A Casal lane is at most 32 steps (2 bars at `1/16`) and a Trado part 64 (4 bars): in a longer section it loops, and so does a stop or a hit inside it. Split the section (`Build A` / `Build B`), with equal `bars`.
- A silence means muting rows and gates together; synth and reverb tails keep sounding.
- A sweep or an impact can be a free Reza voice played by Trado, or its own synth track.
