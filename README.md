# Pazo by Valongo Audio

**Create, shape and refine music in your DAW.**

Work with your AI app as a creative partner. Develop drum arrangements in Trado, design kits in Reza, compose harmony and melodies in Casal, and create original Vital and Surge XT presets. Pazo Link brings ideas into your open DAW template for live refinement. Connect an optional DAW MCP to extend the workflow to tracks, routing, instrument controls and mixing.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [Optional DAW MCPs](docs/DAW-MCPS.md) · [Trado & Pazo macOS Walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md)
- **Plug-in guides:** [Trado User Guide](https://valongoaudio.com/docs/trado/) · [Casal User Guide](https://valongoaudio.com/docs/casal/) · [Reza User Guide](https://valongoaudio.com/docs/reza/)
- **More:** [Example prompts](https://valongoaudio.com/docs/pazo/#example-prompts) · [Pazo and Trado test report](https://valongoaudio.com/docs/pazo-benchmark/)

---

## Everything Pazo can do for you

From one sound to a full arrangement, keep your music playable and editable in the instruments you use.

- **One brief, the whole session:** Drums, bass, chords, arp, lead and pad from a single prompt, with sections, bar counts and builds planned like a producer would. Every part stays in step between Trado and Casal, and every file is validated before you load it.
- **Straight into your open DAW:** Fill your own 6-track live template over **Pazo Link** in Logic Pro, Ableton Live, Bitwig Studio, REAPER, Cubase, Fender Studio Pro, UA LUNA and more — Trado and Casal stay live and editable. Alpha direct project export (`.dawproject`, `.rpp`, `.mdproject`) is also available on request.
- **Songs and feels for your kit:** Full Song Mode arrangements, odd meters, fills, custom Drummer styles you keep shaping on the XY pad — and note maps for any non-GM kit, straight from a screenshot of its pads.
- **A kit made for your song:** Describe the drums and get a whole Reza kit, or a single kick, snare or hat. Pazo picks an engine for each voice, tunes the kit to your key and writes files you can open, play and keep shaping.
- **Chords, bass, arps and melodies:** Up to 16 tracks sharing one progression, each in its own register so nothing collides. A bassline that follows your drums. Styles you can still move on the XY pad and Reroll.
- **Original presets, designed to be played:** From a description, from a WAV reference, or one preset per track of your song. Four named Macros, CC 1 for intensity and CC 74 for character, so Casal moves the sound with no MIDI Learn. On macOS each one is rendered and level-checked.
- **Edit the open session:** Ask for ghost notes, a busier chorus arp or a new bridge while your DAW keeps playing. Changes land on the next part boundary, your hand edits are protected, and Cmd-Z undoes.
- **Smart synth selection (`select_synth`):** Ranks your installed instruments for a role, sound, genre and destination, reporting scoring, constraints and ambiguities while respecting explicit preferences. Audio quality and DAW playback are not verified by selection.
- **Host preset formats (`.vstpreset` & `.aupreset`):** Export standard VST3 (`.vstpreset`) and macOS Audio Unit (`.aupreset`, Alpha) presets directly for individual Vital, Surge XT and Arturia patches or across a full session. See the [preset export guide](https://valongoaudio.com/docs/pazo/#preset-export-formats).
- **Arturia (Alpha / Experimental, macOS):** Design original presets from scratch on 10 mapped synths with automatic Casal CC expression (`CC 74`, `CC 71`, `CC 77`, `CC 1`), or browse and export local catalog presets from any installed Arturia instrument to `.vstpreset` or `.aupreset`. See the [Arturia tools guide](https://valongoaudio.com/docs/pazo/#arturia-tools-alpha).
- **Take every part anywhere:** The whole song, each track and each part as standard .mid files, written by Trado’s and Casal’s own engines. Open them in any DAW.

Connects to your AI app through MCP (Model Context Protocol) and runs locally on your Mac. Trado and Casal send the MIDI; your drum instrument and your melodic instruments make the sound.

---

## How to get started

### Prerequisites

1. Install **[Trado & Casal for macOS](https://github.com/valongo-audio/trado-casal/releases/download/v1.0.0-beta.12/Trado-Casal-macOS-beta12.pkg)** (one signed installer that also installs the `pazo-link` and `pazo-midi` helpers and Casal's factory Vital presets). Match the Pazo release to your Trado & Casal installer. On macOS, leave **Pazo — AI assistant** selected in that installer and it installs and registers Pazo for you: skip the install command below.
2. Have Python 3.12+ (or [uv](https://docs.astral.sh/uv/getting-started/installation/)) and an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio).
3. Optional instruments for full multi-track sessions: a drum plug-in of your choice for Trado, plus **Vital** and/or **Surge XT** for Casal synth tracks and preset design.

### Install Pazo

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta release and register Pazo in your detected AI clients:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.15/pazo-1.0.0b15-py3-none-any.whl"
pazo setup
```

`pazo setup` uses the `full` profile (Trado, Casal, Vital, and Surge XT) and copies Casal's factory Vital presets into your Vital user folder. For drums only, use `pazo setup --profile trado`.

Or from a local checkout, run `./install.sh` on macOS/Linux (or `.\install.ps1` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo doctor` in Terminal).
2. Ask for a full multi-track session for your DAW, a Trado drum arrangement or kit note map, a Casal chord/bass song, or a Vital / Surge XT preset.
3. Enable **Pazo Link** in Trado and **Link** in Casal inside your 6-track DAW template to fill and edit sessions live — or open a `.tradosong` / `.casalsong` directly (alpha DAW project export is also available on request).

Full tool reference and client setup guides: [Pazo User Guide](https://valongoaudio.com/docs/pazo/).

---

## Preset export (`.vstpreset` & `.aupreset`) and Arturia (Alpha)

### When to use `.vstpreset` vs `.aupreset`

- **`.vstpreset` (VST3 · cross-platform):** Standard Steinberg VST3 preset container. Use it in VST3 hosts such as **REAPER** (load directly from the FX preset menu or via `set_fx_preset` in `reaper-mcp`), **Bitwig Studio**, and **Cubase**.
- **`.aupreset` (Audio Unit · macOS · Alpha):** Apple Audio Unit XML plist container, reload-verified against the installed AU. Use it in macOS AU hosts such as **Ableton Live** (drag or load directly onto the AU instance) and **Logic Pro**.

### Coverage by engine

| Engine | Formats & workflows |
| --- | --- |
| **Vital** & **Surge XT** | Native `.vital` / `.fxp` patches, plus direct `.vstpreset` (`vstpreset_path`) and `.aupreset` (`aupreset_path`) export during creation, standalone conversion via `export_aupreset` / `pazo au-preset`, and session-wide VST3 export via `init_live_session` (`sync_vstpresets: true` / `pazo link init --vstpresets`). |
| **Reza** | Native `.rezakit` / `.rezavoice` files, plus `.vstpreset` (session export) and `.aupreset` (`export_aupreset` / `pazo au-preset`). |
| **Arturia (Alpha / Experimental · macOS)** | **1. Design from scratch (10 mapped synths):** `Mini V4`, `Acid V`, `CS-80 V4`, `Jun-6 V`, `Jup-8 V4`, `KORG MS-20 V`, `MiniFreak V`, `OP-Xa V`, `Prophet-5 V`, and `SEM V3` with automatic Casal CC expression (`CC 74`, `CC 71`, `CC 77`, `CC 1`), saved as `.vstpreset` or `.aupreset`.<br>**2. Local catalog browse & export (any installed instrument):** Explore any installed Arturia instrument (e.g. `Pigments`, `DX7 V`) and export selected local presets to `.vstpreset` or `.aupreset` preserving original metadata. |

### Preset export, validation & Arturia MCP / CLI tools

| Area | Tools / CLI | Notes |
| --- | --- | --- |
| **Vital & Surge XT export** | `create_vital_preset`, `create_surge_preset` | Optional `vstpreset_path` and `aupreset_path` parameters emit standard host presets alongside the native `.vital` / `.fxp` file. |
| **Audio Unit export (Alpha, macOS)** | `export_aupreset` · CLI: `pazo au-preset <vital\|surge\|reza\|arturia> <preset> <out.aupreset>` | Converts existing presets into reload-verified `.aupreset` plists. |
| **Session VST3 export** | `init_live_session` (`sync_vstpresets: true`) · CLI: `pazo link init <session.pazo.json> --vstpresets` | Prepares `.vstpreset` files for compatible installed VST3 plug-ins in a session. |
| **Audio validation** | `validate_audio` | Offline AU render check for Vital, Surge XT and Reza; supports `quick: true` for faster single-preset checks. |
| **Arturia (Alpha, macOS)** | `list_catalog` (`arturia_instruments` / `arturia_presets`), `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset` | Discover installed instruments/presets, inspect mapped controls and Casal CCs, author on the 10 mapped synths, or export any installed catalog preset to `.vstpreset` / `.aupreset`. |

> **Alpha / Experimental note:** `.aupreset` and Arturia tools run isolated plug-in reload verification on macOS only; DAW loading and playback compatibility depend on your host and installed instrument version and remain under evaluation.

---

## Optional third-party DAW MCP servers (alpha)

Pazo Link handles Trado, Casal and Reza. Connecting an optional DAW MCP to the same AI client turns Pazo into a live end-to-end workflow: design or export a verified `.vstpreset` / `.aupreset`, add `Trado` / `Casal` + synth tracks in your open DAW, load the preset onto the live plug-in, and sculpt synth parameters or mix levels from chat. Follow each project's own installation and connection documentation. Pazo setup manages Pazo only; existing external MCP installations and client entries remain intact.

Examples of independent integrations:

- **REAPER:** [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp) (TwelveTake Studios LLC) — loads `.vstpreset` directly by path (`set_fx_preset`) and exposes every parameter of any loaded VST3/AU plug-in automatically (`get_fx_params` / `set_fx_param`).
- **Ableton Live:** [AbletonMCP](https://github.com/ahujasid/ableton-mcp) (Siddharth Ahuja) — drag `.aupreset` onto AU instances on macOS; click **Configure** on an `AuPluginDevice` to expose controls beyond `Device On`.
- **Bitwig Studio:** [wigai-full](https://github.com/glassdimly/wigai-full) (glassdimly, fork of fabb's archived WigAI) — reads/edits exposed device parameters and pairs with Bitwig's `.vstpreset` browser.

### Prompts that use a DAW integration

Explore these workflows with your chosen DAW MCP.

- *“Build my 6-track template in REAPER with Trado, Casal and Vital, then fill it with a 112 BPM indie pop verse and chorus.”*
- *“Design a warm bass preset for Arturia Mini V4 as a `.vstpreset`, load it onto my Mini V4 track in REAPER, then sweep the filter cutoff and tweak parameters in the Advanced panel live.”*
- *“Create a deep house bass in Vital and an analog pad in Surge XT, export both as `.vstpreset`, add tracks in REAPER with Casal feeding each synth, and load both presets.”*
- *“Browse my installed Arturia Pigments catalog, export a lush pad as a `.vstpreset`, load it on a new REAPER track after Casal, and soften the attack live.”*
- *“Generate an acid bass `.aupreset` for Arturia Acid V so I can drag it onto the AU instance in Ableton Live, then tweak the configured cutoff and resonance while it plays.”*
- *“Add a sidechain in REAPER so the bass ducks under the kick.”*
- *“Read the current device parameters on my selected Lead synth in Bitwig and soften the attack.”*

See [docs/DAW-MCPS.md](docs/DAW-MCPS.md) for the general workflow and upstream documentation. These projects are separate third-party open-source tools (not bundled or required by Pazo), and setup does not certify DAW playback or plug-in compatibility.

---

## Run tests from source (developers)

```sh
uv run --locked --extra dev --extra mcp pytest -q
```

---

## License, trademarks & contributions

- **Source code, skills, agent rules, skin assets, and documentation:** [GNU AGPL-3.0-or-later](LICENSE) (`AGPL-3.0-or-later`).
- **Your music and generated assets** (songs, styles, note maps, presets, MIDI, and DAW projects you create with Pazo): **100% yours and royalty-free**, including for commercial use.
- **Bundled font:** `Inter` is licensed under the SIL Open Font License 1.1 (`OFL-1.1`).
- **Optional third-party DAW MCPs (not bundled):** Pazo can be used alongside independent MIT-licensed DAW MCP servers created by **TwelveTake Studios LLC** ([reaper-mcp](https://github.com/TwelveTake-Studios/reaper-mcp)), **Siddharth Ahuja (`ahujasid`)** ([ableton-mcp](https://github.com/ahujasid/ableton-mcp)), and **glassdimly** ([wigai-full](https://github.com/glassdimly/wigai-full), fork of fabb’s WigAI). See [NOTICE.md](NOTICE.md) and [docs/DAW-MCPS.md](docs/DAW-MCPS.md).
- **Trademarks & PRs:** Valongo Audio and Pazo marks are reserved — see [TRADEMARK.md](TRADEMARK.md) and [NOTICE.md](NOTICE.md). External pull requests require the Valongo Audio CLA — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Support and warranty

Bug reports and feedback are welcome on [GitHub Issues](https://github.com/valongo-audio/pazo/issues) and are handled on a best-effort basis; commercial support is limited and not guaranteed. As stated in the [GNU AGPL-3.0-or-later](LICENSE) license, this software is provided "as is", without warranty of any kind, and Valongo Audio assumes no liability for any damages or loss arising from its use.
