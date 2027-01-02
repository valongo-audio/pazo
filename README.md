# Pazo by Valongo Audio

**Create, shape and refine music in your DAW.**

Work with your AI app as a creative partner. Develop drum arrangements in Trado, design kits in Reza, compose harmony and melodies in Casal, and create original Vital and Surge XT presets. Pazo Link brings ideas into your open DAW for live refinement. If your DAW has an MCP server, Pazo can also use it to add the tracks and route the plug-ins for you.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/) · [Watch demo (1:25)](https://youtu.be/A92p1Vq8egw) · [YouTube channel](https://www.youtube.com/@ValongoAudio)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [DAW MCP servers](https://valongoaudio.com/docs/daw-mcp-servers/) · [Trado & Pazo walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md) (written on macOS)
- **Plug-in guides:** [Trado User Guide](https://valongoaudio.com/docs/trado/) · [Casal User Guide](https://valongoaudio.com/docs/casal/) · [Reza User Guide](https://valongoaudio.com/docs/reza/)
- **More:** [Example prompts](https://valongoaudio.com/docs/pazo/#example-prompts) · [Pazo and Trado test report](https://valongoaudio.com/docs/pazo-benchmark/)

[![Watch Pazo in action — One riff to a full editable DAW session (1:25)](https://img.youtube.com/vi/A92p1Vq8egw/maxresdefault.jpg)](https://youtu.be/A92p1Vq8egw)

---

## Everything Pazo can do for you

From one sound to a full arrangement, keep your music playable and editable in the instruments you use.

- **One brief, the whole session:** Drums, bass, chords, arp, lead and pad from a single prompt, with sections, bar counts and builds planned like a producer would. Every part stays in step between Trado and Casal, and every file is validated before you load it.
- **Straight into your open DAW:** Add the tracks you need, in any number, and Pazo fills them over **Pazo Link** in Logic Pro, Ableton Live, Bitwig Studio, REAPER, Cubase, Fender Studio Pro, UA LUNA and more (Logic Pro is macOS only; host availability on Windows and Linux depends on the DAW). Trado and Casal stay live and editable.
- **Songs and feels for your kit:** Full Song Mode arrangements, odd meters, fills, custom Drummer styles you keep shaping on the XY pad — and note maps for any non-GM kit, straight from a screenshot of its pads.
- **A kit made for your song:** Describe the drums and get a whole Reza kit, or a single kick, snare or hat. Pazo picks an engine for each voice, tunes the kit to your key and writes files you can open, play and keep shaping.
- **Chords, bass, arps and melodies:** Up to 16 tracks sharing one progression, each in its own register so nothing collides. A bassline that follows your drums. Styles you can still move on the XY pad and Reroll.
- **Original presets, designed to be played:** From a description, from a WAV reference, or one preset per track of your song. The whole synth is open, from one plain oscillator to two full Surge XT scenes, and CC 1 and CC 74 let Casal move the sound with no MIDI Learn. On macOS each one is rendered and measured.
- **Edit the open session:** Ask for ghost notes, a busier chorus arp or a new bridge while your DAW keeps playing. Changes land on the next part boundary, your hand edits are protected, and any change can be undone.
- **Host preset formats (`.vstpreset` & `.aupreset`):** Export standard VST3 (`.vstpreset`, any platform) and Audio Unit (`.aupreset`, macOS) presets for Vital, Surge XT and Arturia sounds as you create them, or convert the presets and Reza kits you already have. See the [preset export guide](https://valongoaudio.com/docs/pazo/#preset-export-formats).
- **Arturia (macOS and Windows):** Design original presets from scratch on 20 supported synths that answer Casal's CCs (`CC 74`, `CC 71`, `CC 77`, `CC 1`, depending on the synth), or browse and export local catalog presets from any installed Arturia instrument to `.vstpreset` (on macOS also `.aupreset`). See the [Arturia tools guide](https://valongoaudio.com/docs/pazo/#arturia-tools).

Connects to your AI app through MCP (Model Context Protocol) and runs locally on your computer. Trado and Casal send the MIDI; your drum instrument and your melodic instruments make the sound.

---

## How to get started

### Platforms

Pazo runs on macOS, Windows (x64) and Linux (x86_64). Most of it works the same on the three; some features need macOS:

| Feature | macOS | Windows | Linux |
| --- | :---: | :---: | :---: |
| Write and validate songs, styles, note maps, kits and synth presets | ✓ | ✓ | ✓ |
| Fill and edit open Trado, Casal and Reza instances over Pazo Link | ✓ | ✓ | ✓ |
| `.vstpreset` export of Vital, Surge XT and Reza presets | ✓ | ✓ | ✓ |
| `.aupreset` export (Audio Unit) | ✓ | | |
| Offline audio validation and reference comparison (renders through the Audio Units) | ✓ | | |
| Arturia preset design and catalog export (`.vstpreset`) | ✓ | ✓ | |

The macOS-only features use the Audio Unit version of each instrument and Apple's Command Line Tools (`xcode-select --install`). On Windows and Linux, Pazo checks the files without rendering them and says that the audio was not checked.

### Prerequisites

1. Install **Trado & Casal** from the [latest release](https://github.com/valongo-audio/trado-casal/releases/latest). The installer of each platform also installs the `pazo-link` and `pazo-midi` helpers and Casal's factory presets, and can set up Pazo for you: if it does, skip the install command below. Match the Pazo release to your Trado & Casal installer.

   | Platform | Installer | Pazo option |
   | --- | --- | --- |
   | macOS 10.15+ | `Trado-Casal-macOS-beta<N>.pkg` (signed and notarized) | **Pazo — AI assistant**, selected by default |
   | Windows x64 | `Trado-Casal-Windows-x64-beta<N>.exe` (unsigned) | **Pazo AI Orchestrator**, selected by default |
   | Linux x86_64, glibc 2.35+ | `Trado-Casal-Linux-x86_64-beta<N>.tar.gz` (unsigned) | `./install-linux.sh` asks (yes by default) |

2. Have an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode or LM Studio). Installing by hand also needs [uv](https://docs.astral.sh/uv/getting-started/installation/).
3. Optional instruments for full multi-track sessions: a drum plug-in of your choice for Trado, plus **Vital** and/or **Surge XT** for Casal synth tracks and preset design.

[![Watch the macOS installation guide (1:10)](https://img.youtube.com/vi/iGjTkvrLKTI/maxresdefault.jpg)](https://youtu.be/iGjTkvrLKTI)

On Windows and Linux:

[![Watch the Windows installation guide (1:10)](https://img.youtube.com/vi/WnMy7s0UTRU/maxresdefault.jpg)](https://youtu.be/WnMy7s0UTRU)

[![Watch the Linux installation guide (1:10)](https://img.youtube.com/vi/DnnK8dsDZec/maxresdefault.jpg)](https://youtu.be/DnnK8dsDZec)

The written Windows and Linux steps, including the SmartScreen warning of the unsigned Windows setup and how to uninstall, are in the [Trado & Casal README](https://github.com/valongo-audio/trado-casal#how-to-get-started).

### Install Pazo

With [uv](https://docs.astral.sh/uv/getting-started/installation/), download `pazo-<version>-py3-none-any.whl` from the [latest Pazo release](https://github.com/valongo-audio/pazo/releases/latest), then install it (with the file's real name) and register Pazo in your detected AI clients:

```sh
uv tool install --python 3.12 "./pazo-<version>-py3-none-any.whl[mcp]"
pazo setup
```

`pazo setup` registers Pazo in your AI apps, copies Casal's factory presets into your Vital and Surge XT user folders and installs the Pazo skin for Surge XT. Pazo uses the products you have installed. To upgrade, download the new wheel, add `--force` to the first command and run `pazo setup` again.

To install `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh` on macOS and Linux, or `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` on Windows.

Or from a local checkout, run `./install.sh` on macOS/Linux (or `.\install.ps1` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo doctor` in Terminal).
2. Ask for a full multi-track session for your DAW, a Trado drum arrangement or kit note map, a Casal chord/bass song, or a Vital / Surge XT preset.
3. Check that **Pazo Link** (Trado) and **Link** (Casal) are on in the tracks you add in your DAW, as they are by default, to fill and edit them live — or open a `.tradosong` / `.casalsong` directly.

Full tool reference and client setup guides: [Pazo User Guide](https://valongoaudio.com/docs/pazo/).

---

## Preset export (`.vstpreset` & `.aupreset`) and Arturia

### When to use `.vstpreset` vs `.aupreset`

- **`.vstpreset` (VST3 · cross-platform):** The standard VST3 preset format. Use it in VST3 hosts such as **REAPER** (import it from the plug-in's preset menu), **Bitwig Studio**, and **Cubase**.
- **`.aupreset` (Audio Unit · macOS):** Apple's Audio Unit preset format. Use it in macOS AU hosts such as **Logic Pro** (the plug-in window's Settings menu) and **Ableton Live** (from the plug-in's AU preset folder).

### Coverage by engine

| Engine | Formats & workflows |
| --- | --- |
| **Vital** & **Surge XT** | Native `.vital` / `.fxp` patches, plus direct `.vstpreset` (`vstpreset_path`) and `.aupreset` (`aupreset_path`) export during creation, or conversion of existing presets with `export_vstpreset` / `pazo vst-preset` and `export_aupreset` / `pazo au-preset`. |
| **Reza** | Native `.rezakit` / `.rezavoice` files, plus `.vstpreset` (`export_vstpreset` / `pazo vst-preset`) and `.aupreset` (`export_aupreset` / `pazo au-preset`). |
| **Arturia (macOS, Windows)** | **1. Design from scratch (20 synths, with the version you have installed):** `Mini V4`, `Acid V`, `CS-80 V4`, `Jun-6 V`, `Jup-8 V4`, `KORG MS-20 V`, `MiniFreak V`, `OP-Xa V`, `Prophet-5 V`, `SEM V3`, `Solina V2`, `MiniBrute V`, `Memory V`, `Synthx V`, `Jup-8000 V`, `SQ80 V`, `Prophet-VS V`, `CZ V`, `DX7 V`, and `Matrix-12 V2`, answering Casal's CCs (`CC 74`, `CC 71`, `CC 77`, `CC 1`, depending on the synth), saved as `.vstpreset` (on macOS also `.aupreset`).<br>**2. Local catalog browse & export (any installed instrument):** Explore any installed Arturia instrument (e.g. `Pigments`) and export selected local presets to `.vstpreset` (on macOS also `.aupreset`) preserving original metadata. |

### Preset export, validation & Arturia MCP / CLI tools

| Area | Tools / CLI | Notes |
| --- | --- | --- |
| **Vital & Surge XT export** | `create_vital_preset`, `create_surge_preset` | Optional `vstpreset_path` and `aupreset_path` parameters emit standard host presets alongside the native `.vital` / `.fxp` file. |
| **VST3 export** | `export_vstpreset` · CLI: `pazo vst-preset <vital\|surge\|reza> <preset> <out.vstpreset>` | Converts existing presets into `.vstpreset` on any OS, keeping the sound and its author. |
| **Audio Unit export (macOS)** | `export_aupreset` · CLI: `pazo au-preset <vital\|surge\|reza\|arturia> <preset> <out.aupreset>` | Converts existing presets into `.aupreset` files. Arturia needs `--instrument`. |
| **MIDI export (macOS, Windows, Linux)** | `export_midi` · CLI: `pazo export-midi <song> --out <file.mid>` | Exports a `.tradosong` or `.casalsong` to `.mid` as the plug-in plays it; `track` picks a Casal track. |
| **Audio validation (macOS)** | `validate_audio` | Offline render check for Vital, Surge XT, Reza and Arturia presets; supports `quick: true` for faster single-preset checks. |
| **Arturia (macOS, Windows)** | `list_catalog` (`arturia_instruments` / `arturia_presets`), `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset` · CLI: `pazo arturia catalog\|params\|describe\|create\|export` | Discover installed instruments/presets, inspect supported controls and Casal CCs, author on the 20 supported synths, or export any installed catalog preset to `.vstpreset` (on macOS also `.aupreset`). |

---

## Working with a DAW MCP server

Pazo fills the tracks you have open over Link. If your DAW has an MCP server connected to the same AI app, Pazo can use it to add the tracks, insert the plug-ins and route Trado or Casal into your instruments first, then do its usual work. Pazo neither bundles nor depends on any DAW MCP server.

- [DAW MCP servers](https://valongoaudio.com/docs/daw-mcp-servers/): community projects for Ableton Live, Logic Pro, REAPER, Bitwig Studio, Cubase, FL Studio, Fender Studio Pro, Pro Tools, Ardour and more. Know one that's missing? [Open an issue](https://github.com/valongo-audio/pazo/issues/new).
- [How Pazo works with them, with example prompts](https://valongoaudio.com/docs/pazo/#working-with-a-daw-mcp-server).

---

## Run tests from source (developers)

```sh
uv run --locked --extra dev --extra mcp pytest -q
```

---

## License, trademarks & contributions

- **Source code, skills, agent rules, skin assets, and documentation:** [GNU AGPL-3.0-or-later](LICENSE) (`AGPL-3.0-or-later`).
- **Your music and generated assets** (songs, styles, note maps, presets, MIDI, and live sessions you create with Pazo): **100% yours and royalty-free**, including for commercial use.
- **Bundled font:** `Inter` is licensed under the SIL Open Font License 1.1 (`OFL-1.1`).
- **Trademarks & PRs:** Valongo Audio and Pazo marks are reserved — see [TRADEMARK.md](TRADEMARK.md) and [NOTICE.md](NOTICE.md). External pull requests require the Valongo Audio CLA — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Support and warranty

Bug reports and feedback are welcome on [GitHub Issues](https://github.com/valongo-audio/pazo/issues) and are handled on a best-effort basis; commercial support is limited and not guaranteed. As stated in the [GNU AGPL-3.0-or-later](LICENSE) license, this software is provided "as is", without warranty of any kind, and Valongo Audio assumes no liability for any damages or loss arising from its use.
