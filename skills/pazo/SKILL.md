---
name: pazo
description: Prompt-to-DAW orchestrator for Trado, Reza, Casal, Vital, Surge XT and Arturia. Fills and edits the tracks open in the DAW over Link, with an optional DAW MCP. Use to compose or live-edit a session.
---

# Pazo — Prompt-to-DAW Orchestrator

Turn a musical prompt into a session using installed plugins.

**Single asset, not a song:** for one preset, voice or kit, delegate to `vital-preset`, `surge-preset`, `arturia-preset` or `reza` (Quick Mode only if asked) without step 2; if unnamed, pick or propose options per CREATIVE-DIRECTION §3. Inside `pazo`, Quick Mode is never used.

## Rules

1. Black box: use only Pazo skills, their `references/`, `pazo-mcp`, and any optional DAW MCP already connected (web search for musical knowledge, the host's manual or the connected DAW MCP’s own documentation). Never read plugin or compiler source.
2. Work on the tracks the user has open, whatever their number and names. Trado and Casal play live: never bypass them with DAW MIDI clips, even through a DAW MCP or when Link fails (stop and report).
3. Never target an uninstalled plugin.
4. No artist, album, song or brand names in the slug, file or track names, `title`, `comment` or metadata. Name things as [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) §2 says.
5. Never fake a limit. Say what cannot be built before writing any file, and offer the closest option.
6. When in doubt, ask, but only in the single question round of step 2. After it, decide, build and report each decision; the only later questions are the confirmations the flow names (replacing an instance's content, an unclear track match, a mix or sound change you propose, the one save offer).
7. Creative choices come from the music and the user's request, never from habit or because a tool exists. The user validates everything: report your picks so they can be changed. Change the DAW mixer, an open Reza's levels or an open synth's sound only when the user asks; when one would help, propose it in one line and wait for the OK ([references/LIVE-EDITING.md](references/LIVE-EDITING.md) §7).

## Flow

### 1. Setup

- If `pazo-mcp`'s tools are not available, stop: ask the user to run `pazo setup` and restart the client. Never substitute the CLI, internal binaries or another preset MCP for it.
- Call `doctor` first. For live work, discover the DAW MCP tools and inspect the project and Link state (see LIVE-EDITING). Report missing products with fix hints and use what is installed; stop if no instrument or sequencer works.
- Call `list_catalog` only for the categories needed (`reza_kits`, `casal_songs`, `vital_presets`, `arturia_presets`…) with `query`; never `"all"`.

### 2. One question round

Ask in one message only what you cannot decide yourself, then wait. Write no file first. Use the client's question tool if available. For each non-DAW question, put your pick first and mark it "(recommended)".

- **DAW**, if unspecified and not detected by the connected MCP. Work live over Link (+ optional DAW MCP).
- **Style or mood**, only if missing. Propose a **title** (from the prompt, or spontaneous if open), tempo, key, length, sound design and synth lineup so one reply can adjust anything.
- **Synth lineup (when unnamed):** one proposal for every track per CREATIVE-DIRECTION §3, never track by track.
- **Limits** (only if relevant to the request/workflow — "X isn't possible; I'll do Y unless you say otherwise"): mid-song tempo/meter changes, `CC 65`/`CC 5` portamento, `CC 1` vibrato, Reza multi-out, missing products. Check connected DAW MCP support for live needs.
- **Catalog only:** promise roles backed by installed assets; for gaps, offer omission or a verified substitute. Ask about ties only when they matter.

General delegation ("you choose the rest") leaves the DAW open; if delegated too, use the session open over Link. State picks and limits first.

### 3. Plan

Read [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) first.

- Lock title, BPM, time signature, key (`root` + `scale`) and sections with explicit `bars`.
- Song Mode: Trado and Casal match part count and `bars` per part. When reusing an installed song, copy it to the session folder and align its parts there; never edit the installed file.
- Tracks: plan for the instances `read_live_session` lists. If the brief needs more, list the missing tracks (sequencer → instrument) and ask the user to add them, or add them with a DAW MCP. Never assume a fixed layout. Each sequencer's MIDI must reach its instrument, wired as the open host requires ([Wiring a new track](references/LIVE-EDITING.md#wiring-a-new-track)): some hosts use one track, others two.
  - Drums: Trado drives the drum instrument: Reza (tuned to the song root, `reza` skill) or the musician's own. A `.tradosong` with embedded Drummer `styles` + `recipe` (`.style`, `.json`).
  - Another drum instrument: one of Trado's 10 factory maps, or a user map written from evidence (`trado` skill, `NOTE-MAPS.md`); ask for that evidence in step 2.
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
- Batch `validate_asset` for songs/kits, then `validate_audio` for new presets/kits/voices (Arturia checks AU during creation). Retry only failed items.

### 5. Build

1. `read_live_session`, then match each planned part to an instance by its `track` label, kind and content. If a match is unclear, ask.
2. Fill all instances in **one** `apply_live_edit` call: `{"id", "path"}` with each validated or catalog file (`"track"` picks one track of a Casal song; `"kit_key"` tunes Reza to the song root). Do not read a file just to send it back. Same parts and `bars` everywhere. If an instance holds content, get the user's OK, then add `"replace_all": true`. For small changes use `ops`.
3. In the same or a later call set `note_map` (Trado), `track/name` and `synth_profile` (Casal) and `song_mode`.
4. Leave instances outside the plan untouched; say which still hold old content and offer to clear them.
5. Tell the user the BPM, the meter if not 4/4, and which preset file to open in each synth.

Details, wiring per DAW and DAW MCP use: [references/LIVE-EDITING.md](references/LIVE-EDITING.md).

### 6. Report

What was applied or queued per track, and what the user must still do (BPM, meter, presets to pick); each track's origin (catalog, custom, scratch) and what it does; total bars and duration; `validate_audio` metrics, or "audio not checked"; your picks; each limit (asked, done); any mix or sound change you would suggest, not yet applied.

Then, only if something is worth reusing, ask **once** for the whole session whether to keep it in the plug-ins' own folders, naming the items ("Shall I save the bass style and the kit to your Casal and Reza libraries?"). On a yes, `save_to_library` per item (`folder` = genre for a style, role for a synth preset) and tell the user what each `next` says. Do not ask during the work; if the user asked for it up front, just do it.

## After Delivery

For open-session changes, follow [references/LIVE-EDITING.md](references/LIVE-EDITING.md) (`read_live_session`, `apply_live_edit`, `revert_live_edit`, DAW MCP metering and requested changes, export). New sections, tracks or sounds follow CREATIVE-DIRECTION. Never rebuild over an open project silently.

`.mid` files or editable MIDI clips: `export_midi` on the exported song, never by hand or shell.

**Operate the DAW or plug-in UI only when the user asks** (Computer Use, `osascript`, Accessibility), never on your own initiative, and never touch transport on your own. Use Link, files or a DAW MCP first ([references/LIVE-EDITING.md](references/LIVE-EDITING.md)); if a step needs a click, check the DAW MCP's tools first, else ask in one short sentence: the user does it or asks you to (*Reload* too).
