# Pazo by Valongo Audio

**Open-source local MCP server, CLI, and DAW orchestrator for the Valongo Audio suite (`Trado`, `Reza`, `Casal`, `Vital`, and `Surge XT`).**

Pazo connects the MCP-compatible AI assistant you already use (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio) directly to **[Trado and Casal](https://github.com/valongo-audio/trado-casal)** and your synth instruments on your computer. Rather than generating rendered audio in the cloud, Pazo writes validated, native, editable musical files — drum songs, harmonic arrangements, synth presets, and complete multi-track DAW projects — and can apply live edits to your running DAW session.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [Trado & Pazo macOS Walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md)
- **Plug-in guides:** [Trado User Guide](https://valongoaudio.com/docs/trado/) · [Casal User Guide](https://valongoaudio.com/docs/casal/)
- **Deep dives:** [Five drum workflows with Trado & Pazo](https://valongoaudio.com/blog/five-drum-workflows-with-trado-and-pazo/) · [Benchmarking Pazo & Trado](https://valongoaudio.com/blog/benchmarking-pazo-and-trado/)

---

## What Pazo does

- **Multi-track sessions & DAW projects:** plans song structure, tempo, key, and bar counts from a brief, and compiles ready-to-open projects for **Bitwig Studio** (`.dawproject`), **REAPER** (`.rpp`), and **MorningDAW** (`.mdproject`) — or populates a 6-track live template in **Logic Pro**, **Ableton Live**, **Cubase**, **Fender Studio Pro 8**, and **UA LUNA**.
- **Drums for Trado:** authors and validates multi-part `.tradosong` arrangements (including odd meters, fills, and Song Mode sequences), reusable `.style` files for Trado's Drummer XY pad, and `<TRADOKIT>` XML note maps for any drum plug-in from a pad list or screenshot.
- **Drum kits and voices for Reza (Experimental):** designs `.rezakit` kits and single `.rezavoice` voices on Reza's five engines, tuned to the song's key, validated against Reza's format and level-checked offline when Reza's Audio Unit is installed; it can also put Reza on a session's Drums track.
- **Harmony, bass & melodies for Casal:** builds multi-track `.casalsong` files (chords, bass, arpeggios, leads, and pads) with shared progressions, register separation, voicings, strums, and XY-responsive styles aligned to your drum sections.
- **Original synth presets (Vital & Surge XT):** creates and edits `.vital` and `.fxp` patches from text briefs, track roles, or a WAV reference — wired with named Macros and CC 1 / CC 74 expression for Casal and checked by macOS audio-level validation.
- **Non-destructive mix pass:** optional gain staging, stereo placement, subtractive EQ, dynamics, and master limiting written directly into generated DAW projects.
- **Live DAW editing (`Pazo Link`):** reads open Trado and Casal instances and pushes part edits on the next part boundary while preserving manual step edits and supporting one-step undo.
- **Standard MIDI export (`pazo-midi`):** renders the full arrangement plus per-track and per-part `.mid` files using Trado's and Casal's own playback engines.
- **Local & self-contained:** pure Python 3.12+ running locally over standard MCP stdio with no hosted APIs, no accounts, and zero telemetry. Use a cloud AI client under its own privacy terms, or pair with **LM Studio** for a fully offline workflow.

---

## How to get started

### Prerequisites

1. Install **[Trado & Casal for macOS](https://github.com/valongo-audio/trado-casal/releases/download/v1.0.0-beta.9/Trado-Casal-macOS-beta9.pkg)** (one signed installer that also installs the `pazo-link` and `pazo-midi` helpers and Casal's factory Vital presets). Match the Pazo release to your Trado & Casal installer. On macOS, leave **Pazo — AI assistant** selected in that installer and it installs and registers Pazo for you: skip the install command below.
2. Have Python 3.12+ (or [uv](https://docs.astral.sh/uv/getting-started/installation/)) and an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio).
3. Optional instruments for full multi-track sessions: a drum plug-in of your choice for Trado, plus **Vital** and/or **Surge XT** for Casal synth tracks and preset design.

### Install Pazo 1.0 Beta 8

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta release and register Pazo in your detected AI clients:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.10/pazo-1.0.0b10-py3-none-any.whl"
pazo setup
```

`pazo setup` uses the `full` profile (Trado, Casal, Vital, and Surge XT) and copies Casal's factory Vital presets into your Vital user folder. For drums only, use `pazo setup --profile trado`.

Or from a local checkout, run `./install.sh` on macOS/Linux (or `.\install.ps1` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo doctor` in Terminal).
2. Ask for a full multi-track session for your DAW, a Trado drum arrangement or kit note map, a Casal chord/bass song, or a Vital / Surge XT preset.
3. Open the generated DAW project, `.tradosong`, or `.casalsong` — or enable **Pazo Link** in Trado and Casal to edit parts live inside your open DAW session.

Full tool reference and client setup guides: [Pazo User Guide](https://valongoaudio.com/docs/pazo/).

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
- **Trademarks & PRs:** Valongo Audio and Pazo marks are reserved — see [TRADEMARK.md](TRADEMARK.md) and [NOTICE.md](NOTICE.md). External pull requests require the Valongo Audio CLA — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Support and warranty

Bug reports and feedback are welcome on [GitHub Issues](https://github.com/valongo-audio/pazo/issues) and are handled on a best-effort basis; commercial support is limited and not guaranteed. As stated in the [GNU AGPL-3.0-or-later](LICENSE) license, this software is provided "as is", without warranty of any kind, and Valongo Audio assumes no liability for any damages or loss arising from its use.
