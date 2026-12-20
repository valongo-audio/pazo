# Trado profile authoring

Use `list_catalog` for reference songs and styles. Select a verified map in the workspace or use `create_trado_note_map` to build one. An installed song or a product name does not establish a kit's note numbers. Trado embeds **10 built-in factory note maps** inside the plugin binary (do not scan `Application Support/Valongo Audio/Trado` with `find` looking for factory `.xml` files, and never probe Trado's VST3 FX parameters via a DAW MCP): `General MIDI`, `BFD (BFD Player)`, `Drumazon 2 / TR-909`, `Groove Agent`, `Logic Drum Kit Designer`, `MODO DRUM`, `MY DRUM CORE`, `Reza`, `Tekno`, `TR-808`. Over Link, switch a factory or user note map via `{"op": "set", "path": "note_map", "value": "<Map Name>"}` (and `song_mode` via `true|false`). If a drum instrument is outside those 10 factory maps and has no verified user map, ask the user for its note map or whether it uses `General MIDI` before authoring.

## Note map evidence

Confirm the instrument and version, exact kit or preset, MIDI mode, and routing. Ask for the assignment table, preset export, legible screenshot, or pasted numeric note and channel list that matches that target. Ask for the missing assignment when a source is ambiguous. If using named notes, first confirm the source's octave convention. Trado labels MIDI 36 as C1 and MIDI 60 as C3.

`create_trado_note_map` accepts a `mapping` object with `name`, `target`, `evidence` and `rows`. The target includes `instrument`, `kit`, `midi_mode`, `routing` and optional `version`. Evidence repeats that target and provides `kind` (`user`, `official` or `unofficial`), `source`, `reference` and optional `revision`. Unofficial evidence needs `user_confirmed: true` and `uncertainty`. Each row includes numeric `out` (0–127) and a `reference` to the assignment. Optional `role` is a space-separated list with the primary role first. Supply a `choice` for folded roles. For a confirmed subset, list `omissions` and set `accept_partial: true`.

The tool emits UTF-8 `<TRADOKIT version="1">` XML with 1–32 `ROW` elements in grid order. The root `name` has up to 48 characters. An optional row `name` has up to 16 UTF-8 bytes. Omit `icon` to use the native default. An optional root `channel` sets the instance channel. An optional row `ch` overrides it. Both use 1–16. If the root omits `channel`, pass `instance_channel` when inherited and explicit rows share a note. Effective channel/note pairs and role assignments must be unique.

Roles are `kick`, `snare`, `rim`, `clap`, `hat`, `hat_open`, `ride`, `crash`, `tom1` through `tom6` (high to low), `kick_sub`, `snare_alt`, `clap_room`, `clap_click`, `shaker`, `perc` and `cowbell`. A row without a role can be addressed as `name:<row name>` when its label is unique. Use `validate_trado_note_map` to inspect routing before applying the map in Trado through **Note map → Your note maps**.

## Song and style files

Use `generate_trado_song` with the song object, the selected `map_path` and a new `.tradosong` output. File paths in MCP are workspace-relative. The top-level object contains `type: "song"`, `schema: 1`, a name and a `parts` array of 1–32 parts. Give each part a name, `bars` (1–64), `length` (1–64 steps), and an explicit `groove` with the intended rate. Rates are `1/4`, `1/8`, `1/16`, `1/32`, `1/8T` and `1/16T`. Groove can also set `swing` (50–75), `humanize_velocity`, `humanize_timing_ms`, `accent_velocity`, `beat_emphasis`, `note_length` and `flam_ms`. Host transport controls tempo and meter.

- A manual part uses `rows`. Each row identifies an `instrument` by role or unique `name:` label and uses a `steps` bit string starting at step 1. Optional `acc`, `flam` and `clk` are bit strings. Optional `vel`, `chance`, `rep`, `cond` and `ofs` are space-separated per-step values.
- A Drummer part uses 16, 32 or 64 steps and a `recipe` referencing the `id` of an embedded top-level `styles` entry. Set `x` and `y` in 0–1, the intended `pieces` and a seed for reproducibility. Use the style reference below for the style object. The workspace writer accepts standalone `.style` (the preferred extension) and recognized style `.json` files; Trado and Casal load both.
- If the selected map lacks a role or name, confirm the missing route or agree on an omission or substitution before generating. The coverage report lists the routes the authored rows and recipe settings use.

Use `validate_asset` for standalone map, song or style validation. Song results can report that native loading remains unverified. Confirm the selected map, Song Mode and audible routing in Trado.

## Never operate the DAW or plug-in UI

**NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI**: no Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT).

- Change a live session **only** through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` with `styles/<id>`, `<part>/recipe`, `note_map`, `song_mode`, `revert_live_edit`), validated files on disk, or an optional DAW MCP already connected in the client. Never stop or start transport on your own initiative to make an edit: a playing part's edit is queued for its boundary.
- If something truly needs a human action in the DAW (press *Reload* in Trado's Drummer browser to see a saved file, change the BPM, load a preset, insert a plug-in), **stop and ask the user for it in one short sentence**.

An open song changes only through `apply_live_edit` (`format_guide("live")`): a recipe by `<part>/recipe`, a style by `styles/<id>`. `validate_asset` parses a standalone `.style` (or `.json` with `"type": "style"`) with Trado's own loader when the installed `pazo-midi` supports it; without it, the result carries a warning, never an error.
