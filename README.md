# Pazo by Valongo Audio

**Ask your AI for the song. Trado and Casal play it.**

Brief your own AI app the way you would brief a producer. Pazo turns it into a whole session: drums for your kit in Trado, or a kit made for the song in Reza; chords, bass, arps and melodies in Casal; original Vital and Surge XT presets made to be played by them; pushed straight into your open DAW template. Then keep changing it while you listen. No audio generator, no subscriptions, no credits — your plug-ins play every note.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [Optional DAW MCPs](docs/DAW-MCPS.md) · [Trado & Pazo macOS Walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md)
- **Plug-in guides:** [Trado User Guide](https://valongoaudio.com/docs/trado/) · [Casal User Guide](https://valongoaudio.com/docs/casal/) · [Reza User Guide](https://valongoaudio.com/docs/reza/)
- **More:** [Example prompts](https://valongoaudio.com/docs/pazo/#example-prompts) · [Pazo and Trado test report](https://valongoaudio.com/docs/pazo-benchmark/)

---

## Everything Pazo can do for you

From one sound to a finished session — and every result is a file your plug-ins play, not a dead render.

- **One brief, the whole session:** Drums, bass, chords, arp, lead and pad from a single prompt, with sections, bar counts and builds planned like a producer would. Every part stays in step between Trado and Casal, and every file is validated before you load it.
- **Straight into your open DAW:** Fill your own 6-track live template over **Pazo Link** in Logic Pro, Ableton Live, Bitwig Studio, REAPER, Cubase, Fender Studio Pro, UA LUNA and more — Trado and Casal stay live and editable. Experimental direct project export (`.dawproject`, `.rpp`, `.mdproject`) is also available on request.
- **Songs and feels for your kit:** Full Song Mode arrangements, odd meters, fills, custom Drummer styles you keep shaping on the XY pad — and note maps for any non-GM kit, straight from a screenshot of its pads.
- **A kit made for your song:** Describe the drums and get a whole Reza kit, or a single kick, snare or hat. Pazo picks an engine for each voice, tunes the kit to your key and writes files you can open, play and keep shaping.
- **Chords, bass, arps and melodies:** Up to 16 tracks sharing one progression, each in its own register so nothing collides. A bassline that follows your drums. Styles you can still move on the XY pad and Reroll.
- **Original presets, designed to be played:** From a description, from a WAV reference, or one preset per track of your song. Four named Macros, CC 1 for intensity and CC 74 for character, so Casal moves the sound with no MIDI Learn. On macOS each one is rendered and level-checked.
- **Edit the open session:** Ask for ghost notes, a busier chorus arp or a new bridge while your DAW keeps playing. Changes land on the next part boundary, your hand edits are protected, and Cmd-Z undoes.
- **Smart synth selection (`select_synth`):** Ranks your installed instruments for a role, sound, genre and destination, reporting scoring, constraints and ambiguities while respecting explicit preferences. Audio quality and DAW playback are not verified by selection.
- **Take every part anywhere:** The whole song, each track and each part as standard .mid files, written by Trado’s and Casal’s own engines. Open them in any DAW.

Connects to your AI app through MCP (Model Context Protocol) and runs locally on your Mac. Trado and Casal send the MIDI; your drum instrument and your melodic instruments make the sound.

---

## How to get started

### Prerequisites

1. Install **[Trado & Casal for macOS](https://github.com/valongo-audio/trado-casal/releases/download/v1.0.0-beta.11/Trado-Casal-macOS-beta11.pkg)** (one signed installer that also installs the `pazo-link` and `pazo-midi` helpers and Casal's factory Vital presets). Match the Pazo release to your Trado & Casal installer. On macOS, leave **Pazo — AI assistant** selected in that installer and it installs and registers Pazo for you: skip the install command below.
2. Have Python 3.12+ (or [uv](https://docs.astral.sh/uv/getting-started/installation/)) and an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio).
3. Optional instruments for full multi-track sessions: a drum plug-in of your choice for Trado, plus **Vital** and/or **Surge XT** for Casal synth tracks and preset design.

### Install Pazo

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta release and register Pazo in your detected AI clients:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.13/pazo-1.0.0b13-py3-none-any.whl"
pazo setup
```

`pazo setup` uses the `full` profile (Trado, Casal, Vital, and Surge XT) and copies Casal's factory Vital presets into your Vital user folder. For drums only, use `pazo setup --profile trado`.

Or from a local checkout, run `./install.sh` on macOS/Linux (or `.\install.ps1` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo doctor` in Terminal).
2. Ask for a full multi-track session for your DAW, a Trado drum arrangement or kit note map, a Casal chord/bass song, or a Vital / Surge XT preset.
3. Enable **Pazo Link** in Trado and **Link** in Casal inside your 6-track DAW template to fill and edit sessions live — or open a `.tradosong` / `.casalsong` directly (experimental DAW project export is also available on request).

Full tool reference and client setup guides: [Pazo User Guide](https://valongoaudio.com/docs/pazo/).

---

## Optional third-party DAW MCP servers (experimental)

Pazo has **zero internal dependency** on external DAW MCPs and works standalone with `pazo-mcp` and `pazo-link`. If you also want your AI client to inspect or tweak exposed synth/plug-in parameters live inside your DAW, `pazo setup` provides opt-in flags (all support `--dry-run` and `--clients`) for the three DAWs with open controller/scripting APIs:

- **REAPER — [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp)** by **TwelveTake Studios LLC** (`MIT`): `pazo setup --reaper-mcp` (see [docs/REAPER-MCP.md](docs/REAPER-MCP.md)).
- **Ableton Live — [AbletonMCP](https://github.com/ahujasid/ableton-mcp)** by **Siddharth Ahuja (`ahujasid`)** (`MIT`): `pazo setup --ableton-mcp` (installs the SHA-256-verified Remote Script and registers `ableton-mcp`).
- **Bitwig Studio — [WigAI](https://github.com/fabb/WigAI)** by **fabb** (`MIT`): `pazo setup --bitwig-mcp` (installs the SHA-256-verified `WigAI.bwextension` and registers `http://localhost:61169/mcp`).

### Prompts that use a DAW integration

REAPER is the integration we have tested most, with very good results.

- *“Build my 6-track template in REAPER with Trado, Casal and Vital, then fill it with a 112 BPM indie pop verse and chorus.”*
- *“List the FX parameters on the Bass track in REAPER, then lower the filter cutoff slightly and add a touch of resonance.”*
- *“Add a sidechain in REAPER so the bass ducks under the kick.”*
- *“Read the configured parameters on the Chords synth in Ableton and open the filter cutoff slightly.”*
- *“Read the current device parameters on my selected Lead synth in Bitwig and soften the attack.”*

See [docs/DAW-MCPS.md](docs/DAW-MCPS.md) for in-DAW activation steps, VST3 parameter caveats, and limitations. These projects are separate third-party open-source tools (not bundled or required by Pazo), and setup does not certify DAW playback or plug-in compatibility.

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
- **Optional third-party DAW MCPs (not bundled):** Pazo can be used alongside independent MIT-licensed DAW MCP servers created by **TwelveTake Studios LLC** ([reaper-mcp](https://github.com/TwelveTake-Studios/reaper-mcp)), **Siddharth Ahuja (`ahujasid`)** ([ableton-mcp](https://github.com/ahujasid/ableton-mcp)), and **fabb** ([WigAI](https://github.com/fabb/WigAI)). See [NOTICE.md](NOTICE.md) and [docs/DAW-MCPS.md](docs/DAW-MCPS.md).
- **Trademarks & PRs:** Valongo Audio and Pazo marks are reserved — see [TRADEMARK.md](TRADEMARK.md) and [NOTICE.md](NOTICE.md). External pull requests require the Valongo Audio CLA — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Support and warranty

Bug reports and feedback are welcome on [GitHub Issues](https://github.com/valongo-audio/pazo/issues) and are handled on a best-effort basis; commercial support is limited and not guaranteed. As stated in the [GNU AGPL-3.0-or-later](LICENSE) license, this software is provided "as is", without warranty of any kind, and Valongo Audio assumes no liability for any damages or loss arising from its use.
