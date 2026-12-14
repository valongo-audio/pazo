# Pazo by Valongo Audio

Pazo is a local MCP server and command-line tool for Trado. Connect your AI assistant to turn a prompt into an editable drum arrangement, make a reusable Drummer style, or build a MIDI note map from the pads of your drum kit.

[Pazo user guide](docs/USER-GUIDE-PAZO.md) · [Trado and Pazo on macOS](docs/TRADO-MACOS-WALKTHROUGH.md) · [Valongo Audio](https://valongoaudio.com/pazo/)

## Install Pazo 1.0 Beta 1

Install [Trado for macOS](https://valongoaudio.com/trado/#download) to play your arrangements in a DAW and use Pazo Link for live editing. Pazo runs on macOS, Linux and Windows with Python 3.12 or later.

With [uv](https://docs.astral.sh/uv/getting-started/installation/), install the beta and register the Trado profile:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.1/pazo-1.0.0b1-py3-none-any.whl"
pazo setup --profile trado
```

From a checkout of the [beta tag](https://github.com/valongo-audio/pazo/tree/v1.0.0-beta.1), run `./install.sh --profile trado` on macOS or Linux, or `.\install.ps1 --profile trado` in PowerShell. Use `--dry-run` to preview changes or `--clients codex` to target one client.

## Get started

1. Restart your MCP client and ask it to run `doctor`, or run `pazo --profile trado doctor` in a terminal.
2. Describe a drum arrangement or share a verified pad map for the kit already loaded in your DAW. Pazo writes a validated `.tradosong`, `.style`, or XML note map.
3. Import the song in Trado. For live edits, enable **Settings → SONG → Pazo Link** in Trado and keep the DAW session open.

The [Pazo user guide](docs/USER-GUIDE-PAZO.md#mcp-tools-and-cli-reference) lists the available tools and commands. Pazo runs locally and uses standard MCP over stdio. The AI client you choose handles prompts and attachments.

## Run the tests

```sh
uv run --locked --extra dev --extra mcp pytest -q
```

## License

- **Code, skills, agent rules, skin assets, and documentation** are licensed under [GNU AGPL-3.0-or-later](LICENSE) (`AGPL-3.0-or-later`).
- **Your music and generated assets** (songs, styles, note maps, presets, MIDI, and DAW projects you create with Pazo) are **100% yours and royalty-free**, including for commercial use.
- **Bundled font:** `Inter` is licensed under the SIL Open Font License 1.1 (`OFL-1.1`).
- **Trademarks & contributions:** Valongo Audio and Pazo marks are reserved — see [TRADEMARK.md](TRADEMARK.md) and [NOTICE.md](NOTICE.md). External pull requests require the Valongo Audio CLA — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Support and warranty

Bug reports and feedback are welcome on [GitHub Issues](https://github.com/valongo-audio/pazo/issues) and are handled on a best-effort basis; commercial support is limited and not guaranteed. As stated in the [GNU AGPL-3.0-or-later](LICENSE) license, this software is provided "as is", without warranty of any kind, and Valongo Audio assumes no liability for any damages or loss arising from its use.
