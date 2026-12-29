# Trado Note Maps

A note map tells Trado which MIDI note and channel plays each row, so a song written with roles (`kick`, `snare`, `hat`...) plays any drum instrument. Trado embeds **10 factory maps** in the plugin: `General MIDI`, `BFD (BFD Player)`, `Drumazon 2 / TR-909`, `Groove Agent`, `Logic Drum Kit Designer`, `MODO DRUM`, `MY DRUM CORE`, `Reza`, `Tekno`, `TR-808`. They are not files: never `find` them in `Application Support` or probe Trado's VST3 parameters through a DAW MCP. For any other instrument, kit or preset, write a user map with `create_trado_note_map`.

## Evidence first

An installed song, a product name, General MIDI or a different kit never establishes a kit's notes.

1. Confirm the instrument and version, the exact kit or preset, MIDI mode and routing (which channel it listens on).
2. Get the assignments from the musician's own pad or preset export, a legible screenshot, a pasted note and channel list, or the manufacturer's table for that exact layout. Ask for the specific missing assignment in one request when a source is cropped, covers another kit or preset, or leaves a note or channel ambiguous.
3. Prefer MIDI numbers. With named notes, first confirm the source's octave convention: Trado labels MIDI 36 as C1 and MIDI 60 as C3.
4. With no confirmed row, ask for evidence before creating a custom `<TRADOKIT>` user map. If the musician proceeds or delegates without supplying notes, do not leave Trado empty: write the song against Trado's active factory map (such as `General MIDI`), report the map used, and offer to build a custom map once they share their kit's assignments.

## Create the map

`create_trado_note_map(relative_path, mapping, instance_channel=None)` writes `<kit>.xml` (a `<TRADOKIT>` user map) in the session folder. `mapping` holds:

- `name` (up to 48 characters) and `target`: `instrument`, `kit`, `midi_mode`, `routing`, optional `version`.
- `evidence`: the same `target`, `kind` (`user`, `official` or `unofficial`), `source`, `reference`, optional `revision`. Unofficial evidence needs `user_confirmed: true` and `uncertainty`.
- `rows`, 1–32 in grid order: numeric `out` (0–127) and the `reference` of its assignment. Optional `name` (up to 16 UTF-8 bytes), `icon` (omit for the native default), `ch` (1–16, overrides the instance channel) and `role`: space-separated, primary first, each role once in the whole map. A folded row (one destination for several roles) needs `choice`.
- Optional root `channel` (1–16) sets the instance channel on load. Without it, pass `instance_channel` when an inherited row and an explicit row share a note. Effective channel/note pairs must be unique.
- A confirmed subset: list `omissions` and set `accept_partial: true` after the musician agrees.

Roles: `kick`, `snare`, `rim`, `clap`, `hat`, `hat_open`, `ride`, `crash`, `tom1` to `tom6` (high to low), `kick_sub`, `snare_alt`, `clap_room`, `clap_click`, `shaker`, `perc`, `cowbell`. A row without a role is addressed as `name:<row name>` when its label is unique.

The result's `coverage` lists the routes, references, choices, omissions and `unmapped_roles`. Keep the `mapping` JSON beside the XML: the XML does not carry the evidence.

## Write songs for it

Call `validate_trado_note_map(relative_path)` and write the song with only the roles and `name:` rows it reports as routed. For a role the map lacks, agree on an omission or substitution with the musician before writing.

## Apply it

- A factory map: over Link, `{"op": "set", "path": "note_map", "value": "<factory map name>"}`.
- A user map goes into Trado's own folder first: `save_to_library` with its path (the user asked for the map, so this is the delivery, not an offer). Then select it over Link with `note_map` set to the file name `next` shows, or relay `next` (**Note map → Your note maps → <name>**) when Link is not available. Trado warns before rows lose steps.
- Confirm the active map, the instrument and the audible routing with the musician: a valid map is not proof that the right pads sound.
