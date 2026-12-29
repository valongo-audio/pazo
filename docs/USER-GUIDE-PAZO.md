# Pazo User Guide

Pazo is the AI creative companion for the Valongo Audio suite. It runs on your computer as an MCP server (`pazo-mcp`) and a command-line tool (`pazo`), so the AI assistant you already use — cloud or 100% local — can write music and sounds for your instruments: drum songs and Drummer styles for **Trado**, drum kits and voices for **Reza**, chords, basslines, arpeggios and melodies for **Casal**, original presets for **Vital** and **Surge XT**, and complete multi-track sessions pushed live into the tracks open in your DAW.

Pazo creates native, editable instrument files and can work on the session already open in your DAW. You stay in control of every step, note and knob. If your DAW has an MCP server, Pazo can also use it to add the tracks and route the plug-ins for you.

Looking for plug-in setup, step editing or DAW MIDI routing? See the [Trado User Guide](https://valongoaudio.com/docs/trado/) and the [Casal User Guide](https://valongoaudio.com/docs/casal/).

- [What Pazo can do](#what-pazo-can-do)
- [Requirements and install](#requirements-and-install)
- [Connect your MCP client](#connect-your-mcp-client)
- [Verify your setup](#verify-your-setup)
- [How a Pazo session works](#how-a-pazo-session-works)
- [Full sessions in your DAW](#full-sessions-in-your-daw)
- [Drums with Trado](#drums-with-trado)
- [Drum sounds with Reza](#drum-sounds-with-reza)
- [Harmony and lines with Casal](#harmony-and-lines-with-casal)
- [Vital and Surge XT presets](#vital-and-surge-xt-presets)
- [Live DAW editing with Pazo Link](#live-daw-editing-with-pazo-link)
- [Working with a DAW MCP server](#working-with-a-daw-mcp-server)
- [Preset export formats](#preset-export-formats)
- [Arturia tools](#arturia-tools)
- [Example prompts](#example-prompts)
- [Tips](#tips)
- [MCP tools and CLI reference](#mcp-tools-and-cli-reference)
- [Privacy, offline use and diagnostics](#privacy-offline-use-and-diagnostics)
- [Troubleshooting](#troubleshooting)

## What Pazo can do

| Ask for… | Pazo writes | You open it in |
| --- | --- | --- |
| A complete track or sketch | A session with drums, bass, chords, arp, lead and pad, pushed live into the tracks you have open | Your running DAW |
| A drum song or groove | `.tradosong` with Song Mode parts and embedded Drummer styles | Trado |
| A reusable drum feel | `.style` for Trado's Drummer | Trado → Drummer |
| A drum kit or a single voice | `.rezakit` or `.rezavoice` on any of Reza's five engines, validated and level-checked | Reza → kit browser or voice menu |
| A kit mapping | XML note map from a screenshot or pad table | Trado → Settings → Note map |
| Chords, bass, arps, melodies | `.casalsong` with shared progression, voicings, strums and styles | Casal |
| A synth sound | Original `.vital` or `.fxp` preset, level-checked | Vital or Surge XT |
| A change to what's playing | A live edit of the open Trado or Casal instance | Your running DAW |

Pazo builds only with what you have installed. It checks your instruments first and tells you what is missing instead of writing files you cannot play.

## Requirements and install

Pazo runs locally on macOS, Windows (x64) and Linux (x86_64), next to Trado, Casal and Reza. To hear sessions and edit them live you need:

- **Trado and Casal**, installed with the installer for your system from the [releases page](https://github.com/valongo-audio/trado-casal/releases) (see [Trado User Guide — Installation and DAW setup](https://valongoaudio.com/docs/trado/#macos-and-daw-setup)). It also places the local `pazo-link` and `pazo-midi` helpers on your computer.
- **Reza** (optional), in the same installer, to hear and use the kits and voices Pazo writes. On macOS, Reza's Audio Unit also lets Pazo check them offline.
- **Vital** and/or **Surge XT** (both free) for synth tracks and presets.
- **A drum instrument** of your choice for Trado (Logic Drum Kit Designer, BFD, Groove Agent, a Drum Rack or any kit with a note map).

Install or update Trado, Casal and Pazo together, from the same release.

### What needs macOS

Writing and validating songs, styles, note maps, kits and presets, live editing over Pazo Link and `.vstpreset` export work on the three systems. Arturia preset design and catalog export work on macOS and Windows. These need macOS: `.aupreset` export, offline audio validation and reference comparison (they render through the Audio Units). On Windows and Linux, Pazo checks presets and kits statically and says that the audio was not checked.

### Folders by system

Paths in this guide are written for macOS. On Windows and Linux:

| What | macOS | Windows | Linux |
| --- | --- | --- | --- |
| Your songs, styles, note maps, kits, voices and Pazo's logs (`Valongo Audio/…`) | `~/Library/Application Support` | `%APPDATA%` | `~/.local/share` (`$XDG_DATA_HOME`) |
| `pazo-link`, `pazo-midi` | `/Library/Application Support/Valongo Audio/bin` | `C:\ProgramData\Valongo Audio\bin` | `~/.local/share/Valongo Audio/bin` |
| Factory styles of Trado and Casal | `/Library/Application Support/Valongo Audio` | `C:\ProgramData\Valongo Audio` | `~/.local/share/Valongo Audio/Factory` |
| Vital user presets | `~/Music/Vital/User/Presets` | `Documents\Vital\User\Presets` | `~/.local/share/vital/User/Presets` |
| Surge XT user patches | `~/Documents/Surge XT/Patches` | `Documents\Surge XT\Patches` | `~/.local/share/surge-xt/patches` |
| Pazo workspace | `~/Music/Pazo` | `%USERPROFILE%\Music\Pazo` | `~/Music/Pazo` |

### Option 1: the Trado & Casal installer (recommended)

The installer of each system installs **Trado**, **Casal**, **Reza**, `pazo-link`, `pazo-midi` and Casal's factory presets, and includes **Pazo** as an option (selected by default):

1. Download the installer for your system from the [releases page](https://github.com/valongo-audio/trado-casal/releases):
   - **macOS:** `Trado-Casal-macOS-beta<number>.pkg`, signed and notarized. Leave **Pazo — AI assistant (optional)** checked.
   - **Windows:** `Trado-Casal-Windows-x64-beta<number>.exe`, unsigned (SmartScreen may warn). Leave **Pazo AI Orchestrator** checked.
   - **Linux:** `Trado-Casal-Linux-x86_64-beta<number>.tar.gz`. Run `./install-linux.sh` without `sudo` and answer yes to Pazo.
2. The installer downloads `uv` if it is not already installed, installs Pazo with Python 3.12, and runs `pazo setup` for your detected AI apps.
3. Restart your AI app and ask it to run `doctor`.

The [README](https://github.com/valongo-audio/trado-casal#how-to-get-started) has the full steps, the checksum check and how to uninstall.

If your computer is offline during installation, the plug-ins still install normally. Once you are online (or if you install a new AI app later), run:

```sh
bash "/Library/Application Support/Valongo Audio/pazo/install-pazo.sh"   # macOS
bash "$HOME/.local/share/Valongo Audio/pazo/install-pazo.sh"             # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File "C:\ProgramData\Valongo Audio\pazo\install-pazo.ps1"   # Windows
```

The setup log is `~/Library/Logs/Valongo Audio/pazo-install.log` on macOS and `%APPDATA%\Valongo Audio\Pazo\Logs\install.log` on Windows; on Linux it is printed in the terminal.

### Option 2: Manual install (macOS, Windows, Linux)

Prefer installing from a terminal? Follow the two steps below.

#### 1. Install `uv`

`uv` manages Python 3.12 and installs `pazo` in an isolated environment:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh   # macOS and Linux
```

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # Windows
```

Or with Homebrew on macOS:

```sh
brew install uv
```

#### 2. Install Pazo and register it with your AI apps

First download `pazo-<version>-py3-none-any.whl` from the [latest Pazo release](https://github.com/valongo-audio/pazo/releases/latest). Then run, with the file's real name:

```sh
uv tool install --python 3.12 "./pazo-<version>-py3-none-any.whl[mcp]"
pazo setup
```

Setup registers the local MCP server in every AI app it detects and links Pazo's skills (the instructions your assistant follows for each instrument). Pazo works with the products you have installed: with only Trado, everything for drums works and `pazo doctor` tells you what the rest would add.

Prefer installing from a local Git checkout? Use the tag shown on the [latest Pazo release](https://github.com/valongo-audio/pazo/releases/latest):

```sh
git clone --branch <release-tag> https://github.com/valongo-audio/pazo.git
cd pazo
./install.sh        # macOS and Linux
.\install.ps1       # Windows (PowerShell)
```

### Managing your installation

`pazo setup` is idempotent and safe to re-run at any time.

| Command | Effect |
| --- | --- |
| `pazo setup --dry-run` | Preview every config and skill change without writing anything. |
| `pazo setup --clients claude-desktop,cursor` | Configure only specific clients instead of auto-detecting. |
| `pazo setup --skip-mcp` | Link skills only without modifying MCP config files. |
| `pazo setup --surge-extra-content` | Also download Surge XT's free Additional Content packs (extra wavetables). |
| `pazo setup --uninstall` | Remove Pazo's skill links, `pazo-mcp` entries and the Pazo Surge XT skin (leaves third-party DAW MCPs untouched). |

To upgrade, use the wheel URL from the [new release](https://github.com/valongo-audio/pazo/releases) with `uv tool install --force`, then rerun `pazo setup`.

## Connect your MCP client

`pazo setup` detects installed desktop and CLI MCP clients automatically and registers `pazo-mcp` over local `stdio`.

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

On Windows, the configs of Claude Desktop and VS Code are under `%APPDATA%` (`Claude\`, `Code\User\`); on Linux, under `~/.config` (`Claude/`, `Code/User/`). The `~/.…` paths of the other clients are the same, inside your user folder.

Restart or reconnect your client after running `pazo setup` so it loads the new MCP server entry.

### Manual configuration for other clients

Any local client that supports standard `stdio` MCP servers (such as Raycast, Goose, Windsurf, or Cherry Studio) works with `pazo-mcp`.

**JSON** (`mcpServers` format):

```json
{
  "mcpServers": {
    "pazo": {
      "command": "pazo-mcp"
    }
  }
}
```

**TOML** (Codex-style config):

```toml
[mcp_servers.pazo]
command = "pazo-mcp"
```

If a desktop client does not inherit your shell `PATH`, point `command` to the full path returned by `which pazo-mcp` (`where pazo-mcp` on Windows), typically `~/.local/bin/pazo-mcp` (`%USERPROFILE%\.local\bin\pazo-mcp.exe`).

### About ChatGPT on the web

`pazo-mcp` implements local `stdio` transport only — it does not open a network port or run a remote HTTP server. Because `chatgpt.com` runs in the cloud, it cannot launch a local `stdio` process or reach your DAW's local shared-memory bus. Use the **ChatGPT desktop app (Codex)** or another local MCP client instead.

## Verify your setup

After restarting your client, ask your assistant to run the `doctor` tool, or run it directly in Terminal:

```sh
pazo doctor
```

`doctor` lists every product Pazo can use and how to fix what is missing:

- **Trado, Casal**: plug-ins found, with their AU versions for Logic Pro.
- **Vital, Surge XT**: synths found (`available_synths`) and their preset folders.
- **Audio validation**: whether Pazo can render presets offline to check their level (macOS, with the AU versions installed).
- **`pazo-link`**: the live DAW bridge helper, present and compatible.
- **`pazo-midi`**: the helper that checks songs with the plug-ins' own engines.
- **Format compatibility**: the song and preset formats Pazo writes.

### Workspace folder (`PAZO_WORKSPACE_DIR`)

Pazo's workspace file tools (`write_workspace_file`, `read_workspace_file`) are sandboxed to `~/Music/Pazo/` so chat-only clients can create files safely without terminal access. Each session gets its own folder:

```text
~/Music/Pazo/<session-name>/
├── *.tradosong, *.casalsong   # only the ones written for this session
└── presets/                 # custom .vital / .fxp
```

To use a different folder, set `PAZO_WORKSPACE_DIR` to the same directory in both your terminal and your MCP client's environment.

## How a Pazo session works

Ask for a track the way you would brief a producer: genre or mood, tempo, length, which instruments, what you want to hear. In clients that support skills you can start with `/pazo`; otherwise just ask.

1. **Check.** Pazo runs `doctor` and looks at your installed songs, styles, kits and presets.
2. **One question round.** It asks, in a single message, only what it cannot decide: your DAW if you did not say, style if you gave none, and any limit your request hits (for example a tempo change mid-song). Each question comes with a recommended answer, and Pazo lists its own picks (tempo, key, length, sound choices) so one reply can change any of them.
3. **Plan.** Title, tempo, meter, key and sections with exact bar counts. Trado and Casal get the same parts with the same lengths, so Song Mode stays in step.
4. **Write.** Drums, harmony, presets and kits — reusing installed assets for supporting roles and writing new ones for the hero sounds — each one validated, and presets rendered offline to check their level.
5. **Apply.** Push each part into its open track over Pazo Link. If a part has no track, Pazo tells you which one to add.
6. **Report.** What each track is, where it came from (catalog or new), total bars and length, the measured preset levels (or "audio not checked"), and every decision and limit.

Pazo cannot hear. It reports measurements, never how something sounds: the listening verdict is yours.

## Full sessions in your DAW

Pazo fills and edits the tracks you have open over Pazo Link. Trado and Casal stay live and editable, with no flattened MIDI clips. There is no fixed layout: add the tracks your song needs, in any number and with any names.

### Add your tracks

1. Put **Trado** in front of a drum instrument and one **Casal** in front of each synth. A clear track name (`Bass`, `Pad`…) helps Pazo tell them apart.
2. Wire each one's MIDI into its instrument (see the DAW setup sections in the [Trado](https://valongoaudio.com/docs/trado/#macos-and-daw-setup) and [Casal](https://valongoaudio.com/docs/casal/) guides):
   - **Logic Pro:** Load **AU MIDI FX → Valongo Audio → Trado MIDI** / **Casal MIDI** in the MIDI FX slot above the Software Instrument. No extra routing needed.
   - **Ableton Live:** Set the instrument track's **MIDI From** to the track that holds Trado or Casal, and **Monitor** to **In**.
   - **Bitwig Studio, REAPER & MorningDAW:** Place Trado / Casal (VST3) directly before the instrument on the same track.
   - **Cubase & Fender Studio Pro:** Insert Trado / Casal (VST3) and set the instrument track's MIDI input to that plug-in's MIDI output.
3. Turn on **Pazo Link** in Trado and **Link** in Casal, and check that each track triggers its instrument.

### Fill them

1. Ask Pazo for a session. It reads the open tracks and plans the parts for them. If the song needs another track, it tells you which one.
2. Pazo pushes all the parts in one step and leaves other tracks as they are. It asks before replacing anything a track already holds.
3. Set the tempo it gives you (and the meter if not 4/4) and open each new preset in its synth.
4. Press play and keep editing in chat.

### Iterating live

- **For tweaks while listening** (busier hi-hats, octave up on the chorus, a new fill, a different chord voicing): use **Pazo Link** live editing — changes land on the next part boundary without closing your project.
- **For larger changes** to a live session, ask Pazo to update the relevant tracks and parts. It asks before replacing the content of a track.

## Drums with Trado

Every file Pazo creates stays standard, editable Trado data. You can tweak any hit, velocity, offset or lock by hand in Trado at any time.

In a DAW project the drum track holds Trado alone; load your own drum instrument on it and, if its pads differ from Trado's built-in map, select a note map.

### Full Song Mode arrangements

Ask your connected assistant for a multi-part song with the tempo, meter, feel, bar count for each section, and where you want fills. To fit drums around a demo, include a bar-and-accent sheet or provide a MIDI or audio reference if your AI client supports it. Set the song’s tempo and meter in your DAW.

Ask the assistant to save the `.tradosong` in your Pazo workspace and validate it. If you have an XML note map for the kit, ask it to check the song against that map as well. To open it in Trado:

- Choose **File → Import song from file...** and select the `.tradosong` file, or
- Copy the JSON and choose **File → Import song from clipboard**.

Then enable **Song Mode** in Trado to play the arrangement in sequence or drag it into your DAW as `.mid`. See the [Trado manual for creating, importing, and saving songs](https://valongoaudio.com/docs/trado/#songs-and-parts). For prompts you can adapt, see [Example prompts](#example-prompts).

### Custom Drummer styles

Describe an era, genre, or drummer pocket and ask Pazo for a reusable `.style` (and a multi-part `.tradosong` to audition it). Pazo validates the style's bar limits, piece roles, and XY pad range so you can keep sculpting complexity and intensity by hand in Trado's Drummer view. See [Trado User Guide — Drummer](https://valongoaudio.com/docs/trado/#drummer).

### Custom XML note maps

Trado includes factory note maps for General MIDI, Reza, Logic Drum Kit Designer, BFD, Groove Agent, MODO DRUM, MY DRUM CORE, Tekno, Drumazon 2 / TR-909 and TR-808.

If you use Ableton Drum Rack, Native Instruments Battery, Kontakt, or any custom kit:

1. Load the actual kit preset in your DAW and check the pad note assignments (take a screenshot of the pads, export its keymap, or verify numeric note numbers with a MIDI monitor). Trado labels **MIDI note 36 as C1** and **note 60 as C3**.
2. Share the screenshot or pad table with your assistant and ask it to create and validate a Trado XML note map.
3. Pazo asks if any pad note or MIDI channel is ambiguous instead of guessing, validates the map, and, when you ask it to, saves it into Trado's user note maps folder (`~/Library/Application Support/Valongo Audio/Trado/Kits/`).
4. In Trado, select it under **Settings → MIDI OUT → Note map → Your note maps**.

See [Trado User Guide — Note maps](https://valongoaudio.com/docs/trado/#note-maps) for manual editing and role assignment inside Trado. For a detailed step-by-step walkthrough of mapping a custom kit and checking every pad, see [TRADO-MACOS-WALKTHROUGH.md](https://github.com/valongo-audio/pazo/blob/main/docs/TRADO-MACOS-WALKTHROUGH.md).

## Drum sounds with Reza

**Reza** is the suite's drum synthesizer: 16 voices on five engines (`CLUB`, `WARM`, `PCM`, `SNAP` and `REZA`). Pazo can design a whole kit (`.rezakit`) or a single voice (`.rezavoice`), check it against Reza's format and, when Reza's Audio Unit is installed, render it offline to measure peak, level per voice and headroom. It reports numbers only: whether it sounds right is your call.

- **A kit for a session.** When you ask for synthesized drums in a full track, Pazo can put Reza on the Drums track after Trado, write or pick the kit and tune it to the song's key, so the kick lands on the tonic and the rest stays put.
- **A kit or a voice on its own.** Pazo writes the file in `~/Music/Pazo/` and, if you want to keep it in Reza, saves it to `~/Library/Application Support/Valongo Audio/Reza/Kits/` or `…/Reza/Voices/`. Load a kit from Reza's kit browser (the **USER** filter, or **Open Kits Folder…**) and a voice from the voice-preset button of any voice. Both reach you validated: Reza rejects a file with anything wrong whole, without touching your kit.
- **Live.** With Link on, Pazo reads the kit open in a Reza instance and sends changes to it without cutting the audio. Every change is one undo step labelled `Pazo`, and Reza refuses a patch if you touched something while Pazo was preparing it.
- **Reuse before creating.** Pazo browses the factory and user kits first (`list_catalog`) and only writes a new one when nothing fits what you asked for.
- **Load and tune live.** *"Put a factory techno kit on my open Reza and tune it to F#."* Pazo loads the installed kit over Link and sets **Kit Key** for you. Installed Trado and Casal songs load the same way, also from chat apps without access to your files. Pazo asks before replacing what a track holds.

Install Reza and Pazo from the same release. See the [Reza User Guide](https://valongoaudio.com/docs/reza/) for the kit browser, voices and engines.

## Harmony and lines with Casal

Ask for a progression, a bassline, chords, an arpeggio, a melody or a pad — or all of them together. Pazo writes one `.casalsong` with up to 16 tracks sharing a single chord progression, so every line follows the same harmony.

- **Styles, not frozen notes.** Each track gets its own embedded styles and parts are driven by recipes, so Casal's **XY pad** and **Reroll** keep working on everything Pazo writes.
- **Registers that never collide.** The bass stays low, chord voicings sit above it, arps and melodies above those.
- **Song Mode that lines up.** Every part has explicit bars, chord cycles fit the section, and part *n* in Casal matches part *n* in Trado.
- **Movement built in.** Velocity arcs, varied note lengths, slow CC sweeps and polymetric lanes, in proportion to the genre — or kept minimal and hypnotic if you ask.
- **Ready for your instrument.** Casal plays any instrument plug-in; Pazo's preset design and ready-made CC contract cover Vital and Surge XT. Tracks named `Bass`, `Chords`, `Arp`, `Melody` or `Pad` drive Vital or Surge XT on MIDI channel 1: velocity, `CC 1` (intensity), `CC 74` (character) and ±2-semitone slides on mono lines.

To open a song on its own, ask Pazo to save it to Casal's songs folder (`~/Library/Application Support/Valongo Audio/Casal/Songs/`) and pick it in Casal's **Presets** browser, or import the file.

### Reusing and keeping styles

Pazo sees the factory styles of Trado and Casal, which their installer copies to `/Library/Application Support/Valongo Audio/{Trado,Casal}/Styles/`, and your own, and it reuses one that fits before writing a new one. Ask it to keep one of its own for good ("save that bass style") and it adds it to `~/Library/Application Support/Valongo Audio/{Trado,Casal}/Styles/<genre>/`.

### Keeping your work in the plug-ins

Pazo works in `~/Music/Pazo/`. When it finishes something you may want to reuse, it asks once whether to save it to the plug-in's own folders, or you can ask at any time ("save that kit to Reza"). It never replaces a different file without your confirmation, nor a factory style.

| What | Where you find it |
| --- | --- |
| Trado or Casal song | The song browser, next time you open it |
| Trado or Casal style | The style browser, next time you open it. If Trado's is already open, press **Reload** |
| Trado note map | **Settings → Note map → Your note maps** |
| Reza kit | The kit browser, **USER** filter |
| Reza voice | The voice-preset button of any voice |
| Vital or Surge XT preset | The `Pazo` folder of the synth's user presets |

If a Casal instance already has a style with that name inside, it keeps its version, so your project sounds the same. To use a new style right away in an open instance, ask Pazo to put it there live: no file is needed.

## Vital and Surge XT presets

Pazo designs original presets from scratch — it never copies or edits third-party patches. Ask for one sound, a pack, or one preset per track of a song.

**Three ways to brief a sound:**

1. **From a description.** Role (`bass`, `chords`, `arpeggio`, `melody`, `pad`), genre and tempo, 3–4 concrete adjectives (*woody, resonant, intimate*), how it moves over a note and a phrase, what soft notes and accents do, and how much space.
2. **From a reference.** A WAV file, a described hardware family, or (on macOS) another synth you have as an Audio Unit. Pazo captures the character without cloning or sampling it, and compares the render with the reference using measured spectral, envelope and stereo distances.
3. **For a Casal song.** One preset per track, fitted to each track's note range and to the CC and velocity moves the song actually uses.

**What every preset has:**

- It sounds full at rest, with all four **Macros** at zero.
- **CC 1** adds intensity and **CC 74** changes character or space, so Casal's lanes move the sound with no MIDI Learn.
- Velocity does what the part needs (level, tone, attack, or deliberately nothing).
- Four named Macros, each with an audible job, and a one-line comment explaining them.

**Validation.** On macOS with the AU versions installed, Pazo renders every preset offline and checks that it sounds and that velocity and CC change it; level and peaks are reported, not judged, since you set them with the channel fader. If rendering is not available (or on Linux and Windows), Pazo says that only the static checks ran.

**Where they go:** the session's `presets/` folder. If you want to keep one, Pazo saves it to the `Pazo` bank of Vital's user presets (`~/Music/Vital/User/Presets/Pazo/<Role>/`) or Surge XT's user patches.

**Quick mode.** Say *quick*, *fast* or *no validation* for a single preset: Pazo asks nothing, states its assumptions, stays inside safe level limits and skips the render. Never used inside a full session.

**Vital or Surge XT?** Pazo uses the synth you ask for. If you do not choose, it picks the one that suits each sound best among those installed (for example Surge XT's string model for a plucked sound) and tells you why.

## Live DAW editing with Pazo Link

Pazo Link lets your assistant read and edit open **Trado** and **Casal** instances while your DAW keeps running — no exporting, saving or reloading.

1. Turn on **Settings → SONG → Pazo Link** in Trado and **Link** in Casal.
2. Ask your assistant to read the live session (`read_live_session`). It sees every open instance, including unsaved tweaks. If several are open, tell it which track you mean.
3. Ask for surgical changes: *ghost notes on the snare in part 2*, *make the chorus arp busier*, *push the bass up an octave in the drop*, *add a bridge after part 4*. Pazo edits only what you name, in every instance at once.
4. Listen. Edits to the part that is playing are **queued** until its next boundary, so the music never glitches.
5. Undo in one step with `revert_live_edit`, or with **Cmd-Z** (**Ctrl-Z** on Windows and Linux) in the plug-in. Save your DAW project or song preset to keep the result.

**Recipes and styles live.** Change a part's style or XY position and the plug-in regenerates that part; add or replace a style in the open song. Trado's locked rows are kept; Casal asks you to unlock locked steps first.

**Manual-edit protection.** If you change something by hand after Pazo read the session, Pazo refuses to overwrite it (`conflict`) and reads a fresh snapshot first.

**Working with your DAW.** Pazo Link communicates directly with compatible Valongo Audio plug-ins. For host-level actions such as setting tempo, inserting plug-ins and transport control, use your DAW or connect an independent DAW MCP that exposes those actions. Pazo provides setup steps for the actions you perform manually. By default, load new synth presets through your instrument or host's preset controls.

<span id="optional-third-party-daw-mcp-servers-experimental"></span>
<span id="optional-third-party-daw-mcp-servers-alpha"></span>
<span id="prompts-that-use-a-daw-integration"></span>

### Working with a DAW MCP server

Pazo fills the tracks you have open: you add a track with Trado, Casal or Reza, and Pazo writes into it over Link. If your DAW has an MCP server connected to the same AI app, Pazo uses it for the setup steps — adding tracks, inserting plug-ins and routing Trado or Casal into the instrument — and then does its usual work. Pazo neither bundles nor depends on any DAW MCP server: choose one for your DAW and follow its README to install it. Anything the server can't do, Pazo asks you to do in one short sentence.

Trado and Casal keep playing live, so Pazo doesn't replace them with MIDI clips unless you ask for MIDI. It doesn't start or stop the transport, or change levels, effects or a synth's sound, unless you ask (when it thinks a change would help, it suggests it and waits for your OK), and it confirms before deleting or overwriting anything in your project. `pazo setup` manages Pazo's own entries only and leaves other MCP servers in your AI app untouched.

Pazo and your DAW's server sit side by side in your AI app, so you can ask for things that need both: whatever the DAW server can do, the assistant can combine with Pazo. Ask in plain words; if a step isn't possible, it tells you.

- *"Set up a new session in the open project: drums with Trado into Reza, and a bass line with Casal into Vital. Then write a 16-bar funk groove at 104 BPM in E minor."*
- *"Add a pad track with Casal and Surge XT that follows the chords the bass is already playing."*
- *"The project has verse and chorus markers. Write drums and bass that change at each marker."*
- *"Add a Trado track in front of my own drum plug-in, pick the right note map, and give me a half-time groove for the bridge."*
- *"Duplicate the Casal chords track with a different synth after it, and keep both following the same song."*
- *"Turn the chorus bassline into MIDI notes on a new instrument track, so I can edit it by hand."*
- *"Rename the Pazo tracks after their roles and tell me how each one is routed."*
- *"Undo the last change, on both the DAW tracks and the Trado part."*

Looking for a server for your DAW? See [DAW MCP servers](https://valongoaudio.com/docs/daw-mcp-servers/), a list of community projects for Ableton Live, Logic Pro, REAPER, Bitwig Studio, Cubase, FL Studio, Studio Pro, Pro Tools and Ardour. Know one that's missing? [Open an issue](https://github.com/valongo-audio/pazo/issues/new) and we'll add it.

## Preset export formats

Pazo supports native instrument files and standard host preset formats, so you can keep sounds alongside your projects and load them through compatible DAW preset workflows.

### Exporting `.vstpreset` files for VST3 hosts

When you ask for a Vital or Surge XT sound, ask for a `.vstpreset` too: Pazo writes it next to the native preset. You can also convert presets you already have, including Reza kits and voices, on any system. The sound and its author stay as they are, and a Reza voice is placed alone in a neutral kit. Trado and Casal don't use these formats: open their songs and styles in their own browsers, or let Pazo fill them over Link.

```sh
pazo vst-preset vital warm-bass.vital "Warm Bass.vstpreset"
pazo vst-preset reza reza-signature.rezakit "Reza Sig.vstpreset"
```

For Arturia, new presets and presets exported from your catalog can be saved as `.vstpreset`. Use the appropriate host-specific loading workflow below.

<span id="exporting-aupreset-files-for-macos-audio-unit-hosts-experimental"></span>
<span id="exporting-aupreset-files-for-macos-audio-unit-hosts-alpha"></span>

### Exporting `.aupreset` files for macOS Audio Unit hosts

> **macOS AU only:** `export_aupreset` (MCP) and `pazo au-preset` (CLI) convert Vital (`.vital`), Surge XT (`.fxp`), Reza (`.rezakit` / `.rezavoice`), or Arturia presets into Apple `.aupreset` XML plists using each plug-in's installed Audio Unit. Pazo checks that each `.aupreset` reloads in the installed Audio Unit. Loading in each DAW follows the vendor's documentation and hasn't been checked host by host yet.

```sh
pazo au-preset vital warm-bass.vital "Warm Bass.aupreset"
pazo au-preset surge glass-pad.fxp "Glass Pad.aupreset"
pazo au-preset reza reza-signature.rezakit "Reza Sig.aupreset"
```

Pazo reports the recommended AU preset directory as `preset_folder_hint` (normally `~/Library/Audio/Presets/<Vendor>/<Plugin>/`). Keep the plug-in installed in the same format as the preset, and use your host's own loading workflow.

### Loading presets in your DAW

Host support for preset formats and controls varies. The following workflows are based on the DAW vendors' documentation. Pazo checks that each `.aupreset` reloads in the installed Audio Unit; loading Pazo presets in each DAW hasn't been checked host by host yet.

| DAW | Format and loading workflow |
| --- | --- |
| **Logic Pro** | **AU**: in the plug-in window, use the Settings menu and **Load Setting** to select the file. The focused plug-in slot also exposes settings in the Browser. [Apple guide](https://support.apple.com/en-mo/guide/logicpro/lgcp4dcb0092/mac) |
| **Ableton Live 12** | **AU**: place the file in the AU preset directory for that vendor and plug-in, then expand the plug-in in Live's Browser. **VST3**: Live stores these presets as `.vstpreset` files in its User Library, accessible from the Browser or the plug-in's subfolder. [Plug-in presets](https://www.ableton.com/en/live-manual/12/using-plug-ins/#plug-in-presets) · [AU preset handling](https://help.ableton.com/hc/en-us/articles/209775145-AU-preset-handling) |
| **Bitwig Studio** | **VST3**: use the **Plug-in Presets** source in the Browser, which supports VSTPRESET files. [Bitwig Browser guide](https://www.bitwig.com/userguide/latest/browsers/) |
| **Cubase** | **VST3**: open the instrument's Preset Browser and choose **Load Preset**, then select the preset. The standard preset directory is `~/Library/Audio/Presets/<Vendor>/<Plugin>/` on macOS and `Documents\VST3 Presets\<Vendor>\<Plugin>\` on Windows. [Loading presets](https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/vst_instruments/vst_instruments_loading_vst_presets_t.html) · [Preset folders](https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/audio_effects/audio_effects_effect_presets_c.html) |
| **REAPER** | **VST3**: open the plug-in's preset menu and choose **Import VST3 preset (.vstpreset)**. REAPER's scripting API also accepts a full VST3 preset file path. **AU**: the exact Pazo preset import workflow is pending host testing. [REAPER User Guide](https://dlx.reaper.fm/userguide/ReaperUserGuide773.pdf#page=199) · [ReaScript API](https://www.reaper.fm/sdk/reascript/reascripthelp.html#TrackFX_SetPreset) |
| **Fender Studio Pro** | The plug-in's Preset Menu includes **Load Preset File** and **Import Preset**. Direct import of Pazo-generated AU and VST3 files through these controls hasn't been checked yet. [Studio Pro manual](https://fenderstudiopromanual.fender.com/en/Content/Mixing_Topics/Effects_Signal_Routing.htm) |
| **Universal Audio LUNA** | The host's Presets Browser is opened from the plug-in title bar or the insert menu. LUNA supports Audio Units on macOS and VST3. Loading Pazo preset files there hasn't been checked yet. [LUNA plug-in guide](https://help.uaudio.com/hc/en-us/articles/34498519722132-Using-Insert-Plug-Ins) |

<span id="arturia-tools-alpha"></span>

## Arturia tools

Pazo's Arturia integration on macOS and Windows lets you explore installed Arturia instruments, inspect local preset metadata, design new presets for supported synths, and export selected local presets to standard `.vstpreset` files, or `.aupreset` on macOS. On Windows the audio of a new preset is not checked. Preset authoring adapters in beta 16 cover 20 synths: Mini V4, Jun-6 V, Prophet-5 V, MiniFreak V, Jup-8 V4, OP-Xa V, CS-80 V4, KORG MS-20 V, Acid V, SEM V3, Solina V2, MiniBrute V, Memory V, Synthx V, Jup-8000 V, SQ80 V, Prophet-VS V, CZ V, DX7 V, and Matrix-12 V2. Compatibility depends on the installed instrument version.

- `list_catalog` with `arturia_instruments` or `arturia_presets` discovers installed instruments and local preset metadata.
- `list_arturia_parameters` lists the controls and MIDI CC mappings available for supported authoring instruments.
- `create_arturia_preset` creates a sound from the installed instrument's init template or refines a prior Pazo-created preset.
- `describe_arturia_preset` inspects supported preset files.
- `export_arturia_preset` exports a selected local catalog preset, preserving its original metadata.

Try asking, “List my installed Arturia instruments and design a warm bass preset for a supported synth. Save it as a VST3 preset.” Load the result in your DAW using its preset controls.

## Example prompts

Adapt these freely; Pazo asks only for what is missing.

1. **A full track.** *"Make a 3-minute melodic techno track at 124 BPM in A minor for Bitwig: drums, rolling bass, stab chords, an arp and a wide pad. Build up in the first minute and leave a 2-bar break before the drop."*
2. **A sketch in your open tracks.** *"I have drums, bass, chords and a pad open in Logic. Fill them with a 6-part lo-fi hip-hop sketch at 82 BPM, dusty swung drums, jazzy seventh chords and a soft Rhodes-like pad."*
3. **Bass for your drums.** *"Read my live Trado session and write a Casal bassline in E minor that follows the same parts and bar counts, locked to the kick in the verses and walking in the chorus."*
4. **A progression with character.** *"Write a 4-part Casal song in D♭ major for a neo-soul ballad: open voicings, slow rake strums, passing chords into each turnaround, and a counter-melody only in the last part."*
5. **A custom Casal style.** *"Create a Casal arp style for 1990s trance: 16th-note gates that get busier towards the top of the XY pad, octave jumps, three Reroll variants."*
6. **A Vital preset.** *"Design a Vital bass for deep house at 122 BPM: round, rubbery, slightly detuned, short decay. CC 1 should open the filter and add drive; CC 74 adds a little room."*
7. **Presets for a song.** *"Make one Surge XT preset per track of `night-drive.casalsong`, all from the same analog-synth family but clearly different from each other, and check their levels."*
8. **From a reference.** *"Here's `pluck.wav`. Make a Vital pluck with the same brightness and decay, not a copy, and tell me how close it measures."*
9. **Drums for a track you already recorded.** *"I have a 104 BPM guitar and bass track. Verse, bars 1–8: accents on beat 1 and the 'and' of 2. Full stop on bar 16. Chorus, bars 17–24: straight eighths. Write a Trado song lined up with those bars, with the kick on the accents and bar 16 left empty."*
10. **Live tweak.** *"In the open session, make the second chorus bigger: Casal chords an octave up with a wider spread, Trado's crash on every downbeat, and a 1-bar tom fill before it."*
11. **A drum kit.** *"Design a Reza kit for dusty 90s boom bap: a warm kick tuned to D, a short crisp snare with a little room, loose hats. Mix the WARM and PCM engines, validate it and tell me the peak of every voice."*
12. **A single voice.** *"Make a Reza kick voice on the WARM engine with a long sub tail, tuned to F, and save it so I can load it on any kit."*
13. **Reza on your drums.** *"For my house sketch, use Reza for the drums: pick a factory kit that fits, tune it to the song's key and leave Trado in front of it."*

14. **A drum song.** *"Write a 118 BPM Trado song in Song Mode: 4-bar intro with closed hat and rimshot, 8-bar verse with light ghost notes, 4-bar pre-chorus that builds into a one-beat stop, 8-bar chorus with a crash on bar 1, and a 4-bar outro that strips back to kick and rimshot."*
15. **A Drummer style of your own.** *"Create a Trado Drummer style with a dry snare 10 ms behind the beat, quiet sixteenth ghost notes, a minimal kick on the left of the XY pad and a busier one on the right, plus beat, half-bar and full-bar fills. Add a 4-part song to try it."*
16. **Your kit, mapped.** *"Here is a screenshot of my Drum Rack (MIDI 36 = C1). Create and validate a Trado note map for these pads, ask me if any note or channel is unclear, and stage it so I can select it under Your note maps."*

If your AI app accepts audio, you can attach a short bounce of your track to prompt 9 instead of describing it. Check the sections against the audio in your DAW afterwards.

## Tips

- **Say your DAW in the first message** and Pazo skips that question.
- **Give bar counts** for sections you care about (*8-bar intro, 16-bar verse*); otherwise Pazo picks a structure and tells you.
- **"You choose the rest"** works: Pazo decides tempo, key and sounds and lists them, so one reply can change any.
- **Reuse what you like.** Name an installed Trado song, Casal song or preset and Pazo builds around it without touching the original file.
- **Iterate live, rebuild rarely.** Once a session is open, small changes are faster over Link; ask for a rebuild only for big structural changes.
- **Small local models** do better with one task per prompt (one preset, one song).
- **Keep your session folders.** Everything under `~/Music/Pazo/` is plain files you can reopen, version or share.

## MCP tools and CLI reference

### MCP tools

| Group | Tools | Purpose |
| --- | --- | --- |
| Discovery & guides | `doctor`, `list_catalog`, `format_guide` | Check what is installed, browse installed songs, styles, kits and presets, and load format guides. |
| Keeping files | `save_to_library` | Copy a finished song, style, note map, kit, voice or synth preset to its plug-in's own folder, when you ask or accept. |
| Workspace files | `write_workspace_file`, `read_workspace_file` | Read and write session files inside `~/Music/Pazo/`. |
| Validation | `validate_asset`, `validate_audio`, `compare_preset_audio` | Validate any song, style, kit or preset; render presets and kits offline to check level and response; compare a preset with a reference WAV. |
| Trado note maps | `create_trado_note_map`, `validate_trado_note_map` | Build and check a custom kit map. |
| Vital | `create_vital_preset`, `edit_vital_preset`, `describe_vital_preset`, `list_vital_parameters` | Design, edit and inspect `.vital` presets. |
| Surge XT | `create_surge_preset`, `edit_surge_preset`, `describe_surge_preset`, `list_surge_parameters` | Design, edit and inspect `.fxp` presets. |
| Arturia (macOS, Windows) | `list_catalog`, `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset` | Discover local instruments and presets, inspect supported controls, author and export host presets. |
| MIDI `.mid` | `export_midi` | Render a Trado or Casal song to a Standard MIDI File with the plug-ins' own engine, on macOS, Windows and Linux. CLI: `pazo export-midi <song> --out <file.mid>`. |
| VST3 `.vstpreset` | `export_vstpreset`, `create_vital_preset`, `create_surge_preset`, `create_arturia_preset`, `export_arturia_preset` | Write a standard VST3 preset when you create a sound, or convert an existing Vital, Surge XT, Reza or Arturia one. |
| Audio Unit `.aupreset` (macOS) | `export_aupreset` | Convert a Vital, Surge XT, Reza, or Arturia preset into a reload-verified macOS `.aupreset` plist. |
| Live DAW editing | `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit` | Read open instances, fill or edit them, and undo. |

### Command-line interface (`pazo`)

| Command | Purpose |
| --- | --- |
| `pazo --version` | Show the installed Pazo version. |
| `pazo doctor` | Check installed products, helpers, audio validation and workspace. |
| `pazo setup [flags]` | Configure MCP clients and skills (`--dry-run`, `--clients`, `--skip-mcp`, `--surge-extra-content`, `--uninstall`). |
| `pazo validate <path>` | Validate a song, style, preset, or note map. |
| `pazo trado map create\|validate\|load` | Create a note map from structured evidence, validate it, or stage it for Trado. |
| `pazo trado song generate <source> --map <kit.xml> --out <song.tradosong>` | Validate a draft song against a note map and write the `.tradosong`. |
| `pazo au-render <vital\|surge> <preset> <out.wav>` | Render a preset to WAV on macOS (`--note`, `--vel`, `--dur`). |
| `pazo vst-preset <vital\|surge\|reza> <preset> <out.vstpreset>` | Export a preset to a `.vstpreset` (`--overwrite`). |
| `pazo au-preset <vital\|surge\|reza\|arturia> <preset> <out.aupreset>` | macOS AU: export a preset to a reload-verified `.aupreset` (`--instrument`, `--name`, `--overwrite`). |
| `pazo install-surge-content` | Download Surge XT's free Additional Content packs (`--list`, `--packs`, `--uninstall`). |
| `pazo install-skin` | Install or update the Pazo skin for Surge XT. |
| `pazo diagnostics [--out FILE]` | Build a sanitized local support ZIP with `doctor` output, versions and bounded logs. |

## Privacy, offline use and diagnostics

- **100% local execution, zero telemetry:** Pazo runs directly on your machine with no Valongo Audio account, no cloud relay, and no analytics. When you use a hosted language model, your AI client handles prompts, attachments, and tool results under its provider’s terms. For offline use, configure **LM Studio** with a local model.
- **Ephemeral live snapshots:** `read_live_session` deletes temporary snapshot files from `~/Library/Application Support/Valongo Audio/live/` immediately after reading them into session memory.
- **Bounded local logs:** Pazo writes a small, size-limited diagnostic log to `~/Library/Application Support/Valongo Audio/Pazo/Logs/pazo.log`.
- **Sanitized support bundles:** run `pazo diagnostics` to create a local ZIP. Your username, home path, and credential-like tokens are stripped automatically, and no audio, MIDI, prompts, or project paths are included. Nothing is uploaded — inspect the ZIP before attaching it to a bug report.
- **Ask your assistant for it:** the `diagnostics` MCP tool does the same without a terminal. It takes no path: the ZIP goes to your Desktop (or your home folder if there is no Desktop) and the assistant tells you where it is. Review it before sharing.
- **Pazo's own log:** the CLI and `pazo-mcp` keep a small rotating log (256 KB, two backups) in `Valongo Audio/Pazo/Logs/pazo.log` under your application-support folder. It records only the start, the command or tool name, whether it succeeded, how long it took and the type of any error. For each call to its native helpers (`pazo-link`, `pazo-midi`) it adds a line with the outcome, such as `ok`, `timeout` or `no_link`, and the exit code. It never records what you asked for, file names, paths, prompts or error messages. It stays on your machine, is included in the support ZIP (sanitized) and can be turned off by setting `PAZO_LOG=off`.

## Troubleshooting

### My MCP client does not see Pazo

1. Run `pazo setup --dry-run` to check which clients and config files Pazo detected.
2. Restart the MCP client completely (quit and reopen desktop apps such as Claude Desktop or LM Studio).
3. If your client reports `command not found` for `pazo-mcp` or `uv`, make sure `~/.local/bin` is on your `PATH`, or replace `"command": "pazo-mcp"` with the absolute path returned by `which pazo-mcp` (`where pazo-mcp` on Windows).
4. Verify Python 3.12+ is available and run `pazo doctor` in Terminal.

### Pazo says a product or synth is missing

Run `pazo doctor` and follow its fix hint. Pazo only builds with installed instruments; install the missing one (or tell Pazo to use another) and ask again.

### `bridge_unavailable` when using live DAW editing

1. Confirm Trado or Casal is open in your DAW with **Pazo Link** (Trado) or **Link** (Casal) enabled.
2. Run `pazo doctor` and check that `pazo-link` is found (the Trado & Casal installer puts it in the folder listed under [Folders by system](#folders-by-system)). You can also set `PAZO_LINK_BIN` explicitly.
3. If `doctor` reports an incompatible helper, reinstall Trado and Casal with the installer from the same release as your Pazo.
4. Make sure your MCP client is running locally on the same computer as your DAW.

### `conflict` or `conflict_reverted` on a live edit

You edited steps or settings inside the plug-in after Pazo read the session. Pazo refuses to overwrite manual DAW edits. Ask your assistant to read the live session again and re-apply only the change you want.

### A track stays silent after Pazo fills it

Check that Link is on in that Trado or Casal instance, that its MIDI reaches the instrument, and that the instrument has a preset loaded.

### Audio was not checked

`validate_audio` needs macOS and the AU versions of Vital or Surge XT: on Windows and Linux it is always unavailable. Without them Pazo still validates the files statically and says so. Listen at a low monitor level before turning it up.

### `busy` or `timeout` on a live edit

- **`busy`**: another Pazo process currently holds the live lock (`~/Library/Application Support/Valongo Audio/live/.lock`). Wait for the other command to finish and retry.
- **`timeout`**: the plug-in did not acknowledge the update in time. Some DAWs (such as Fender Studio Pro 8) only process effect plug-ins while the transport is running — start playback or check that the plug-in's track is active and not frozen/disabled.

### Generated patterns trigger the wrong pads or no sound

1. Check that **Settings → MIDI OUT → Note map** in Trado matches the drum instrument preset you actually loaded.
2. Check octave numbering (**MIDI 36 = C1** in Trado; some samplers display MIDI 36 as C2) and the output MIDI channel.
3. For DAW MIDI routing, audio/MIDI activity lights, and mute/solo checks, see [Trado User Guide — Troubleshooting](https://valongoaudio.com/docs/trado/#troubleshooting).
