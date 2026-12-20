# Pazo Specification

## 1. Architecture Overview

Pazo is a single GitHub repository that ships as:
1. **A pure-Python CLI & local MCP server (`pazo`, `pazo-mcp`)** runnable via `uvx`.
2. **A cross-platform multi-client Agent Plugin** (`plugin.json` for Antigravity, `.claude-plugin/plugin.json` for Claude Code, `skills/` + `install.sh` / `install.ps1` for Antigravity, Claude Code, Claude Desktop, VS Code / Copilot, OpenAI Codex, OpenCode, and Cursor on macOS, Linux, and Windows) that registers a single `pazo-mcp` server (with built-in contract-enforced Vital & Surge XT authoring and zero external MCP dependencies). For MCP-only clients without shell/filesystem access (such as Claude Desktop chat), `pazo-mcp` also exposes sandboxed `write_workspace_file` / `read_workspace_file` (under `~/Music/Pazo/`), `format_guide("pazo")`, and the `pazo` MCP Prompt.
3. **Path 1 · 1-Click Direct project exports** (§2, §10): a `.dawproject` compiler verified end-to-end in **Bitwig Studio** (with experimental/advanced `--daw cubase` and `--daw studiopro` CLI profiles preserved), plus a pure-Python plain-text `.rpp` writer and validator verified end-to-end in **REAPER 7.86** (`src/pazo/reaper.py`, `build_reaper_project`, `pazo build --daw reaper`, `pazo validate <file.rpp>`–`.2` complete).
4. **Path 2 · Universal Live Template & Live Session Bridge** (§5, §10): for **all other DAWs** (Studio Pro 8, Cubase, Logic Pro, Ableton Live, MorningDAW, LUNA…), one pre-wired 6-track DAW template bootstrapped in one atomic `pazo-link push` (`init_live_session` MCP tool / `pazo link init` CLI) alongside prepared Vital/Surge XT `Pazo/` presets and a concise checklist — after which both paths converge on the same live iteration workflow (`read_live_session`, `apply_live_edit`, `revert_live_edit`).

Pazo ships **no product content** (no factory songs, styles, kits, or presets) and **never depends on cloned product source repositories**. End users install each product with its own installer and install Pazo via `uvx` or `./install.sh`; Pazo inspects installed prerequisites via `doctor` and works cleanly with whatever is present.

```text
Prompt ──► /pazo skill (User's LLM)
              ├── Trado .song / .tradosong
              ├── Casal .casalsong
              ├── Reza <REZA> kit XML (.rezakit / .rezavoice)
              └── Vital .vital / Surge XT .fxp presets (built-in pazo-mcp + validate_audio)
                      │
                      ├──► Path 1 · 1-Click Direct (dynamic tracks)
                      │      ├── Bitwig Studio: pazo build -> <Title>.dawproject
                      │      └── REAPER: pazo build --daw reaper -> <Title>.rpp
                      │
                      └──► Path 2 · Universal Live Template (6 pre-wired tracks, all other DAWs)
                             └── init_live_session / pazo link init (§10):
                                  ├── One atomic pazo-link push (Trado + Reza* + Casal + silent unused slots)
                                  ├── Prepared Vital/Surge Pazo/ presets (+ .vstpreset on request)
                                  └── Concise checklist (BPM, Pazo/ preset names, Reza kit path if off-bus)
                                          │
                                          ▼
                             Both paths converge on live iteration (§5):
                               read_live_session -> read_live_part -> apply_live_edit -> revert_live_edit
```

## 1.5 Installed Prerequisites & System Paths

All paths are resolved cross-platform in `src/pazo/paths.py` without consulting any sibling repositories:

| Prerequisite | macOS | Windows | Linux | Enables |
|---|---|---|---|---|
| **VST3 plugins** (`Trado.vst3`, `Casal.vst3`, `Reza.vst3`, `Vital.vst3`, `Surge XT.vst3`) | `~/Library/Audio/Plug-Ins/VST3` & `/Library/Audio/Plug-Ins/VST3` | `%COMMONPROGRAMFILES%\VST3` & `%LOCALAPPDATA%\Programs\Common\VST3` | `~/.vst3`, `/usr/lib/vst3`, `/usr/local/lib/vst3` | Running Trado, Casal, Reza, Vital, and Surge XT inside DAW sessions |
| **CLAP plugins** (`Vital.clap`, `Surge XT.clap`) | `~/Library/Audio/Plug-Ins/CLAP` & `/Library/Audio/Plug-Ins/CLAP` | `%COMMONPROGRAMFILES%\CLAP` & `%LOCALAPPDATA%\Programs\Common\CLAP` | `~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap` | Bitwig CLAP synth chains (`casal_vital`, `vital`, `casal_surge`, `surge`) |
| **AU components** (`Trado MIDI.component`, `Reza.component`, `Vital.component`, `Surge XT.component`) | `~/Library/Audio/Plug-Ins/Components` & `/Library/Audio/Plug-Ins/Components` | *(macOS only)* | *(macOS only)* | Trado MIDI FX in Logic Pro and optional offline audio validation for Reza, Vital, and Surge XT |
| **Product app-support root** (`<valongo_app_support_dir>`) | `~/Library/Application Support/Valongo Audio` | `%APPDATA%\Valongo Audio` | `$XDG_DATA_HOME/Valongo Audio` (`~/.local/share/Valongo Audio`) | Product libraries, user songs and kits, and `bin/pazo-link` |
| `Trado/Styles` | `<root>/Trado/Styles` (`.style` / `.json`, any sub-folder) | `<root>\Trado\Styles` | `<root>/Trado/Styles` | The user's Drummer styles in `list_catalog(category="trado_styles")`; `save_style` adds here |
| `Casal/Styles` | `<root>/Casal/Styles` (`.style` / `.json`, any sub-folder) | `<root>\Casal\Styles` | `<root>/Casal/Styles` | The user's Casal styles in `list_catalog(category="casal_styles")`; `save_style` adds here |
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
> `save_style(product, genre, style)` adds `<product>/Styles/<genre>/<id>.style` to the user's styles after the product's own checks. It refuses an `id` already used by a factory or user style and never overwrites a file. Casal reads its folder when an instance is created; Trado on *Reload*.

## 2. Empirically Verified Formats

### 2.1 Plugin Identifiers & Track Chains

In Bitwig's `project.xml`, MIDI-producing VST3 plugins sit directly in front of their target instrument inside the same `<Track><Channel><Devices>` list (Cubase / Studio Pro profiles reverse the order, §2.5). Trado and Casal declare VST3 sub-category `Fx` (`moduleinfo.json`) with a MIDI output, hence `deviceRole="audioFX"`:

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

**Critical caching rule (verified live):** Bitwig caches unpacked `.dawproject` preset files by their `plugins/<uuid>.clap-preset` filename across open tabs. **Every generated preset entry MUST use a fresh random UUID4.**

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

### 2.5 DAW Profiles & MIDI Routing (`--daw bitwig | cubase | studiopro`)

| Profile | Synth format | `<Devices>` order | Stock DSP identity | Master | `<Application>` |
|---|---|---|---|---|---|
| `bitwig` | CLAP `.clap-preset` | `Trado → Reza`, `Casal → Vital/Surge XT` (MIDI flows down the chain; Trado in Reza note-map mode, Reza in Omni) | Bitwig `deviceID`s (EQ+, Compressor, Peak Limiter, Gate) | `<Track>` wrapping a `master` `<Channel>` | `Bitwig Studio 6.1` |
| `cubase` | VST3 `.vstpreset` (§2.4) | instrument, then the Trado / Casal `audioFX` insert on the same track, then stock DSP (Cubase 16 export order) | element type + generic `deviceName` only (no Bitwig IDs) | top-level `<Channel role="master">` (Cubase 16 export) | `Pazo <version>` |
| `studiopro` (alias `fender`) | VST3 `.vstpreset` (§2.4) | Trado / Casal `audioFX` device before the instrument on the same track, then stock DSP | same as `cubase` | `<Track>` wrapping the master channel (form Studio Pro already imported) | `Pazo <version>` |

**Standard limit (XSD evidence):** the official DAWproject v1.0 `Project.xsd` has no element or attribute for MIDI input, MIDI output, note routing, or sidechain. The only `destination` attributes (`channel` and `send`, both `xs:IDREF`) route audio to mixer channels; `deviceRole` is limited to `instrument | noteFX | audioFX | analyzer`. The Cubase 16 reference export confirms this: its Reza/Trado and Vital/Casal tracks carry no MIDI Input information. A `.dawproject` therefore cannot preset "Trado → Reza" or "Casal → Vital" in hosts where insert FX do not feed the instrument directly. Pazo places Trado / Casal as `audioFX` devices on the instrument's own track (before the instrument for Studio Pro, after it for Cubase), so they load and are offered as MIDI sources in one click, and returns one warning per track in `BuildResult.warnings` (printed by `pazo build`, returned by `build_dawproject`):
- **Cubase:** set the track's MIDI Input (Inspector › input routing) to the `Trado` / `Casal` insert (user-confirmed behaviour for VST3 `Fx` plugins with MIDI output).
- **Studio Pro:** set the instrument track input to `<track> · Inserts · <Trado|Casal>/MIDI Output 1` with monitoring on (the port naming Studio Pro 8 stores in its own `.song` files).

**Studio Pro "Preset file is corrupted":** that dialog text is Vital's own error string (present in `Vital.clap` and `Vital.vst3`). Studio Pro 8 does load CLAP (`clapservice`) but registers its own `.clappreset` type, and the imported Bitwig-style `.clap-preset` (`b"clap"` + id header + JSON) reached Vital as unparseable state. Its own `.vstpreset` files share Pazo's container layout byte for byte. The `studiopro` profile therefore avoids CLAP and ships Vital / Surge XT as verified VST3 states. The exact Studio Pro CLAP state handling remains unverified without a Studio Pro export.

## 3. Session Manifest Schema (`session.pazo.json`, v1)

A Pazo session manifest describes a complete multi-track DAW session in portable JSON. Relative asset paths resolve against the manifest file's directory (`~` is expanded).

### 3.1 Top-Level Fields

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `schema` | int | no | `1` | Must be `1`. |
| `title` | string | yes | — | Session title (1–120 chars), written to `metadata.xml`. |
| `author` | string | no | `"Valongo Audio"` | Written to `metadata.xml` (`<Artist>`, `<Producer>`). |
| `genre` | string | no | `""` | Written to `metadata.xml` (`<Genre>`). |
| `comment` | string | no | `""` | Written to `metadata.xml` (`<Comment>`). |
| `tempo` | number | yes | — | Project tempo in BPM (`20..666`). |
| `time_signature` | string \| object | no | `"4/4"` | `"N/D"` or `{"numerator": 1..32, "denominator": 1\|2\|4\|8\|16\|32}`. |
| `key` | string \| object | no | `null` | E.g. `"A minor"` or `{"root": "A", "scale": "Natural minor"}`. |
| `daw` | string | no | `"bitwig"` | Target DAW profile (§2.5): `"bitwig"`, `"cubase"`, or `"studiopro"` (aliases `"fender"`, `"studio-pro"`, `"fender-studio-pro"`). CLI `--daw` / MCP `daw` override it. |
| `song_mode` | bool | no | `true` | Default Song Mode for Trado and Casal tracks. |
| `scenes` | int | no | `8` | Number of Bitwig Clip Launcher scenes (`1..32`). |
| `arrangement` | list | no | `[]` | Shared Song Mode section map (1–32 entries: `name`, `bars`, optional `trado_part`, `casal_part` by index or name). Remaps Trado and Casal to identical aligned sections without editing source song files, and emits timeline `<Markers timeUnit="beats">` Cue Markers in `project.xml` (falling back to Song Mode part `bars` when omitted). |
| `fx_buses` | list | no | `[{"id": "fx1", "name": "FX 1"}]` | Effect return buses (`id`, `name`, optional `color`, `volume`, `pan`, `mute`, `devices`). |
| `synth_preference` | string | no | `"auto"` | `"auto"`, `"vital"` or `"surge"`; constrains synth choice to installed synths. |
| `master` | object | no | `{}` | Master bus (`volume_db` or `volume`, `pan`, `mute`, `devices` for stock EQ/Compressor/Limiter/Gate). |
| `tracks` | list | yes | — | 1–64 track definitions (see §3.2). |

### 3.2 Track Object & Supported Chains

Each track has `name` (required), `role` (`drums`, `bass`, `chords`, `arpeggio`, `melody`, `pad`, `other`; aliases `arp`, `lead`, `keys`, `perc`), optional `chain` (inferred from plugin blocks when omitted), optional mixer/display fields (`color` `#RRGGBB`, `comment`, `volume` `0..2` or `volume_db` `-60..6`, `pan` `0..1`, `mute`, `solo`, `sends`), optional `insert_fx` (DAW-stock `.dawproject` v1.0 `<Equalizer>`, `<Compressor>`, `<Limiter>`, `<NoiseGate>`), and optional `midi_clips` (clips of notes: `name`, `time` and `duration` in quarter-note beats, notes with `time` relative to the clip, `duration`, `key`, `velocity`, `channel`; no CC). Every builder writes them: `.dawproject` clips, `.rpp` MIDI items (§10.8.1), linear `.mdproject` timeline cells (§10.9.6) and scene clips (§10.9.3); the bundle writes them as SMF. A note starting at or after its clip's end is dropped; one sounding past it is cut there.

| `chain` | Required plugin blocks | Topology |
|---|---|---|
| `trado` | `trado` (+ optional `reza`) | `Trado (VST3 audioFX)` in front of the track's drum instrument: Reza (`reza` block), another plug-in (`instrument`) or the one the musician loads (+ optional `midi_clips`) |
| `casal` | `casal` | `Casal (VST3 audioFX)` alone: it emits MIDI for any instrument the musician has |
| `casal_vital` | `casal`, `vital` | `Casal (VST3 audioFX) -> Vital (CLAP instrument)` |
| `casal_surge` | `casal`, `surge` | `Casal (VST3 audioFX) -> Surge XT (CLAP instrument)` |
| `vital` | `vital` | `Vital (CLAP instrument)` (+ optional `midi_clips`) |
| `surge` | `surge` | `Surge XT (CLAP instrument)` (+ optional `midi_clips`) |
| `reza` | `reza` | `Reza (VST3 instrument)` (+ optional `midi_clips`) |
| `midi` | *(none)* | Native `.dawproject` MIDI track with `midi_clips` (usable when Trado/Reza are absent) |

**Plugin input blocks:**
- `trado` on a `trado` track: `song` (required path to schema-1 Trado song JSON, normally `.tradosong`, with legacy `.song` and recognized `.json` supported), optional `kit` (path to `<TRADOKIT version="1">` XML), `link_send` (`true`), `song_mode`, `active` (`0..31`), `channel` (`1..16`, default 1), `sync` (`true`). Manifest path validation checks file existence when enabled. The state builder parses the files, uses Trado's built-in 16-row note map if `kit` is omitted (pass `kit` to match the musician's own drum instrument), and lets the kit's root channel override the track's `channel`.
- `reza`: `kit` (required path to `.rezakit` / `<REZA>` XML), optional `kit_key` (pitch class e.g. `"A"`), `tune_scope` (`"tonal"` or `"all"`), `kit_name` (defaults to the manifest `title`), `midi_channel` (`0..16`).
- `casal`: `song` (required path to `.casalsong`/`.json`), optional `track` (Casal song track name), `synth_profile` (`"vital"`; also used for Surge XT, which mirrors the same MIDI contract), `link` (`true`), `song_mode`, `follow_trado` (`true`), `active` (`0..31`), `own_harmony`.
- `vital`: `preset` (required path to `.vital` JSON), optional `role` override.
- `surge`: `preset` (required path to Surge XT `.fxp`), optional `role` override.

## 4. Trado Profile

Pazo's standalone Trado contract covers local MCP creation and validation for Trado user note maps, the Trado profile for authoring and Link, offline workflow verification, and validated map staging. [Trado + Pazo product contract](TRADO-PRODUCT-CONTRACT.md)

### Profiles

| Profile | Products | Skills linked by `pazo setup` | Notes |
|---|---|---|---|
| `full` (default) | Trado, Casal, Reza, Vital, Surge XT | all | Uses whatever is installed; a missing product is reported (`doctor`) and the rest continues. Reza and Surge XT are optional. `pazo setup` also copies Casal's factory Vital presets from the installer (`/Library/Application Support/Valongo Audio/Casal/Presets/Vital`, `PAZO_CASAL_PRESETS_DIR` overrides) into the Vital `Casal` bank, touching only files that ship with Casal. |
| `trado` | Trado | `trado` | Below. |

`pazo setup`, the CLI and `pazo-mcp` default to `full`; `pazo setup` registers `pazo-mcp` with `--profile <name>` for any other profile.

### Trado-only profile

Append `--profile trado` after `pazo-mcp` in the existing client's stdio launch arguments and reconnect. Remove the selector or use `--profile full` and reconnect to restore the full registry. Both entry points default to `full` and take their selection from launch arguments independently of which products are installed. For the CLI, put `--profile trado` before the subcommand. It permits `doctor`, `diagnostics`, `validate` and `trado`. The `trado` subcommands also run in the full profile.

- `doctor` reports Trado, its schema and catalog status, and optional Link and native validation helpers. Both profiles accept Trado VST3 or the macOS Trado MIDI AU for installation diagnostics. The compiled Trado `.dawproject` track requires VST3. `list_catalog` accepts `trado_songs`, `trado_styles` and `all` (the default). An empty category also selects both. `format_guide` accepts `list`, `trado` and `live`. The full profile registers the `pazo` prompt.
- `pazo diagnostics [--profile trado|full] [--out <path.zip>]` creates a local ZIP. It contains the selected doctor's JSON report, OS and tool versions, and the available Trado and Pazo logs. The command replaces home paths with `~`, redacts credentials and environment assignments in the logs, and prints the archive path and entries for review. Pazo leaves sharing the archive to the user.
- File tools are `create_trado_note_map`, `validate_trado_note_map`, `load_trado_note_map`, `generate_trado_song`, `validate_asset`, `read_workspace_file`, `write_workspace_file` and `save_style` (no `product`: Trado only). The MCP song generator is exclusive to this profile. MCP file arguments are workspace-relative (`PAZO_WORKSPACE_DIR` when set, otherwise `~/Music/Pazo`). Trado `validate_asset` also accepts absolute paths inside that workspace and supports batches via `paths`. The generic reader accepts recognized Trado assets and `.txt`/`.md` evidence. The Trado generic writer accepts validated styles and text evidence and defaults to `overwrite=true`. Dedicated map and song writers require fresh output paths. Trado-profile authoring protects the Trado installation and app-data directories.
- `read_live_session`, `read_live_part`, `apply_live_edit` and `revert_live_edit` expose Trado instances and edit records. Link uses a shared bus. Pazo discards indexed snapshots from other products without reading their payloads and refuses a scoped push when it detects unrelated patch files. The song payload has no note-map field. Before adding a route, the assistant confirms the instance, its active map, downstream kit and inherited channel with the musician. Pazo checks song payloads and revisions. Active-route verification and map application through Link remain open. Live changes are in memory. Use Trado to save them as a song file. Use `replace_all: true` only for deliberate live payload replacement after reviewing `would_clear`.

### Trado authoring and staging

The Pazo manifest is schema 1 (default 1). The standalone map is `TRADOKIT` XML version 1. Songs and Trado Link payloads are schema-1 JSON with `type: "song"`. Save new songs as `.tradosong`. Pazo's Drummer style validator accepts only schema 1 for standalone `.style` or recognized JSON and for entries in the song's top-level `styles` array. The bundled examples and `doctor`'s declared Pazo style baseline use schema 1. Recipes in generated songs reference embedded styles by ID. Compiled plugin state uses the separate `TRADO` XML version 1 payload in §2.3.

- `create_trado_note_map(relative_path, mapping, instance_channel=None)` takes the exact instrument, kit, MIDI mode and routing (with version when known), evidence for that same target and a numeric assignment with a reference for each row. Unofficial evidence requires user confirmation and an uncertainty description. Folded roles require a documented choice. Ask for the missing assignment when the kit or notes are ambiguous. A partial map needs at least one confirmed row, nonempty `omissions` and `accept_partial: true` after the musician agrees. The creation coverage contains the target, source, row references, choices, omissions and routes. The generated XML contains the map itself. Retain the mapping input or coverage report for provenance when sharing or regenerating it.
- `validate_trado_note_map(relative_path, instance_channel=None)` checks the same XML and MIDI route rules, including duplicate effective channel/note pairs. If an inherited row shares a note with an explicit row and the root has no channel, the caller must supply the intended instance channel. The validator also reads Trado-saved maps with no root name.
- `generate_trado_song(relative_path, song, map_path, instance_channel=None)` checks the supplied song against the selected map, including instrument settings, locks, manual rows and emitted recipe roles. Generation succeeds with a partial map that covers every used reference. Missing or ambiguous routes leave no output. Generic `validate_asset` and `pazo validate` take neither a selected map nor an instance-channel override. They attempt a native load for locally valid songs if `pazo-midi` is available and warn when the native check cannot run.
- `load_trado_note_map(relative_path, overwrite=False, instance_channel=None)` and `pazo trado map load <map.xml>` revalidate the source and stage its bytes at `<valongo_app_support_dir>/Trado/Kits/<stem>.xml`. Both profiles expose the operation. An identical file reports `already_staged` without rewriting. Replacing different content requires `overwrite=true` in MCP after user confirmation or `--overwrite` in the CLI. Destination symlinks, junctions and non-regular files are rejected. The result gives `destination`, `status` and `menu_action` with the exact **Note map → Your note maps → \<filename stem\>** selection. Pazo reports staging. The musician applies the map in Trado.

| Workflow | CLI |
|---|---|
| Diagnose Trado | `pazo --profile trado doctor` |
| Create a map | `pazo trado map create <mapping.json> --out <map.xml>` |
| Validate a map | `pazo trado map validate <map.xml>` or `pazo --profile trado validate <map.xml>` |
| Stage a map | `pazo trado map load <map.xml>` |
| Generate and validate a song | `pazo trado song generate <song.json> --map <map.xml> --out <song.tradosong>` or `pazo --profile trado validate <song.tradosong>` |

The dedicated `trado` commands accept `--instance-channel`. Keep the song and map as separate files, apply the map in Trado, then open the song and confirm Song Mode for the arrangement. Link leaves the source files untouched. [The offline workflow test](TRADO-PRODUCT-CONTRACT.md#offline-workflow-check) covers authoring, validation and a fake Link edit using synthetic fixtures. A separate headless check can verify files together with `pazo-midi info --song <song.tradosong> --plugin trado --kit <map.xml>`. Real-client reconnect, map menu loading, audible routing and real-host live timing and revision behavior remain release checks.

## 5. Live Session Bridge

**Path 1** (`.dawproject` for Bitwig, `.rpp` for REAPER) creates dynamic projects directly, while **Path 2** (`init_live_session` / `pazo link init`, §10) bootstraps a pre-wired 6-track DAW template across all other DAWs using the same `pazo-link` bus; afterwards, the Pull/Push bridge is the universal way to **change** any open session in **any DAW**.

- **In-memory source of truth (zero *Save song* friction).** The live plugin instances own the current state, not a linked song file on disk. Pazo never requires the user to save first, never overwrites user song files, and works identically on unsaved manual tweaks, factory songs, *Start empty* sketches, or freshly opened `.dawproject` sessions.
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
    - Missing binary or exit code 2 (no bus): the bridge tools return `bridge_unavailable` and Pazo keeps working in `.dawproject` mode.
- **MCP tools:**
  - `read_live_session()` → runs `pazo-link pull`, reads every live instance snapshot from `live/` (deleting each file once read: snapshots contain the user's songs; Pazo keeps them in memory for the session), and returns a compact view per instance (§5.1), plus matching `session.pazo.json` metadata when available.
    - `detected_instance_count` counts discovered instances; `instance_count` counts the views received. If any detected instance has no usable snapshot for the current generation, the result is `ok: false`, `status: partial`, with per-track errors. The available views remain readable, but edits require a fresh, complete pull.
    - The helper waits up to 2,000 ms by default and returns sooner if all instances reply. Set `PAZO_LINK_PULL_TIMEOUT_MS` (1–4,000 ms) in the Pazo MCP server environment to override it. This does not change the push timeout.
  - `read_live_part(id, part)` → one whole part from the in-memory snapshot, without pulling (§5.1).
  - `apply_live_edit(edits)` → takes `ops` by path or a whole `payload` per instance (§5.1) and validates every resulting payload; **all or nothing:** right before writing, compares each touched instance's `edit_rev` from `pazo-link list` with its snapshot and, if any changed, writes no patch and reports which instance the user edited (a chord change must never leave the song with two harmonies); then writes all `live/<id>.patch.{json,xml}` files atomically (temp file + rename) with each instance's `editRev`, runs **one** `pazo-link push` so Casal, Trado, and Reza transition together, and reports per-instance results (applied immediately, queued for next part boundary, or rejected due to concurrent edit). If an instance still rejects in the remaining milliseconds, Pazo reverts the ones that applied by pushing their pulled snapshot, expecting the `new_edit_rev` from their ack. Returns an `edit_id`.
  - `revert_live_edit(edit_id)` → pushes the pulled snapshot of every instance that edit touched, as one ordinary push expecting each ack's `new_edit_rev`: if the user edited or undid something after the change, that instance rejects and Pazo overwrites nothing. This is how the user undoes a multi-instance change ("Pazo, undo that"); `Cmd+Z` in a plugin only undoes the instance with focus.
- **Concurrent user edits while the LLM thinks (`editRev`, zero plugin conflict UI):** if an instance's `editRev` still matches the pulled snapshot, the patch applies automatically. If the user edited that instance while Pazo was generating, the plugin **silently rejects the patch** (never overwriting user work) and writes `live/<id>.ack.json` (`status: "conflict"`, current `editRev`). Pazo informs the user in chat and offers to re-pull and reapply — no modal or *Apply / Discard* conflict UI is needed in C++ plugins.
- **Queued patch vs. user edit:** if the user edits the part that is waiting for its boundary, the user wins: the instance drops that patch, its notice says "Pazo · <part> cancelled", and it reports `last_patch_cancelled` in its next snapshot (cleared once dumped). Pazo sees it on its next pull and offers to reapply across all instances.
- **Parts go by position.** Trado and Casal follow each other's active part by index (`activePart` 1–32), and the user may order and name parts as they like. When a request touches both plugins, Pazo pairs parts by position and uses names only as labels; if the names at one position differ, it says so instead of guessing.
- **When the change sounds & Undo:** parts that are not playing are replaced at once; the playing part at its next boundary (Casal `Advance` / Song Mode section change; Trado's part-change mode; Reza's next hit/bar); immediately with the transport stopped. Each push is **one undo step** ("Pazo") in each plugin instance it touched (multi-instance undo goes through `revert_live_edit`), with a simple read-only "Pazo · <parts>" notice.
- **Vital (zero-config MIDI only):** no live API and no `Vital.config` patching (`pazo` never mutates Vital's global MIDI Learn). Casal drives Vital strictly via zero-config MIDI (`Velocity`, `CC 1` intensity, `CC 74` character, `Pitch Bend ±2`; each preset decides what those lanes modulate); Vital's 4 Macros stay for the user in Vital or DAW automation. To change a Vital patch, Pazo rewrites the `.vital` preset and tells the user to re-select it (or users in Bitwig / Studio Pro / Cubase can use optional `edit_dawproject` round-trip when editing Vital + mixer together).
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
- **Edits by path.** Each `apply_live_edit` entry carries either `ops` (new, the normal way) or `payload` (a whole song or kit, as today):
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
- **Recipes and styles.** A plugin's Pull holds a part's `recipe` **and** the steps it generated (Trado `rows`, Casal `lanes`), and it keeps the steps of a patch as they are: Trado's `trado::drummer::batch::plan` copies a part with `rows` and only stores its recipe, and Casal's reader lets the `lanes` of a pattern win over its `recipe`; the generator runs again only for a part that arrives without them (pinned by `test_drummerbatch.cpp` and `test_casal_preset.cpp` in the plugin repository). Changing `recipe` by Link was therefore a silent no-op (live case: Trado `Bajada` X 0.37 → 0.90 left every step as it was). `apply_ops` now tracks, per part, whether the batch changed its recipe (`<part>/recipe[/…]`, Trado `<part>/fillsWheel`) or a style the part uses, and whether it wrote its steps (a whole part, a row or a lane; a Casal lane's `locks` do not count). A part with a changed recipe or style and no step edits runs its recipe again:
  - **No locks:** its `rows` (Trado) or `lanes` (Casal) are dropped from the patch and the plugin regenerates them with its own engine; the result lists `regenerated: [{path, by: "plugin"}]` plus a note, and the `view` is read back from the plugin after the push.
  - **Trado with `locks`:** the plugin leaves a locked row empty when it regenerates, so Pazo sends all the rows: the locked ones as they are, the unlocked ones from `plan_trado_recipe` (the planner of the `.dawproject` export; `regenerated … by: "pazo", kept: [locks]`).
  - **Casal with locked lane steps:** refused (`invalid_op`, lanes named), because Pazo does not run Casal's generator around locks; edit the lanes, or free them in the same batch (`P/lanes/<lane>/locks` = `[]`).
  - A recipe or style set to what it already is regenerates nothing, so what the musician played by hand stays.
  - `{"op": "set", "path": "styles/<id>", "value": <style>}` inserts a style or replaces the one with that id (`value.id` must equal `<id>`; ids are 1..64 of `a-z`, `0-9`, `-`, `_`); `{"op": "clear", "path": "styles/<id>"}` removes it and `live_validate` rejects it while a recipe still names it. The `view` lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns one whole style. Before a push, each embedded style that a batch adds or changes also goes through `pazo-midi info --style FILE --plugin trado|casal` (the plugin's own parser; a choke clash or a gap in the coverage of `anchor` is refused with its message). Without a `pazo-midi` that has `--style` (exit 2) nothing is added to the checks and the plugin still decides when it loads the patch.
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
  - `src/pazo/surge_author.py` + `src/pazo/builders/surge_state.py` synthesize original Surge XT `<patch>` XML wrapped in `.fxp` with physical-unit parameter helpers (`_hz`, `_ms`, `_s`, `_db`, `_cents`), avoiding any runtime dependency on external MCP servers (such as `surge-xt-mcp`) or open OSC plugin instances during offline `.dawproject` builds.
  - Verified empirically against `Surge XT 1.3.4` CLAP (`org.surge-synth-team.surge-xt`): CLAP `state->save()` emits the exact 32-byte `sub3` header + UTF-8 `<patch revision="22">` XML (identical to `.fxp` inner chunk), wrapped in Bitwig's `.clap-preset` header with a fresh UUID4 per entry. Presets for all 5 roles round-trip cleanly through `Surge XT.clap` `state->load()` / `state->save()`.
- **Manifest chains, MIDI contract & validation:**
  - Add `casal_surge` and `surge` track chains and a zero-config `Casal <-> Surge XT` MIDI contract matching Vital (`Velocity`, `CC 1` intensity via Mod Wheel, `CC 74` character via `Macro 3`, `Pitch Bend ±2`).
  - Optional offline audio validation through the shared `validate_audio` (macOS AU host compiled on first use into a cache folder; `status: "unavailable"` elsewhere), with the same per-role checks and thresholds as Vital, so the `pazo` package remains 100 % pure Python.
- **Dedicated skill (`skills/surge-preset/`):** self-contained `SKILL.md` (+ `references/`) mirroring `skills/vital-preset/` (same headings, same open sound-design rules in §6.1), and `skills/pazo/SKILL.md` per-track Vital vs. Surge XT routing guidance.
- **Future Live Bridge extension (optional):**

### 6.1 Open Sound Design (Vital & Surge XT)

Preset authoring never prescribes a timbre. Earlier role templates pre-filled a complete subtractive patch and the contract required a filter, timbral velocity and fixed macro names, so every song converged on the same "saw into low-pass with reverb" sound. Current design:

- **Neutral start:** `create_vital_preset` starts silent (all oscillators, filters and FX off); `create_surge_preset` starts from Scene A with no filter or waveshaper. The author must choose a wavetable (Vital) or oscillator algorithm (Surge XT) for every enabled oscillator.
- **Roles add mix hygiene only:** voice mode/polyphony, `velocity_track` / `vca_velsense`, poly high-pass (Vital EQ, Surge Scene low cut), bass mono width and filtered sends, Surge send/safety FX slots, neutral output level.
- **Contract = integration + mix health:** author/brand hygiene, MPE off, pitch bend `±2`, active `CC 1` and `CC 74` routings (any destination), 4 named and wired macros (free names), a sound source with no silent routing, chords/pad polyphonic (`>= 4` voices), bass low-end rules, CPU budget.
- **Quick Mode (opt-in):** `vital-preset`, `surge-preset` and `reza` share a `Quick Mode` section for one preset, voice or kit on explicit request (never inside a `pazo` session or for factory banks): no questions, catalog, references, render or audio validation; the write-time contract check (`validate_asset` for Reza) and per-role / per-family level caps replace them, and the answer says audio was not checked. No tool or code changes: `create_*` never renders.
- **Audio validation (`validate_audio`):** RMS `-18..-9 dBFS` (`-24..-10` for chords/pad, heard stacked), peak `< 0.98`, 4-note chord headroom, bass `< 120 Hz` mono, and velocity / `CC 1` / `CC 74` each audibly changing the sound by any measure (timbre, level, stereo, tail or pitch).
- **Level fix (`validate_audio(..., fix_level=True)`):** for a Vital or Surge XT item whose only violations are level ones (base RMS outside the role window, any measured peak `>= 0.98`), the tool changes the preset's output `volume` and nothing else, renders again and returns `level_fix = {"param": "volume", "from_db", "to_db", "delta_db", "reached", "reason"}` next to the new metrics.
  - `delta_db = min(centre − rms, −1 dBFS − max_peak)`, where `centre` is the middle of the role window and `max_peak` the highest peak among every render of the role (base, velocity, `CC` and chord).
  - The value is clamped to the parameter range (Vital `-80..+8 dB`, stored as `(dB + 80)^2`; Surge XT `volume` `-48..+6 dB`) and written in place; the rest of the file is unchanged.
  - Without `fix_level`, such an item carries `fix`, naming `fix_level=True`, so the preset skills need no text about it.
  - `reached: false` with a `reason` when the clamp or the peak ceiling leaves the RMS outside the window (too much dynamic range: a sound-design choice the tool does not make). Items with other violations, Reza kits and voices are never changed.
- **No repeat renders:** inside one `pazo-mcp` process, an item whose file content (SHA-256), kind, role and `kit_key` match an earlier **passed**, audio-checked result returns that result with `cached: true` and no render. Failed and unavailable results are never cached. `create_*` and `edit_*` still never render (Quick Mode above).
- **Vital palette exposed:** custom wavetable frames (`harmonics`, `pulse`, `formants`, `samples`, `shape`), multi-frame built-ins (`pwm`, `harmonic_sweep`, `formant_sweep`, `fold`, `sync_sweep`, `stepped`, `noise`), warp/FM/RM, spectral morph, stack styles, all 14 oscillator destinations (`3` = Effects, `4` = Direct Out).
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
- **Pazo integration (`src/pazo/builders/casal_state.py`, `src/pazo/manifest.py`):**
  - `SYNTH_PROFILES` includes `"surge-xt": (2, 0)` alongside `"vital": (2, 0)`.
  - `validate_manifest` automatically defaults `casal.synth_profile` to `"surge-xt"` on `casal_surge` tracks and `"vital"` on `casal_vital` tracks (while preserving any explicit override, including `""` for Generic).
  - Skills (`skills/casal/SKILL.md`, `skills/pazo/SKILL.md`, `skills/pazo/references/MANIFEST.md`) document both native factory profiles.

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


## 10. 2-Path DAW Delivery Model

A Pazo session needs three things to sound immediately when the user presses Spacebar: (1) tracks with plugins loaded, (2) plugin states populated, and (3) MIDI flowing from **Trado** / **Casal** into **Reza** / **Vital** / **Surge XT**. Because `.dawproject` v1.0 has no MIDI routing elements (`§2.5`) and generated project files carry host-specific limits, Pazo defaults to **Path 2 (Universal Live Template + `pazo-link`)** across all DAWs and keeps **Path 1 (direct project files)** as experimental / on request. Both converge on the exact same live iteration workflow (`§5`).

### 10.1 The Two Paths & Experimental Project Writers

| Path | Target DAWs | Initial Delivery | Track Topology | Live Iteration (`§5`) |
|---|---|---|---|---|
| **Path 2 · Universal Live Template (default)** | **Any DAW** (Logic Pro, Ableton Live, Bitwig Studio, REAPER, Cubase, Fender Studio Pro, MorningDAW, LUNA, FL Studio…) | One 6-track DAW template wired once + `init_live_session` / `pazo link init` + prepared `Pazo/` presets + concise checklist | Fixed 6-track template (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) with pre-wired MIDI routing | `read_live_session` → `apply_live_edit` → `revert_live_edit` |
| **Path 1 · Direct Project Files (experimental, on request)** | **Bitwig Studio** (`.dawproject`), **REAPER** (`.rpp`), **MorningDAW** (`.mdproject`), plus `--daw cubase` / `--daw studiopro` | Self-contained project file built via `pazo build` / MCP project builders | Dynamic tracks created per `session.pazo.json` (`Trado → Reza`, `Casal → Vital/Surge XT`) | `read_live_session` → `apply_live_edit` → `revert_live_edit` |

- **Zero internal coupling to external DAW MCPs:** Pazo core (`pazo-mcp`, `doctor`, default `pazo setup`) has no runtime dependency on any third-party DAW MCP server. When the user optionally connects an independent DAW MCP server in their AI client alongside `pazo-mcp`, the client discovers those tools directly and Pazo's skills guide live synth parameter editing (read-before-write, VST3 over AU, no UI automation). See [DAW-MCPS.md](DAW-MCPS.md) and [REAPER-MCP.md](REAPER-MCP.md).

### 10.2 Universal 6-Track DAW Template (Path 2)

The user sets up **one** project template per DAW with MIDI routing pre-wired once and saves it in their DAW:

| Template Track | Track Name | Driver Plugin | Sound Source | Pre-Wired MIDI Routing |
|---|---|---|---|---|
| 1 | `Drums` | `Trado` (`Trado MIDI` AU in Logic) | `Reza` | `Trado → Reza` (16-row Reza note map, Omni) |
| 2 | `Bass` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` (Ch 1, `±2 st` bend, `CC 1`, `CC 74`) |
| 3 | `Chords` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 4 | `Arp` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 5 | `Lead` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 6 | `Pad` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |

- **DAW-specific wiring inside the template (done once):**
  - **Logic Pro:** `Trado MIDI` / `Casal MIDI` AU (`IS_MIDI_EFFECT TRUE`) sits in the instrument track's **MIDI FX** slot directly ahead of `Reza` / `Vital` / `Surge XT`.
  - **Studio Pro 8 / Cubase / Ableton Live / MorningDAW / LUNA:** route each driver (`Trado` / `Casal`) to its target instrument (`Reza` / `Vital` / `Surge XT`) using that DAW's MIDI input selector or track MIDI send, and name each track (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) so plugin `Link` presence reports clear `track` labels.
  - **Dual-synth templates:** users who mix Vital and Surge XT across tracks may keep their preferred synth on each slot (or pick the synth preset from the returned checklist when swapping Vital ↔ Surge XT on a template track).

### 10.3 `pazo-link` Session Bootstrap (`init_live_session` & `pazo link init`)

Bootstraps an open Path 2 template (or any open DAW session containing live Trado / Casal instances) from a validated `session.pazo.json` manifest in **one atomic `pazo-link push`** aligned 100 % with `src/pazo/link.py`:

- **Interfaces:**
  - **MCP tool:** `init_live_session(manifest_path: str | None = None, manifest: dict[str, Any] | None = None, silence_unused: bool = True, sync_vstpresets: bool = False)`
  - **CLI subcommand:** `pazo link init <manifest.pazo.json> [--no-silence-unused] [--vstpresets] [--json]`
- **Bootstrap pipeline:**
  1. **Load & compile manifest state:** parse `session.pazo.json` via `load_manifest(validate_paths=True)`. Apply `manifest.arrangement` (`apply_trado_arrangement`, `apply_casal_arrangement`), `manifest.key.root` → `reza.kit_key` fallback, `track.casal.synth_profile`, `song_mode`, and `active`.
  2. **Discover live instances:** call `LiveBridgeClient.list_instances()` (`pazo-link list`) to collect `LiveInstanceInfo` records (`id`, `kind`, `track`, `song_name`, `active_part`, `song_mode`, `playing`, `edit_rev`).
  3. **Deterministic pairing (§10.4):** match manifest tracks (`trado`, optional `reza`, and every `casal`) against `list` instances, and collect all remaining unpaired live `casal` (and optional unpaired `trado`) template slots. Abort cleanly before writing any patch files on `missing_instances` or `unmatched_roles`.
  4. **Build & validate all live payloads (`validate_live_payload`):**
     - **Arrangement labels.** Before building patches, check each `arrangement[i].name` against the plugin kinds that will receive it, including unused slots when silencing is enabled. Trado part names allow 24 UTF-8 bytes and Casal part and pattern names allow 32. Names within the applicable limits are sent verbatim. Invalid names return `validation_failed` with the manifest field and plugin limit before any patch is written. Offline manifest validation continues to allow 64 characters.
     - **Trado (`<id>.patch.json`):** schema-1 Trado song JSON (`type: "song"`, with the arrangement applied and embedded styles retained when present). The patch carries song data. The template's Trado note map is selected separately.
     - **Reza (`<id>.patch.xml`, when on bus):** `<REZA version="1">` XML from `build_reza_state_xml` (Kit Key + `tune_scope` applied; wrapped by `write_patch_file` into `<PAZO_PATCH id="..." kind="reza" edit_rev="...">`; passes `validate_reza_xml`).
     - **Used Casal tracks (`<id>.patch.json`):** single-track `.casalsong` JSON dict (`format: "casal-song"`, `version: 1`, `tracks: [<selected_track>]` or normalized single-track root `patterns` when source uses shorthand, with `arrangement` applied and `track.casal.active` mapped 1-based; passes `validate_casal_song`). Projecting a single track guarantees each Casal instance loads the exact paired track (`styles`, `patterns`, `active`, `ownHarmony`, `settings`, `voiceLock`) without ambiguity.
     - **Unused Casal template slots (`<id>.patch.json`, when `silence_unused=True`):** valid empty/silent `.casalsong` payload (§10.5).
  5. **One atomic `pazo-link push`:** write all `live/<id>.patch.{json,xml}` files atomically (`LiveBridgeClient.write_patch_file`, each tagged with `expected_edit_rev = inst.edit_rev` from step 2) and invoke **one** `LiveBridgeClient.push(touched_ids)` so Trado, Reza (if on bus), used Casal slots, and silenced unused slots update together in one `pushGeneration`. Delete all `.patch.*` and `.ack.json` files immediately (`_safe_unlink` in `link.py`).
  6. **Export prepared presets (§10.7):** write Vital (`Pazo/`) and Surge XT (`Pazo/`) user presets and the tuned `.rezakit` in `Reza/Kits/Pazo/` (`.vstpreset` files only with `sync_vstpresets=True`).
  7. **Return structured result & concise checklist:**
     - Machine-readable JSON fields: `ok`, `status` (`"applied"` | `"queued"` | error status), `gen`, `title`, `bpm`, `key`, `paired` (list of `{track_name, role, id, kind, live_track, edit_status}`), `silenced` (list of `{id, kind, live_track, edit_status}`), `prepared_presets` (list of `{track_name, plugin, preset_name, path, vstpreset_path?}`), `results` (`{id: PushAck}`), `warnings`, and `checklist`.
     - Concise human `checklist`:
       1. Exact DAW transport BPM to set (`Set DAW tempo to <tempo> BPM`, plus time signature if not `4/4`).
       2. Exact `Pazo/` preset names to pick in Vital (`Pazo/<Title> · <Track>.vital`) and Surge XT (`Pazo/<Title> · <Track>.fxp`) for each used synth track.
       3. Exact Reza kit path (`Reza/Kits/Pazo/<Title> · <Track>.rezakit`, Kit Key already applied) **if** Reza is not yet live on the `Link` bus (omitted when Reza was pushed over `Link`).
- **Convergence:** once bootstrapped, every subsequent edit uses `read_live_session` → (`read_live_part`) → `apply_live_edit` → `revert_live_edit` (`§5`), which works identically across Bitwig, REAPER, Studio Pro, Cubase, Logic, Ableton Live, MorningDAW, and LUNA.

### 10.4 Deterministic Pairing Rules (`pazo-link list` ↔ `session.pazo.json`)

All name comparisons normalize whitespace (`strip()`) and case (`lower()`). Canonical role resolution uses the union of `manifest.py:ROLE_ALIASES` and `casal_state.py` track keywords:

| Canonical Role | Accepted Track / Role Aliases (Case-Insensitive) |
|---|---|
| `drums` | `drums`, `drum`, `percussion`, `perc` |
| `bass` | `bass`, `sub` |
| `chords` | `chords`, `chord`, `keys`, `piano`, `organ`, `stab` |
| `arpeggio` | `arpeggio`, `arp`, `pluck`, `seq` |
| `melody` | `melody`, `lead`, `riff`, `solo` |
| `pad` | `pad`, `pads`, `strings`, `atmos`, `wash` |
| `other` | `other`, `fx` |

1. **Pairing `Trado` (`kind == "trado"`):**
   - Required whenever any track in `session.pazo.json` defines `track.trado`.
   - If 1 live `trado` instance exists, pair it directly (emitting a warning only if its non-empty `inst.track` resolves to a non-`drums` canonical role).
   - If `>1` live `trado` instances exist, match exact case-insensitive `inst.track == track.name`, then canonical role `drums`, breaking remaining ties deterministically by ascending `id` (with a duplicate-slot warning).
2. **Pairing `Reza` (`kind == "reza"` — Optional on Bus):**
   - When a manifest track defines `track.reza`: if `>=1` live `reza` instance exists on the bus, pair by exact `inst.track == track.name`, then canonical role `drums`, else sole live `reza` instance, and push `<REZA version="1">` XML in the atomic batch.
   - If **zero** live `reza` instances are on the bus, **do not fail**: emit a `reza_not_on_bus` warning, export the Kit-Key-tuned `.rezakit` into `Reza/Kits/Pazo/`, and include its exact path in `checklist`.
3. **Pairing `Casal` (`kind == "casal"`):**
   - Iterate over manifest tracks with `track.casal` in manifest order. Each live `casal` instance may be claimed at most once, using strict 4-tier priority:
     1. **Exact track name match:** case-insensitive `inst.track == track.name` or `inst.track == track.casal.track`.
     2. **Canonical role match:** `canonical_role(inst.track) == canonical_role(track.role)` (e.g. template slot `Lead` matches `role: "melody"`; `Arp` matches `role: "arpeggio"`; `Keys` matches `role: "chords"`).
     3. **Token alias match:** word/token search inside `inst.track` against the target role's alias table (e.g. `"02 Casal Bass"` → `"bass"`).
     4. **Sole-instance unlabeled fallback:** only when the manifest has **1** Casal track and `list` has **1** unassigned live Casal instance with empty `inst.track == ""` (emits a warning).
   - **Tie-breaking:** if multiple unassigned live Casal instances match at the same priority tier, pick the earliest sorted by `(inst.track.lower(), inst.id)` and emit a `duplicate_live_slots` warning (any extra slot becomes eligible for silencing).

### 10.5 Empty/Silent Payload for Unused Template Slots

Every live `casal` instance returned by `pazo-link list` that is not paired to any manifest track receives a valid empty `.casalsong` payload (when `silence_unused=True`, default) in the **same atomic `pazo-link push`** so notes or chords from a previous song never linger:

```json
{
  "format": "casal-song",
  "version": 1,
  "id": "pazo-silent-slot",
  "name": "<Title> (Unused)",
  "bpm": 120,
  "parts": [
    { "name": "Part 1", "bars": 4 }
  ],
  "patterns": [
    {
      "name": "Part 1",
      "rate": "1/16",
      "lanes": {
        "gate": {
          "length": 16,
          "on": true,
          "steps": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        }
      }
    }
  ]
}
```

- **Song Mode bar alignment:** when the manifest defines `arrangement` (or Song Mode `parts`), `parts` and `patterns` mirror those exact section `name`s and `bars` (repeating the silent 16-step `gate: [0, ..., 0]` pattern for each section) so unused template slots stay bar-aligned if the user later unmutes or activates them. When `manifest.key` matches `casal_state.ROOTS`/`SCALES`, `key` is included; otherwise `key` is omitted.
- **Plugin limits.** `bpm` is clamped to `30..300`. Manifest arrangement names use the checks in §10.3. When section labels are derived from a reference song in the absence of an arrangement, they are fitted to 32 UTF-8 bytes for Casal parts and patterns and 24 for Trado parts. The silent Trado song title is fitted to 48 UTF-8 bytes, including ` (Unused)`.
- **Validation & silence guarantee:** passes `validate_casal_song()` with zero errors (`src/pazo/builders/casal_state.py`); `gate` lane `on: true` with all `0` steps emits zero MIDI Note-On events while keeping the track's template MIDI wiring intact.
- **Unpaired `trado` slots:** if `list` reports a live `trado` instance when the manifest has no `trado` track (e.g. synth-only or native `midi` drum session) and `silence_unused=True`, push a valid empty Trado `.song` (`schema: 1`, `type: "song"`, `parts` aligned with `length: 16`, `bars`, and `rows: []` — valid per `validate_trado_song` and silent in `build_trado_state_xml`).

### 10.6 Error & Warning Behavior

Aligned with `LinkBridgeError` and `PushAck` in `src/pazo/link.py`:

| Condition | Result `status` (`ok`) | Behavior & User Action |
|---|---|---|
| `pazo-link` missing or exit code `2` (no bus) | `bridge_unavailable` (`false`) | Write no patches; tell user to open the DAW template with Trado/Casal (or use Bitwig `.dawproject`). |
| `live/.lock` held / exit code `3` | `busy` (`false`) | Write no patches; ask user to retry once the other Pazo session completes. |
| Manifest or `validate_live_payload` failure | `validation_failed` (`false`) | Abort before touching `live/`; return exact `validation_errors`. |
| Missing required `trado` or too few `casal` slots | `missing_instances` (`false`) | Abort before touching `live/`; list missing roles and currently detected `live_instances`. |
| Any Casal track fails §10.4 pairing rules | `unmatched_roles` (`false`) | Abort before touching `live/`; report `unmatched_tracks`, `available_instances`, and template track naming hints. |
| `edit_rev` changed before `push` / `timeout` ack | `conflict` / `partial_conflict` / `timeout` (`false`) | Never force-overwrite user edits; return `conflicts` (`id`, `kind`, `track`, `expected_edit_rev`, `current_edit_rev`) + `results`, and instruct caller to re-run `init_live_session` / `pazo link init`. |
| Transport playing (`playing: true`) during `push` | `queued` (`true`) | Valid non-error ack (`PushAck.succeeded`); report queued slots applying at next part boundary. |
| Reza absent on bus (`reza_not_on_bus`) | `applied` / `queued` (`true`) | Non-fatal warning; write tuned `.rezakit` to `Reza/Kits/Pazo/` and place exact path in `checklist`. |
| Duplicate role matches on bus (`duplicate_live_slots`) | `applied` / `queued` (`true`) | Non-fatal warning; deterministic tie-break pairs first slot and silences extras (`silence_unused=True`). |
| `.vst3` lacks `moduleinfo.json` (`vstpreset_skipped`) | `applied` / `queued` (`true`) | Non-fatal warning/note; skip `.vstpreset` copy without guessing `<Vendor>/<Plugin>`, while Vital/Surge XT still receive native `Pazo/` presets. |

### 10.7 Prepared Preset Paths (macOS / Windows / Linux)

All paths resolve cross-platform in `src/pazo/paths.py`. File stems use filesystem-safe `<Title> · <Track>` and overwrite cleanly on rebuild of the same session title:

| Asset | macOS | Windows | Linux | Rule |
|---|---|---|---|---|
| **Vital preset (`Pazo/`)** | `~/Music/Vital/User/Presets/Pazo/<Title> · <Track>.vital` | `~/Documents/Vital/User/Presets/Pazo/<Title> · <Track>.vital` *(or `~/Music/...` if present)* | `$XDG_DATA_HOME/vital/User/Presets/Pazo/<Title> · <Track>.vital` *(or `~/Music/...` if present)* | Always written for Vital tracks (`author: "Valongo Audio"` enforced). |
| **Surge XT patch (`Pazo/`)** | `~/Documents/Surge XT/Patches/Pazo/<Title> · <Track>.fxp` | `~/Documents/Surge XT/Patches/Pazo/<Title> · <Track>.fxp` | `$XDG_DATA_HOME/surge-xt/patches/Pazo/<Title> · <Track>.fxp` *(or `~/Documents/...` if present)* | Always written for Surge XT tracks (preserves embedded `.wt` wavetables). |
| **Reza kit (`Pazo/`)** | `~/Library/Application Support/Valongo Audio/Reza/Kits/Pazo/<Title> · <Track>.rezakit` | `%APPDATA%\Valongo Audio\Reza\Kits\Pazo\<Title> · <Track>.rezakit` | `$XDG_DATA_HOME/Valongo Audio/Reza/Kits/Pazo/<Title> · <Track>.rezakit` | Written with Kit Key + `tune_scope` applied whenever presets are prepared. |
| **Standard VST3 `.vstpreset`** | `~/Library/Audio/Presets/<Vendor>/<Plugin>/Pazo/<Title> · <Track>.vstpreset` | `%USERPROFILE%\Documents\VST3 Presets\<Vendor>\<Plugin>\Pazo\<Title> · <Track>.vstpreset` | `~/.vst3/presets/<Vendor>/<Plugin>/Pazo/<Title> · <Track>.vstpreset` | **Opt-in** (`sync_vstpresets=True`, CLI `--vstpresets`; off by default): a write error is a `vstpreset_failed` warning. Written **only** when the installed `.vst3` bundle's `moduleinfo.json` (`Contents/Resources/moduleinfo.json` or bundle root) exposes `Vendor` and `Name` (`Trado`, `Casal`, `Reza` ship JUCE 8 `moduleinfo.json`; `Vital.vst3` 1.6.4 and `Surge XT.vst3` 1.3.4 omit it — **never guess** `<Vendor>/<Plugin>`). |

### 10.8 REAPER `.rpp` Writer

- **Goal:** bring **REAPER** into **Path 1 · 1-Click Direct** alongside Bitwig via a plain-text `.rpp` generator (`--daw reaper` / `build_reaper_project`), emitting dynamic tracks (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`), same-track VST3 FX chains (`Trado → Reza`, `Casal → Vital/Surge XT` — REAPER passes MIDI sequentially down `<FXCHAIN>` without external MIDI buses), mixer gains/pans/mutes/solos, tempo/time signature (`TEMPO`), and timeline cue markers (`MARKER`) that play on first Spacebar press with zero manual wiring.
- **Empirically verified REAPER 7.86 `<VST ...>` VST3 framing** (captured from real `test_reaper.rpp` + `~/Library/Application Support/REAPER/reaper-vstplugins64.ini`):
  - Opening line: `<VST "<display>" <filename> 0 "" <hash32>{<CLASS_ID_32_HEX>} ""`
    - `Trado`: `"VST3: Trado (Valongo Audio)" Trado.vst3` · `381999647{ABCDEF019182FAEB566C6E675472646F}`
    - `Reza`: `"VST3i: Reza (Valongo Audio)" Reza.vst3` · `181677688{ABCDEF019182FAEB566C6E6752657A61}`
    - `Casal`: `"VST3: Casal (Valongo Audio)" Casal.vst3` · `1029959283{ABCDEF019182FAEB566C6E674373616C}`
    - `Vital`: `"VST3i: Vital (Vital Audio)" Vital.vst3` · `1854596000{56535456697461766974616C00000000}`
    - `Surge XT`: `"VST3i: Surge XT (Surge Synth Team) (2->6ch)" Surge_XT.vst3` · `661331015{ABCDEF019182FAEB566D624153675854}`
    - When `reaper-vstplugins64.ini` is present on disk, Pazo may resolve the host-local `<hash32>` / `<filename>` from it, falling back to the verified defaults above.
  - **Blob 0 (routing + size header, base64 wrapped at 128 chars):**
    - `uint32 LE`: `hash32`
    - `uint32 LE`: `0xfeed5eee` (REAPER VST3 magic)
    - `uint32 LE`: `num_in_ch` followed by `num_in_ch × uint64 LE` pin bitmasks (`1 << i`)
    - `uint32 LE`: `num_out_ch` followed by `num_out_ch × uint64 LE` pin bitmasks (`1 << i`)
    - `uint32 LE`: `len(blob1)`
    - `uint32 LE`: `1` (chunk version / present)
    - `uint32 LE`: `0x0000ffff` (flags; `0` also valid)
  - **Blob 1 (VST3 component state, base64 wrapped at 128 chars):**
    - `uint32 LE`: `len(comp_chunk)`
    - `uint32 LE`: `1`
    - `bytes`: `comp_chunk` — byte-identical to `unpack_vst3_preset_raw(build_*_vstpreset(...))[1]` (including `JUCE_PRIVATE_TAIL` for Trado/Reza/Casal and `JUCE_EMPTY_PRIVATE_TAIL` for Vital/Surge XT)
    - `uint32 LE`: `0` (controller state length = 0)
    - `uint32 LE`: `0`
  - **Blob 2 (trailer, base64):** 6 zero bytes (`AAAAAAAA`).
  - Followed by `WAK 0 0` and `>`.

#### 10.8.1 `midi_clips` as MIDI Items

Each clip of a track becomes one `<ITEM>` after the track's `<FXCHAIN>`, so the track's instrument (Reza, Vital, Surge XT) plays it; a `midi` track has no FX and its items reach no instrument (the builder `report` says so, §10.10).

```text
<ITEM
  POSITION <clip.time × 60 / tempo, seconds>
  LENGTH <clip.duration × 60 / tempo, seconds>
  LOOP 0
  NAME "<clip.name>"
  IGUID {<guid>}
  <SOURCE MIDI
    HASDATA 1 960 QN
    E <delta> 9<ch> <key> <vel>      note on, hex bytes
    E <delta> 8<ch> <key> 00         note off
    E <delta> b0 7b 00               all notes off at the clip end (item length)
    IGNTEMPO 0 <tempo> <num> <den>
    GUID {<guid>}
  >
>
```

- Times: the project tempo is constant (§10.8 `TEMPO`), so beats → seconds is exact. Events are at 960 PPQ from the item start, each `<delta>` from the previous event; at one tick, offs come before ons.
- Velocity `round(velocity × 127)` clamped to `1..127`; `<ch>` is the note's `channel` (`0..15`).
- `validate_reaper_project` also checks every item: `POSITION ≥ 0`, `LENGTH > 0`, one `SOURCE MIDI` with `HASDATA`, and `E` lines of four fields with hex bytes.

### 10.9 MorningDAW `.mdproject` Writer

- **Goal:** bring **MorningDAW** into **Path 1 · 1-Click Direct** alongside Bitwig (`.dawproject`) and REAPER (`.rpp`) via a pure-Python `.mdproject` v4 JSON generator (`--daw morningdaw` / `build_morningdaw_project`), emitting dynamic tracks with same-track `Trado → Reza` and `Casal → Vital/Surge XT` chains, mixer gains/pans/mutes/solos/colors, tempo/key/scale, empty timeline patterns spanning the full arrangement length, and section markers (`markers`) without duplicate baked MIDI clips.
- **Empirically verified MorningDAW 1.8.7 `.mdproject` v4 layout** (captured from real `Ascending Elegy.mdproject`, `first_light.mdproject`, and `vst3-scan-cache.txt`):
  - Top-level JSON: `{"format": "mdproject", "version": 4, "active_song": 0, "songs": [song], "saved_with": "1.8.7"}`.
  - Song metadata: `title`, `author`, `notes`, `target: "studio"`, `bpm`, `lpb: 4` (4 rows per beat = 16 rows per 4/4 bar), `key` (`0..11`, C=0), `scale` (`"Major"` / `"Minor"` / etc.), `rows: 64` (4 bars per pattern), `order: [0..P-1]`, `patterns` (empty `cells: []` patterns spanning total arrangement length), `arr_clips: []`, `markers` (`{"start": beat * 4.0, "name": ..., "color": abgr_uint32}`).
  - Track arrays (length `N`): `track_ids` (`1..N`), `track_kinds` (`7` = plugin instrument track), `track_inst` (`1..N` 1-based index into `instruments[]`), `track_instrument_empty` (`false`), `pattern_lanes` (`false`), `track_heights` (`68.0`), `track_mix` (`gain` linear amplitude, `pan` `-1..+1`, `color` ABGR uint32 `0xFF000000 | (b << 16) | (g << 8) | r`, `mute`, `solo`, `name`), `track_instrument_dev` (`kind: 11`, `on: 1`, `clap_id`, `plugin_name`, `plugin_vendor`, 128-float `params`), `instruments` (`kind: 7`, `clap_id`, `plugin_name`, `plugin_vendor`, `clap_state`, default `opm`/`ssg`/`midi`/`nes` stubs), and `track_dsp` (list per track; pre-instrument `Trado`/`Casal` device has `kind: 6`, `on: 1`, `inst_side: 1`, `clap_id`, `clap_state`).
  - **VST3 `clap_id` & `RDV3` `clap_state` framing (all 5 plugins):**
    - `Trado`: `vst3:ABCDEF019182FAEB566C6E675472646F` (`Valongo Audio`)
    - `Reza`: `vst3:ABCDEF019182FAEB566C6E6752657A61` (`Valongo Audio`)
    - `Casal`: `vst3:ABCDEF019182FAEB566C6E674373616C` (`Valongo Audio`)
    - `Vital`: `vst3:56535456697461766974616C00000000` (`Vital Audio`)
    - `Surge XT`: `vst3:ABCDEF019182FAEB566D624153675854` (`Surge Synth Team`)
    - `clap_state` = `base64(b"RDV3" + struct.pack("<I", len(comp_chunk)) + comp_chunk + struct.pack("<I", 0))`, where `comp_chunk` is byte-identical to `unpack_vst3_preset_raw(build_*_vstpreset(...))[1]`.

#### 10.9.1 Scenes Layout

`--layout linear|scenes` selects one of two layouts of the same writer. `linear` (the default) is the layout above, unchanged byte for byte: plugin-driven, with Trado/Casal active and empty timeline patterns. `scenes` is clip-driven: one MorningDAW scene per section, with one MIDI clip per track holding the notes Trado/Casal play in that section, and the sequencers bypassed. Rationale in `D12`.

- **CLI:** `pazo build <manifest> --daw morningdaw [--layout linear|scenes]`. `--layout` with any other DAW is a usage error (exit `2`). **MCP:** `build_morningdaw_project(..., layout="linear")`.
- The MIDI comes from the bundle MIDI stage (§11.2 `--midi`). The build writes `midi/` beside the `.mdproject`, with the same files `pazo bundle --midi` writes.

#### 10.9.2 Verified Scene and Cell Serialization (MorningDAW 1.8.7)

Sources: the user's `No Te Vayas.mdproject` (3 scenes made by hand in MorningDAW), the bundled demos (`Contents/Resources/assets/demos/*.mdproject`) and the app's own CLI. `MorningDaw --export-midi <song.mdproject> <out.mid>` runs headless and writes a 480 PPQ format 1 SMF of the timeline, which serves as a decoding oracle. The app bundle ships no JSON schema.

- **Scenes:** `songs[0].stage = [{"name", "pattern", "clips": [{"track_id", "rows", "name"}]}]`. The binary also knows the scene keys `quant`, `mode`, `once`, `then_arrangement` and `launch` (follow actions). The sample stores none of them, and Pazo omits them so MorningDAW uses its defaults.
- **Scene pattern:** `scene.pattern` indexes `patterns`. That single pattern holds the cells of every clip in the scene, and its `rows` is the longest clip. Scene patterns never appear in `order`: in the sample, patterns 11, 20 and 21 are missing from a 41-entry `order` of empty 64-row timeline patterns.
- **Clip:** `track_id` is a value from `track_ids` (a stable id, not a column). `rows` is the clip length. `name` is free text. A track with nothing in a scene has no clip.
- **Cell:** `{"t", "r", "inst", "vol", "note"…"note16", "tm"}`.
  - `t` is the 0-based column in the track arrays. `r` is the row from the clip start (`lpb 4`, so one 16th per row). `inst` is the track's `track_inst`.
  - `note`, `note2` … `note16` are positional note columns, so `note2` may appear without `note`. Stored value = **MIDI note + 2**, verified against the export for any key and track kind: cell 38 exports as 36.
  - `vol` is the velocity of the first column present in the cell.
  - `tm` holds one `[col, nudge, gate, vel]` per note. These names come from a debug string in the binary. `col` is 0-based (`0` → `note`). `nudge` is the position inside the row × 65536 (`0..65535`). `gate` is the length in rows × 256, with no upper bound: the demos go past 255. `vel` is `1..127`. Verified by the export: gate 112 gives 52.5 ticks and gate 194 gives 91 ticks at 120 ticks per row; nudge 7100 gives +13 ticks.
  - Cells without a note (`inst`, `r`, `t`, optional `vol`) also exist, but Pazo never writes them. The note length lives in `gate`, so there is no note-off cell.
- **Timeline gating:** cells in `order` patterns sound only where an `arr_clips` entry `{"t", "start", "len", "name"}` (rows) covers them. That is why plugin-driven tracks in `linear` (empty patterns, no `arr_clips`) add no notes, and why `--export-midi` ignores `stage`.
- **CC / pitch bend:** the only verified CC lanes are on timeline clips: `arr_clips[].cc = [{"cc", "p": [...]}]`. `cc: 129` exports as channel aftertouch, and the unit of `p` is not decoded. No scene clip with `cc` has been seen, so scene clips carry **notes only** (§10.9.5).
- **Sequencers:** the sample keeps Trado and Casal inserts with their state but `on: 0` while the scenes play their clips.
- **Reza multi-out folder (verified, not emitted):**
  - A folder track has `track_kinds` `19` and `track_mix.group: true`.
  - The Reza track and its 16 return tracks have `track_mix.parent: <folder track_id>`.
  - Each return track is kind `19`, `track_inst 0`, with empty `track_dsp`, `instrument_output_of: <Reza track_id>`, `instrument_output: 1..16`, and the name `"<track> <bus>"`.

#### 10.9.3 Scenes Build Pipeline

1. **Sections:** `_collect_section_markers(manifest)` (the `arrangement`, else Song Mode parts), the same list the markers use. One scene per entry, in order. A repeated name gets ` 2`, ` 3`. With no sections the build fails with `no_sections`.
2. **MIDI:** `render_session_midi(manifest, out_dir)` (§11.2) writes `midi/NN-<slug>.mid`. The build asks for every track (`require_all`) and writes no `bundle.json`, so it never replaces the report of a real bundle in the same folder.
   - Tracks `trado`, `casal_vital` and `casal_surge` need `pazo-midi` (capability `midi_export`). Tracks with `midi_clips` do not.
   - Helper missing → `MorningDawBuildError("midi_export_unavailable")`, naming the tracks and the `doctor` fix. Helper failed → `midi_export_failed`.
   - No `.mdproject` is written in either case; scenes are never partial or empty.
   - CLI exit `3` (capability) or `4` (helper), as `pazo bundle`.
3. **Slicing:** per track, the section window `[start, end)` in ticks (bars → ticks from the time signature, at the file's PPQ).
   - A note-on inside the window becomes a note at `row = floor(rel / ticks_per_row)`, with `nudge` from the remainder.
   - Notes are cut at the window end. Notes still sounding from the previous section are not re-triggered.
   - A track with no notes in the window gets no clip.
4. **Columns:** greedy allocation per track. A note takes the lowest column whose previous note has ended and that holds no note in the same row (a cell has one slot per column), so no column ever overlaps itself. `gate` is rounded down for the same reason. A 17th simultaneous note is dropped with warning `columns_full`.
5. **Layout:**
   - Timeline patterns are unchanged (`order = [0..P-1]`). The `S` scene patterns are appended at `P..P+S-1` and stay out of `order`.
   - Pattern and clip `rows = bars × numerator × 16 / denominator`, the same for every clip in a scene.
   - Clip `name = "<track> · <section>"`. Markers are kept.
6. **Devices:** Trado/Casal inserts keep their state with `on: 0`, so they do not double the clips. A Pazo Link edit then means a rebuild (the clip-driven reminder in `skills/pazo`). Reza, Vital and Surge XT are unchanged.
7. **Warnings:**
   - `cc_dropped` per track: CC 1, CC 74, CC 64 and pitch bend in the source `.mid` are not written to the scene clips.
   - `columns_full`.
   - `silent_section`: a scene with no clips is kept, with no clips.

#### 10.9.4 Validator Additions (`validate_morningdaw_project`)

- **`stage` (when present):** each `pattern` is in range, unique and not in `order`. Each `clips[].track_id` is in `track_ids`, at most once per scene, with `0 < rows ≤ pattern rows`.
- **Scene-pattern cells:**
  - `t` is in range and its `track_ids[t]` has a clip in that scene.
  - `inst == track_inst[t]`, and `0 ≤ r <` that clip's `rows`.
  - Note values `2..129`.
  - Every `tm` entry is `[col, nudge, gate, vel]`: `col` names a note key present in the cell, `0 ≤ nudge ≤ 65535`, `gate ≥ 1`, `1 ≤ vel ≤ 127`.
- **Sequencer bypass:** with a non-empty `stage`, every Trado/Casal insert must have `on: 0`; without scenes it must have `on: 1`, as before.
- **Tests (`tests/test_morningdaw.py`):**
  - `linear` output is identical to today's.
  - Validate round trip; scenes = sections (count, names, order, repeat suffix).
  - Clips decode back to the sliced notes. Missing `pazo-midi` → error and no file.
  - A `midi_clips`-only session builds without the helper.
  - **Export oracle**, skipped when `/Applications/MorningDaw.app` (or `MORNINGDAW_BIN`) is absent:
    - A temporary copy moves the scene patterns into `order` and adds covering `arr_clips`.
    - `--export-midi` must then give the source notes back: pitch and velocity exact, start and length ±1 tick at 480 PPQ.

#### 10.9.6 `midi_clips` in the Linear Layout

Verified with MorningDAW 1.8.7's own `--export-midi`, not assumed: a linear document with cells in its 64-row timeline patterns and one covering `arr_clips` entry exports the notes with exact pitch and velocity, start and length; a note crossing a pattern boundary keeps its length; a note outside every `arr_clips` entry is not played.

- **Cells:** the notes of every clip of a track, in timeline rows (`row = beats × lpb`), are encoded with `notes_to_cells` (§10.9.2) over the whole track at once, so a held note keeps its column across patterns, then split by pattern (`pattern = row // 64`, `r = row % 64`). `inst` is the track's `track_inst` (`0` for a `midi` track with no instrument).
- **Gating:** one `arr_clips` entry per clip, `{"t": <column>, "start": <first row>, "len": <rows>, "name": <clip.name>}`.
- **Length:** when a clip ends after the arrangement, empty 64-row patterns are appended to `patterns` and `order`. A session without `midi_clips` gives the same bytes as before.
- **Warning:** `columns_full` when a track has more than 16 notes at once (as scenes).
- **Validator:** timeline cells follow the scene-cell rules (§10.9.4) with the track's `arr_clips` instead of a scene clip; every `arr_clips` entry has `t` in range, `start ≥ 0` and `len > 0`.

### 10.10 Builder Result

`build_dawproject`, `build_reaper_project` and `build_morningdaw_project` return, besides `output_path`, `daw`, `track_count`, `plugin_states` and `synced_files`:

Implemented in `src/pazo/build_report.py`; `BuildResult.as_tool_result()` is the MCP payload.

- **`warnings`:** a list of `{"code", "tracks", "message"}`. Warnings with the same code and the same text once the track name is replaced by `<track>` form one entry listing every track, in manifest order. Project-wide warnings have `tracks: []`. Codes: `midi_input_manual` (Cubase / Studio Pro MIDI Input, §2.5), `short_song`, `missing_part_bars`, `cc_dropped`, `columns_full`, `silent_section`, `midi_file_missing`, `vstpreset_failed`, `vstpreset_skipped`, and `note` for any other text. The Python `BuildResult.warnings` keeps the flat strings the CLI prints; `BuildResult.warning_groups` holds the groups.
- **`tracks`:** per manifest track `{"name", "chain", "instrument", "played_by", "mode"}`:

| Track | `instrument` | `played_by` | `mode` |
|---|---|---|---|
| `trado` | `Reza`, the `instrument`, or `none` (the musician loads one) | `Trado` (`scene clips` in MorningDAW scenes) | `plugin` (`clip` in scenes) |
| `casal_vital` / `casal_surge` | `Vital` / `Surge XT` | `Casal` (`scene clips` in scenes) | `plugin` (`clip` in scenes) |
| `trado` / `casal_*` with `midi_clips` | as above | `Trado + MIDI clips` / `Casal + MIDI clips` | `plugin` |
| `reza` / `vital` / `surge` with `midi_clips` | that plugin | `MIDI clips` | `clip` |
| same, without `midi_clips` | that plugin | `nothing` | `none` |
| `midi` | `none` | `MIDI clips` | `clip` |

- **`report`:** short finished text the agent copies as is: the project line (DAW, path, track count), one line per track (`- Bass: Vital, played live by Casal (plugin-driven)`; `- Perc: no instrument; its MIDI clips are in the project (clip-driven): load an instrument on the track to hear them`; `- Pad: Vital; nothing plays it (no clips, no sequencer)`), then one line per warning group (`- midi_input_manual (Bass, Chords): <message>`), or `Warnings: none`.


### 10.11 Variety Notes and Session History

Builders also return **`variety`**: a list of `{"code", "tracks", "message"}` for the agent (never in `report`, never an error). Implemented in `src/pazo/variety.py`; fingerprints and history in `src/pazo/session_history.py`. The CLI prints them as `[VARIETY]` lines.

| Code | When |
|---|---|
| `same_preset` | two synth tracks load the same preset file |
| `same_architecture` | two synth tracks share synth, oscillator sources and filter models |
| `one_synth` | three or more synth tracks all on one synth |
| `flat_style` | a Casal style uses fewer than three `gate.weights` tiers (X barely changes it) |
| `static_recipes` | three or more recipe sections move less than 30 (Casal) or 0.3 (Trado) in `x` |
| `stock_title` | the title uses a stock word (`neon`, `midnight`, `pulse`, `drift`…) |
| `repeated_title_word`, `repeated_architecture`, `repeated_kit`, `repeated_groove` | the same title word, synth architecture on the same role, Reza kit (path or kit name) or Trado song/style name appears in one of the 12 newest sessions next to this one (`<workspace>/*/session.pazo.json`) |

`list_catalog(category="pazo_sessions")` (not part of `"all"`) returns newest-first summaries of the sessions in the Pazo workspace (`PAZO_WORKSPACE_DIR` or `~/Music/Pazo`): title, genre, tempo, key, first progressions, and per track the synth, preset and `architecture` line, Reza kit engines and drive mode, Trado styles, swing and `x`/`y` travel, Casal styles (kind, rate, weight tiers) and recipe travel; plus `history`, a digest of title words, synth and architectures per role, kits, kit engines, groove styles, keys and progressions to avoid repeating. The `pazo` skill reads it in step 1 and follows `references/CREATIVE-DIRECTION.md`.


## 11. Offline Session Bundle

`pazo bundle` writes optional, DAW-independent artifacts next to the editable project of a session: standard MIDI files, real-instrument stems and a rough-mix preview. Pazo stays pure Python (its own code; `numpy` is already a dependency) and never reads the sibling repos: it calls two native helpers compiled from the plugins' own C++ and installed in `Valongo Audio/bin` by `make build` in each repo, plus the existing macOS AU host. Rationale in `D11`.

### 11.1 Helpers and Capabilities

| Helper | Built by | Does | Capability in `doctor` |
|---|---|---|---|
| `pazo-link` | `trado-casal` | Live bridge: lists, pulls and pushes open Trado and Casal instances over Link (§10) | live bridge |
| `pazo-midi` | `trado-casal` | Plays a Trado or Casal state headless with the real processor and writes the SMF it emits (Song Mode, swing, fills, voicings, strums, arps, CC 1/74, pitch bend) | `midi_export` |
| `pazo-reza` | `drum-synth` (`RZ.BNC`, V125) | Renders a `.mid` with a Reza kit through `Source/dsp/` to a 24-bit stereo WAV | `reza_render` |
| `au_render.py` | Pazo (existing) | Swift AU host for Vital, Surge XT and Reza on macOS | `synth_au_render` |

- **Shared contract (version 1).** `--version` prints `{"name", "contract", "version"}`; `doctor` marks a helper available only when the file is executable **and** `contract == 1`. `LiveBridgeClient` refuses a `pazo-link` without that contract and asks to reinstall Trado & Casal from the same release. `pazo-link` and `pazo-midi` ship in the same installer, so `doctor` (every profile) warns with `helpers_version_skew` when their `version` differs, and the diagnostics ZIP records it. Every call prints one JSON object on `stdout` (`{"status":"ok", …}` or `{"status":"error","code":"usage|invalid_input|io|render","message"}`) and exits `0` ok, `1` input rejected, `2` usage, `3` output I/O, `4` render failure. Pazo maps them to `BundleError` codes and never parses `stderr`.
- **Calls Pazo makes.** `pazo-midi render --state <xml> --out <f.mid> --bpm <tempo> --time-sig <N/D>` and `pazo-midi info --state <xml>` (`info --song <file> --plugin trado|casal` to check a song, §12.1); `pazo-reza render --kit <tuned.rezakit> --midi <f.mid> --out <f.wav> [--start-bar S --bars N] --tail <s>`. Overrides: `PAZO_MIDI_BIN`, `PAZO_REZA_BIN` (as `PAZO_LINK_BIN`).

### 11.2 Command, MCP Tool and Output Layout

- **CLI:** `pazo bundle <session.pazo.json> [--midi | --preview | --full] [--bars N] [--section NAME] [--out DIR]`. **MCP:** `build_session_bundle(manifest_path, mode="preview", bars=8, section=None, out_dir=None)` (`mode` `midi`, `preview` or `full`). Default `--preview --bars 8`. Implemented today: `pazo bundle <manifest> --midi [--out DIR]` and `build_session_bundle(manifest_path, mode="midi", out_dir=None)`; the other modes and `--bars`/`--section` come with the audio design.
- **`--midi`** writes only `midi/` and `bundle.json`. It needs no AU and no `pazo-reza`. It is `render_session_midi(manifest, out_dir)`, the MIDI stage the other modes and the MorningDAW scenes layout (§10.9.3) call. A missing `pazo-midi` skips the Trado/Casal tracks (11.5); a failed helper call writes nothing. Only this mode is implemented, so the CLI requires `--midi`; the audio design below stays for later (see `the user guide`).
- **Modes.** MIDI is always the whole song (it is cheap). `--preview` renders only the requested window (bars 1..N, or one `arrangement` section) and writes `audio/preview.wav`; stems are rendered to a temporary folder and discarded, so `audio/stems/` always means the full song. `--full` writes `audio/stems/*.wav` and a full `audio/preview.wav`.
- **Layout** (inside `--out`, default the manifest's folder, beside the `.dawproject`/`.rpp`/`.mdproject` and `presets/`):
  ```
  midi/NN-<track-slug>.mid     one SMF per track (format 0, as the helper wrote it)
  midi/song.mid                format 1: conductor (title, tempo, time signature, section markers) + one named track per manifest track
  audio/stems/NN-<track-slug>.wav   --full only; stereo, 24-bit, 48 kHz
  audio/preview.wav            stereo, 24-bit, 48 kHz
  bundle.json                  report (11.5)
  ```
  `NN` is the 1-based manifest track index. Writes are atomic (temp + `os.replace`); a rerun overwrites.

### 11.3 Pipeline per Track

1. **MIDI source.**
   - `trado`, `casal_vital`, `casal_surge`: Pazo builds the same plugin state XML it embeds in the project (`build_trado_state_xml` / `build_casal_state_xml`, with `arrangement` applied) and calls `pazo-midi render --state`. Passing the state, not the song file, makes the MIDI identical to what the DAW plays from the session (Pazo bakes recipe parts in Python).
   - `reza`, `vital`, `surge`, `midi` with `midi_clips`: Pazo writes the SMF from the clips itself.
2. **`song.mid`.** New `src/pazo/smf.py` (pure Python SMF reader/writer) merges the per-track files at 960 PPQ. Section markers come from `arrangement` (or from `pazo-midi info` part names when there is none).
3. **Window.** Bars → seconds from the manifest tempo and time signature (constant tempo, as the helpers render). A window starting after bar 1 is rendered from one bar earlier and cropped. Synth renders get **chase** at the window start, like a DAW: note-ons for notes still sounding, and the last CC 1, CC 74, CC 64 and pitch bend per channel. MIDI is cropped by Pazo; the helpers always render from bar 1.
4. **Stem.**
   - Reza: `pazo-reza` with the Kit-Key-tuned `.rezakit` Pazo writes to `presets/`. Fallback on macOS when missing: `au_render` with the Reza AU.
   - Vital / Surge XT: `au_render` with the track preset and the SMF events. CC and pitch bend already pass as raw bytes. New `render_midi_to_wav()` keeps the host's WAV on disk instead of returning float64 arrays, converts it to 24-bit in chunks, and sets the timeout to `60 s + 4 × total_s` per job (today it is `15 s` per job, whatever the length).
   - Tail: 2 s after the window end for every stem.
   - Concurrency: `pazo-reza` and one AU host per plugin kind run at the same time (at most 3 processes). Within a kind, jobs stay sequential on one AU instance.
5. **Track `chain: midi`:** MIDI only, no stem.

### 11.4 Rough Mix and Protection Limiter

- **Gain:** `track.volume` (linear) × `master.volume`. **Pan:** stereo balance (centre = unity on both channels; `pan < 0.5` attenuates the right channel linearly to silence at 0, mirrored above 0.5). **Mute:** excluded. **Solo:** when any track is soloed, only soloed tracks. Insert FX, sends and FX buses are **not** applied; `bundle.json` says so.
- **Limiter:** ceiling −1.0 dBFS sample peak. Gain is computed on 1 ms blocks with 1 ms look-ahead, instant attack and 150 ms release, then interpolated per sample. It is vectorised in `numpy`; only the per-block release recursion loops. Any residual over is hard-clipped at the ceiling and counted.
- **Metrics:** duration, sample peak dBFS (pre- and post-limiter), integrated loudness (ITU-R BS.1770-4: K-weighting, 400 ms blocks, −70 LUFS absolute and −10 LU relative gates), RMS dBFS, maximum limiter gain reduction. Warnings: gain reduction > 3 dB ("mix too hot"), any stem above 0 dBFS before the mix, silent stem (peak < −60 dBFS), NaN/Inf (error).

### 11.5 Degradation and `bundle.json`

In the MIDI report and MCP response, `tracks[].pitch_classes` lists the distinct, sorted MIDI note-on pitch classes (C = 0). An empty list means no notes were emitted. A null value means the track was skipped.

| Situation | `midi/` | Drum stem | Synth stems | `preview.wav` |
|---|---|---|---|---|
| macOS, all helpers and AUs | ✓ | `pazo-reza` | AU | ✓ |
| macOS, no `pazo-reza` | ✓ | Reza AU | AU | ✓ |
| A synth AU missing | ✓ | ✓ | that track skipped | partial |
| Linux / Windows | ✓ if `pazo-midi` exists | ✓ if `pazo-reza` exists | skipped | partial, or none without stems |
| No `pazo-midi` | only tracks with `midi_clips` | from those | from those | partial, or exit `3` if nothing renders |

`pazo doctor` follows this table. On macOS, with `pazo-reza` absent and the Reza Audio Unit ready, the `reza_render` entry reads `ok` ("Not needed on macOS") and carries no fix; it reads `missing` only when neither is available.

- A partial preview is still written, with `"partial": true` and the missing tracks listed. Today both helpers are macOS-only builds. Their C++ is portable, so the table already covers other platforms.
- **`bundle.json`:** `{"schema": 1, "mode", "window": {"start_bar", "bars", "start_s", "end_s"}, "tracks": [{"index", "name", "chain", "midi", "stem", "renderer": "pazo-midi|pazo-reza|au|clips|none", "skipped_reason"}], "preview": {"path", "partial", "duration_s", "peak_dbfs", "peak_pre_limiter_dbfs", "lufs", "rms_dbfs", "limiter_max_gr_db"}, "not_applied": ["insert_fx", "sends"], "warnings": [...], "timings_s": {...}}`.
- **`pazo bundle` exit codes:** `0` done (possibly partial; read `warnings`), `1` manifest invalid, `2` usage, `3` nothing could be rendered (capability missing), `4` a helper failed. When `pazo-midi` refuses a track's state, Pazo asks it to load that track's source song (`info --song --plugin`); if the plugin refuses the song, the error is `invalid_song` with the plugin's reason.

## 12. Skills Layout and Context Budget

A skill's `SKILL.md` is loaded whole when the skill triggers; files under `references/` are read only when a step needs them.

### 12.1 What Goes Where

- **`SKILL.md`:** what every run of the skill needs: prerequisites, brief and questions, the rules that change the result, the workflow, output destination, validation. Each rule once, in plain sentences; no rule repeated from another section or from a domain skill (the orchestrator points to the domain skill instead).
- **`references/`:** anything used only on some runs or only on request:
  - `vital-preset`, `surge-preset`, `reza`: `references/QUICK-MODE.md` (the whole Quick Mode: When, What It Skips, What It Keeps, Safe Levels, Cost, Destination, Closing Line). `SKILL.md` keeps a short `## Quick Mode` section: when it applies (explicit request or `mode=quick`, never inside a `pazo` session) and the pointer.
  - `vital-preset`, `surge-preset`: `references/REFERENCE-MATCHING.md` (Mode 2 from a WAV, a local AU or a hardware family, the iteration rules and the hardware-family DNA tables, kept out of `AUTHORING.md` so they are not read as defaults). `SKILL.md` keeps one line for Mode 2 and the pointer. Both synth skills keep identical headings.
  - `pazo`: `references/LIVE-EDITING.md` (pull, workflow check, pairing by position, atomic push, conflicts, multi-instance undo, synths and new tracks), served by `format_guide("live")`. `trado`, `casal` and `reza` keep `## Live Editing` with only their own rule (payload shape, boundary behaviour) and a pointer to `format_guide("live")`.
- **Delegation:** inside a `pazo` session the orchestrator loads each domain skill and follows it; it calls `format_guide(<domain>)` only when that skill cannot be loaded (clients without skills). `format_guide(<domain>)` keeps returning `SKILL.md` plus references for those clients.
- **One `format_guide` call per format.** Keys: `list`, `pazo`, `manifest`, `template`, `live`, `trado`, `casal`, `reza`, `vital`, `surge`, `mix`. A format key returns its `SKILL.md` and every reference an authoring run needs: `pazo` (skill, creative direction), `trado` (song schema, style authoring, groove palette), `casal` (song schema, blocks and styles, line palette), `reza` (kit and voice schema, kit palette), `vital` and `surge` (contract, authoring), `mix` (mixing, mastering). `QUICK-MODE.md` and `REFERENCE-MATCHING.md` stay out (used on request only). There are no partial keys: the 2026-12-09 runs asked for them in pairs.
- **The catalog offers only files its validator accepts; scale gaps are warnings.** `list_catalog(category="casal_songs")` runs `validate_casal_song` on each file and skips the ones it rejects (a `version` other than 1, bad JSON, a missing `format`): they do not count in `counts` and come back in `skipped_invalid.casal_songs` (up to 10, each `{path, error}` with the first error), a key present only when something was skipped, so a stale song is never planned on. `validate_asset` on a valid `.casalsong` adds `warnings` (never errors) when notes leave the declared key (`parts[i].key`, else the song `key`): a chord cell with an explicit factory quality (or the `fixedShape` shape) whose tones are outside the scale, and a `transpose` lane whose semitone shift moves the scale off itself (octaves are fine). `auto` chords, custom qualities and songs without a key are not checked.
- **A song is checked by its plugin's loader.** `validate_asset` on a `.tradosong` or `.casalsong` that passes the Python validator also runs `pazo-midi info --song <file> --plugin trado|casal`, the loader `build_session_bundle` and a dropped song use. A refusal is an error with the plugin's message (the first one it finds); without `pazo-midi`, or if the call fails, the song stays valid with one warning saying it was not checked. A standalone Trado style (`.style`, or `.json` with `"type": "style"`) passing the Python validator is parsed the same way by `pazo-midi info --style <file> --plugin trado` (the parser and validator Trado loads it with, which also catch a choke clash or a gap in the coverage of `anchor`): a refusal is an error with the plugin's message; without `pazo-midi`, or with one that answers `unknown option --style` (exit 2, a version before `--style`), the style stays valid with one warning saying it was not checked, never a false error. Trado and Casal load user styles with either extension; `.style` is the preferred one.
- **A tool on the wrong file names the right one.** `validate_asset` on a `.dawproject`, `.rpp` or `.mdproject` still validates it and adds `use`: the builder already validated it, and what each track plays and its warnings are in the builder's `report` (§10.10). `validate_asset` on a `.wav` names `compare_preset_audio`; `validate_audio` on a file it cannot render (`.tradosong`, `.casalsong`, `.pazo.json`, a project) names `validate_asset`.
- **Self-contained skills:** no file is shared across skill folders (symlinked and copied installs break relative paths).

### 12.2 Size Caps

| Skill | `SKILL.md` max bytes |
|---|---:|
| `pazo` | 8 500 |
| `vital-preset`, `surge-preset` | 10 000 |
| `reza` | 8 000 |
| `casal` | 7 500 |
| `trado` | 6 000 |
| `mix` | 5 500 |

- Every `description` ≤ 350 characters.
- The test suite enforces these limits.

## 13. End-to-End Quality Gate

Four test modules run against the real helpers of a casal-trado build, with nothing mocked. They skip cleanly when `PAZO_MIDI_BIN` does not name a built `pazo-midi`; with it (`PAZO_MIDI_BIN=<casal-trado>/build/pazo-midi uv run --extra dev --extra mcp pytest`) every other test still uses the fake helper (`tests/conftest.py` keeps the real path as `PAZO_TEST_REAL_MIDI_BIN`).

| Module | What it proves |
|---|---|
| `tests/test_style_differential.py` | Every factory style of Trado (`pazo validate` and `pazo-midi info --style`) and Casal (`pazo-midi` only: Pazo has no standalone Casal style validator) passes. ~170 seeded mutations (`hat`/`hat_open` choke clashes over the XY pad, holes in the `anchor` coverage, unknown pieces and roles, invalid ASCII patterns, inconsistent bars, missing fields, size limits) give **no style that `pazo validate` accepts and `pazo-midi` rejects**. The Python validator alone is more permissive than the plugin's parser; that is why the plugin check is chained and why, without `pazo-midi`, a style the plugin would reject never gets a silent OK (it carries the "not checked" warning). |
| `tests/test_midi_invariants.py` | `pazo-midi render` of recipe songs at (0.2, 0.3) and (0.85, 0.85) of the XY pad: non-empty file, a different pattern at each point, every `note_on` closed by a `note_off` of a length above zero, only notes of Trado's default map for the roles the style uses. Files go to `/tmp/valongo-e2e-midi/` and are removed. |
| `tests/test_trado_profile_contract.py` | `initialize` carries the "never operate the DAW or plug-in UI" rule; every tool `skills/trado/SKILL.md`, `PROFILE.md` and `LIVE-EDITING.md` name exists in `tools/list` of `--profile trado`; `format_guide("trado")` and `format_guide("live")` return the rule and the `styles/<id>` + `recipe` flow. Needs no helper. |


### Optional third-party DAW MCP setup

Pazo works standalone with zero external DAW MCP dependencies. For users who want optional live synth/plug-in parameter editing via an external DAW MCP connected in their AI client alongside `pazo-mcp`, `pazo setup` provides three opt-in flags (all supporting `--dry-run` and `--clients`, preserving existing entries, and never removed by `--uninstall`):

- **REAPER (`--reaper-mcp`):** installs the external TwelveTake Studios REAPER MCP 1.16.0 (`MIT`) bridge and registers `reaper-mcp` (see [REAPER-MCP.md](REAPER-MCP.md)).
- **Ableton Live (`--ableton-mcp`):** downloads the SHA-256-verified `AbletonMCP_Remote_Script/__init__.py` from Siddharth Ahuja's `ahujasid/ableton-mcp` (`MIT`) and registers `ableton-mcp` (`ableton-mcp==1.5.0`).
- **Bitwig Studio (`--bitwig-mcp`):** downloads the SHA-256-verified `WigAI.bwextension` (`0.10.1`) from fabb's `fabb/WigAI` (`MIT`) and registers `wigai` (`http://localhost:61169/mcp`) in HTTP-capable clients (skipping `claude_desktop_config.json` with a Connectors/`mcp-remote` hint).
- See [DAW-MCPS.md](DAW-MCPS.md) for activation steps, VST3 caveats, and credits. DAW operation, plug-in compatibility, and listening acceptance are not verified by installation.

### Optional macOS Audio Unit `.aupreset` export (experimental)

`export_aupreset` (MCP, `full` profile) and `pazo au-preset <vital|surge|reza|arturia>` (CLI) — plus `.aupreset` output directly in `create_arturia_preset` / `export_arturia_preset` — serialize each installed Audio Unit's live `fullState` to an Apple XML `.aupreset` plist and reload-verify it in a fresh AU subprocess. Isolated AU reload does not certify DAW playback or listening acceptance.
