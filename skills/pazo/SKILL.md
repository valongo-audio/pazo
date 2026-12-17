---
name: pazo
description: Prompt-to-DAW orchestrator for Trado, Reza, Casal, Vital and Surge XT. Asks which DAW the user targets, then builds a Bitwig .dawproject, REAPER .rpp or MorningDAW .mdproject, or fills the 6-track live template via init_live_session (Studio Pro 8, Cubase, Logic Pro, Ableton Live, LUNA). Use to compose a track, sketch or multi-track session.
---

# Pazo — Prompt-to-DAW Orchestrator

Turn a musical prompt into a multi-track session (Trado drums, Reza kits, Casal harmony, original Vital / Surge XT presets) built only from what the user has installed.

**Single asset, not a song:** when the person asks only for a preset, a drum voice or a kit, delegate to `vital-preset`, `surge-preset` or `reza` (in their Quick Mode only if the person asked for it) without the question round below. Inside a `pazo` session, Quick Mode is never used.

## Rules

1. Black box: use only Pazo skills, their `references/` files and `pazo-mcp`. Never read plugin or compiler source.
2. Build only with the builders in step 5 (or `pazo build`). Never hand-edit a compiled project.
3. Never target an uninstalled plugin.
4. No artist, album, song or brand names in the slug, file or track names, `title`, `comment` or metadata. Name things as [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md) §2 says.
5. Never fake a limit. Say what cannot be built before writing any file, and offer the closest option.
6. When in doubt, ask, but only in the single question round of step 2. After it, decide, build and report each decision.

## Flow

### 1. Setup

- Call `doctor` first. A missing product: say so with its fix hint and build from what is installed; stop if no instrument or sequencer works.
- Call `list_catalog` once per category you need (`reza_kits`, `casal_songs`, `vital_presets`…), with `query` to narrow; never `"all"`. Always call it once with `pazo_sessions` (what earlier sessions used).

### 2. One question round

Ask in one message only what you cannot decide yourself, then wait. Write no file before the answer. Use the client's question tool if available. For each non-DAW question or confirmation, put your pick first and mark it "(recommended)".

- **DAW**, if unspecified. Ask neutrally without a default, conditional fallback or recommendation. Offer Bitwig Studio, REAPER or MorningDAW (project file), or another DAW via the live template.
- **Style or mood**, only if the prompt gives none. Choose tempo, key, length, sound design and mix yourself and list your picks in the same message, so one reply can change them.
- **Limits** the request hits, as "X is not possible; I will do Y unless you say otherwise": tempo or meter changes mid-song (`.dawproject` and `.rpp` are static), `CC 65` / `CC 5` portamento, `CC 1` as vibrato (it is the intensity control), sidechain, Reza multi-out, MorningDAW stock effects, a missing product.
- **Catalog only:** promise roles backed by installed assets. For a requested role with no fit, name the gap and offer omission or a verified installed substitute. Ask about ties only when the choice matters.

General creative delegation ("you choose the rest") still leaves the DAW question open. Once the user explicitly delegates the DAW itself, choose Bitwig (`daw="bitwig"`) with live plugins and no MIDI files or clips. State your creative picks and any limits before building.

### 3. Plan

Follow [references/CREATIVE-DIRECTION.md](references/CREATIVE-DIRECTION.md): history, three directions, the best tool per sound, X/Y plan, checklist.

- Lock title, BPM, time signature, key (`root` + `scale`) and sections with explicit `bars`. Sketch: 4–6 parts unless the user gives a number. Full track: 8–14 parts, about 2.5–4.5 min.
- Song Mode: Trado and Casal get the same part count and identical `bars` per part. Reusing installed songs: a top-level `arrangement` in `session.pazo.json` maps `trado_part` and `casal_part` with explicit `bars`, without touching the installed files.
- Tracks:
  - `Drums`: `chain: "trado"` (Trado alone; the musician loads their own drum instrument on the track), or `"midi"` without Trado. A `.tradosong` with embedded Drummer `styles` + `recipe` (standalone `.style`; `.json` loads too).
  - If the musician's drum instrument needs its own pad layout, reference a validated Trado note map as `trado.kit`; if it is missing, say so.
  - `Bass`, `Chords`, `Arp`, `Melody`, `Pad`: `chain: "casal_vital"` or `"casal_surge"`, one shared `.casalsong` with embedded `track.styles` + `recipe`, and a role-matched `.vital` or `.fxp` per track.
  - Own instrument, or no Vital/Surge XT: `chain: "casal"`; they load it on the track.
- Synth per track: the user's choice; else the best synth for that sound (CREATIVE-DIRECTION §3) among `available_synths`, honoring a non-`auto` `synth_preference`. Every track gets its own identity line (source → shaping → motion → space).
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

- Default hybrid: installed catalog assets for supporting roles, custom ones for hero voices, empty catalog categories and assets used in recent sessions (CREATIVE-DIRECTION §4). Catalog only or all custom when the user says so.
- Load each domain skill (`trado`, `casal`, `reza`, `vital-preset`, `surge-preset`, `mix`) and follow it; call `format_guide(<domain>)` only when skills cannot load. Destinations: the session folder for `trado`, `casal`, `reza`; `presets/` for synths; `session.pazo.json` for `mix`.
- Batch `validate_asset` for songs and kits, then `validate_audio` for new presets, kits and voices. Retry only failed items in the affected batch.

### 5. Build

Write `session.pazo.json` per [references/MANIFEST.md](references/MANIFEST.md), then build. Builders validate their output; call `validate_asset` only to diagnose a builder error. Act on the result's `variety` notes: fix each unintended one (edit the asset, rebuild) or justify it in the report.

- Path 1 (project file), Bitwig: `build_dawproject(manifest_path, output_path, daw="bitwig")`. A Cubase or Studio Pro `.dawproject` (`daw="cubase"` / `"studiopro"`) only on request: it cannot store MIDI routing.
- REAPER: `build_reaper_project`. MorningDAW: `build_morningdaw_project`, linear. Both sync `Pazo/` presets.
- MorningDAW scenes only on request (`layout="scenes"`, needs `pazo-midi`): scenes hold the notes, not CC or pitch bend. Manual steps for multi-out and stock effects: [references/MORNINGDAW-DEVICES.md](references/MORNINGDAW-DEVICES.md).
- Path 2, live template (any other DAW): have the user open the 6-track template (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) with Link on in Trado and Casal ([references/TEMPLATE-GUIDE.md](references/TEMPLATE-GUIDE.md) the first time), call `init_live_session(manifest_path=...)` and show its `checklist`. On `bridge_unavailable`, `missing_instances` or `unmatched_roles`, show the exact slots; do not guess.
- MIDI files only if asked: `build_session_bundle(manifest_path=...)`.

Trado and Casal play their parts live; the project stores no MIDI. Only MorningDAW scenes and `midi` tracks store MIDI: say so when you use them.

### 6. Report

The builder's `report`, copied as is, or the live `checklist`; each track's origin (catalog, custom, scratch) and identity line; total bars and duration; `validate_audio` metrics, or "audio not checked"; your picks; each limit (asked, done).

## After Delivery

For any change to a delivered session, follow [references/LIVE-EDITING.md](references/LIVE-EDITING.md) (or `format_guide("live")`): `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit`. Never rebuild over an open project silently: if it is unclear whether to edit live or rebuild, ask.

**Never operate the DAW or plug-in UI** (no Computer Use, `osascript`, Accessibility clicks, no transport control): use Link or files; if a click is needed (*Reload*, BPM, preset, plug-in), ask in one short sentence.
