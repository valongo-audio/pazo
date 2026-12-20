# Optional Third-Party DAW MCP Servers (Experimental)

Pazo works standalone with zero external DAW MCP dependencies: **Trado**, **Casal**, and **Reza** connect directly over **Pazo Link** (`pazo-link`), and **Vital** / **Surge XT** presets are written straight to their preset folders.

If you also want your AI client to inspect or tweak exposed plug-in parameters live inside your open DAW — for example adjusting a synth filter or macro without touching the DAW UI — `pazo setup` provides opt-in flags for the three DAWs that expose an open controller/scripting API:

- `--reaper-mcp` — **REAPER**
- `--ableton-mcp` — **Ableton Live**
- `--bitwig-mcp` — **Bitwig Studio**

Pazo does **not** bundle, require, or call these servers internally. Your AI client connects to each server independently and discovers its tools directly; Pazo's skills simply guide the assistant to read current parameters before editing, prefer VST3 over AU where available, and never use screen clicks or UI scripting.

## Supported third-party DAW MCPs

| DAW | Third-party project | Author | License | Opt-in command | Capabilities & limits |
| --- | --- | --- | --- | --- | --- |
| **REAPER** | [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp) (`twelvetake-reaper-mcp==1.16.0`) | TwelveTake Studios LLC | MIT | `pazo setup --reaper-mcp` | Full ReaScript bridge: tracks, transport, FX parameters and FX preset/state operations. Requires loading `reaper_mcp_bridge.lua` inside REAPER (see [REAPER-MCP.md](REAPER-MCP.md)). |
| **Ableton Live** | [AbletonMCP](https://github.com/ahujasid/ableton-mcp) (`ableton-mcp==1.5.0`) | Siddharth Ahuja (`ahujasid`) | MIT | `pazo setup --ableton-mcp` | Live session control and exposed device/plug-in parameters via Ableton's Remote Script API. Prefer VST3 over AU; Ableton exposes up to 128 configured parameters per device and does not load raw `.vstpreset` files over MCP. |
| **Bitwig Studio** | [WigAI](https://github.com/fabb/WigAI) (`0.10.1`) | `fabb` | MIT | `pazo setup --bitwig-mcp` | Live session control and exposed device/remote parameters via a Bitwig Controller Extension (`http://localhost:61169/mcp`). Prefer VST3 over AU; does not load raw `.vstpreset` files over MCP. |

### Other DAWs (Logic Pro, Cubase, Fender Studio Pro, UA LUNA, MorningDAW)

These hosts do not currently expose an open plug-in parameter API for MCP servers without forbidden UI automation. Use Pazo's standard **6-track live template + Pazo Link** workflow; Pazo edits Trado, Casal, and Reza live over Link and tells you in one sentence when a synth preset needs to be picked inside the DAW.

## Setup instructions

All three flags support `--dry-run` to preview changes without writing anything, and `--clients` to target specific AI apps. You can combine flags in one command (for example `pazo setup --reaper-mcp --ableton-mcp --bitwig-mcp`). Existing server entries in your client configs are left untouched.

### REAPER (`--reaper-mcp`)

```sh
pazo setup --reaper-mcp --dry-run   # preview changes
pazo setup --reaper-mcp             # install bridge and register reaper-mcp
```

Then in **REAPER**, open **Actions → Show action list… → New action… → Load ReaScript…**, run `reaper_mcp_bridge.lua`, and restart your AI client.

- **How to use with Pazo:** Open your 6-track template with Pazo Link enabled and ask your assistant to inspect FX parameters on a track before editing (*"list the FX parameters on the Bass track in REAPER, then lower the filter cutoff slightly and add a touch of resonance"*).
- **Docs:** [REAPER-MCP.md](REAPER-MCP.md) · [Official REAPER ReaScript docs](https://www.reaper.fm/sdk/reascript/reascript.php) · [REAPER User Guide](https://www.reaper.fm/userguide.php).

### Ableton Live (`--ableton-mcp`)

```sh
pazo setup --ableton-mcp --dry-run  # preview changes
pazo setup --ableton-mcp            # download verified Remote Script and register ableton-mcp
```

What it does:
1. Downloads the pinned `AbletonMCP_Remote_Script/__init__.py` from `ahujasid/ableton-mcp`, verifies its SHA-256 digest, backs up a different existing file (`.bak`), and installs it into Ableton's User Library (`~/Music/Ableton/User Library/Remote Scripts/AbletonMCP/` on macOS, `~/Documents/Ableton/User Library/Remote Scripts/AbletonMCP/` on Windows).
2. Registers `ableton-mcp` (`uv tool run --python 3.12 --from ableton-mcp==1.5.0 ableton-mcp`) alongside `pazo-mcp` in your selected AI clients.

Then in **Ableton Live**:
1. Restart Ableton Live, open **Settings → Link, Tempo & MIDI → Control Surface**, and select **AbletonMCP**.
2. Restart your AI client and test on a disposable Live set.
3. For third-party synths (Vital, Surge XT, Arturia V Collection, etc.), load the **VST3** version, click the **Configure** triangle on the device header, click the controls you want exposed inside the plug-in UI (up to 128 per device), exit Configure mode, and right-click the title bar → **Save as Default Configuration**.
4. **How to use with Pazo:** Ask your assistant to read the configured parameters before tweaking (*"read the configured parameters on the Chords synth in Ableton and open the filter cutoff slightly"*).
5. **Docs:** [Ableton Live Manual — MIDI & Key Remote Control](https://www.ableton.com/en/live-manual/12/midi-and-key-remote-control/) · [Ableton Live Manual — Working with Instruments and Effects](https://www.ableton.com/en/live-manual/12/working-with-instruments-and-effects/).

### Bitwig Studio (`--bitwig-mcp`)

```sh
pazo setup --bitwig-mcp --dry-run   # preview changes
pazo setup --bitwig-mcp             # download verified WigAI.bwextension and register wigai
```

What it does:
1. Downloads the pinned `WigAI.bwextension` (`0.10.1`) from `fabb/WigAI`, verifies its SHA-256 digest, and installs it into Bitwig's Extensions folder (`~/Documents/Bitwig Studio/Extensions/` on macOS/Windows, `~/Bitwig Studio/Extensions/` on Linux).
2. Registers the local HTTP MCP server `wigai` (`http://localhost:61169/mcp`) in clients that support Streamable HTTP in their config file (Antigravity, Claude Code, Codex, Cursor, VS Code, OpenCode, LM Studio).
   - **Claude Desktop note:** `claude_desktop_config.json` only accepts `stdio` servers, so Pazo skips writing a raw URL there; connect `http://localhost:61169/mcp` via **Settings → Connectors** or via `npx -y mcp-remote http://localhost:61169/mcp`.

Then in **Bitwig Studio**:
1. Open **Settings → Extensions** (or **Controllers**) and enable **WigAI** (serves locally at `http://localhost:61169/mcp`).
2. Restart your AI client and test on a disposable Bitwig project, loading **VST3** plug-ins where parameter control is desired.
3. **How to use with Pazo:** Select the target track/device and ask your assistant to inspect parameters before making small adjustments (*"read the current device parameters on my selected Lead synth in Bitwig and soften the attack"*).
4. **Docs:** [Bitwig Support — Where do I install Controller Scripts or Extensions?](https://www.bitwig.com/support/technical_support/where-do-i-install-controller-scripts-or-extensions-12/) · [Bitwig Studio User Guide](https://www.bitwig.com/userguide/latest/).

## Prompts that use a DAW integration

REAPER is the integration we have tested most, with very good results.

- *“Build my 6-track template in REAPER with Trado, Casal and Vital, then fill it with a 112 BPM indie pop verse and chorus.”*
- *“List the FX parameters on the Bass track in REAPER, then lower the filter cutoff slightly and add a touch of resonance.”*
- *“Add a sidechain in REAPER so the bass ducks under the kick.”*
- *“Read the configured parameters on the Chords synth in Ableton and open the filter cutoff slightly.”*
- *“Read the current device parameters on my selected Lead synth in Bitwig and soften the attack.”*

## Important notes & limitations

- **Experimental:** live DAW MCP parameter editing is optional and experimental. Installation or configuration does **not** certify DAW playback, plug-in compatibility, or listening acceptance.
- **Separate permissions:** third-party DAW MCP servers can modify the project currently open in your DAW. Review each project's documentation and test on a disposable project first.
- **Independent projects:** each third-party server is maintained separately by its own authors under the MIT License. `pazo setup --uninstall` only removes Pazo's own entries and leaves third-party DAW MCP installations intact.
- **No UI automation:** Pazo's rules still forbid clicking, keystrokes, AppleScript/osascript, Accessibility scripting, or Computer Use on DAW or plug-in windows.

## Credits

Pazo's optional DAW MCP workflow builds on the open-source work of independent developers in the audio MCP community:

- **[TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp)** by **TwelveTake Studios LLC** — licensed under the [MIT License](https://github.com/TwelveTake-Studios/reaper-mcp/blob/main/LICENSE).
- **[AbletonMCP](https://github.com/ahujasid/ableton-mcp)** by **Siddharth Ahuja (`ahujasid`)** — licensed under the [MIT License](https://github.com/ahujasid/ableton-mcp/blob/main/LICENSE).
- **[WigAI](https://github.com/fabb/WigAI)** by **fabb** — licensed under the [MIT License](https://github.com/fabb/WigAI/blob/main/LICENSE).
