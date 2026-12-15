# Pazo by Valongo Audio

**A free, open-source AI music copilot for your DAW — bring your own AI assistant, keep 100% editable tracks, with zero cloud subscriptions and zero black-box audio.**

Instead of generating a flat, uneditable audio file in the cloud, Pazo connects the AI app you already use (Claude, Codex, Cursor, VS Code, Antigravity, LM Studio, or local models) directly to **[Trado and Casal](https://github.com/valongo-audio/trado-casal)** on your computer. Describe a song, groove, chord progression or bass line in plain language, and Pazo writes validated, editable drum arrangements, Casal songs, kit note maps, Vital and Surge XT presets, and live DAW edits while you listen.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [Trado & Pazo macOS Walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md)
- **Deep dives:** [Five drum workflows with Trado & Pazo](https://valongoaudio.com/blog/five-drum-workflows-with-trado-and-pazo/) · [Benchmarking Pazo & Trado](https://valongoaudio.com/blog/benchmarking-pazo-and-trado/)

---

## What can Pazo do in Wave 1 (Trado & Casal Beta)?

- **Write full drum arrangements:** ask for an intro-to-outro `.tradosong`, odd meters (`7/8`, `5/4`), fills, or drums locked to your existing tempo and sections — every hit stays editable in Trado's grid and Song Mode.
- **Refine parts live inside your DAW:** with **Pazo Link** enabled in Trado, Pazo reads your open session and edits parts while you listen, protecting manual edits and supporting one-step undo.
- **Create custom Drummer styles:** author reusable `.style` files whose dynamics and complexity respond musically to Trado's XY pad.
- **Write the harmony and bass with Casal:** ask for chords, arpeggios or a bass line that fits your drum song's sections, as an editable `.casalsong` that drives your own synth.
- **Design synth sounds:** create and edit Vital and Surge XT presets for each track, checked by ear-level audio validation on macOS.
- **Map any drum plug-in:** share a pad list or screenshot of your drum kit and Pazo generates and validates an XML note map so Trado plays the exact pieces of your kit.
- **100% local & private:** Pazo runs locally via standard MCP over stdio with zero telemetry and no accounts. Use a cloud AI app under its own privacy terms, or pair Pazo with **LM Studio** for a completely offline setup.

---

## How to get started

### Prerequisites

1. Install **Trado & Casal for macOS** (one installer, which also adds the Pazo helpers and Casal's Vital presets) so you can play arrangements in your DAW and use live editing via Pazo Link. Use the Pazo release that matches your Trado & Casal installer.
2. Have Python 3.12+ (or [uv](https://docs.astral.sh/uv/getting-started/installation/)) and an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio).

### Install Pazo 1.0 Beta 3

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta release and register Pazo in your detected AI clients:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.3/pazo-1.0.0b3-py3-none-any.whl"
pazo setup
```

`pazo setup` uses the `full` profile: Trado, Casal, Vital and Surge XT. It also copies Casal's Vital presets into your Vital user folder. For drums only, use `pazo setup --profile trado`.

Or from a local checkout, run `./install.sh` on macOS/Linux (or `.\install.ps1` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo doctor` in Terminal).
2. Ask for a drum arrangement, a note map for your kit, a Casal song with chords and bass, or a synth preset.
3. Open the generated `.tradosong` in Trado or `.casalsong` in Casal — or enable **Pazo Link** in Trado and Casal for live editing inside your open DAW project.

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
