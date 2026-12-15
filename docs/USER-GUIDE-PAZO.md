# Pazo User Guide

Pazo is a local AI composition tool for **Trado**. It runs locally on your computer as an MCP server (`pazo-mcp`) and command-line tool (`pazo`), so you can connect your own AI assistant — cloud or 100% local — without subscriptions, credits, cloud lock-in, or black-box audio.

Looking for plug-in setup, step editing, Drummer, or DAW MIDI routing? See the [Trado User Guide](https://valongoaudio.com/docs/trado/).

- [Requirements and install](#requirements-and-install)
- [Connect your MCP client](#connect-your-mcp-client)
- [Verify your setup](#verify-your-setup)
- [Core workflows with Trado](#core-workflows-with-trado)
- [MCP tools and CLI reference](#mcp-tools-and-cli-reference)
- [Privacy, offline use and diagnostics](#privacy-offline-use-and-diagnostics)
- [Troubleshooting](#troubleshooting)

## Requirements and install

Pazo runs locally on **macOS, Linux and Windows** (Python 3.12+). To hear patterns in a DAW and use live editing, install **Trado** on macOS first using the signed `.pkg` installer (see [Trado User Guide — macOS and DAW setup](https://valongoaudio.com/docs/trado/#macos-and-daw-setup)). Trado's installer also places the local `pazo-link` and `pazo-midi` helpers in `/Library/Application Support/Valongo Audio/bin/` (source builds use `~/Library/Application Support/Valongo Audio/bin/`).

### 1. Install `uv`

`uv` manages Python 3.12 and installs `pazo` in an isolated environment:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Or with Homebrew on macOS:

```sh
brew install uv
```

### 2. Install Pazo and register the Trado profile

For the Trado beta, install Pazo and register the `trado` profile with your detected MCP clients.

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.2/pazo-1.0.0b2-py3-none-any.whl"
pazo setup --profile trado
```

Setup registers the local MCP server with the Trado profile and links the Trado skill.

Prefer installing from a local Git checkout?

```sh
git clone --branch v1.0.0-beta.2 https://github.com/valongo-audio/pazo.git
cd pazo
./install.sh --profile trado
```

### Managing your installation

`pazo setup` is idempotent and safe to re-run at any time.

| Command | Effect |
| --- | --- |
| `pazo setup --profile trado --dry-run` | Preview every config and skill change without writing anything. |
| `pazo setup --profile trado --clients claude-desktop,cursor` | Configure only specific clients instead of auto-detecting. |
| `pazo setup --profile trado --skip-mcp` | Link skills only without modifying MCP config files. |
| `pazo setup --profile trado --uninstall` | Remove Pazo's skill links and `pazo-mcp` entries cleanly. |

To upgrade, use the wheel URL from the [new release](https://github.com/valongo-audio/pazo/releases) with `uv tool install --force`, then rerun `pazo setup --profile trado`.

## Connect your MCP client

`pazo setup --profile trado` detects installed desktop and CLI MCP clients automatically and registers `pazo-mcp` over local `stdio`.

### Auto-configured clients

| Client | Notes | Config path (macOS) |
| --- | --- | --- |
| **Claude Desktop** | Desktop AI app | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| **LM Studio** | 100% offline local models | `~/.lmstudio/mcp.json` |
| **Claude Code** | Terminal coding agent | `~/.claude.json` |
| **Cursor** | Editor with MCP support | `~/.cursor/mcp.json` |
| **OpenAI Codex** | Codex CLI and ChatGPT desktop app | `~/.codex/config.toml` |
| **VS Code / Copilot** | Editor with MCP support | `~/Library/Application Support/Code/User/mcp.json` |
| **Antigravity** | Agent workspace | `~/.gemini/config/mcp_config.json` |
| **OpenCode** | Terminal coding agent | `~/.config/opencode/opencode.json` |

Restart or reconnect your client after running `pazo setup` so it loads the new MCP server entry.

### Manual configuration for other clients

Any local client that supports standard `stdio` MCP servers (such as Raycast, Goose, Windsurf, or Cherry Studio) works with `pazo-mcp`.

**JSON** (`mcpServers` format):

```json
{
  "mcpServers": {
    "pazo": {
      "command": "pazo-mcp",
      "args": ["--profile", "trado"]
    }
  }
}
```

**TOML** (Codex-style config):

```toml
[mcp_servers.pazo]
command = "pazo-mcp"
args = ["--profile", "trado"]
```

If a desktop client does not inherit your shell `PATH`, point `command` to the full path returned by `which pazo-mcp` (typically `~/.local/bin/pazo-mcp`).

### About ChatGPT on the web

`pazo-mcp` implements local `stdio` transport only — it does not open a network port or run a remote HTTP server. Because `chatgpt.com` runs in the cloud, it cannot launch a local `stdio` process or reach your DAW's local shared-memory bus. Use the **ChatGPT desktop app (Codex)** or another local MCP client instead.

## Verify your setup

After restarting your client, ask your assistant to run the `doctor` tool, or run it directly in Terminal:

```sh
pazo --profile trado doctor
```

A healthy Trado setup reports:

- **Trado plug-in** shows which Trado plug-in Pazo detects. Check **Trado MIDI** in your DAW if you use the AU MIDI FX in Logic Pro or UA LUNA.
- **`pazo-link`**: confirms the live DAW bridge helper is present and compatible.
- **`pazo-midi`**: confirms the offline MIDI verification helper is available.
- **Format compatibility** reports the song schema Pazo writes and any compatibility warnings.

### Workspace folder (`PAZO_WORKSPACE_DIR`)

Pazo's workspace file tools (`write_workspace_file`, `read_workspace_file`) are sandboxed to `~/Music/Pazo/` so chat-only clients can create `.tradosong`, `.style`, and `.xml` files safely without terminal access.

To use a different folder, set `PAZO_WORKSPACE_DIR` to the same directory in both your terminal and your MCP client's environment. Pass paths relative to that workspace root (for example `indie-demo/verse-chorus.tradosong`).

## Core workflows with Trado

Every file Pazo creates stays standard, editable Trado data and MIDI. You can tweak any hit, velocity, offset, or lock by hand in Trado at any time.

### Full Song Mode arrangements

Ask your connected assistant for a multi-part song with the tempo, meter, feel, bar count for each section, and where you want fills. To fit drums around a demo, include a bar-and-accent sheet or provide a MIDI or audio reference if your AI client supports it. Set the song’s tempo and meter in your DAW.

Ask the assistant to save the `.tradosong` in your Pazo workspace and validate it. If you have an XML note map for the kit, ask it to check the song against that map as well. To open it in Trado:

- Choose **File → Import song from file...** and select the `.tradosong` file, or
- Copy the JSON and choose **File → Import song from clipboard**.

Then enable **Song Mode** in Trado to play the arrangement in sequence or drag it into your DAW as `.mid`. See the [Trado manual for creating, importing, and saving songs](https://valongoaudio.com/docs/trado/#songs-and-parts). For prompts you can adapt, see [Five practical drum workflows with Trado and Pazo](https://valongoaudio.com/blog/five-drum-workflows-with-trado-and-pazo/).

### Live DAW editing with Pazo Link

Pazo Link lets your assistant read and edit an open Trado session while your DAW stays running — no exporting or reloading required.

1. Open Trado in your DAW and turn on **Settings → SONG → Pazo Link**.
2. Ask your assistant to read your live Trado session (`read_live_session`). If more than one Trado instance is open, tell it which track or instance you want to edit.
3. Ask for surgical changes — for example, adding snare ghost notes to Part 2 while leaving your kick pattern untouched, or adding a 1-bar tom fill at the end of Part 4.
4. Listen to the update in your DAW. If playback is running, edits to the playing part may show as `queued` until the next part boundary.
5. Undo in one step via your assistant (`revert_live_edit`) or directly in Trado (**Cmd-Z**). Save your DAW project or song preset to keep the result.

**Manual-edit protection:** every Trado instance tracks an `edit_rev` counter. If you tweak steps by hand in Trado after Pazo read the session, `apply_live_edit` refuses to overwrite your work (`conflict`) and asks your assistant to read a fresh snapshot first.

### Custom Drummer styles

Describe an era, genre, or drummer pocket and ask Pazo for a reusable `.style` (and a multi-part `.tradosong` to audition it). Pazo validates the style's bar limits, piece roles, and XY pad range so you can keep sculpting complexity and intensity by hand in Trado's Drummer view. See [Trado User Guide — Drummer](https://valongoaudio.com/docs/trado/#drummer).

### Custom XML note maps

Trado includes factory note maps for General MIDI, Logic Drum Kit Designer, BFD, Groove Agent, MODO DRUM, MY DRUM CORE, Tekno, Drumazon 2 / TR-909 and TR-808.

If you use Ableton Drum Rack, Native Instruments Battery, Kontakt, or any custom kit:

1. Load the actual kit preset in your DAW and check the pad note assignments (take a screenshot of the pads, export its keymap, or verify numeric note numbers with a MIDI monitor). Trado labels **MIDI note 36 as C1** and **note 60 as C3**.
2. Share the screenshot or pad table with your assistant and ask it to create, validate, and stage a Trado XML note map.
3. Pazo asks if any pad note or MIDI channel is ambiguous instead of guessing, validates the map, and stages it into Trado's user note maps folder (`~/Library/Application Support/Valongo Audio/Trado/NoteMaps/`).
4. In Trado, select it under **Settings → MIDI OUT → Note map → Your note maps**.

See [Trado User Guide — Note maps](https://valongoaudio.com/docs/trado/#note-maps) for manual editing and role assignment inside Trado. For a detailed step-by-step walkthrough of mapping a custom kit and checking every pad, see [TRADO-MACOS-WALKTHROUGH.md](https://github.com/valongo-audio/pazo/blob/main/docs/TRADO-MACOS-WALKTHROUGH.md).

## MCP tools and CLI reference

### MCP tools (`--profile trado`)

In `--profile trado`, `pazo-mcp` exposes **14 tools** tailored to Trado workflows:

| Group | Tools | Purpose |
| --- | --- | --- |
| Discovery & guides | `doctor`, `list_catalog`, `format_guide` | Inspect setup health, browse installed songs/styles, and load format guides. |
| Workspace files | `write_workspace_file`, `read_workspace_file` | Read and write `.tradosong`, `.style`, and `.xml` files inside `~/Music/Pazo/`. |
| Trado authoring & validation | `generate_trado_song`, `validate_asset` | Generate note-map-checked songs and validate `.tradosong` / `.style` files (including Song Mode alignment). |
| Custom note maps | `create_trado_note_map`, `validate_trado_note_map`, `load_trado_note_map` | Build a note map from verified pad evidence, validate it, and stage it into Trado's **Your note maps**. |
| Live DAW editing | `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit` | Inspect open Trado instances, apply validated path or whole-song edits, and undo batches safely. |

### Command-line interface (`pazo`)

| Command | Purpose |
| --- | --- |
| `pazo --version` | Show the installed Pazo version. |
| `pazo --profile trado doctor` | Check Trado plug-in visibility, `pazo-link`, `pazo-midi`, and workspace readiness. |
| `pazo setup --profile trado [flags]` | Configure MCP clients and skills (`--dry-run`, `--clients`, `--skip-mcp`, `--uninstall`). |
| `pazo --profile trado validate <path>` | Validate a `.tradosong`, `.style`, or XML note map. |
| `pazo trado map create\|validate\|load` | Create a note map from structured evidence, validate it, or stage it for Trado. |
| `pazo trado song generate <source> --map <kit.xml> --out <song.tradosong>` | Validate a draft song against the selected XML note map and write the `.tradosong`. |
| `pazo diagnostics [--profile trado] [--out FILE]` | Build a sanitized local support ZIP with `doctor` output, versions, and bounded logs. |

## Privacy, offline use and diagnostics

- **100% local execution, zero telemetry:** Pazo runs directly on your machine with no Valongo Audio account, no cloud relay, and no analytics. When you use a hosted language model, your AI client handles prompts, attachments, and tool results under its provider’s terms. For offline use, configure **LM Studio** with a local model.
- **Ephemeral live snapshots:** `read_live_session` deletes temporary snapshot files from `~/Library/Application Support/Valongo Audio/live/` immediately after reading them into session memory.
- **Bounded local logs:** Pazo writes a small, size-limited diagnostic log to `~/Library/Logs/Valongo Audio/Pazo/pazo.log` (and Trado writes to `~/Library/Logs/Valongo Audio/Trado/trado.log`).
- **Sanitized support bundles:** run `pazo diagnostics --profile trado` to create a local ZIP (`pazo-diagnostics-trado-<timestamp>.zip`). Your username, home path, and credential-like tokens are stripped automatically, and no audio, MIDI, prompts, or project paths are included. Nothing is uploaded — inspect the ZIP before attaching it to a bug report.

## Troubleshooting

### My MCP client does not see Pazo

1. Run `pazo setup --profile trado --dry-run` to check which clients and config files Pazo detected.
2. Restart the MCP client completely (quit and reopen desktop apps such as Claude Desktop or LM Studio).
3. If your client reports `command not found` for `pazo-mcp` or `uv`, make sure `~/.local/bin` is on your `PATH`, or replace `"command": "pazo-mcp"` with the absolute path returned by `which pazo-mcp`.
4. Verify Python 3.12+ is available and run `pazo --profile trado doctor` in Terminal.

### `bridge_unavailable` when using live DAW editing

1. Confirm Trado is open in your DAW and **Settings → SONG → Pazo Link** is enabled.
2. Run `pazo --profile trado doctor` and check that `pazo-link` is found at `/Library/Application Support/Valongo Audio/bin/pazo-link` (installed automatically by Trado's `.pkg` installer) or `~/Library/Application Support/Valongo Audio/bin/pazo-link` for source builds. You can also set `PAZO_LINK_BIN` explicitly.
3. Make sure your MCP client is running locally on the same Mac as your DAW.

### `conflict` or `conflict_reverted` on a live edit

You edited steps or settings inside Trado after Pazo read the session. Pazo refuses to overwrite manual DAW edits. Ask your assistant to call `read_live_session` again and re-apply only the change you want.

### `busy` or `timeout` on a live edit

- **`busy`**: another Pazo process currently holds the live lock (`~/Library/Application Support/Valongo Audio/live/.lock`). Wait for the other command to finish and retry.
- **`timeout`**: the plug-in did not acknowledge the update in time. Some DAWs (such as Fender Studio Pro 8) only process effect plug-ins while the transport is running — start playback or check that Trado's track is active and not frozen/disabled.

### Generated patterns trigger the wrong pads or no sound

1. Check that **Settings → MIDI OUT → Note map** in Trado matches the drum instrument preset you actually loaded.
2. Check octave numbering (**MIDI 36 = C1** in Trado; some samplers display MIDI 36 as C2) and the output MIDI channel.
3. For DAW MIDI routing, audio/MIDI activity lights, and mute/solo checks, see [Trado User Guide — Troubleshooting](https://valongoaudio.com/docs/trado/#troubleshooting).
