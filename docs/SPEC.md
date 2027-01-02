# Pazo Specification

## 1. Architecture Overview

Pazo is a single GitHub repository that ships as:
1. **A pure-Python CLI & local MCP server (`pazo`, `pazo-mcp`)** runnable via `uvx`.
2. **A cross-platform multi-client Agent Plugin** (`plugin.json` for Antigravity, `.claude-plugin/plugin.json` for Claude Code, `skills/` + `install.sh` / `install.ps1` for Antigravity, Claude Code, Claude Desktop, VS Code / Copilot, OpenAI Codex, OpenCode, and Cursor on macOS, Linux, and Windows) that registers a single `pazo-mcp` server (with built-in Vital & Surge XT authoring and zero external MCP dependencies). For MCP-only clients without shell/filesystem access (such as Claude Desktop chat), `pazo-mcp` also exposes sandboxed `write_workspace_file` / `read_workspace_file` (under `~/Music/Pazo/`), `format_guide("pazo")`, and the `pazo` MCP Prompt.
3. **Live Session Bridge** (§5, §10): in **any DAW**, Pazo reads, fills and edits the Trado, Casal and Reza instances the user has open over `pazo-link` (`read_live_session`, `apply_live_edit`, `revert_live_edit`). The user decides which tracks exist.

Pazo ships **no product content** (no factory songs, styles, kits, or presets) and **never depends on cloned product source repositories**. End users install each product with its own installer and install Pazo via `uvx` or `./install.sh`; Pazo inspects installed prerequisites via `doctor` and works cleanly with whatever is present.

```text
Prompt ──► /pazo skill (User's LLM)
              ├── Trado .song / .tradosong
              ├── Casal .casalsong
              ├── Reza <REZA> kit XML (.rezakit / .rezavoice)
              └── Vital .vital / Surge XT .fxp presets (built-in pazo-mcp + validate_audio)
                      │
                      └──► Tracks open in the DAW, over pazo-link (§5, §10):
                             read_live_session -> read_live_part -> apply_live_edit -> revert_live_edit
```

## 1.5 Installed Prerequisites & System Paths

All paths are resolved cross-platform in `src/pazo/paths.py` without consulting any sibling repositories:

| Prerequisite | macOS | Windows | Linux | Enables |
|---|---|---|---|---|
| **VST3 plugins** (`Trado.vst3`, `Casal.vst3`, `Reza.vst3`, `Vital.vst3`, `Surge XT.vst3`) | `~/Library/Audio/Plug-Ins/VST3` & `/Library/Audio/Plug-Ins/VST3` | `%COMMONPROGRAMFILES%\VST3` & `%LOCALAPPDATA%\Programs\Common\VST3` | `~/.vst3`, `/usr/lib/vst3`, `/usr/local/lib/vst3` | Running Trado, Casal, Reza, Vital, and Surge XT inside DAW sessions |
| **CLAP plugins** (`Vital.clap`, `Surge XT.clap`) | `~/Library/Audio/Plug-Ins/CLAP` & `/Library/Audio/Plug-Ins/CLAP` | `%COMMONPROGRAMFILES%\CLAP` & `%LOCALAPPDATA%\Programs\Common\CLAP` | `~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap` | Vital and Surge XT as CLAP (doctor reports either format) |
| **AU components** (`Trado MIDI.component`, `Reza.component`, `Vital.component`, `Surge XT.component`) | `~/Library/Audio/Plug-Ins/Components` & `/Library/Audio/Plug-Ins/Components` | *(macOS only)* | *(macOS only)* | Trado MIDI FX in Logic Pro and optional offline audio validation for Reza, Vital, and Surge XT |
| **Product app-support root** (`<valongo_app_support_dir>`) | `~/Library/Application Support/Valongo Audio` | `%APPDATA%\Valongo Audio` | `$XDG_DATA_HOME/Valongo Audio` (`~/.local/share/Valongo Audio`) | Product libraries, user songs and kits, and `bin/pazo-link` |
| `Trado/Styles` | `<root>/Trado/Styles` (`.style` / `.json`, any sub-folder) | `<root>\Trado\Styles` | `<root>/Trado/Styles` | The user's Drummer styles in `list_catalog(category="trado_styles")`; `save_to_library` adds here |
| `Casal/Styles` | `<root>/Casal/Styles` (`.style` / `.json`, any sub-folder) | `<root>\Casal\Styles` | `<root>/Casal/Styles` | The user's Casal styles in `list_catalog(category="casal_styles")`; `save_to_library` adds here |
| **Factory styles** | `/Library/Application Support/Valongo Audio/{Trado,Casal}/Styles` | *(no installer)* | *(no installer)* | The same categories, `origin: "factory"` (`PAZO_FACTORY_DIR` overrides the root) |
| `Trado/Songs` | `<root>/Trado/Songs` (`.tradosong` / `.song`) | `<root>\Trado\Songs` | `<root>/Trado/Songs` | Reusable Trado drum songs in `list_catalog(category="trado_songs")` |
| `Casal/Songs` | `<root>/Casal/Songs` (`.casalsong`) | `<root>\Casal\Songs` | `<root>/Casal/Songs` | Reusable Casal songs in `list_catalog(category="casal_songs")` |
| `Reza/Kits` | `<root>/Reza/Kits` (`.rezakit`) | `<root>\Reza\Kits` | `<root>/Reza/Kits` | Reusable Reza drum kits in `list_catalog(category="reza_kits")` |
| `Reza/Voices` | `<root>/Reza/Voices` (`.rezavoice`) | `<root>\Reza\Voices` | `<root>/Reza/Voices` | Reusable Reza single-voice presets in `list_catalog(category="reza_voices")` |
| **Vital user presets** (incl. `Casal/` factory bank & `Pazo/`) | `~/Music/Vital/User/Presets` | `~/Documents/Vital/User/Presets` | `$XDG_DATA_HOME/vital/User/Presets` | Reusable Vital presets in `list_catalog(category="vital_presets")` (never reads third-party `Vital/Presets/`) |
| **Surge XT user patches** (incl. `Casal/`, `Pazo/`, optional `Additional Content/`) | `~/Documents/Surge XT/Patches` | `~/Documents/Surge XT/Patches` | `$XDG_DATA_HOME/surge-xt/patches` | Reusable Surge XT patches in `list_catalog(category="surge_presets")` (never reads `patches_factory/` or `patches_3rdparty/`) |
| **Surge XT user wavetables** (incl. optional `Additional Content/`) | `~/Documents/Surge XT/Wavetables` | `~/Documents/Surge XT/Wavetables` | `$XDG_DATA_HOME/surge-xt/wavetables` | User `.wt`/`.wav` wavetables discovered in `list_catalog(category="surge_wavetables")` and opt-in Additional Content target |
| **Surge XT user skins** (`Pazo.surge-skin`) | `~/Documents/Surge XT/Skins` | `~/Documents/Surge XT/Skins` | `$XDG_DATA_HOME/surge-xt/skins` | Optional Pazo-branded Surge XT skin (`Pazo.surge-skin`) installed by `pazo setup` and checked by `pazo doctor` |
| **Live bridge binary** (`pazo-link`) | `<root>/bin/pazo-link` or `/Library/Application Support/Valongo Audio/bin/pazo-link` | `<root>\bin\pazo-link.exe` | `<root>/bin/pazo-link` | Optional live DAW editing over Link (`read_live_session`, `apply_live_edit`, `revert_live_edit`) |

`pazo-link` and `pazo-midi` honor `PAZO_LINK_BIN` and `PAZO_MIDI_BIN` first. On macOS, each helper tries the user app-support `bin` directory before the system app-support `bin` directory.

> **Factory content:** Pazo ships no product content. Trado and Casal embed their factory styles, and their installer also writes them as read-only files under the system folder above, replacing the two folders on every install; the plug-ins never read them. Pazo lists them next to the user's styles. An entry has `id`, `name`, `genre` (the first sub-folder), `tags`, `origin` and `path` (Casal: also `kind` and `energy`); a user style with a factory `id` carries `overrides_factory` (it wins inside the plug-in). `id=` with one style category returns the style with its `content`, so a client without file access can embed it. Factory songs, kits and voices are still only inside the plug-ins: where an installed folder is absent or empty, `list_catalog` says so and Pazo composes that part from scratch.
>
> **Workspace first.** Pazo writes in its workspace, single files included. `save_to_library(path, folder="", overwrite=False, instance_channel=None)` (`library_save.py`) copies one finished workspace file to the plug-in that uses it, only when the user asks or accepts one offer at the end. The kind comes from the content, which passes the checks of `validate_asset` first: Trado songs to `Trado/Songs`, note maps to `Trado/Kits`, Casal songs to `Casal/Songs`, Reza kits and voices to `Reza/Kits` and `Reza/Voices`, `.vital` and `.fxp` to the `Pazo` bank of Vital and Surge XT, and styles to `<product>/Styles/<genre>/<id>.style`. `folder` is the genre (required for a style) or an optional sub-folder of the synth bank; elsewhere it is refused, because those browsers list only the top folder.
>
> **Tool definitions.** `published()` (`tool_schema.py`) registers every tool with a description for each parameter and the MCP hints `readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`. Say a thing once: in the parameter if it is about the parameter, in the description otherwise. `tests/test_tool_schema.py` caps what the model reads. The server reports Pazo's own version.
>
> **No silent replacement.** Every tool that writes a file refuses an existing one unless `overwrite=true`, and then writes nothing, not even the other files of the same call (`refuse_to_replace` in `paths.py`). `edit_vital_preset` and `edit_surge_preset` without `output_path` edit their own file in place; with one, the same rule applies to it.
>
> The result has `kind`, `status` (`saved`, `already_saved` for identical content, `replaced`), `path` and `next`, what the user does to see it. Files are written whole. Different content at the destination is refused without `overwrite=true`; a factory style `id` is always refused, and a user style is replaced where it is. `.vstpreset` and `.aupreset` have no library here: the host loads them.
>
> Open instances list a new file when the matching browser opens: Trado and Casal re-read songs and styles, Trado its note maps, Reza its kits and voices. In Casal a style the instance already has keeps its version, so nothing that plays changes.

## 2. Empirically Verified Formats

### 2.1 Plugin Identifiers

Trado and Casal declare VST3 sub-category `Fx` (`moduleinfo.json`) with a MIDI output, so hosts treat them as audio effects placed before the instrument:

| Role | Element | `deviceID` | `deviceName` | `deviceRole` | State extension |
|---|---|---|---|---|---|
| Drum sequencer | `<Vst3Plugin>` | `ABCDEF019182FAEB566C6E675472646F` | `Trado` | `audioFX` | `.vstpreset` |
| Drum synth | `<Vst3Plugin>` | `ABCDEF019182FAEB566C6E6752657A61` | `Reza` | `instrument` | `.vstpreset` |
| Harmonic sequencer | `<Vst3Plugin>` | `ABCDEF019182FAEB566C6E674373616C` | `Casal` | `audioFX` | `.vstpreset` |
| Synth (Bitwig CLAP) | `<ClapPlugin>` | `audio.vital.synth` | `Vital` | `instrument` | `.clap-preset` |
| Synth (Bitwig CLAP) | `<ClapPlugin>` | `org.surge-synth-team.surge-xt` | `Surge XT` | `instrument` | `.clap-preset` |
| Synth (VST3: Cubase / Studio Pro) | `<Vst3Plugin>` | `56535456697461766974616C00000000` | `Vital` | `instrument` | `.vstpreset` (§2.4) |
| Synth (VST3: Cubase / Studio Pro) | `<Vst3Plugin>` | `ABCDEF019182FAEB566D624153675854` | `Surge XT` | `instrument` | `.vstpreset` (§2.4) |

VST3 class IDs are the "Audio Module Class" entries returned by `IPluginFactory::getClassInfo` of the installed bundles (Vital also matches the Cubase export's `deviceID`). Trado / Reza / Casal / Surge XT use the JUCE scheme `ABCDEF01 9182FAEB <manufacturer> <plugin code>`; Vital uses the JUCE VST2-compatible ID (`VSTV` + `Vita` + `vital`).

### 2.2 Vital `.clap-preset` Layout (Verified Live in Bitwig 6.1)

```text
Offset  Size  Content
0       4     b"clap"
4       4     uint32_be(len(b"audio.vital.synth")) == 17
8       17    b"audio.vital.synth"
25      N     Compact UTF-8 JSON of the .vital preset
25+N    1     b"\x00" (null terminator)
```


### 2.3 Steinberg `.vstpreset` + JUCE 8 Layout (Trado, Reza, Casal)

All three plugins use the standard 48-byte Steinberg VST3 preset header, a single `Comp` chunk containing the JUCE `getStateInformation()` payload followed by a fixed 60-byte JUCE VST3 wrapper trailer, an empty `Cont` chunk, and a 48-byte `List` footer. Cubase 16.0.5 writes exactly this layout (`Comp@48`, `Cont` at `list_offset` with size 0) for every plugin; Studio Pro 8 writes the same plus an optional third `Info` chunk (`MetaInfo` XML), which Steinberg defines as optional. The container is therefore not the cause of Studio Pro's "Preset file is corrupted" dialog (§2.5):

```text
[Header — 48 bytes]
  0..4    b"VST3"
  4..8    int32_le(1)                          # version
  8..40   ASCII ClassID (32 bytes, uppercase hex)
  40..48  int64_le(list_offset)                # == 48 + len(comp_chunk)

[Comp Chunk — starts at offset 48]
  Payload + JUCE_PRIVATE_TAIL (60 bytes):
    b"\x00\x00\x00\x00\x00\x00\x00\x00JUCEPrivateData"
    b"\x00\x01\x01Bypass\x00\x01\x01\x03\x00\x1d"
    b"\x00\x00\x00\x00\x00\x00\x00JUCEPrivateData"

[Chunk List — 48 bytes at list_offset]
  0..4    b"List"
  4..8    int32_le(2)                          # 2 entries: Comp, Cont
  8..12   b"Comp"
  12..20  int64_le(48)                         # Comp offset
  20..28  int64_le(len(comp_chunk))            # Comp size
  28..32  b"Cont"
  32..40  int64_le(list_offset)                # Cont offset
  40..48  int64_le(0)                          # Cont size (0)
```

**Per-plugin `Payload` format inside `Comp`:**
- **Reza (`ABCDEF019182FAEB566C6E6752657A61`):** Raw UTF-8 `<REZA version="1">...</REZA>\n` (no `VC2!` prefix).
- **Trado (`ABCDEF019182FAEB566C6E675472646F`):** Raw UTF-8 `<TRADO version="1" ...>...</TRADO>` (no `VC2!` prefix). The builder embeds map rows and routing. When present, `<DRUMMER>` carries `<RECIPE>`, JSON in `<STYLE>` and any preserved `<UNMAPPED>` hits.
- **Casal (`ABCDEF019182FAEB566C6E674373616C`):** JUCE `copyXmlToBinary` framing:
  `b"VC2!" + uint32_le(len(xml_utf8)) + xml_utf8 + b"\x00"` (the length excludes the trailing NUL; verified on Casal states written by Cubase 16 and Studio Pro 8)
  where `xml_utf8` is `<?xml version="1.0" encoding="UTF-8"?> <CASAL version="1" ...>...</CASAL>`.

### 2.4 Vital & Surge XT VST3 `.vstpreset` Layouts (Cubase / Studio Pro profiles)

Both use the §2.3 Steinberg container (`Comp` + empty `Cont`); only the `Comp` payload differs. `pack_vital_vstpreset` reproduces the Cubase 16 export file byte for byte when fed the same JSON bytes, and both real plugins accept Pazo-generated states through `IComponent::setState` (a following `getState` returns the Pazo preset name, edited values, and `author: "Valongo Audio"`).

```text
Vital (Comp = JUCE VST2-compatible state, all integers big-endian):
  b"VstW" u32(8) u32(1) u32(0)                     # wrapper header: size, version, bypass
  b"CcnK" u32(152 + 4 + len(chunk)) b"FBCh" u32(2) # fxBank byteSize, magic, version
  b"Vita" u32(0x00010604) u32(0)                   # fxID, fxVersion (Vital 1.6.4), numPrograms
  128 * b"\x00"  u32(len(chunk))  chunk
  chunk = compact .vital JSON + b"\x00" + JUCE_EMPTY_PRIVATE_TAIL

Surge XT (Comp = getState stream, no VstW wrapper):
  sub3 chunk (§6, incl. embedded .wt slots) + JUCE_EMPTY_PRIVATE_TAIL

JUCE_EMPTY_PRIVATE_TAIL = 16 * b"\x00" + b"JUCEPrivateData"   # 31 bytes (no bypass parameter)
```

## 4. Setup, Diagnostics and Trado Files

`pazo setup` links every skill and registers one `pazo-mcp` server with every tool; there are no profiles. It uses whatever is installed: a missing product is reported (`doctor`) and the rest continues, so a musician with only Trado gets the full Trado workflow. Reza and Surge XT are optional. `pazo setup` also copies Casal's factory Vital presets from the installer (`/Library/Application Support/Valongo Audio/Casal/Presets/Vital`, `PAZO_CASAL_PRESETS_DIR` overrides) into the Vital `Casal` bank, touching only files that ship with Casal. It also copies missing Surge XT presets from `/Library/Application Support/Valongo Audio/Casal/Presets/Surge XT` (`PAZO_CASAL_SURGE_PRESETS_DIR` overrides) into the Surge XT `Casal` bank; existing files are preserved, and uninstall removes only files identical to the packaged copies. The [Trado + Pazo product contract](TRADO-PRODUCT-CONTRACT.md) covers note maps, songs for any kit, offline workflow verification and validated map staging.

- `doctor` accepts Trado VST3 or the macOS Trado MIDI AU for installation diagnostics.
- `pazo diagnostics [--out <path.zip>]` creates a local ZIP. It contains the doctor's JSON report, OS and tool versions, and the available Trado and Pazo logs. The command replaces home paths with `~`, redacts credentials and environment assignments in the logs, and prints the archive path and entries for review. Pazo leaves sharing the archive to the user.
- The MCP tool `diagnostics` wraps the same bundle with no arguments: it writes `pazo-diagnostics-<timestamp>.zip` to `~/Desktop` when that folder exists, otherwise to the home folder, and returns the path, the entry sizes and the included and absent logs. A connected agent cannot choose the destination.
- `pazo.log` (`runlog.py`): the CLI and `pazo-mcp` attach a `RotatingFileHandler` (256 KB, two backups) at `<Valongo app support>/Pazo/Logs/pazo.log`, the first place the bundle looks. Events are `start` (entry, version), `cli` (command name), `tool` (tool name, ok, milliseconds, and the exception type on error), `helper` (one call to a native helper: name, subcommand, status, exit code or signal, milliseconds) and `exit` (code). Only an allow-list of keys can be written; arguments, paths, prompts and exception messages never are. Nothing is printed to stdout or stderr, a failure to create the file turns logging off silently, and `PAZO_LOG=off` disables it. A helper `status` is `ok`, `nonzero`, `timeout`, `spawn_failed`, `no_link`, `busy` or `bad_contract`; anything else is written as `other`. The native helpers (`pazo-midi`, `pazo-link`) keep no log of their own by design: Pazo records their calls.
- `read_live_session`, `read_live_part`, `apply_live_edit` and `revert_live_edit` expose Trado instances and edit records. The song payload has no note-map field; the active map changes by the `note_map` path. Before adding a route, the assistant confirms the instance, its active map, downstream kit and inherited channel with the musician. Pazo checks song payloads and revisions. Live changes are in memory. Use Trado to save them as a song file. Use `replace_all: true` only for deliberate live payload replacement after reviewing `would_clear`.

### Trado authoring and staging

The standalone map is `TRADOKIT` XML version 1. Songs and Trado Link payloads are schema-1 JSON with `type: "song"`. Save new songs as `.tradosong`. Pazo's Drummer style validator accepts only schema 1 for standalone `.style` or recognized JSON and for entries in the song's top-level `styles` array. The bundled examples and `doctor`'s declared Pazo style baseline use schema 1. Recipes in generated songs reference embedded styles by ID. Compiled plugin state uses the separate `TRADO` XML version 1 payload in §2.3.

- `create_trado_note_map(relative_path, mapping, instance_channel=None)` takes the exact instrument, kit, MIDI mode and routing (with version when known), evidence for that same target and a numeric assignment with a reference for each row. Unofficial evidence requires user confirmation and an uncertainty description. Folded roles require a documented choice. Ask for the missing assignment when the kit or notes are ambiguous. A partial map needs at least one confirmed row, nonempty `omissions` and `accept_partial: true` after the musician agrees. The creation coverage contains the target, source, row references, choices, omissions and routes. The generated XML contains the map itself. Retain the mapping input or coverage report for provenance when sharing or regenerating it.
- `validate_trado_note_map(relative_path, instance_channel=None)` checks the same XML and MIDI route rules, including duplicate effective channel/note pairs. If an inherited row shares a note with an explicit row and the root has no channel, the caller must supply the intended instance channel. The validator also reads Trado-saved maps with no root name.
- `pazo trado song generate <song.json> --map <map.xml> --out <song.tradosong>` checks the supplied song against the selected map, including instrument settings, locks, manual rows and emitted recipe roles. Generation succeeds with a partial map that covers every used reference. Missing or ambiguous routes leave no output. Over MCP, the assistant writes the song with `write_workspace_file` using only the roles `validate_trado_note_map` reports as routed. Generic `validate_asset` and `pazo validate` take neither a selected map nor an instance-channel override. They attempt a native load for locally valid songs if `pazo-midi` is available and warn when the native check cannot run.
- For a note map, `save_to_library(path, overwrite=False, instance_channel=None)` and `pazo trado map load <map.xml>` revalidate the source and copy its bytes to `<valongo_app_support_dir>/Trado/Kits/<stem>.xml`. An identical file reports `already_saved` (CLI: `already_staged`) without rewriting. Replacing different content requires `overwrite=true` in MCP after user confirmation or `--overwrite` in the CLI. Destination symlinks, junctions and non-regular files are rejected. The result gives the destination, the status and the exact **Note map → Your note maps → \<filename stem\>** selection. Pazo reports staging. The musician applies the map in Trado.

| Workflow | CLI |
|---|---|
| Diagnose Trado | `pazo doctor` |
| Create a map | `pazo trado map create <mapping.json> --out <map.xml>` |
| Validate a map | `pazo trado map validate <map.xml>` or `pazo validate <map.xml>` |
| Stage a map | `pazo trado map load <map.xml>` |
| Generate and validate a song | `pazo trado song generate <song.json> --map <map.xml> --out <song.tradosong>` or `pazo validate <song.tradosong>` |

The dedicated `trado` commands accept `--instance-channel`. Keep the song and map as separate files, apply the map in Trado, then open the song and confirm Song Mode for the arrangement. Link leaves the source files untouched. [The offline workflow test](TRADO-PRODUCT-CONTRACT.md#offline-workflow-check) covers authoring, validation and a fake Link edit using synthetic fixtures. A separate headless check can verify files together with `pazo-midi info --song <song.tradosong> --plugin trado --kit <map.xml>`. Real-client reconnect, map menu loading, audible routing and real-host live timing and revision behavior remain release checks.

## 5. Live Session Bridge

The Pull/Push bridge is the only way Pazo **fills or changes** the open session.

- **In-memory source of truth (zero *Save song* friction).** The live plugin instances own the current state, not a linked song file on disk. Pazo never requires the user to save first, never overwrites user song files, and works identically on unsaved manual tweaks, factory songs, *Start empty* sketches.
- **The DAW belongs to the user.** Pazo never edits the DAW project. If the user wants a brand-new track, the user inserts the plugin instance in their DAW and Pazo pushes into it (or uses `.casalsong` / `C132`). Existing instances update in place.
- **Transport:** the `Link` shared-memory bus (layout 1, `/valink1.<uid>`), reached through the `pazo-link` C++ binary that trado-casal's `make build` installs in `<userApplicationDataDirectory>/Valongo Audio/bin/pazo-link` (macOS: `~/Library/Application Support/Valongo Audio/bin`). The seqlock lives only in C++ (`common/LinkBus.h`); Python never touches shared memory.
  - **Layout 1 contents (`Kind::trado` and `Kind::reza` included, so suite integration needs no new segment name):**
    - `Kind::trado` and `Kind::reza` in `Kind`.
    - `activePart` (`uint8_t`), `songMode` (`uint8_t`), and `playing` (`uint8_t`) in `Presence`'s existing reserved bytes (no `unsaved` gate needed).
    - `editRev` (`uint32_t`) as a new `Presence` field, bumped on **every state change** (user edit, Pazo patch, or undo), so Pazo can check it with `list` without a pull. Acks return the resulting `new_edit_rev`.
    - Two header generation counters on separate cache lines: `pullGeneration` and `pushGeneration`.
    - Reserved shared musical state in the 4 KiB header (`root`, `scale`, `energy`) for live `Kit Key` and shared energy. `root`/`scale` are written by whoever publishes the harmony, in the same step (not a second source); `energy` gets a single writer, chosen when shared energy is specified.
  - **On-demand exchange folder:** `<userApplicationDataDirectory>/Valongo Audio/live/` (macOS: `~/Library/Application Support/Valongo Audio/live/`). Written **only** during an explicit `pull` or `push` — zero periodic disk I/O (`E62`). Payloads reuse each plugin's native song/kit format (`.casalsong`, `.tradosong`, `<REZA>` XML) plus minimal metadata (`id`, `gen`, `editRev`) so Pazo reuses its existing validators and builders.
  - **`pazo-link` commands:**
    - `pazo-link list` → JSON of live instances: `id`, `kind` (`casal`/`trado`/`reza`), `track`, `song_name`, `active_part`, `song_mode`, `playing`, `edit_rev`.
    - `pazo-link pull` → bumps `pullGeneration`, waits briefly (up to ~250 ms) for live instances to atomically dump their current in-memory state + monotonic `editRev` to `live/<id>.{json,xml}`, and returns the snapshot index JSON.
    - `pazo-link push` → bumps `pushGeneration` once Pazo has atomically written validated `live/<id>.patch.{json,xml}` files (each tagged with its expected `editRev`) for all touched instances in one batch, waits briefly for `live/<id>.ack.json` acknowledgements, deletes them, and returns per-instance status (`applied`, `queued`, `conflict`, or `timeout`) with `new_edit_rev`. A later cancellation of a queued patch arrives in the next snapshot, never as a stray ack.
    - `pull` and `push` hold an `flock` on `live/.lock`; a second Pazo session at the same time gets `busy` instead of mixing files.
    - Every snapshot and ack carries `gen` (the generation that requested it); files from another generation (an interrupted run) are ignored and deleted.
    - Missing binary or exit code 2 (no bus): the bridge tools return `bridge_unavailable` and Pazo cannot read or edit the open session.
- **MCP tools:**
  - `read_live_session()` → runs `pazo-link pull`, reads every live instance snapshot from `live/` (deleting each file once read: snapshots contain the user's songs; Pazo keeps them in memory for the session), and returns a compact view per instance (§5.1).
    - `detected_instance_count` counts discovered instances; `instance_count` counts the views received. If any detected instance has no usable snapshot for the current generation, the result is `ok: false`, `status: partial`, with per-track errors. The available views remain readable, but edits require a fresh, complete pull.
    - The helper waits up to 2,000 ms by default and returns sooner if all instances reply. Set `PAZO_LINK_PULL_TIMEOUT_MS` (1–4,000 ms) in the Pazo MCP server environment to override it. This does not change the push timeout.
  - `read_live_part(id, part)` → one whole part from the in-memory snapshot, without pulling (§5.1).
  - `apply_live_edit(edits)` → takes `ops`, a file `path` or a whole `payload` per instance (§5.1) and validates every resulting payload; **all or nothing:** right before writing, compares each touched instance's `edit_rev` from `pazo-link list` with its snapshot and, if any changed, writes no patch and reports which instance the user edited (a chord change must never leave the song with two harmonies); then writes all `live/<id>.patch.{json,xml}` files atomically (temp file + rename) with each instance's `editRev`, runs **one** `pazo-link push` so Casal, Trado, and Reza transition together, and reports per-instance results (applied immediately, queued for next part boundary, or rejected due to concurrent edit). If an instance still rejects in the remaining milliseconds, Pazo reverts the ones that applied by pushing their pulled snapshot, expecting the `new_edit_rev` from their ack. A failed push says why at the top level: `conflict` (the instance changed), `error` (the plugin rejected the value; its message is in `error` and in the results) or `timeout` (no answer: closed, removed or busy). A push where some applied and others did not answer is `conflict_reverted`. `revert_live_edit` uses the same three for the instances it could not revert. Returns an `edit_id`.
  - `revert_live_edit(edit_id)` → pushes the pulled snapshot of every instance that edit touched, as one ordinary push expecting each ack's `new_edit_rev`: if the user edited or undid something after the change, that instance rejects and Pazo overwrites nothing. This is how the user undoes a multi-instance change ("Pazo, undo that"); `Cmd+Z` in a plugin only undoes the instance with focus.
- **Concurrent user edits while the LLM thinks (`editRev`, zero plugin conflict UI):** if an instance's `editRev` still matches the pulled snapshot, the patch applies automatically. If the user edited that instance while Pazo was generating, the plugin **silently rejects the patch** (never overwriting user work) and writes `live/<id>.ack.json` (`status: "conflict"`, current `editRev`). Pazo informs the user in chat and offers to re-pull and reapply — no modal or *Apply / Discard* conflict UI is needed in C++ plugins.
- **Queued patch vs. user edit:** if the user edits the part that is waiting for its boundary, the user wins: the instance drops that patch, its notice says "Pazo · <part> cancelled", and it reports `last_patch_cancelled` in its next snapshot (cleared once dumped). Pazo sees it on its next pull and offers to reapply across all instances.
- **Parts go by position.** Trado and Casal follow each other's active part by index (`activePart` 1–32), and the user may order and name parts as they like. When a request touches both plugins, Pazo pairs parts by position and uses names only as labels; if the names at one position differ, it says so instead of guessing.
- **When the change sounds & Undo:** parts that are not playing are replaced at once; the playing part at its next boundary (Casal `Advance` / Song Mode section change; Trado's part-change mode; Reza's next hit/bar); immediately with the transport stopped. Each push is **one undo step** ("Pazo") in each plugin instance it touched (multi-instance undo goes through `revert_live_edit`), with a simple read-only "Pazo · <parts>" notice.
- **Vital (zero-config MIDI only):** no live API and no `Vital.config` patching (`pazo` never mutates Vital's global MIDI Learn). Casal drives Vital strictly via zero-config MIDI (`Velocity`, `CC 1`, `CC 74`, pitch bend; each preset decides what those lanes modulate); Vital's Macros stay for the user in Vital or DAW automation. To change a Vital patch, Pazo rewrites the `.vital` preset and tells the user to re-select it.
- **Reza:** joins in a second phase using the exact same Pull/Push hook (`Kind::reza`, `<REZA>` XML dump/patch + 1 undo step — no linked `.rezakit` file required).
- **Windows & Logic AU:** on Windows, only segment open/map changes (`CreateFileMapping` + `MapViewOfFile`, `Local\valink1.<user>`); the `pazo-link` CLI, JSON, `live/` folder, and install path (`%APPDATA%\Valongo Audio\bin`) stay identical. On Logic Pro Apple Silicon, if `E62.5` finds that out-of-process AU sandboxing blocks `shm_open`, the same `live/` snapshot/patch files can fall back to a signal file or manual Sync button without changing the payload format.

### 5.1 Compact Live Read and Edits by Path

Only Pazo changes: `pazo-link`, the bus, the `live/` files and the plugins (Casal, Trado, Reza) stay as they are, because Pazo already keeps every pulled payload in memory and the plugins keep receiving a whole song or kit.

- **Summary, not payload.** `read_live_session()` keeps pulling everything into memory but returns, per instance, a `view` instead of `payload`:
  - **Casal:** one entry per song part (`len(payload.parts)`) with the part's `name`, `bars`, `key` and `chord`, its pattern's other fields (`voice` included), and only the lanes that differ from the same lane in an empty pattern (a fixed table, `tests/fixtures/live/README.md`), each lane's `steps` cut to its `length`; a lane's `direction`, `rotate` and `rate` appear only when not default. Pattern `N` is `tracks[0].patterns[N-1]`. The plugin's payload has no song `name`, `bpm` or `key` (the name is the instance's `song_name`, the key is per part; they are copied if a payload has them). `tracks[0].active` follows playback, so it is not shown and is not a user edit.
  - **Trado:** one entry per part with `name`, `length`, `bars`, `groove`; only rows with a hit inside `length`; `steps` and per-step strings (`vel`, `acc`, …) cut to `length`.
  - **Reza:** kit name, the 21 `<MASTER>` attributes, and per voice its `path` (which carries the XML `index`) and `model` (the engine), `tune`, `decay`, `tone`, `punch`. Numeric attributes are JSON numbers.
  - **Paths in the view.** Every part, lane, row and voice carries the `path` that edits use, so the model copies addresses instead of building them.
  - **Nothing hidden silently.** Each view has `hidden`: `patterns` (paths of Casal patterns past the song's parts with a non-empty lane; pattern fields alone play nothing), `steps` (non-empty steps past a `length`; in Trado, hits) and `tracks` (extra Casal tracks, which a live instance does not have). Empty is `{}`.
  - `part_alignment` covers the song parts. A row has `missing: true` when any participating Casal or Trado instance lacks that part. Name and bar mismatches compare the parts that are present.
  - Budget: the 2-part host-test session (2 Casal, Trado, Reza) fits in 10,000 characters of compact JSON (7,486 measured). A test checks it against the real fixtures. The four live tools send their result as one compact JSON text with no structured copy: the MCP SDK indents a returned dict, which makes the same views 13,500 characters. The whole `read_live_session` result for that session is about 8,900 characters.
- **Detail on demand (`read_live_part`, new tool).** `read_live_part(id, part)` returns one whole part (Casal: every lane, all 32 steps, with `length`; Trado: every row, 64 steps) or, for Reza, `part` = `"master"` or a voice index (all its attributes: 21 for the master, 55 per voice). It reads Pazo's in-memory snapshot and never pulls, so it costs no bus round trip and cannot move `edit_rev`. Without a pulled snapshot it returns `not_pulled`; a part that does not exist, `invalid_path`.
- **Edits by path.** Each `apply_live_edit` entry carries exactly one of `ops` (the normal way), `path` (a whole song or kit read from a file) or `payload` (the same, sent as content). An unknown key in an entry (an instance setting such as `song_mode` beside `path`, say) is `validation_failed`, never ignored; those settings are `set` ops, sent in a later call after a `path` or `payload`:
  - **Files (`live_files.py`).** An entry's `path` is relative to the workspace, or absolute inside the workspace or the plugin's own library (`Trado/Songs`, `Casal/Songs`, `Reza/Kits`); links are resolved first, and any other folder, type or size over 4 MiB is refused. The content goes through the same checks and `replace_all` rule as a `payload`. A Casal song with several tracks is reduced to one: `track` (name, or position from 1), else the track named like the instance, else an error that lists them.
  - **Kit Key.** `kit_key` (a note name) on a Reza entry sets `master/master_macro_tune` with the calculation of Reza's own menu, after the entry's other changes. It works alone or with `ops`, `path` or `payload`, and leaves `master_macro_tune_scope` as it is.
  - `{"op": "set", "path": P, "value": V}` replaces the value at `P` (a scalar, a step, a lane, a row, a whole part). Setting a Trado row for an instrument the part lacks adds it, as do the omitted keys below; any other missing path is an error.
  - `{"op": "copy", "from": P1, "path": P2}` copies one subtree onto another of the same kind inside one instance (part to part, lane to lane, row to row, voice to voice).
  - `{"op": "clear", "path": P}` resets a part, lane or row to its empty value (the value an empty pattern or row has in the plugin's own export).
  - **Paths:** `/`-separated. Parts by position `1..32` (as `active_part` and `part_alignment`); Casal lanes as `<part>/lanes/<key>` with the payload key (`lanes/` is needed because `velocity` is both a pattern field and a lane); other Casal fields as `<part>/<field>` (Trado: `name`, `length`, `bars`, `groove`, `recipe`, `locks`, `fillsWheel`); Trado rows as `<part>/<instrument>`; the styles a song carries as `styles/<id>` (Casal: those of the first track); steps by position `1..n` (`1/lanes/gate/3` and `1/kick/3` mean a step of `steps`); Reza `master/<attr>` and `voice/<index>/<attr>` with the XML `index` (`0..15`).
  - Setting a song field on a missing part reports the requested path and part position. Invalid bar values are reported at `<part>/bars` using the same one-based position.
  - **Values.** `set` takes what the views and `read_live_part` return (their `path` keys are ignored). A whole lane or row needs `steps`, and its omitted fields take their empty value. A short step list or string writes from step 1 and keeps the steps past it. A whole Casal or Trado part needs `lanes` or `rows`: unlisted ones are emptied or removed, an unlisted `recipe` is dropped, other unlisted fields stay. A Reza voice or `master` updates only the attributes given. A value of another JSON type than the current one is an error, and so is a `length` with decimals. A CC lane keeps its `controller` when a whole lane omits it; a lane also takes `controller` (CC lanes) and `locks`.
  - **Omitted keys.** `set` also creates the keys the plugins leave out while unset: Casal `name`, `bars`, `key`, `chord`, `alternatives` (in the song part), `recipe` (in the pattern), chord cell `steps`, lane `controller` and `locks`; Trado `name`, `bars`, `groove`, `recipe`, `locks`, `fillsWheel`; and the keys inside those objects (`<part>/groove/swing`). Any other missing path is still an error; the live checks judge what was created.
  - **Limits.** `copy` works on whole parts, lanes, rows and voices (a voice keeps its `index`, `midiNote` and `outputBus`, which are routing; a lane copied onto a CC lane brings its `controller` or keeps the target's; a part copy includes its `name`; a Trado row copy may create the row). Clearing a part empties its lanes or rows and drops `recipe`; name, bars, harmony and pattern settings stay, as does each CC lane's `controller`. Ops cannot add song parts: a whole part past the song cannot be set or copied onto. The per-step fields of an existing Trado row always count as present. Instrument names and value ranges are left to the validators.
  - **Live checks (`live_validate.py`).** After the asset validators, a Casal or Trado live payload (from ops or whole) must also pass the plugin loaders' limits: known keys only, step and field ranges, instrument keys (the 21 roles or `name:<row>`), lane names and per-lane options, inline voicing/strum/passing blocks. Asset validation (`validate_asset`, builders) is unchanged. Ops are also refused when the instance would not play them: `root`/`scale` under a part `key`, a part `chord` with own harmony, `voice`/`pitchA` under a voice lock (those fields are compared whatever else the batch changes; whole-part copies are allowed). Embedded styles are checked whole, each reported as `styles/<id>: …` (`validate_trado_style`, Casal's style validator, unique ids). Not checked: custom qualities and progressions (only their ids); whether a Trado instrument has a row in the instance; steps past a `length` or on a switched-off lane.
  - Pazo applies the ops in order to a copy of the in-memory payload, runs the existing validators on the **whole** result, and writes that whole payload as the patch. The model never sends or receives the full payload.
  - If an op makes hidden steps audible (a larger `length`), the result lists them in `revealed` as `{path, steps}`, so old content does not come back unnoticed. Only old content still holding its value after the last op is listed (Casal: non-empty steps; Trado: hits).
  - A Casal edit that leaves changed step values past the final lane `length` preserves those values and returns a per-instance `warnings` entry for each affected lane. Each entry has `code: "inaudible_steps"`, the lane `path`, the one-based `steps`, the final `length`, and a `message`. Extending the lane to include the writes in the same edit avoids the warning.
  - The result lists per instance the changed paths with `before`/`after` (up to 20, with the total in `change_count`) and a `view` of the affected parts, master or voices. Payload edits also show song or kit metadata. Their diff compares the pre-edit snapshot with the refreshed payload, falling back to the submitted payload under the refresh rules below. Large diff values are summarized. Each acknowledgement's `status` distinguishes `applied` from `queued`. If a batch fails during the push, its payload entries report `attempted_changes` and `attempted_change_count` alongside the original acknowledgements and any rollback results.
  - Ops that change nothing are not pushed: that instance reports `unchanged` (there is no `edit_id` when no instance changes). It still passes the `edit_rev` pre-check, so a user edit shows as `conflict`. Reza is compared as XML, with `5` equal to `5.0`.
- **Recipes and styles.** A plugin's Pull holds a part's `recipe` **and** the steps it generated (Trado `rows`, Casal `lanes`), and it keeps the steps of a patch as they are: Trado's `trado::drummer::batch::plan` copies a part with `rows` and only stores its recipe, and Casal's reader lets the `lanes` of a pattern win over its `recipe`; the generator runs again only for a part that arrives without them (pinned by `test_drummerbatch.cpp` and `test_casal_preset.cpp` in the plugin repository). Changing `recipe` by Link was therefore a silent no-op (live case: Trado `Bajada` X 0.37 → 0.90 left every step as it was). `apply_ops` now tracks, per part, whether the batch changed its recipe (`<part>/recipe[/…]`, Trado `<part>/fillsWheel`) or a style the part uses, and whether it wrote its steps (a whole part, a row or a lane; a Casal lane's `locks` and `controller` do not count). A part with a changed recipe or style and no step edits runs its recipe again:
  - **No locks:** its `rows` (Trado) or `lanes` (Casal) are dropped from the patch and the plugin regenerates them with its own engine (a Casal CC lane that has a `controller` is sent with that field alone, so it keeps its CC number); the result lists `regenerated: [{path, by: "plugin"}]` plus a note, and the `view` is read back from the plugin after the push. A Casal pattern also drops what its new or previous style writes outside the lanes (`rate`, `seed`, `pitchA`, `pitchB`, `voice/mode`, `voicing`, `voiceLeading`, `strum`, `passing`), which would override the new result; what neither style declares, what the batch sets itself and what a voice lock replaces stay.
  - **Trado with `locks`:** the plugin leaves a locked row empty when it regenerates, so Pazo sends all the rows: the locked ones as they are, the unlocked ones from `plan_trado_recipe` (`regenerated … by: "pazo", kept: [locks]`).
  - **Casal with locked lane steps:** refused (`invalid_op`, lanes named), because Pazo does not run Casal's generator around locks; edit the lanes, or free them in the same batch (`P/lanes/<lane>/locks` = `[]`).
  - A recipe or style set to what it already is regenerates nothing, so what the musician played by hand stays.
  - `{"op": "set", "path": "styles/<id>", "value": <style>}` inserts a style or replaces the one with that id (`value.id` must equal `<id>`; ids are 1..64 of `a-z`, `0-9`, `-`, `_`); `{"op": "clear", "path": "styles/<id>"}` removes it and `live_validate` rejects it while a recipe still names it. The `view` lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns one whole style. Before a push, each embedded style that a batch adds or changes also goes through `pazo-midi info --style FILE --plugin trado|casal` (the plugin's own parser; a choke clash or a gap in the coverage of `anchor` is refused with its message). Casal is checked as the whole song through `pazo-midi info --song`, as its Link reads the patch: a song's styles may bring voicings, strums and passing chords of their own, which a style checked alone would not know. Without a `pazo-midi` that has `--style` (exit 2) nothing is added to the checks and the plugin still decides when it loads the patch.
- **Part ops.** `add_part` (`from`, optional `name`) appends a copy of that part; `remove_part` (`path`) moves later parts and their Casal pattern slots up. A song keeps 1..32 parts. Each instance is edited on its own: send the same op to every Trado and Casal in one call. Checked in a host (Ableton): add and remove with transport stopped or running, and in Song Mode; removing the playing part in Song Mode is a known bug.
- **Whole-payload guard.** A `payload` that would empty content the snapshot holds fails with `would_clear` unless the entry sets `"replace_all": true`. Content lost means: a Casal part whose lanes or `recipe` are gone, whose `gate` had hits and now has none (without a `recipe`), or a missing non-empty lane; a Trado part or row left without hits; a Reza voice or `<MASTER>` missing or lacking attributes. A missing Casal pattern slot counts even when empty, because the plugin resets its settings: this is the failure of the host test (finding 2). Pazo's own Casal songs have one pattern per song part, not 32, so pushing a whole new song to a live Casal always needs `replace_all`.
- **Several edits after one read.** After a successful push or revert, Pazo runs one internal `pazo-link pull` and replaces the snapshot of each pushed instance whose `edit_rev` equals the ack's `new_edit_rev`, always with the pulled payload (a snapshot shows a queued part as it will be; replacing a queued patch can keep the revision, so the revision alone does not prove the payload). An instance at another revision, or a failed pull (`refresh_error`), keeps the pushed payload as its base. Instances the model has not touched keep the snapshot it last read; a changed one is still caught by the `edit_rev` pre-check, which asks `pazo-link list` again (3 tries) before reporting `instance_gone`, as the list can briefly omit a live instance. The same internal pull returns `cancelled_patches` from earlier pushes (finding 3, as far as the bus allows: a cancellation still happens later, at the part boundary).
- **Unchanged guarantees.** The patch is still a whole song or kit with the expected `edit_rev`; the `pazo-link list` pre-check, the plugin-side `conflict`, the boundary queueing, the user-edit cancellation, and `revert_live_edit` (pushing the stored `before_payload`) work as today. With several edits in a row, `revert_live_edit` undoes the latest edit of an instance; an older one returns `conflict`, as any revert after a later change does today. Pazo refuses it itself, without pushing, because a kept revision would let the plugin accept it. Once the latest is reverted, the one before is the latest, so edits can be undone newest first: Pazo makes it expect the revert's `new_edit_rev`, unless something else had changed the instance between the two edits (then it stays a `conflict`).

## 6. Multi-Synth Support — Surge XT

Adds **Surge XT** (`org.surge-synth-team.surge-xt`) alongside **Vital** as a first-class, open-source synthesizer inside `pazo-mcp` so sessions can mix timbral engines without adding external MCP dependencies.

- **Hybrid synth selection (3-tier priority):**
  1. **User prompt override** (global or per-track, e.g. *"Vital on bass, Surge XT on pad"*) always wins.
  2. **Environment & user preference:** `pazo doctor` detects which synths are installed; a user preference (`auto` | `vital` | `surge`) constrains selection so Pazo never targets an uninstalled synth.
  3. **Automatic per-track selection (`auto` when both are installed):** the LLM chooses per track by the sound the brief needs, knowing each synth's distinctive tools — **Vital:** custom wavetable frames and wavetable motion, warp/FM/RM between oscillators, spectral morph, formant/comb/phaser filters; **Surge XT:** 11 oscillator algorithms (FM2/FM3, Karplus-Strong `String`, `Twist`, `Window`, `Alias`, S&H noise), scene FM routing and ring mod, many analog-modelled filters, 40+ waveshapers, Scala (`.scl`/`.kbm`) tuning — announcing its per-track choices briefly to the user.
- **Native pure-Python authoring inside `pazo-mcp` (no external MCP):**
  - `src/pazo/surge_author.py` + `src/pazo/builders/surge_state.py` synthesize original Surge XT `<patch>` XML wrapped in `.fxp` with physical-unit parameter helpers (`_hz`, `_ms`, `_s`, `_db`, `_cents`), avoiding any runtime dependency on external MCP servers (such as `surge-xt-mcp`) or open OSC plugin instances during offline authoring.
  - Pazo's portable authoring profile writes revision 22. Verified against the official Surge XT 1.3.4 VST3 and CLAP binaries: the plugin loads all five roles and saves native revision 24, retaining the MIDI contract and embedded wavetables. The 32-byte `sub3` header and XML layout are shared by native `.fxp`, `.clap-preset`, VST3 and AU state.
  - `doctor().surge` discovers CLAP, VST3 and AU versions using bundle metadata, Windows PE version resources and Linux package metadata where available. Pazo selects revision 32 for verified 1.4.2 installations and portable revision 22 when versions are legacy, absent, unknown or mixed. `create_surge_preset` and `list_surge_parameters` accept an explicit `target_version` (`1.3.4` or `1.4.2`); edits follow the input patch revision. Audio validation checks the actual AU version before loading newer patches and caches results by that version.
  - Surge XT 1.4.2 adds version-gated filter models/subtypes, corrected Wavetable playback, new Modern oscillator options, Floaty Delay and Convolution with original embedded IRs, and 16 Formula outputs (8 for the legacy profile). Original Formula Lua is serialized as source; Wavetable Script source may accompany precomputed frames for later regeneration in Surge. Pazo's IR builder writes compatible Binn objects in raw Zstandard frames in Python, while edits and host-preset exports preserve native compressed data byte-for-byte. The existing native IR and snapshots are retained when editing parameters. Replacing an IR inside a native compressed block requires Surge's editor.
  - Verified with installed Surge XT 1.4.2 AU/VST3: all five roles load and resave in revision 32. A patch combining Xpander subtype 14, Modern oscillator switches, Floaty Delay, original Convolution IR and Formula output 16 round-trips through VST3 and passes AU audio validation.
- **MIDI contract & validation:**
  - A zero-config `Casal <-> Surge XT` MIDI contract matching Vital (`Velocity`, `CC 1` via Mod Wheel, `CC 74` via `Macro 3`, pitch bend `±2` by default). Surge XT's own map puts Macros 1, 2 and 4–8 on `CC 41`, `42` and `44`–`48`.
  - Optional offline audio validation through the shared `validate_audio` (macOS AU host compiled on first use into a cache folder; `status: "unavailable"` elsewhere), with the same per-role checks and thresholds as Vital, so the `pazo` package remains 100 % pure Python.
- **Dedicated skill (`skills/surge-preset/`):** self-contained `SKILL.md` (+ `references/`) mirroring `skills/vital-preset/` (same headings, same open sound-design rules in §6.1), and `skills/pazo/SKILL.md` per-track Vital vs. Surge XT routing guidance.
- **Future Live Bridge extension (optional):**

### 6.1 Open Sound Design (Vital & Surge XT)

Preset authoring never prescribes a timbre. Earlier role templates pre-filled a complete subtractive patch and the contract required a filter, timbral velocity and fixed macro names, so every song converged on the same "saw into low-pass with reverb" sound. Current design:

- **Neutral start:** `create_vital_preset` starts silent (all oscillators, filters and FX off); `create_surge_preset` starts from Scene A with no filter or waveshaper. The author must choose a wavetable (Vital) or oscillator algorithm (Surge XT) for every enabled oscillator.
- **Known names only:** both synth tools reject a parameter or modulation target the synth does not have and name the closest ones. `builders/vital_params.py` lists the settings the installed Vital 1.6.4 reports; the Surge XT list is the patch template. Oscillator controls in Surge XT take the name and range of the chosen type (`OSC_TYPE_PARAMS`).
- **LFO shapes (Vital):** `lfo_shapes` takes a name, `steps` or `points`.
- **Roles set voice behavior and neutral routing:** voice mode/polyphony, legato/portamento, `velocity_track` / `vca_velsense`, neutral output level; Surge XT also gets its two silent send FX slots, unity LFO magnitudes, and overridable Wide filter topology for polyphonic roles; bass and melody start Serial 1. Existing presets retain their values.
- **Errors only for what cannot work:** author/brand hygiene, MPE off, a sound source with no silent routing, a source chosen for every enabled oscillator, and no per-voice source on a global Surge XT parameter (it crashes).
- **Warnings for what may be the design's choice** (`vital_preset_warnings`, `surge_preset_warnings`; returned by create, edit, `validate_asset` and `validate_audio`): `CC 1` or `CC 74` that moves nothing, a macro routed without a name or named without a route, a pitch bend range other than `2`, a chord or pad role with fewer than 4 voices, a routed Surge XT LFO at zero magnitude. Macros are optional (0–4 in Vital, 0–8 in Surge XT), and there is no unison, oversampling or CPU limit. Stereo width, sends and low end are the author's and the DAW's.
- **Pitch bend range:** free in the preset (`pitch_bend_range`), but Casal must use the same one. A `.casalsong` carries it (`settings.slide.bendRange`); a Link patch does not, so there the user sets it in Casal.
- **Surge XT scenes:** every Scene A name works for Scene B with `b_` in front; `scene_mode` and `split_key` choose what plays. Role defaults go to both scenes.
- **Skills state facts, not taste:** the tables in the synth skills say what exists and how it behaves, with no timbre tied to a role. Hardware-family recipes stay in `REFERENCE-MATCHING.md`, read only when the brief names one.
- **Quick Mode (opt-in):** `vital-preset`, `surge-preset` and `reza` share a `Quick Mode` section for one preset, voice or kit on explicit request (never inside a `pazo` session or for factory banks): no questions, catalog, references, render or audio validation; the write-time contract check (`validate_asset` for Reza) replaces them, and the answer says audio was not checked. No tool or code changes: `create_*` never renders.
- **Audio validation (`validate_audio`):** it fails only on a silent preset, voice or 4-note chord and on a Kick A off `kit_key` (its note is read where its pitch sweep comes to rest: 150 ms windows every 50 ms, until two agree within 30 cents or the kick has faded). For a synth, `responses` says whether velocity, `CC 1` and `CC 74` change anything audible (timbre, level, stereo, tail or pitch); one that does not is a warning. Active RMS, peaks and stereo width come back as metrics. Full synth validation also measures a three-second note at the role pitch with deterministic and original phases (`held_note`). It reports side/mid ratio, bounded stereo width, low-band stereo and sustained centroid/high-band spans (10th–90th percentile, active 100 ms frames from 250 ms after onset, above 2 kHz high band). Short decays with insufficient active frames report null motion. These are descriptive data with no aesthetic pass/fail threshold. Routed ordinary Surge LFOs at zero base magnitude generate warnings. The tool never changes the file.
- **Arturia audio (`arturia_audio.py`):** `validate_audio` also renders `.vstpreset` and `.aupreset` files of the verified Arturia models (`role` required), found by the archive ID in their state. It measures velocity, `CC 74`, `CC 71`, `CC 77` and `CC 1`, each lane in a plug-in of its own because a controller edits the parameters, plus the natural-phase `held_note`. These synths never play equal notes alike: each end of a lane is rendered twice, the smallest difference counts, and it must exceed the shared threshold and 1.5 times the variation between equal notes. Only silence fails; a dead lane is a warning, since the design may not need it and many models expose no control to fix it.
- **No repeat renders:** inside one `pazo-mcp` process, an item whose file content (SHA-256), kind, role and `kit_key` match an earlier **passed**, audio-checked result returns that result with `cached: true` and no render. Failed and unavailable results are never cached. `create_*` and `edit_*` still never render (Quick Mode above).
- **Vital palette exposed:** custom wavetable frames (`harmonics`, `pulse`, `formants`, `samples`, `shape`), multi-frame built-ins (`pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped`, `noise`), warp/FM/RM, spectral morph, stack styles, all 14 oscillator destinations (`3` = Effects, `4` = Direct Out).
- **Parameter discovery:** `list_vital_parameters(prefix=..., search=...)` and `list_surge_parameters(search=..., effect=..., target_version=...)` expose targeted facts; FX controls have source-checked names, raw ranges and units for both versions. `list_arturia_parameters(instrument, search=...)` asks the installed plug-in itself (VST3 `getParameterInfo` and `getParamStringByValue`, in the isolated host, once per process): label, value in `Default`, unit, the name of every switch position, and the value shown at five points of a continuous control. Pazo ships none of that text; when the plug-in is missing or does not answer, the list has only names and ranges, and `details` gives the reason.
- **Arturia versions:** the control map was checked on the versions in `AUTHORING_VERSIONS`, which are used as they are. Any other version of the same model is asked once per process: Pazo writes a different value to every control, loads the state and keeps the controls whose parameter shows that value, twice. Switches take the number of positions the plug-in reports. Under 75 % of the synth's own controls the version is refused. When the set of built-in effects differs, `fx<slot>_type` is left out, because the plug-in does not name the loaded effect. A reordered effect list with the same effects cannot be detected. Asking for a control the installed version lacks is an error; there is no other notice.
- **Arturia built-in effects (`arturia_effects.py`):** one table gives the slots, the loadable effects and the field and parameter id of every setting of the 19 models with a rack; `Jun-6 V` has fixed effects. Names are `fx<slot>_type`, `_on` (`_bypass` in `CZ V` and `DX7 V`), `_mix`, `_send`/`_send_level` where they exist, and `fx<slot>_<effect>_<setting>`. The loaded effect and a few switches exist only in the preset state: they have no id, their position names ship in the table, and they are verified in the state after a fresh reload instead of through the Audio Unit. The listing shows slot 1's own controls plus an `effects` summary; `search` returns the settings. `create_arturia_preset` returns `warnings` for settings of an effect that is not loaded, is off or has no mix or send level. Loading the trance gate on an empty step pattern turns every step on, as `Memory V` and `Synthx V` do, because an empty one mutes the synth.
- **Skills:** each patch's identity (source, filter or none, envelope) is decided from the brief before authoring, and tracks of one song should differ in architecture unless the brief asks otherwise.

## 7. Pazo Surge XT Skin

Ships an original, standard **Surge XT** skin (`Pazo.surge-skin`, Skin Engine `version="2"`) designed to make Surge XT calm, structured, and immediately readable for **any** preset (factory, third-party, or Pazo-authored) without hiding synthesis features.

### 7.1 Visual Identity & Original Assets

- **Brand mark:** Original geometric Pazo gable-arch & 3-bar harmonic keystone emblem (`PAZO / FOR SURGE XT`) in SVG.
- **Color system (Architectural Slate + Semantic Module Coding):**
  - Surfaces: Canvas `#12151B`, Primary Card `#1A1F28`, Recessed Display/Well `#0E1117`, Secondary Utility `#141820`, Hairline Border `#2A3242` / `#222936`.
  - Text: Primary `#E6ECF5`, Muted `#8B95A8`, Dim `#5A657A`.
  - Module accents: **Pazo Amber `#F2A93B`** (Brand + Hero Macros 1–8), **Atlantic Cyan `#38BDF8`** (Oscillators & Mixer), **Terracotta Coral `#F06A52`** (Filters & Waveshaper), **Moss Emerald `#34D399`** (FEG, AEG & Scene Out), **Iris Violet `#A78BFA`** (Modulators & LFOs), **Ice Blue `#60A5FA`** (FX Rack).
- **Typography:** Bundled SIL Open Font License 1.1 static TTFs (`fonts/Inter-Regular.ttf`, `fonts/Inter-SemiBold.ttf`, with `fonts/OFL.txt`), loaded automatically by Surge XT's `SkinFontLoader` via `<default-font family="Inter-Regular"/>` and `<font id="fonts.widgets.modbutton" family="Inter-SemiBold" size="9"/>`.
- **Graphics:** 100 % original vector SVGs in `SVG/` (background layout, color-coded horizontal & vertical slider trays/handles/hover/tempo-sync overlays, switches, and emblem); no copied third-party graphics or trade dress.

### 7.2 Layout Architecture — Variant C: Pazo Modular Deck (`1020 × 632`)

Empirically verified against Surge XT 1.3.4's skin engine (`SkinModel.cpp`, `SkinSupport.cpp`, `SurgeGUIEditor.cpp`):
- **Custom canvas size:** `<window-size x="1020" y="632"/>` (scales smoothly with Surge XT's native zoom engine).
- **Zero hidden controls (`0 %` `class="none"`):** Scene A/B, Scene Mode, Split/Poly, Playmode, Pitch Bend, Drift, Noise Color, FM Routing/Depth, Osc 1–3, Mixer (Mute/Solo/Route/Levels/Pre-Filter), Dual Filter 1 & 2, Filter Config/Feedback/Balance/Offset/Link, Waveshaper + Analysis, Keytrack/HPF, FEG/AEG + Modes/Shapes, Velocity/Gain, Scene Output & Sends 1–4, 16-slot FX Matrix + Returns 1–4 + 12 FX Params, all 8 Macros + all 30 Mod Sources, and LFO 1–6 / SLFO 1–6 + DAHDSR remain 100 % accessible.
- **5 architectural rooms:**
  1. **Top Header (`y=0..48`):** Pazo emblem, Scene A/B + Mode + Split/Poly, centered Patch Browser + Category/Patch Jog + Undo/Redo + Save, Status pills (MPE/Tune/Zoom) + Global FX Bypass + Character, Master VU Meter & Volume.
  2. **Upper Synthesis Plane (`y=56..398`, `x=10..848`):**
     - *Bay 1 — Source (Cyan, `x=10..330`):* Oscillator (`x=10..170`) + Mixer (`x=176..330`, top) + Voice/FM/Scene Pitch (`x=176..330`, bottom, visually subdued).
     - *Bay 2 — Filters & Waveshaper (Coral, `x=338..672`):* Filter Config + Feedback + Filter Analysis at top; symmetric Filter 1 (left) and Filter 2 (right); Balance + Waveshaper selector/drive/analysis + Keytrack/HPF/EnvMod neatly aligned below.
     - *Bay 3 — Envelopes & Scene Out (Emerald, `x=680..848`):* Stacked FEG (top), AEG + Vel/Gain (middle), and Scene Out & Sends (bottom).
  3. **Right Full-Height Inspector — FX Rack (Ice Blue, `x=856..1010`, `y=56..612`):** 16-slot FX Grid, Returns 1–4, FX Type + Preset + Jog, 12-slot `fx.param.panel`, and Surge Menu at bottom-right.
  4. **Bottom Performance & Modulation Console (`x=10..848`, `y=406..612`):**
     - *Pazo Macro Stage (`controls.modulation.panel` at `x=52, y=424`):* Respects Surge XT's hardcoded `743 × 70` modulation grid while visually spotlighting Row 0 (the 8 `89×22` Macros) inside a warm Amber framed performance stage with slot indices `1–8`, and dimming unused buttons on Rows 1–3 (MIDI / LFO 1–6 / SLFO 1–6) into a quiet recessed tray.
     - *LFO Sculptor (Violet, `y=504..612`):* LFO Title/Presets, Rate/Phase/Deform/Amp, Trigger/Unipolar, Waveform/StepSeq Display + MSEG button, and DAHDSR Envelope.
  5. **Aligned Built-in Overlays:** `msegeditor.window`, `formulaeditor.window`, `tuningeditor.window`, `wtseditor.window`, `modlist.window`, `filter.filter_analysis.window`, `filter.waveshaper_analysis.window`, `oscilloscope.window`, and `controls.patch.save.window` repositioned cleanly to fit `1020 × 632`.

### 7.3 Packaging, Installation & Diagnostics

- **Source & package path:** `src/pazo/skins/Pazo.surge-skin/` (included in wheel builds via `pyproject.toml`).
- **User installation target (`surge_user_skins_dir()` in `src/pazo/paths.py`):**
  - macOS / Windows: `~/Documents/Surge XT/Skins/Pazo.surge-skin`
  - Linux: `$XDG_DATA_HOME/surge-xt/skins/Pazo.surge-skin` (or `~/Documents/Surge XT/Skins/Pazo.surge-skin` if present)
- **Installer (`pazo setup`, `./install.sh`, `.\install.ps1`, and `pazo install-skin`):** Copies `Pazo.surge-skin/` cleanly and idempotently into `surge_user_skins_dir() / "Pazo.surge-skin"` (Surge XT scans user `Skins/` recursively; copy avoids macOS/Windows symlink quirks across sandboxes and DAW hosts). `--uninstall` removes the installed `Pazo.surge-skin/` directory when managed by Pazo.
- **Diagnostics (`pazo doctor`):** Reports optional prerequisite `surge_pazo_skin` (`status: "ok"` when `Pazo.surge-skin/skin.xml` is installed, `"missing"` with fix hint `Run 'pazo setup' or './install.sh' to install Pazo.surge-skin`).

## 8. Native Casal `Surge XT` Synth Profile

Gives **Surge XT** first-class parity with **Vital** inside Casal's data-driven synth profile table (`casal/data/synths/<id>.json`, zero C++ synth-specific code):

- **Casal factory profile (`trado-casal/casal/data/synths/surge-xt.json`):** `id = "surge-xt"`, `name = "Surge XT"`, `bendRange = 2`, `slideMode = "pitch-bend"`, `defaultCc = [{cc: 1, name: "Intensity", neutral: 0}, {cc: 74, name: "Character", neutral: 0}]`, `rank = 2` (right below `Vital`, `rank = 1`).
- **Pazo integration (`src/pazo/builders/casal_state.py`):**
  - `SYNTH_PROFILES` includes `"surge-xt": (2, 0)` alongside `"vital": (2, 0)`.
  - Skills (`skills/casal/SKILL.md`, `skills/pazo/SKILL.md`) document both native factory profiles.

## 9. Surge XT Synthesized `.wt` Wavetables & Opt-In Additional Content

Extends Surge XT support along two orthogonal, pure-Python axes while keeping the Pazo repository and wheel 100 % free of third-party binaries.

### 9.1 Block A — Synthesized `.wt` Wavetables Embedded in `.fxp` & `.clap-preset`

Verified directly against Surge XT 1.3.4 (`PatchFileHeaderStructs.h`, `SurgePatch.cpp`, `Wavetable.cpp`, `WavetableOscillator.cpp`, `WindowOscillator.cpp`, `doc/WT fileformat.txt`):

- **Binary `.wt` chunk layout (`wt_header` = 12 bytes + interleaved frame samples):**
  ```text
  Offset  Size  Content
  0       4     b"vawt" (standalone .wt magic; BuildWT() accepts any 4-byte tag in sub3,
                so b"vawt" makes every embedded chunk simultaneously a valid .wt file)
  4       4     uint32_le(wave_size)   # samples per frame; power of 2 in 2..4096 (default 2048)
  8       2     uint16_le(wave_count)  # frames in 1..512
  10      2     uint16_le(flags)       # 0x0000 = float32 [-1.0, +1.0] (4 B/sample, default)
                                       # 0x0004 = wtf_int16 (15-bit ±16384 = 0 dBFS, 2 B/sample)
                                       # 0x000C = wtf_int16 | wtf_int16_is_16 (full 16-bit ±32767)
  12      N     Little-endian wave_count * wave_size samples (frame 0..wave_count-1)
  ```
- **Packaging inside Surge XT `sub3` (`src/pazo/state_packers.py`):**
  - 32-byte `patch_header`: `b"sub3"` + `uint32_le(xml_size)` + `6 × uint32_le(wtsize[sc][osc])` in row-major order:
    `[0]=A:Osc1, [1]=A:Osc2, [2]=A:Osc3, [3]=B:Osc1, [4]=B:Osc2, [5]=B:Osc3`.
  - Followed by `xml_size` UTF-8 bytes of `<patch revision="22">` XML, then the raw `.wt` chunks in ascending slot order for every slot with `wtsize > 0`.
  - Both `.fxp` (`pack_surge_fxp` / `unpack_surge_fxp_full`) and Bitwig `.clap-preset` (`pack_surge_clap_preset` / `unpack_surge_clap_preset_full` + `build_surge_clap_preset`) preserve embedded wavetables end-to-end.
- **XML `<extraoscdata>` & Oscillator Defaults:**
  - Embedded wavetables declare their display name in `<extraoscdata>`:
    `<osc_extra_sc{sc}_osc{osc} scene="{sc}" osc="{osc}" wavetable_display_name="<Name>" extra_n="0" />`
    (validated against `BRAND_RE`; prevents Surge XT's fallback `"(Patch Wavetable)"` label).
  - When an oscillator uses `wavetable` (`type=2`) or `window` (`type=7`), `surge_author.py` initializes clean oscillator defaults instead of Classic defaults: `param0` (`Morph`) = `0.0` with `extend_range="1"` (smooth frame interpolation; `extend_range="0"` enables stepped frame selection), `param1` (`Skew Vertical` / `Formant`) = `0.0`, `param2` (`Saturate` / `Window`) = `0.0` (or `0` for `window`), `param3..param4` = `0.0`, `param5` (`Unison Detune`) = `0.1`, `param6` (`Unison Voices`) = `1`.
- **Ergonomic parity with `vital_author.py` (`src/pazo/surge_author.py`):**
  - Accepts `wavetables={1: "formant_sweep", 2: {"name": ..., "frames": [...], "frame_size": 2048, "sample_format": "float32"}}` or list form `["pwm", ...]` in `create_surge_preset` and `edit_surge_preset` (passing `None` for a slot clears its wavetable on edit).
  - All 19 mathematical built-in waveforms/morphs (`saw`, `warm_saw`, `supersaw_bright`, `square`, `pulse`, `saw_pulse`, `triangle`, `sine`, `sub`, `organ`, `bell`, `vocal`, `pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped`, `noise`) plus custom frames (`harmonics`, `pulse`, `formants`, `samples`, `shape`) are synthesized 100 % from pure math (zero external files or third-party data).
  - Passing `wavetables` for an oscillator without explicitly specifying `oscN_type` defaults `oscN_type` to `"wavetable"` (while explicit `"window"` is preserved and incompatible oscillator types raise a clear error).
  - Exposed across `create_surge_preset`, `edit_surge_preset`, `describe_surge_preset` (reports embedded wavetable metadata per slot), `list_surge_parameters` (lists built-ins, custom spec, and `wavetable`/`window` parameter maps), and `skills/surge-preset/`.

### 9.2 Block B — Opt-In Cross-Platform Surge XT Additional Content Installer & Discovery

Pazo can install the optional Surge XT Additional Content packs:

- **Cross-platform Surge XT user data paths (`src/pazo/paths.py`):**
  - `surge_user_data_dir()`: `~/Documents/Surge XT` on macOS and Windows; `$XDG_DATA_HOME/surge-xt` (default `~/.local/share/surge-xt`, falling back to `~/Documents/Surge XT` only if present and XDG dir is absent) on Linux.
  - `surge_user_wavetables_dir()`: `<user_data>/Wavetables` on macOS/Windows; `<user_data>/wavetables` on Linux (same fallback convention).
  - Installed packs live cleanly under `<user_wavetables>/Additional Content/<pack_id>/` (wavetable packs) and `<user_patches>/Additional Content/<pack_id>/` (patch packs), tracked by `<user_data>/.pazo-additional-content.json`.
- **Direct HTTPS catalog (`src/pazo/surge_content.py`, no `svn`):**
  - Downloads packs directly via HTTPS (`raw` GitHub URLs from `surge-synthesizer/surge-extra-content`) matching the Surge XT `Additional-Content` wiki:
    - Wavetable packs (`.zip`): `akwf-wav-2048`, `akwf-wt-512`, `akwf-64`, `akwf-512`, `akwf-1024`, `basstables-vol1`, `basstables-vol2`, `emu-vsco-2048`.
    - Patch packs: `philippe-favre-2024` (`.zip`, rewritten from wiki `/blob/` to `/raw/`), `psiome-album` (`.7z`).
  - Profile presets: `recommended` (default: `akwf-wt-512`, `basstables-vol1`, `basstables-vol2`, `emu-vsco-2048`, `philippe-favre-2024`, `psiome-album`), `all` (all 10 packs), or comma-separated pack IDs.
- **Safe, portable, idempotent extraction:**
  - `.zip`: stdlib `zipfile` with strict zip-slip protection (rejects absolute paths, drive letters, `..` traversal, and symlinks escaping target dir).
  - `.7z`: detects available extractor (`py7zr`, `7z`, `7zz`, `7za`, `unar`, or libarchive `bsdtar`/`tar`), validates archive member paths against traversal before extraction, and when no `.7z` extractor is present prints OS-specific install instructions (macOS `brew install sevenzip`, Linux `apt/dnf install 7zip`, Windows `winget install 7zip.7zip`) and skips `.7z` gracefully without aborting `.zip` packs.
  - Idempotent: already-installed packs recorded in `.pazo-additional-content.json` with existing non-empty directories are skipped unless `--force` is passed. `--uninstall` removes only Pazo-managed packs.
- **Opt-in CLI integration (`pazo setup` + `pazo install-surge-content`):**
  - Default `pazo setup` never touches the network; opt-in via `pazo setup --surge-extra-content [--surge-packs recommended|all|<ids>]` or standalone `pazo install-surge-content [--list] [--packs ...] [--dry-run] [--force] [--uninstall]`.
- **Diagnostics & discovery (`doctor`, `list_catalog`, skills):**
  - `pazo doctor` reports optional prerequisite `surge_additional_content` (installed packs + file counts, with opt-in setup hint when absent).
  - `list_catalog` adds category `surge_wavetables` (user wavetables & installed Additional Content wavetables; never reads factory `wavetables/` or `wavetables_3rdparty/`) and tags Additional Content patches in `surge_presets` with `origin: "additional_content"`.
  - Skills (`skills/surge-preset/`, `skills/pazo/`) and install scripts/docs work identically across macOS, Linux, and Windows, both with and without Additional Content installed.


## 10. Session Delivery

The user adds the tracks they need, wires each Trado or Casal to its instrument and turns Link on. There is no template, fixed layout, session manifest or DAW project file. The assistant reads the open instances, matches its parts to them by track label, kind and content, and asks when a match is unclear.

- **Filling an instance.** `apply_live_edit` takes `{"id", "path"}` (or `{"id", "payload"}`) with a whole Trado song, one track of a Casal song or a Reza kit, and all instances go in one atomic push (§5). `replace_all: true` is required when it drops live content, and only with the user's agreement.
- **Missing tracks.** The assistant names them and the user adds them, or it uses an optional DAW MCP. Instances outside the plan stay untouched.
- **Presets.** Vital, Surge XT and Arturia presets are written as files; the user opens them in the synth.

### 10.1 Optional DAW MCP integration

- **Zero internal coupling to external DAW MCPs:** Pazo core (`pazo-mcp`, `doctor`, `pazo setup`) has no runtime dependency on any third-party DAW MCP server and `pazo setup` installs none. When the user optionally connects an independent DAW MCP server in their AI client alongside `pazo-mcp`, the client discovers those tools directly and Pazo's skills guide live synth parameter editing (read-before-write, VST3 over AU, no UI automation). See [DAW-MCPS.md](DAW-MCPS.md).

## 12. Skills Layout and Context Budget

A skill's `SKILL.md` is loaded whole when the skill triggers; files under `references/` are read only when a step needs them.

### 12.1 What Goes Where

- **`SKILL.md`:** what every run of the skill needs: prerequisites, brief and questions, the rules that change the result, the workflow, output destination, validation. Each rule once, in plain sentences; no rule repeated from another section or from a domain skill (the orchestrator points to the domain skill instead).
- **`references/`:** anything used only on some runs or only on request:
  - `vital-preset`, `surge-preset`, `reza`: `references/QUICK-MODE.md` (the whole Quick Mode: When, What It Skips, What It Keeps, Cost, Destination, Closing Line). `SKILL.md` keeps a short `## Quick Mode` section: when it applies (explicit request or `mode=quick`, never inside a `pazo` session) and the pointer.
  - `vital-preset`, `surge-preset`: `references/REFERENCE-MATCHING.md` (Mode 2 from a WAV, a local AU or a hardware family, how to work with the comparison metrics and the hardware-family DNA tables, kept out of `AUTHORING.md` so they are not read as defaults). `SKILL.md` keeps one line for Mode 2 and the pointer. Both synth skills keep identical headings.
  - `pazo`: `references/LIVE-EDITING.md` (pull, workflow check, pairing by position, atomic push, conflicts, multi-instance undo, synths and new tracks), served by `format_guide("live")`. `trado`, `casal` and `reza` keep `## Live Editing` with only their own rule (payload shape, boundary behaviour) and a pointer to `format_guide("live")`.
- **Delegation:** inside a `pazo` session the orchestrator loads each domain skill and follows it; it calls `format_guide(<domain>)` only when that skill cannot be loaded (clients without skills). `format_guide(<domain>)` keeps returning `SKILL.md` plus references for those clients.
- **One `format_guide` call per format.** Keys: `list`, `pazo`, `live`, `trado`, `casal`, `reza`, `vital`, `surge`, `arturia`. A format key returns its `SKILL.md` and every reference an authoring run needs: `pazo` (skill, creative direction), `trado` (song schema, style authoring, groove palette), `casal` (song schema, blocks and styles, line palette), `reza` (kit and voice schema, kit palette), `vital` and `surge` (contract, authoring), `arturia` (models, expression, delivery). `QUICK-MODE.md` and `REFERENCE-MATCHING.md` stay out (used on request only). There are no partial keys: the 2026-12-09 runs asked for them in pairs.
- **The catalog offers only files its validator accepts; scale gaps are warnings.** `list_catalog(category="casal_songs")` runs `validate_casal_song` on each file and skips the ones it rejects (a `version` other than 1, bad JSON, a missing `format`): they do not count in `counts` and come back in `skipped_invalid.casal_songs` (up to 10, each `{path, error}` with the first error), a key present only when something was skipped, so a stale song is never planned on. `validate_asset` on a valid `.casalsong` adds `warnings` (never errors) when notes leave the declared key (`parts[i].key`, else the song `key`): a chord cell with an explicit factory quality (or the `fixedShape` shape) whose tones are outside the scale, and a `transpose` lane whose semitone shift moves the scale off itself (octaves are fine). `auto` chords, custom qualities and songs without a key are not checked.
- **A song is checked by its plugin's loader.** `validate_asset` on a `.tradosong` or `.casalsong` that passes the Python validator also runs `pazo-midi info --song <file> --plugin trado|casal`, the loader a dropped song uses. A refusal is an error with the plugin's message (the first one it finds); without `pazo-midi`, or if the call fails, the song stays valid with one warning saying it was not checked. A standalone Trado style (`.style`, or `.json` with `"type": "style"`) passing the Python validator is parsed the same way by `pazo-midi info --style <file> --plugin trado` (the parser and validator Trado loads it with, which also catch a choke clash or a gap in the coverage of `anchor`): a refusal is an error with the plugin's message; without `pazo-midi`, or with one that answers `unknown option --style` (exit 2, a version before `--style`), the style stays valid with one warning saying it was not checked, never a false error. Trado and Casal load user styles with either extension; `.style` is the preferred one.
- **Relative paths.** `validate_asset` reads a relative path under the workspace (`~/Music/Pazo/`), like the other file tools.
- **A tool on the wrong file names the right one.** `validate_asset` on a `.wav` names `compare_preset_audio`; `validate_audio` on a file it cannot render (`.tradosong`, `.casalsong`) names `validate_asset`.
- **Self-contained skills:** no file is shared across skill folders (symlinked and copied installs break relative paths).

### 12.2 Size Caps

| Skill | `SKILL.md` max bytes |
|---|---:|
| `pazo` | 9 000 |
| `vital-preset`, `surge-preset` | 10 000 |
| `arturia-preset` | 6 000 |
| `reza` | 8 000 |
| `casal` | 7 500 |
| `trado` | 6 000 |

- Every `description` ≤ 350 characters.
- The test suite enforces these limits.

## 13. End-to-End Quality Gate

Four test modules run against the real helpers of a casal-trado build, with nothing mocked. They skip cleanly when `PAZO_MIDI_BIN` does not name a built `pazo-midi`; with it (`PAZO_MIDI_BIN=<casal-trado>/build/pazo-midi uv run --extra dev --extra mcp pytest`) every other test still uses the fake helper (`tests/conftest.py` keeps the real path as `PAZO_TEST_REAL_MIDI_BIN`).

| Module | What it proves |
|---|---|
| `tests/test_style_differential.py` | Every factory style of Trado (`pazo validate` and `pazo-midi info --style`) and Casal (`pazo-midi` only: Pazo has no standalone Casal style validator) passes. ~170 seeded mutations (`hat`/`hat_open` choke clashes over the XY pad, holes in the `anchor` coverage, unknown pieces and roles, invalid ASCII patterns, inconsistent bars, missing fields, size limits) give **no style that `pazo validate` accepts and `pazo-midi` rejects**. The Python validator alone is more permissive than the plugin's parser; that is why the plugin check is chained and why, without `pazo-midi`, a style the plugin would reject never gets a silent OK (it carries the "not checked" warning). |
| `tests/test_midi_invariants.py` | `pazo-midi render` of recipe songs at (0.2, 0.3) and (0.85, 0.85) of the XY pad: non-empty file, a different pattern at each point, every `note_on` closed by a `note_off` of a length above zero, only notes of Trado's default map for the roles the style uses. Files go to `/tmp/valongo-e2e-midi/` and are removed. |
| `tests/test_mcp_stdio_contract.py` | Spawns `pazo-mcp` over stdio: `initialize` carries the "operate the DAW or plug-in UI only on the user's request, never on your own initiative" rule and "never change the mixer, levels, effects or an open synth's sound unless the user asks; propose and wait for the OK"; every tool any skill or reference names exists in `tools/list`; `format_guide("live")` returns the rule, the on-demand rule for mix and sound changes and the `styles/<id>` + `recipe` flow and `format_guide("trado")` the note-map guidance. Needs no helper. |


### Optional third-party DAW MCP integration

The AI client independently connects to a DAW MCP and discovers its documented tools. Pazo has no dependency on external DAW MCP packages, versions, endpoints or tool schemas. Pazo setup and uninstall manage Pazo's own entries only. See [DAW-MCPS.md](DAW-MCPS.md) for examples and links.

### MIDI export

`export_midi` (MCP) and `pazo export-midi <song> --out <file.mid>` (CLI) render a `.tradosong` / `.song` or `.casalsong` with `pazo-midi render` (contract 1, §11.1), on macOS, Windows and Linux: the plug-ins' own engine, never notes rebuilt by Pazo. `track` picks a Casal track, `kit_path` applies a Trado note map, and `events_json_path` also writes the raw events. Without `bpm`, Pazo passes the song's own `bpm`, if it has a usable one; otherwise `pazo-midi` uses 120. To export what was edited live, the song is first written from the open session.

### `.vstpreset` export

`export_vstpreset` (MCP) and `pazo vst-preset <vital|surge|reza>` (CLI) convert an existing `.vital`, `.fxp`, `.rezakit` or `.rezavoice` with the layouts of §2.3 and §2.4, on any platform. The sound and its author are kept and Pazo's authoring rules are not applied, so third-party presets convert too; a `.rezavoice` is placed alone in a neutral 16-voice kit. Arturia uses `export_arturia_preset`. Trado and Casal have no preset export: Link and their own browsers load songs and styles.

### Optional macOS Audio Unit `.aupreset` export

**Arturia in `pazo doctor`:** it counts the instruments ready for authoring and the catalog-only ones, and says whether presets can be rendered when they are created. It looks for the Audio Units but opens none, and does not check licenses.

`export_aupreset` (MCP) and `pazo au-preset <vital|surge|reza|arturia>` (CLI) — plus `.aupreset` output directly in `create_arturia_preset` / `export_arturia_preset` — serialize each installed Audio Unit's live `fullState` to an Apple XML `.aupreset` plist and reload-verify it in a fresh AU subprocess. Isolated AU reload does not certify DAW playback or listening acceptance.
