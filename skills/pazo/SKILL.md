---
name: pazo
description: Prompt-to-DAW orchestrator for Trado, Reza, Casal, Vital, Surge XT and macOS Arturia. Works live over Link (6-track template or optional DAW MCP) or builds experimental .dawproject, .rpp and .mdproject files. Use to compose or live-edit a session.
---

# Pazo — Prompt-to-DAW Orchestrator

**Arturia preset authoring/export and DAW project creation are experimental.** Do not promise generated `.vstpreset`/`.aupreset` files load in a DAW or Arturia's browser; offline checks do not certify DAW compatibility. (Live VST3 parameter tweaks via an optional DAW MCP are separate: see [references/LIVE-EDITING.md](references/LIVE-EDITING.md).)

Turn a musical prompt into a multi-track session (Trado, Reza, Casal, Vital, Surge XT, and macOS Arturia) using only installed plugins.

**Single asset, not a song:** for one preset, voice or kit, delegate to `vital-preset`, `surge-preset`, `arturia-preset` or `reza` (Quick Mode only if asked) without step 2; call `select_synth` if unnamed. Inside `pazo`, Quick Mode is never used.

## Rules

1. Black box: use only Pazo skills, their `references/`, `pazo-mcp`, and any optional DAW MCP already connected (web search for musical knowledge or the connected DAW MCP’s own documentation). Never read plugin or compiler source.
2. Build only with the builders in step 5 (or `pazo build`). Never hand-edit a compiled project.
3. Never target an uninstalled plugin.
4. No artist, album, song or brand names in the slug, file or track names, `title`, `comment` or metadata. Name things as [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) §2 says.
5. Never fake a limit. Say what cannot be built before writing any file, and offer the closest option.
6. When in doubt, ask, but only in the single question round of step 2. After it, decide, build and report each decision.

## Flow

### 1. Setup

- Call `doctor` first. For live work, inspect the connected DAW MCP’s available tools and open project, then pull Link state before composing or making changes. Follow the MCP’s own documentation; ask the user for connection help only when needed. A missing product: say so with its fix hint and build from what is installed; stop if no instrument or sequencer works.
- Call `list_catalog` once per category needed (`reza_kits`, `casal_songs`, `vital_presets`…) with `query`; never `"all"`. Always query `pazo_sessions` once.

### 2. One question round

Ask in one message only what you cannot decide yourself, then wait. Write no file first. Use the client's question tool if available. For each non-DAW question, put your pick first and mark it "(recommended)".

- **DAW**, if unspecified and not identified by the connected MCP. Prefer the live session over Link (+ optional DAW MCP); project files (Bitwig/REAPER/MorningDAW) are experimental, only on request.
- **Style or mood**, only if missing. Choose tempo, key, length, sound design and mix yourself and list your picks in the same message so one reply can change them.
- **Limits** ("X is not possible; I will do Y unless you say otherwise"): mid-song tempo/meter changes (project files are static), `CC 65`/`CC 5` portamento, `CC 1` vibrato (intensity), `.dawproject` sidechain, Reza multi-out, MorningDAW stock FX, missing products. Check whether a connected DAW MCP supports the needed live operations.
- **Catalog only:** promise roles backed by installed assets; for gaps, offer omission or a verified substitute. Ask about ties only when they matter.

General delegation ("you choose the rest") leaves the DAW open; if delegated too, use the live session (`init_live_session`) unless a project file was requested. State picks and limits first.

### 3. Plan

Follow [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md): history, three directions, the best tool per sound, X/Y plan, checklist.

- Lock title, BPM, time signature, key (`root` + `scale`) and sections with explicit `bars`. Sketch: 4–6 parts unless the user gives a number. Full track: 8–14 parts, about 2.5–4.5 min.
- Song Mode: Trado and Casal match part count and `bars` per part. Reusing installed songs: map `trado_part` and `casal_part` with explicit `bars` in `session.pazo.json` `arrangement` without editing installed files.
- Tracks:
  - `Drums`: `chain: "trado"`, Trado before the drum instrument: Reza (`reza`, `kit_key` = song root), another plug-in (`instrument`) or the musician's own; `"midi"` without Trado. A `.tradosong` with embedded Drummer `styles` + `recipe` (`.style`, `.json`).
  - An instrument with another pad layout needs a validated Trado note map as `trado.kit`; if missing, say so.
  - `Bass`, `Chords`, `Arp`, `Melody`, `Pad`: `chain: "casal_vital"` or `"casal_surge"`, shared `.casalsong` with embedded `track.styles` + `recipe`, and a role-matched `.vital` or `.fxp`.
  - Arturia (experimental): follow `arturia-preset` (`chain: "casal"`, `casal.synth_profile: "arturia"`, open VST3 in live session or `instrument`). Other own synths: `chain: "casal"`.
- Synth per track: honor the user's choice; else call `select_synth` (role, sound, genre, DAW, strategy, recent synths). Ask in step 2 whenever `needs_user_choice` is true. Arturia licenses/DAW playback remain unchecked. Write an identity line per track (source → shaping → motion → space).
- Arrangement: the brief wins (a requested loop stays a loop). Otherwise split long sections so each half adds or removes a layer, use short aligned transitions (builds, 1–2 bar breaks, turnarounds), and do not play every track in every section.

Workspace, unless the user names another folder:

```text
~/Music/Pazo/<slug>/          # lowercase ASCII kebab-case title
├── session.pazo.json
├── <Title>.dawproject | .rpp | .mdproject
├── <custom>.tradosong | .casalsong | .rezakit   # only if authored (never .song)
└── presets/                  # only custom .vital / .fxp
```

### 4. Assets

- Default hybrid: installed catalog assets for supporting roles; custom for hero voices, empty categories and recently used assets (CREATIVE-DIRECTION §4). Catalog only or all custom on request.
- Load each domain skill (`trado`, `casal`, `reza`, `vital-preset`, `surge-preset`, `arturia-preset`, `mix`); call `format_guide(<domain>)` only if skills fail to load. Destinations: session folder (`trado`/`casal`/`reza`), `presets/` (synths), `session.pazo.json` (`mix`).
- Batch `validate_asset` for songs/kits, then `validate_audio` for new presets/kits/voices (Arturia checks AU during creation). Retry only failed items.

### 5. Build

Write `session.pazo.json` per [references/MANIFEST.md](references/MANIFEST.md), then build. Builders validate output; call `validate_asset` only to diagnose errors. Fix unintended `variety` notes (edit, rebuild) or justify them in the report.

- **Path 2 — Live session (default):** open the 6-track template (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) with Link on ([references/TEMPLATE-GUIDE.md](references/TEMPLATE-GUIDE.md)) and call `init_live_session(manifest_path=...)` (show `checklist`; on errors, show exact slots). Or edit track-by-track with an optional DAW MCP per [references/LIVE-EDITING.md](references/LIVE-EDITING.md) §7.
- **Path 1 — Project files (experimental, only on request):** Bitwig `build_dawproject(..., daw="bitwig")` (`"cubase"`/`"studiopro"` drop MIDI routing); REAPER `build_reaper_project`; MorningDAW `build_morningdaw_project` (linear; `layout="scenes"` only on request, needs `pazo-midi`, notes only).
- MIDI files only if asked: `build_session_bundle(manifest_path=...)`.

Trado and Casal play live: never bypass them with DAW MIDI clips (even via a DAW MCP or if Link fails — stop and report). Only MorningDAW scenes and requested `midi` tracks store MIDI.

### 6. Report

The builder's `report`, copied as is, or the live `checklist`; each track's origin (catalog, custom, scratch) and identity line; total bars and duration; `validate_audio` metrics, or "audio not checked"; your picks; each limit (asked, done).

## After Delivery

For open-session changes, follow [references/LIVE-EDITING.md](references/LIVE-EDITING.md) (`read_live_session`, `apply_live_edit`, `revert_live_edit`, DAW MCP sculpting/metering, export). New sections, tracks or sounds follow CREATIVE-DIRECTION. Never rebuild over an open project silently.

**Never operate the DAW or plug-in UI** (no Computer Use, `osascript`, Accessibility clicks; never touch transport on your own): use Link, files, or an optional DAW MCP ([references/LIVE-EDITING.md](references/LIVE-EDITING.md)); if a click is needed (*Reload*, BPM, preset), ask in one short sentence.
