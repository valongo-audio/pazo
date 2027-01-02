---
name: pazo
description: Prompt-to-DAW orchestrator for Trado, Reza, Casal, Vital, Surge XT and Arturia. Fills and edits the tracks open in the DAW over Link, with an optional DAW MCP. Use to compose or live-edit a session.
---

# Pazo — Prompt-to-DAW Orchestrator

Turn a musical prompt into a session using installed plugins.

**Single asset, not a song:** for one preset, voice or kit, delegate to `vital-preset`, `surge-preset`, `arturia-preset` or `reza` (Quick Mode only if asked) without step 2; if unnamed, pick or propose options per CREATIVE-DIRECTION §3. Inside `pazo`, Quick Mode is never used.

## Rules

1. Black box: use only Pazo skills, their `references/`, `pazo-mcp`, and any connected DAW/synth MCP for live controls (web search for musical knowledge, the host's manual or the connected DAW MCP’s own documentation). Never read plugin or compiler source.
2. Work on the tracks the user has open, whatever their number and names. Trado and Casal play live: never bypass them with DAW MIDI clips, even through a DAW MCP or when Link fails (stop and report), unless the user explicitly asks for raw MIDI.
3. Never target an uninstalled plugin.
4. No artist, album, song or brand names in the slug, file or track names, `title`, `comment` or metadata. Name things as [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) §2 says.
5. Never fake a limit. Say what cannot be built before writing any file, and offer the closest option.
6. Ask only in step 2's single question round, then decide, build and report each choice; later, ask only about replacing user content, an unclear track match, who plays the notes (sequencers or clips), a mix or sound change you propose, and the one save offer.
7. Creative choices come from the music and the brief, never from habit. The user validates everything: report your picks. Change the DAW mixer, an open Reza's levels or an open synth's sound only when asked; otherwise propose it in one line and wait for OK (LIVE-EDITING, *Mix and sound on demand*).

## Flow

### 1. Setup

- If `pazo-mcp`'s tools are not available, stop: ask the user to run `pazo setup` and restart the client. Never substitute the CLI, internal binaries or another preset MCP for it.
- Call `doctor` first. For live work, discover the DAW MCP tools and inspect the project and Link state (see LIVE-EDITING). Report missing products with fix hints and use what is installed; stop if no instrument or sequencer works.
- Surge XT follows `doctor().surge.authoring_profile`.
- Call `list_catalog` only for the categories needed (`reza_kits`, `casal_songs`, `vital_presets`, `arturia_presets`…) with `query`; never `"all"`.

### 2. One question round

Ask in one message only what you cannot decide yourself, then wait. Write no file first. Use the client's question tool if available. For each non-DAW question, put your pick first and mark it "(recommended)".

- **DAW**, only if unspecified, not detected by a DAW MCP, and no tracks are open over Link (with tracks open the name is not needed: keep DAW-side instructions generic).
- **Style or mood**, only if missing. Propose a **title**, tempo, key, length, sound design and synth lineup so one reply can adjust anything.
- **Synth lineup (when unnamed):** one proposal for all tracks per CREATIVE-DIRECTION §3, never track by track.
- **Limits** (only if relevant — "X isn't possible; I'll do Y unless you say otherwise"): mid-song tempo/meter changes, `CC 65`/`CC 5` portamento, Reza multi-out, missing products. Check connected DAW MCP support for live needs.
- **Catalog only:** promise roles backed by installed assets; for gaps, offer omission or a verified substitute. Ask about ties only when they matter.

After that reply, or at once if the user delegates ("you choose the rest") and tracks are open over Link, stop asking: decide the rest, state picks and limits, and build.

### 3. Plan

Read [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) first.

- Lock title, BPM, time signature, key (`root` + `scale`) and sections with explicit `bars`.
- Song Mode: Trado and Casal match part count and `bars` per part. When reusing an installed song, copy it to the session folder and align its parts there; never edit the installed file.
- Tracks: plan for the instances `read_live_session` lists. If more are needed, list them (sequencer → instrument) and ask the user or add them via DAW MCP. Never assume a fixed layout. Wire each sequencer's MIDI to its instrument per host ([Wiring a new track](references/LIVE-EDITING.md#wiring-a-new-track)).
  - Drums: Trado drives the drum instrument: Reza (tuned to the song root, `reza` skill) or the musician's own. A `.tradosong` with embedded Drummer `styles` + `recipe` (`.style`, `.json`).
  - Another drum instrument: one of Trado's 10 factory maps, or a custom map from evidence (`trado` skill, `NOTE-MAPS.md`; ask once in step 2). If the user delegates or gives no map, keep Trado's active map (e.g. `General MIDI`), build the song and report it; never leave Trado empty.
  - Bass, chords, arp, melody, pad…: Casal drives any synth, with embedded `styles` + `recipe`: Vital or Surge XT (`.vital`, `.fxp`), Arturia (`arturia-preset`, `synth_profile: "arturia"`), a DAW synth or the musician's own.
- Synth per track: honor the user's choice or an open DAW track synth; else pick freely from `doctor` per CREATIVE-DIRECTION §3.
- Arrangement follows the brief (a requested loop stays a loop).

Workspace, unless the user names another folder (an existing one is earlier work: change it only when asked):

```text
~/Music/Pazo/<slug>/          # lowercase ASCII kebab-case title
├── <custom>.tradosong | .casalsong | .rezakit   # only if authored (never .song)
└── presets/                  # only custom .vital / .fxp / .vstpreset / .aupreset
```

### 4. Assets

- Default hybrid: installed catalog assets where an existing asset fits; custom for hero voices, specific sound design or empty categories (CREATIVE-DIRECTION §4). Catalog only or all custom on request.
- Load each domain skill (`trado`, `casal`, `reza`, `vital-preset`, `surge-preset`, `arturia-preset`); call `format_guide(<domain>)` only if skills fail to load.
- Batch `validate_asset` for songs/kits, then `validate_audio` for new presets/kits/voices. Retry only failed items.

### 5. Build

1. `read_live_session`, then match each planned part to an instance by its `track` label, kind and content. Several Casals with the same label: name them by role (LIVE-EDITING, *Read the session*). If a match is still unclear, ask.
2. Fill all instances in **one** `apply_live_edit` call: `{"id", "path"}` per validated or catalog file (`"track"` picks a Casal track; `"kit_key"` tunes Reza). Even in catalog-only sessions, load a fitting installed Reza kit into any open Reza. Same parts and `bars` everywhere. Ask before replacing user content; the defaults of a new instance need no question. Either way the entry carries `"replace_all": true`. Small changes: `ops`.
3. Set `note_map` (Trado), `synth_profile` (Casal; `track/name` too if the file's track has another name) and `song_mode` as `set` ops: in the same entry when it uses `ops`, in a second call after a `path` or `payload` entry, also if that one is `queued`.
4. Leave instances outside the plan untouched; say which still hold old content and offer to clear them.
5. Tell the user the BPM, the meter if not 4/4, and which preset file to open in each synth.

Details, wiring per DAW and DAW MCP use: [references/LIVE-EDITING.md](references/LIVE-EDITING.md).

### 6. Report

What was applied or queued per track, and what the user must still do (BPM, meter, presets to pick); each track's origin (catalog, custom, scratch) and what it does; total bars and duration; `validate_audio` metrics, or "audio not checked"; your picks; each limit (asked, done); any mix or sound change you would suggest, not yet applied.

Then, if reusable items exist, ask **once** for the whole session whether to save them to the plug-ins' folders, naming them. On yes, `save_to_library` per item (`folder` = genre for a style, role for a preset) and relay each `next`. Skip asking if requested up front.

## After Delivery

For open-session changes, follow [references/LIVE-EDITING.md](references/LIVE-EDITING.md) (`read_live_session`, `apply_live_edit`, `revert_live_edit`, MCP sound edits, metering, export). New sections, tracks or sounds follow CREATIVE-DIRECTION. Never rebuild over an open project silently.

`.mid` files or editable MIDI clips: `export_midi` on the exported song, never by hand or shell.

**Operate the DAW or plug-in UI only when the user asks** (Computer Use, `osascript`, Accessibility), never on your own initiative, and never touch transport on your own. If a step seems to need a click (*Reload*, for example), check the DAW MCP's tools first, else ask in one short sentence: the user does it or asks you to.
