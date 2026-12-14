# Pazo by Valongo Audio

**A free, open-source AI music copilot for your DAW — bring your own AI assistant, keep 100% editable tracks, with zero cloud subscriptions and zero black-box audio.**

Instead of generating a flat, uneditable audio file in the cloud, Pazo connects the AI app you already use (Claude, Codex, Cursor, VS Code, Antigravity, LM Studio, or local models) directly to **[Trado](https://github.com/valongo-audio/trado-casal)** on your computer. Describe a song, groove, or drum kit in plain language, and Pazo writes validated, editable drum arrangements, Drummer styles, kit note maps, and live DAW edits while you listen.

- **Website & overview:** [valongoaudio.com/pazo](https://valongoaudio.com/pazo/)
- **Documentation:** [Pazo User Guide](https://valongoaudio.com/docs/pazo/) · [User Guide (repo)](docs/USER-GUIDE-PAZO.md) · [Trado & Pazo macOS Walkthrough](docs/TRADO-MACOS-WALKTHROUGH.md)
- **Deep dives:** [Five drum workflows with Trado & Pazo](https://valongoaudio.com/blog/five-drum-workflows-with-trado-and-pazo/) · [Benchmarking Pazo & Trado](https://valongoaudio.com/blog/benchmarking-pazo-and-trado/)

---

## What can Pazo do in Wave 1 (Trado Beta)?

- **Write full drum arrangements:** ask for an intro-to-outro `.tradosong`, odd meters (`7/8`, `5/4`), fills, or drums locked to your existing tempo and sections — every hit stays editable in Trado's grid and Song Mode.
- **Refine parts live inside your DAW:** with **Pazo Link** enabled in Trado, Pazo reads your open session and edits parts while you listen, protecting manual edits and supporting one-step undo.
- **Create custom Drummer styles:** author reusable `.style` files whose dynamics and complexity respond musically to Trado's XY pad.
- **Map any drum plug-in:** share a pad list or screenshot of your drum kit and Pazo generates and validates an XML note map so Trado plays the exact pieces of your kit.
- **100% local & private:** Pazo runs locally via standard MCP over stdio with zero telemetry and no accounts. Use a cloud AI app under its own privacy terms, or pair Pazo with **LM Studio** for a completely offline setup.

---

## How to get started

### Prerequisites

1. Install **[Trado for macOS](https://valongoaudio.com/trado/)** so you can play arrangements in your DAW and use live editing via Pazo Link.
2. Have Python 3.12+ (or [uv](https://docs.astral.sh/uv/getting-started/installation/)) and an MCP-compatible AI app (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Antigravity, OpenCode, or LM Studio).

### Install Pazo 1.0 Beta 1

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta release and register the Trado profile in your detected AI clients:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.1/pazo-1.0.0b1-py3-none-any.whl"
pazo setup --profile trado
```

Or from a local checkout, run `./install.sh --profile trado` on macOS/Linux (or `.\install.ps1 --profile trado` in PowerShell). Use `--dry-run` to preview changes or `--clients claude-desktop` / `--clients codex` to target a specific app.

### First session

1. Restart your AI app and ask it to run `doctor` (or run `pazo --profile trado doctor` in Terminal).
2. Ask for a drum arrangement, a custom Drummer style, or a note map for your kit.
3. Open the generated `.tradosong` in Trado — or enable **Settings → SONG → Pazo Link** in Trado for live editing inside your open DAW project.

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
