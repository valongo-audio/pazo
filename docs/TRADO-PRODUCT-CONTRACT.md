# Trado + Pazo product contract

The [macOS walkthrough](TRADO-MACOS-WALKTHROUGH.md) covers the musician's workflow, the synthetic developer reproduction and the Universal candidate handoff.

## What the musician gets

Install Pazo once. Bring an assistant that can connect to Pazo's local MCP server, Trado, and any drum instrument or rack addressable through Trado's MIDI note and channel routing. The assistant uses supplied evidence to make a loadable note map for the exact kit or preset, writes an editable Trado song against that map, and can edit the open Trado song through Pazo Link when available. Reza, Casal, the synths and a DAW MCP are optional: Pazo uses what is installed. The map and song remain ordinary Trado files. Pazo runs locally, uses the musician's assistant for composition and interpretation, and ships no instrument keymaps or kit content as part of this feature.

## Activation and compatibility

- `pazo setup` registers one `pazo-mcp` server with every tool. With only Trado installed, `doctor` reports the other products as missing and the Trado tools work unchanged. `list_catalog` takes `trado_songs` and `trado_styles`; `format_guide("trado")` returns the song, style, groove and note-map guides and `format_guide("live")` the live-edit guide.
- `doctor` recognizes Trado VST3 and macOS `Trado MIDI.component` (AU MIDI FX for Logic Pro).
- MCP file tools use the Pazo workspace (`PAZO_WORKSPACE_DIR` when set, otherwise `~/Music/Pazo`). File arguments are workspace-relative. `validate_asset` also accepts absolute paths and supports batches via `paths`. Use `create_trado_note_map` for new maps. Staging uses its own controlled destination.

## Supported files and embedded payloads

| Asset | Reader and version |
|---|---|
| Trado note map | UTF-8 `.xml`, `<TRADOKIT version="1">`. The parser accepts an absent root `name` for existing maps. The standalone map validator adds effective-route checks to the XML parser shared by the state builder. |
| Trado song and Link payload | JSON with `schema: 1` and `type: "song"`. Write new files as `.tradosong`. Pazo also reads legacy `.song` and recognized `.json`. Link carries the song object, including embedded styles when present. Its edit payload has no field for the note map. |
| Trado Drummer style | `.style` or recognized `.json` with `type: "style"`. Pazo's style validator accepts only `schema: 1`, both standalone and in a song's top-level `styles` array. The bundled authoring examples use schema 1. Recipes in generated songs reference an embedded style by ID. |
| Compiled Trado plugin state | The compiler combines the song and map into raw UTF-8 `<TRADO version="1">` for the VST3 state payload. The state embeds grid rows and routing. When present, Drummer data uses `<DRUMMER>` with `<RECIPE>`, JSON in `<STYLE>` and any preserved `<UNMAPPED>` hits. This builder can retain unmapped content. The dedicated song generator (`pazo trado song generate`) requires coverage of the selected map. |

For Trado styles, `doctor` reports Pazo's authoring baseline as `pazo_writes.style_schema = 1`. Local validation rejects any other style schema. The native Trado helper checks whether the installed reader can load the song.

## Tool inventory

| Workflow | MCP | CLI |
|---|---|---|
| Diagnose and find references | `doctor`, `list_catalog` (`trado_songs`, `trado_styles`), `format_guide` (`trado`, `live`) | `pazo doctor` |
| Author and inspect files | `create_trado_note_map` creates native XML and a coverage report. `write_workspace_file` and `read_workspace_file` handle workspace files. | `pazo trado map create <mapping.json> --out <map.xml>` |
| Validate a map | `validate_trado_note_map` checks file and route validity and accepts an intended instance channel. `validate_asset` detects `TRADOKIT` XML. | `pazo trado map validate <map.xml>` or `pazo validate <map.xml>` |
| Keep a map, song or style | `save_to_library` copies a validated workspace file to Trado's own folder after the musician requests it. | `pazo trado map load <map.xml>` |
| Write and validate a song | `write_workspace_file` writes the song, using only the roles `validate_trado_note_map` reports as routed. `validate_asset` checks songs and styles. | `pazo trado song generate <song.json> --map <map.xml> --out <song.tradosong>` checks coverage of the selected map; `pazo validate <song.tradosong>` |
| Edit an open Trado song | `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit` | Live part editing uses MCP. |

The dedicated map and song commands share the same local checks across MCP and CLI. In MCP, call `create_trado_note_map(relative_path, mapping, instance_channel=None)` and `validate_trado_note_map(relative_path, instance_channel=None)`. The dedicated CLI commands accept `--instance-channel`. Generic `validate_asset` and `pazo validate` have no instance-channel override or selected-map input. With a song that passes local validation, they attempt a native load via `pazo-midi` when available and surface a warning when the check cannot run. A successful generic song check does not establish coverage for the selected kit.

## Save, stage and load

- Map creation and song generation require new output paths and refuse an existing file. They publish only after validation. `write_workspace_file` has its own `overwrite` parameter, defaulting to `true`.

- MCP exposes `save_to_library(path, folder="", overwrite=False, instance_channel=None)`. Call it when the musician asks to keep a file in Trado; `folder` is the genre of a style. The rest of this section is about note maps. The CLI accepts `pazo trado map load <map.xml>`. It also accepts `--instance-channel` for inherited routes and `--overwrite` for confirmed replacement.
- Pazo validates the source `TRADOKIT` XML and MIDI routes on each call and copies those bytes to `<valongo_app_support_dir>/Trado/Kits/<stem>.xml`. The filename stem must be compatible with Trado's menu lookup and is limited to 48 characters. Pazo fixes the `.xml` extension for Trado's listing and rejects symlinks or junctions along the destination directory path and non-regular entries at the destination.
- A successful MCP response includes `path`, `status` and `next`; the CLI gives `destination`, `status` and `menu_action`. `saved` (CLI: `staged`) means Pazo published the file. `already_saved` (CLI: `already_staged`) means the destination was byte-identical and required no write. A different existing file requires separate confirmation. Pass `overwrite=true` in MCP after the musician confirms, or use `--overwrite` in the CLI. A refusal leaves the existing file intact and the CLI exits with status 1.
- Follow the returned **Note map → Your note maps → <filename stem>** action in Trado. Trado applies the map when the musician selects it and accepts any step-loss warning.
- Keep the `.tradosong` and its selected map as separate files. Open the saved song in Trado with the intended map active and use Song Mode for the arrangement. Link edits the current in-memory song, including unsaved edits. To retain those edits as a song file, save from Trado. Link leaves the source file on disk alone. Staging overwrite controls the map copy on disk. Live `replace_all` controls deliberate replacement of song content in the instance.

## Evidence and map constraints

1. Identify the instrument, relevant version, exact kit or preset, MIDI mode, and routing. A manufacturer's manual or keymap is sufficient if it establishes the active layout, including whether the kit can remap notes. For a configurable rack, prefer the user's actual pad or preset export, a screenshot with readable assignments, or a pasted numerical note list. Record the source, section or supplied excerpt reference, date or revision where known, and any choices such as which articulation gets the primary role. User-confirmed unofficial evidence is usable with its uncertainty recorded.
2. Ask for the manual section or the note list when the available evidence is missing, conflicting, covers another kit or preset, uses ambiguous octave names, or leaves needed articulations or channels unresolved. Ask for the specific missing fields in one request. Prefer MIDI numbers. Trado calls MIDI 36 C1 and MIDI 60 C3. Convert named notes only after confirming the source's numbering convention. Never infer assignments from a brand, preset name, General MIDI, or a different kit.
3. Supply a `mapping` object with `name`, `target`, `evidence` and `rows`. The target requires `instrument`, `kit`, `midi_mode` and `routing`, with optional `version`. Evidence repeats that exact target and supplies `kind` (`user`, `official` or `unofficial`), `source` and `reference`, with optional `revision`. Unofficial evidence requires `user_confirmed: true` and a nonblank `uncertainty`. Give each row a numeric `out` (0–127) and a `reference` for its assignment. The XML contains 1–32 `ROW` elements in grid order. A generated root name is nonblank and up to 48 characters. An optional row `name` is nonblank and up to 16 UTF-8 bytes. Its default is the primary role label or `Row n`. An optional `icon` must be recognized by the parser.
4. An optional root `channel` sets the instance output to 1–16 on load. Omit it to preserve the instance's channel. An optional row `ch` overrides that output with a channel from 1–16. Validate unique effective `(channel, out)` pairs. The same note on distinct explicit channels is valid. Two inherited rows with the same note always collide. When an inherited row and an explicit row share a note and the effective instance channel is unknown, report the possible conflict and require that channel before claiming routing is valid or staging the map for use. This uniqueness check is a product requirement beyond the native parser.
5. A row can list several space-separated roles, primary first. Each role appears at most once in the entire map. The 21 names are `kick`, `snare`, `rim`, `clap`, `hat`, `hat_open`, `ride`, `crash`, `tom1` through `tom6` (high to low), `kick_sub`, `snare_alt`, `clap_room`, `clap_click`, `shaker`, `perc`, and `cowbell`. Omit `role` for a verified manual-only voice. A folded row requires a `choice` explaining the shared destination. A song's `name:<label>` must resolve to one row, using case-insensitive matching.
6. With incomplete evidence, report the verified routes and missing or uncertain assignments. With zero confirmed rows, request evidence before creating a map. To write a usable subset, obtain the musician's agreement, supply nonempty `omissions` and set `accept_partial: true`. The tool checks the supplied fields for consistency. The assistant obtains the musician's agreement and verifies the source applies to the actual kit. Unsupported articulations such as keyswitches or controllers need an evidenced note route or an explicit omission.
7. Creation returns `coverage` with target, evidence, per-row references and choices, omissions, route details and `unmapped_roles`. Pazo does not embed that provenance or the partial approval in generated XML. Validation of the XML later returns routes and unmapped roles. Staging preserves the source bytes. Retain the input mapping JSON or creation report alongside the XML when sharing or regenerating it.
8. `pazo trado song generate` checks every supplied instrument setting, part row, lock and emitted recipe role against the selected map. It returns `map_path`, `used_instruments` and `unmapped_roles`. A partial map is sufficient when it covers all those references. An uncovered or ambiguous route fails without writing the song. If the musician agrees to omit or substitute a route, update the song input and try again. A valid map, song coverage, native loading and audible response each require their own evidence.

## Explicit routing for live edits

Confirm the instance, its active map, the downstream kit and any inherited channel with the musician before introducing a role or named row. Use the confirmed assignment for every new route, including those introduced by recipe changes. Pull with `read_live_session`, inspect a part with `read_live_part` and use its paths for targeted `ops`. If a pull is partial or a revision conflicts, pull again before editing. Revert newest first within the server session. Whole-song `payload` goes through `would_clear` protection unless the caller deliberately sets `replace_all: true`.

The Link views describe the song. Pazo scopes Link by Trado instance and checks payload and revision validity. Live edit entries have no selected-map argument and the tool does not verify active note routes or apply a map. The assistant's confirmation step provides that check today.

To reproduce the gap offline, use the [offline workflow fixtures and fake Link setup](#offline-workflow-check). The two-pad map has no `hat` route. Adding a `hat` row to the song fails generation with `no verified route`. After pulling the fixture song from fake Link, adding a whole row with `{"op":"set","path":"1/hat","value":{"steps":"1000000000000000"}}` returns `applied` on a stopped fake instance. The result establishes what Pazo sends to Link. Audible output requires a host check.

### Source references

- **Trado map reader and menu.** In `trado-casal/Source/PatternState.cpp`, `state::parseKit` parses the native XML and `state::readKit` applies it to a pattern. `PatternState.h` defines `kKitVersion = 1` and the 48-character map-name limit. `Source/Presets.cpp` uses `presets::parseKitFile`, and `Source/EditorPresets.cpp` routes **Your note maps** through `TradoEditor::loadKit` and `applyKitRows`, which warns before discarding steps on rows with no destination. `Source/NoteMaps.cpp` uses the same parser for embedded factory maps and additionally requires a name and omitted root channel.
- **Map examples.** `trado-casal/kits/tekno.xml` demonstrates preset/mode provenance, role folding and manual-only rows. `trado-casal/tests/data/kits/multichannel.xml` demonstrates per-row channels and omitted root channel. The synthetic fixture `trado-casal/tests/data/kits/layer-routing.xml` repeats MIDI note 60 across separate channels and assigns each row a distinct role. These files demonstrate routing syntax. Use evidence from the musician's kit to establish its layout.
- **Song and live readers.** `trado-casal/Source/EditorPresets.cpp` loads files via `loadSongFile`, and `Source/EditorMidiFiles.cpp` calls `songfile::importSong` in `importSongText`. `Source/PluginProcessor.cpp` uses `songfile::parseAndValidate` for live patches. `trado-casal/songs/factory/rock/rock-odd-time-7-4.json` is a schema-1 arrangement with embedded styles. Pazo's [`trado_state.py`](../src/pazo/builders/trado_state.py) is a build-time consumer and can retain unmapped instruments as `UNMAPPED`. Its current parser alone is insufficient to establish the routing and native-reader checks above.

## Offline workflow check

From the Pazo checkout, use a local Python 3.12+ environment with the project's `dev` and `mcp` extras already available. The fake Link executable uses a Unix shebang.

```sh
PYTHONPATH=src python -m pytest -q tests/test_mcp_server.py::test_trado_offline_workflow
```

The [v1 fixtures](../tests/fixtures/trado_workflow/v1/) include a synthetic pad export, its transcribed mapping, and a two-part song. The test uses the MCP tools to write and validate the map, the song generator to check the routes used by the song, and `validate_asset` on the saved song. A song requesting an unverified hat route is rejected without creating a file. The test seeds the existing fake `pazo-link` helper from the validated song on disk, edits one kick step using a path from the live view, and pulls again to check the revision and persisted edit. It also checks the rest of the payload and the original song file. All generated files and exchange state live under pytest's temporary directory.

Set `PAZO_TRADO_TEST_MIDI_BIN` to an absolute path to an existing local `pazo-midi` build to check the same generated XML and song together through Trado's headless reader using `info --song … --plugin trado --kit …`. Without that setting, the test verifies the Pazo reader and the native-loading warning. Both runs use local code and synthetic data. To verify audible routing, select the map in Trado and play the song in your DAW.
