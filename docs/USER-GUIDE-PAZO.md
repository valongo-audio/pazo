# Pazo User Guide

Pazo is the AI creative companion for the Valongo Audio suite. It runs on your computer as an MCP server (`pazo-mcp`) and a command-line tool (`pazo`), so the AI assistant you already use — cloud or 100% local — can write music and sounds for your instruments: drum songs and Drummer styles for **Trado**, drum kits and voices for **Reza**, chords, basslines, arpeggios and melodies for **Casal**, original presets for **Vital** and **Surge XT**, and complete multi-track sessions pushed live into your open DAW template.

Pazo creates native, editable instrument files and can work on the session already open in your DAW. You stay in control of every step, note and knob. When you want MIDI files, Pazo exports them from the plug-ins' own engines. Optional independent DAW MCP servers extend the creative conversation to track setup, routing, exposed plug-in controls and mixing.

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
- [Optional DAW MCP integrations](#optional-third-party-daw-mcp-servers-alpha)
- [Preset export formats](#preset-export-formats)
- [Arturia tools (alpha)](#arturia-tools-alpha)
- [MIDI files](#midi-files)
- [Example prompts](#example-prompts)
- [Tips](#tips)
- [MCP tools and CLI reference](#mcp-tools-and-cli-reference)
- [Privacy, offline use and diagnostics](#privacy-offline-use-and-diagnostics)
- [Troubleshooting](#troubleshooting)

## What Pazo can do

| Ask for… | Pazo writes | You open it in |
| --- | --- | --- |
| A complete track or sketch | A session with drums, bass, chords, arp, lead and pad, pushed live into your template (alpha project export on request) | Any DAW with the 6-track template |
| A drum song or groove | `.tradosong` with Song Mode parts and embedded Drummer styles | Trado |
| A reusable drum feel | `.style` for Trado's Drummer | Trado → Drummer |
| A drum kit or a single voice | `.rezakit` or `.rezavoice` on any of Reza's five engines, validated and level-checked | Reza → kit browser or voice menu |
| A kit mapping | XML note map from a screenshot or pad table | Trado → Settings → Note map |
| Chords, bass, arps, melodies | `.casalsong` with shared progression, voicings, strums and styles | Casal |
| A synth sound | Original `.vital` or `.fxp` preset, level-checked | Vital or Surge XT |
| A change to what's playing | A live edit of the open Trado or Casal instance | Your running DAW |
| MIDI files | `song.mid` plus one file per track and part | Any DAW or tool |

Pazo builds only with what you have installed. It checks your instruments first and tells you what is missing instead of writing files you cannot play.

## Requirements and install

Pazo runs locally on your Mac (Python 3.12+), next to Trado, Casal and Reza. The Python package also installs on Linux and Windows to write and validate files, but hearing sessions and editing them live needs macOS and:

- **Trado and Casal**, installed with the signed macOS installer (see [Trado User Guide — macOS and DAW setup](https://valongoaudio.com/docs/trado/#macos-and-daw-setup)). The installer also places the local `pazo-link` and `pazo-midi` helpers in `/Library/Application Support/Valongo Audio/bin/`.
- **Reza** (optional), in the same installer, to hear and use the kits and voices Pazo writes. Reza's Audio Unit also lets Pazo check them offline.
- **Vital** and/or **Surge XT** (both free) for synth tracks and presets.
- **A drum instrument** of your choice for Trado (Logic Drum Kit Designer, BFD, Groove Agent, a Drum Rack or any kit with a note map).

Install or update Trado, Casal and Pazo together, from the same release.

### Option 1: macOS all-in-one installer (recommended)

The signed macOS `.pkg` installer installs **Trado**, **Casal**, `pazo-link`, `pazo-midi`, and Casal's factory Vital presets — and includes **Pazo** as a selectable option (checked by default):

1. Download and run the signed macOS `.pkg` installer from [Valongo Audio](https://valongoaudio.com/casal/#get-casal).
2. The installer lists every component. Leave **Pazo — AI assistant (optional)** checked, or untick it if you only want the plug-ins.
3. The installer downloads `uv` if it is not already installed, installs Pazo with Python 3.12, and runs `pazo setup` for your detected AI apps.
4. Restart your AI app and ask it to run `doctor`.

If your Mac is offline during installation, Trado and Casal still install normally. Once you are online (or if you install a new AI app later), run:

```sh
bash "/Library/Application Support/Valongo Audio/pazo/install-pazo.sh"
```

The installer writes Pazo's setup log to `~/Library/Logs/Valongo Audio/pazo-install.log`.

### Option 2: Manual install (macOS, Linux, Windows)

Prefer installing from Terminal (or on Linux/Windows)? Follow the two steps below.

#### 1. Install `uv`

`uv` manages Python 3.12 and installs `pazo` in an isolated environment:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Or with Homebrew on macOS:

```sh
brew install uv
```

#### 2. Install Pazo and register it with your AI apps

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.14/pazo-1.0.0b14-py3-none-any.whl"
pazo setup --profile full
```

Setup registers the local MCP server in every AI app it detects and links Pazo's skills (the instructions your assistant follows for each instrument).

**Profiles:**

| Profile | What it gives your assistant | Use it when |
| --- | --- | --- |
| `full` | The whole suite: sessions, Trado, Casal, Vital, Surge XT, live editing, MIDI export. | You want everything (recommended). |
| `trado` | Drums only: Trado songs, styles, note maps and live editing (15 tools). | You only use Trado and want a smaller toolset for a small local model. |

Prefer installing from a local Git checkout?

```sh
git clone --branch v1.0.0-beta.14 https://github.com/valongo-audio/pazo.git
cd pazo
./install.sh --profile full
```

### Managing your installation

`pazo setup` is idempotent and safe to re-run at any time.

| Command | Effect |
| --- | --- |
| `pazo setup --profile full --dry-run` | Preview every config and skill change without writing anything. |
| `pazo setup --profile full --clients claude-desktop,cursor` | Configure only specific clients instead of auto-detecting. |
| `pazo setup --profile full --skip-mcp` | Link skills only without modifying MCP config files. |
| `pazo setup --profile full --surge-extra-content` | Also download Surge XT's free Additional Content packs (extra wavetables). |
| `pazo setup --uninstall` | Remove Pazo's skill links, `pazo-mcp` entries and the Pazo Surge XT skin (leaves third-party DAW MCPs untouched). |

To switch profile, run `pazo setup` again with the other `--profile`. To upgrade, use the wheel URL from the [new release](https://github.com/valongo-audio/pazo/releases) with `uv tool install --force`, then rerun `pazo setup`.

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

Restart or reconnect your client after running `pazo setup` so it loads the new MCP server entry.

### Manual configuration for other clients

Any local client that supports standard `stdio` MCP servers (such as Raycast, Goose, Windsurf, or Cherry Studio) works with `pazo-mcp`.

**JSON** (`mcpServers` format):

```json
{
  "mcpServers": {
    "pazo": {
      "command": "pazo-mcp",
      "args": ["--profile", "full"]
    }
  }
}
```

**TOML** (Codex-style config):

```toml
[mcp_servers.pazo]
command = "pazo-mcp"
args = ["--profile", "full"]
```

Use `"trado"` instead of `"full"` for the drums-only profile. If a desktop client does not inherit your shell `PATH`, point `command` to the full path returned by `which pazo-mcp` (typically `~/.local/bin/pazo-mcp`).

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
- **`pazo-midi`**: the helper that checks songs with the plug-ins' own engines and exports MIDI.
- **Format compatibility**: the song and preset formats Pazo writes.

### Workspace folder (`PAZO_WORKSPACE_DIR`)

Pazo's workspace file tools (`write_workspace_file`, `read_workspace_file`) are sandboxed to `~/Music/Pazo/` so chat-only clients can create files safely without terminal access. Each session gets its own folder:

```text
~/Music/Pazo/<session-name>/
├── session.pazo.json        # the session description
├── *.tradosong, *.casalsong   # only the ones written for this session
└── presets/                 # custom .vital / .fxp
```

To use a different folder, set `PAZO_WORKSPACE_DIR` to the same directory in both your terminal and your MCP client's environment.

## How a Pazo session works

Ask for a track the way you would brief a producer: genre or mood, tempo, length, which instruments, what you want to hear. In clients that support skills you can start with `/pazo`; otherwise just ask.

1. **Check.** Pazo runs `doctor` and looks at your installed songs, styles, kits and presets — and at your earlier Pazo sessions, so it does not repeat the same grooves, progressions and sounds.
2. **One question round.** It asks, in a single message, only what it cannot decide: your DAW if you did not say, style if you gave none, and any limit your request hits (for example a tempo change mid-song). Each question comes with a recommended answer, and Pazo lists its own picks (tempo, key, length, sound choices) so one reply can change any of them.
3. **Plan.** Title, tempo, meter, key and sections with exact bar counts. Trado and Casal get the same parts with the same lengths, so Song Mode stays in step.
4. **Write.** Drums, harmony, presets and kits — reusing installed assets for supporting roles and writing new ones for the hero sounds — each one validated, and presets rendered offline to check their level.
5. **Apply.** Push the session live into your open 6-track template (or build an alpha project file if you asked for one).
6. **Report.** What each track is, where it came from (catalog or new), total bars and length, the measured preset levels (or "audio not checked"), and every decision and limit.

Pazo cannot hear. It reports measurements, never how something sounds: the listening verdict is yours.

## Full sessions in your DAW

Pazo fills your **6-track live template** over Pazo Link, keeping Trado and Casal live and editable inside any DAW — no flattened MIDI clips. Alpha direct project-file export (`.dawproject`, `.rpp`, `.mdproject`) also remains available on request via `pazo build` or MCP.

### The 6-track live template (any DAW)

For **Logic Pro**, **Ableton Live**, **Bitwig Studio**, **REAPER**, **Cubase**, **Fender Studio Pro**, **UA LUNA**, **MorningDAW**, and any other host, wire MIDI routing once and save it as a DAW template. After that, Pazo fills the whole session live in one step.

| Track | Driver | Instrument |
| --- | --- | --- |
| `Drums` | Trado (`Trado MIDI` AU in Logic) | Your drum instrument (or Reza) |
| `Bass` | Casal (`Casal MIDI` AU in Logic) | Vital or Surge XT |
| `Chords` | Casal (`Casal MIDI` AU in Logic) | Vital or Surge XT |
| `Arp` | Casal (`Casal MIDI` AU in Logic) | Vital or Surge XT |
| `Lead` | Casal (`Casal MIDI` AU in Logic) | Vital or Surge XT |
| `Pad` | Casal (`Casal MIDI` AU in Logic) | Vital or Surge XT |

#### One-time template setup

1. Create six tracks with the exact names above (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) so `pazo-link` pairs every track deterministically.
2. Wire each driver's MIDI into its instrument (see the DAW setup sections in the [Trado](https://valongoaudio.com/docs/trado/#macos-and-daw-setup) and [Casal](https://valongoaudio.com/docs/casal/) guides):
   - **Logic Pro:** Load **AU MIDI FX → Valongo Audio → Trado MIDI** / **Casal MIDI** in the MIDI FX slot above each Software Instrument. No extra routing needed.
   - **Ableton Live:** Pair each driver track with its target instrument track via **MIDI From** (Post FX) and set **Monitor** to **In**.
   - **Bitwig Studio, REAPER & MorningDAW:** Place `Trado` / `Casal` (VST3) directly before the instrument on the same track — MIDI flows sequentially.
   - **Cubase & Fender Studio Pro:** Insert `Trado` / `Casal` (VST3) on each track and set the track's MIDI Input to that plug-in's MIDI output.
3. Turn on **Pazo Link** in Trado and **Link** in Casal, verify each track triggers its instrument, and **Save as Template**. You can mix Vital on some tracks and Surge XT on others.

#### Daily workflow

1. Open your saved 6-track template and ask Pazo for a session (or run `pazo link init ~/Music/Pazo/<session>/session.pazo.json`).
2. Pazo pushes every active part in one atomic step (`init_live_session`), automatically silences any unused slots so notes from a previous song never linger, and writes the session's presets under `Pazo/`.
3. Follow the short checklist Pazo prints: set the DAW transport **BPM** (and meter if not 4/4), pick each `Pazo/<Title> · <Track>` preset in its synth, and load the drum kit if asked.
4. Press play and keep editing live in chat. Need a seventh track? Duplicate any Casal + synth track, rename it (`Pluck`, `FX`…), and ask Pazo to fill it.

<span id="experimental-project-file-export-on-request"></span>

### Alpha project-file export (on request)

If you explicitly ask for a standalone project file instead of filling an open template, Pazo can still compile `session.pazo.json` via `pazo build <session.pazo.json> -o <file> --daw <daw>` (or the corresponding MCP builder) for **Bitwig Studio** (`.dawproject`), **REAPER** (`.rpp`), **MorningDAW** (`.mdproject`, linear or optional `--layout scenes`), or **Cubase / Fender Studio Pro** (`.dawproject`, requires selecting each track's MIDI Input once after import). Generated project files store a single static tempo and meter and are available in alpha; for day-to-day work, the 6-track live template is recommended.

### Iterating live

- **For tweaks while listening** (busier hi-hats, octave up on the chorus, a new fill, a different chord voicing): use **Pazo Link** live editing — changes land on the next part boundary without closing your project.
- **For larger changes** to a live session, ask Pazo to update the relevant tracks and parts. If you use an alpha project file, Pazo never silently overwrites an open file — save any manual DAW tweaks before reopening a rebuilt project.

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

Trado includes factory note maps for General MIDI, Logic Drum Kit Designer, BFD, Groove Agent, MODO DRUM, MY DRUM CORE, Tekno, Drumazon 2 / TR-909 and TR-808.

If you use Ableton Drum Rack, Native Instruments Battery, Kontakt, or any custom kit:

1. Load the actual kit preset in your DAW and check the pad note assignments (take a screenshot of the pads, export its keymap, or verify numeric note numbers with a MIDI monitor). Trado labels **MIDI note 36 as C1** and **note 60 as C3**.
2. Share the screenshot or pad table with your assistant and ask it to create, validate, and stage a Trado XML note map.
3. Pazo asks if any pad note or MIDI channel is ambiguous instead of guessing, validates the map, and stages it into Trado's user note maps folder (`~/Library/Application Support/Valongo Audio/Trado/NoteMaps/`).
4. In Trado, select it under **Settings → MIDI OUT → Note map → Your note maps**.

See [Trado User Guide — Note maps](https://valongoaudio.com/docs/trado/#note-maps) for manual editing and role assignment inside Trado. For a detailed step-by-step walkthrough of mapping a custom kit and checking every pad, see [TRADO-MACOS-WALKTHROUGH.md](https://github.com/valongo-audio/pazo/blob/main/docs/TRADO-MACOS-WALKTHROUGH.md).

## Drum sounds with Reza

**Reza** is the suite's drum synthesizer: 16 voices on five engines (`CLUB`, `WARM`, `PCM`, `SNAP` and `REZA`). Pazo can design a whole kit (`.rezakit`) or a single voice (`.rezavoice`), check it against Reza's format and, when Reza's Audio Unit is installed, render it offline to measure peak, level per voice and headroom. It reports numbers only: whether it sounds right is your call.

- **A kit for a session.** When you ask for synthesized drums in a full track, Pazo can put Reza on the Drums track after Trado, write or pick the kit and tune it to the song's key, so the kick lands on the tonic and the rest stays put.
- **A kit or a voice on its own.** Pazo saves the file in `~/Library/Application Support/Valongo Audio/Reza/Kits/` or `…/Reza/Voices/`. Load a kit from Reza's kit browser (the **USER** filter, or **Open Kits Folder…**) and a voice from the voice-preset button of any voice. Both reach you validated: Reza rejects a file with anything wrong whole, without touching your kit.
- **Live.** With Link on, Pazo reads the kit open in a Reza instance and sends changes to it without cutting the audio. Every change is one undo step labelled `Pazo`, and Reza refuses a patch if you touched something while Pazo was preparing it.
- **Reuse before creating.** Pazo browses the factory and user kits first (`list_catalog`) and only writes a new one when nothing fits what you asked for.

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

Pazo sees the factory styles of Trado and Casal, which their installer copies to `/Library/Application Support/Valongo Audio/{Trado,Casal}/Styles/`, and your own, and it reuses one that fits before writing a new one. Ask it to keep a style for good ("save that bass style") and it adds it to `~/Library/Application Support/Valongo Audio/{Trado,Casal}/Styles/<genre>/`. It never overwrites a style. In Trado press **Reload** in the style browser to see it; Casal lists it in a new instance.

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
- Basic clean-up: mono low end on basses, high-pass on poly sounds, controlled FX tails, and a resting level inside Pazo's target window.

**Validation.** On macOS with the AU versions installed, Pazo renders every preset offline and checks level, peaks, low-end mono, velocity and CC response; a preset that is only too loud or too quiet can be corrected automatically. If rendering is not available (or on Linux and Windows), Pazo says that only the static checks ran.

**Where they go:** Vital's user presets (`~/Music/Vital/User/Presets/Pazo/<Role>/`), Surge XT's user patches, or the session's `presets/` folder.

**Quick mode.** Say *quick*, *fast* or *no validation* for a single preset: Pazo asks nothing, states its assumptions, stays inside safe level limits and skips the render. Never used inside a full session.

**Vital or Surge XT?** Pazo uses the synth you ask for. If you do not choose, it picks the one that suits each sound best among those installed (for example Surge XT's string model for a plucked sound) and tells you why.

## Live DAW editing with Pazo Link

Pazo Link lets your assistant read and edit open **Trado** and **Casal** instances while your DAW keeps running — no exporting, saving or reloading.

1. Turn on **Settings → SONG → Pazo Link** in Trado and **Link** in Casal.
2. Ask your assistant to read the live session (`read_live_session`). It sees every open instance, including unsaved tweaks. If several are open, tell it which track you mean.
3. Ask for surgical changes: *ghost notes on the snare in part 2*, *make the chorus arp busier*, *push the bass up an octave in the drop*, *add a bridge after part 4*. Pazo edits only what you name, in every instance at once.
4. Listen. Edits to the part that is playing are **queued** until its next boundary, so the music never glitches.
5. Undo in one step with `revert_live_edit`, or with **Cmd-Z** in the plug-in. Save your DAW project or song preset to keep the result.

**Recipes and styles live.** Change a part's style or XY position and the plug-in regenerates that part; add or replace a style in the open song. Trado's locked rows are kept; Casal asks you to unlock locked steps first.

**Manual-edit protection.** If you change something by hand after Pazo read the session, Pazo refuses to overwrite it (`conflict`) and reads a fresh snapshot first.

**Working with your DAW.** Pazo Link communicates directly with compatible Valongo Audio plug-ins. For host-level actions such as setting tempo, inserting plug-ins and transport control, use your DAW or connect an independent DAW MCP that exposes those actions. Pazo provides setup steps for the actions you perform manually. By default, load new synth presets through your instrument or host's preset controls.

<span id="optional-third-party-daw-mcp-servers-experimental"></span>

### Optional third-party DAW MCP servers (alpha)

Pazo Link handles Trado, Casal and Reza. An optional DAW MCP connected to the same AI client can manage tracks, plug-in routing, exposed synth and mixer parameters, and metering according to its available tools. Follow each project's own installation and connection documentation. Pazo setup manages Pazo only; existing external MCP installations and client entries remain intact.

Examples of independent integrations:

- **REAPER:** [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp) (TwelveTake Studios LLC).
- **Ableton Live:** [AbletonMCP](https://github.com/ahujasid/ableton-mcp) (Siddharth Ahuja).
- **Bitwig Studio:** [wigai-full](https://github.com/glassdimly/wigai-full) (glassdimly, fork of fabb's archived WigAI).

See [DAW-MCPS.md](DAW-MCPS.md) for the general live workflow.

## Preset export formats

Pazo supports native instrument files and standard host preset formats, so you can keep sounds alongside your projects and load them through compatible DAW preset workflows.

### Exporting `.vstpreset` files for VST3 hosts

For a prepared Pazo session, ask your assistant to export its standard VST3 presets. Use the MCP tool `init_live_session` with `sync_vstpresets: true`, or run:

```sh
pazo link init session.pazo.json --vstpresets
```

This opt-in path prepares standard presets for supported installed VST3 plug-ins (Trado, Casal, Reza, Vital and Surge XT where the required vendor and plug-in metadata is available). Look in `~/Library/Audio/Presets/<Vendor>/<Plugin>/Pazo/` on macOS, or use the file path returned by Pazo. If a plug-in lacks the required metadata, Pazo reports that the standard export was skipped and provides the native preset when available. Use the appropriate host-specific loading workflow below.

<span id="exporting-aupreset-files-for-macos-audio-unit-hosts-experimental"></span>

### Exporting `.aupreset` files for macOS Audio Unit hosts (alpha)

> **Alpha (macOS AU only):** `export_aupreset` (MCP) and `pazo au-preset` (CLI) convert Vital (`.vital`), Surge XT (`.fxp`), Reza (`.rezakit` / `.rezavoice`), or Arturia presets into reload-verified Apple `.aupreset` XML plists using each plug-in's installed Audio Unit. Isolated AU reload verifies the plist structure, not DAW playback or listening acceptance.

```sh
pazo au-preset vital warm-bass.vital "Warm Bass.aupreset"
pazo au-preset surge glass-pad.fxp "Glass Pad.aupreset"
pazo au-preset reza reza-signature.rezakit "Reza Sig.aupreset"
```

Pazo reports the recommended AU preset directory as `preset_folder_hint` (normally `~/Library/Audio/Presets/<Vendor>/<Plugin>/`). Keep the plug-in installed in the same format as the preset, and use your host's own loading workflow.

### Loading presets in your DAW

Host support for preset formats and controls varies. The following workflows are based on the DAW vendors' documentation. Loading Pazo-generated presets in each host is part of the Alpha compatibility testing.

| DAW | Format and loading workflow |
| --- | --- |
| **Logic Pro** | **AU**: in the plug-in window, use the Settings menu and **Load Setting** to select the file. The focused plug-in slot also exposes settings in the Browser. [Apple guide](https://support.apple.com/en-mo/guide/logicpro/lgcp4dcb0092/mac) |
| **Ableton Live 12** | **AU**: place the file in the AU preset directory for that vendor and plug-in, then expand the plug-in in Live's Browser. **VST3**: Live stores these presets as `.vstpreset` files in its User Library, accessible from the Browser or the plug-in's subfolder. [Plug-in presets](https://www.ableton.com/en/live-manual/12/using-plug-ins/#plug-in-presets) · [AU preset handling](https://help.ableton.com/hc/en-us/articles/209775145-AU-preset-handling) |
| **Bitwig Studio** | **VST3**: use the **Plug-in Presets** source in the Browser, which supports VSTPRESET files. [Bitwig Browser guide](https://www.bitwig.com/userguide/latest/browsers/) |
| **Cubase** | **VST3**: open the instrument's Preset Browser and choose **Load Preset**, then select the preset. The standard macOS preset directory is `~/Library/Audio/Presets/<Vendor>/<Plugin>/`. [Loading presets](https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/vst_instruments/vst_instruments_loading_vst_presets_t.html) · [Preset folders](https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/audio_effects/audio_effects_effect_presets_c.html) |
| **REAPER** | **VST3**: open the plug-in's preset menu and choose **Import VST3 preset (.vstpreset)**. REAPER's scripting API also accepts a full VST3 preset file path. **AU**: the exact Pazo preset import workflow is pending host testing. [REAPER User Guide](https://dlx.reaper.fm/userguide/ReaperUserGuide773.pdf#page=199) · [ReaScript API](https://www.reaper.fm/sdk/reascript/reascripthelp.html#TrackFX_SetPreset) |
| **Fender Studio Pro** | The plug-in's Preset Menu includes **Load Preset File** and **Import Preset**. Direct import of Pazo-generated AU and VST3 files through these controls remains in Alpha testing. [Studio Pro manual](https://fenderstudiopromanual.fender.com/en/Content/Mixing_Topics/Effects_Signal_Routing.htm) |
| **Universal Audio LUNA** | The host's Presets Browser is opened from the plug-in title bar or the insert menu. LUNA supports Audio Units on macOS and VST3. Portable preset-file loading from Pazo remains in Alpha testing. [LUNA plug-in guide](https://help.uaudio.com/hc/en-us/articles/34498519722132-Using-Insert-Plug-Ins) |

## Arturia tools (alpha)

Pazo's alpha Arturia integration on macOS lets you explore installed Arturia instruments, inspect local preset metadata, design new presets for supported synths, and export selected local presets to standard `.vstpreset` or `.aupreset` files. Preset authoring adapters in beta 14 cover Mini V4, Jun-6 V, Prophet-5 V, MiniFreak V, Jup-8 V4, OP-Xa V, CS-80 V4, KORG MS-20 V, Acid V and SEM V3. Compatibility depends on the installed instrument version.

- `list_catalog` with `arturia_instruments` or `arturia_presets` discovers installed instruments and local preset metadata.
- `list_arturia_parameters` lists the controls and MIDI CC mappings available for supported authoring instruments.
- `create_arturia_preset` creates a sound from the installed instrument's init template or refines a prior Pazo-created preset.
- `describe_arturia_preset` inspects supported preset files.
- `export_arturia_preset` exports a selected local catalog preset, preserving its original metadata.

Try asking, “List my installed Arturia instruments and design a warm bass preset for a supported synth. Save it as a VST3 preset.” For Arturia you need the relevant installed and licensed instrument. Tool checks run in isolated plug-in instances; host and Arturia browser loading compatibility is still under evaluation. Load the result in your DAW using its preset controls.

## MIDI files

Trado and Casal export `.mid` themselves (drag the **.mid** handle into your DAW). When you want files from a whole session without opening a DAW, ask Pazo for MIDI files: it writes `midi/song.mid` plus one file per track and per part, using the plug-ins' own engines through `pazo-midi`, so the notes match what Trado and Casal play.

### Prompts that use a DAW integration

With your chosen DAW MCP connected alongside Pazo, try these workflows. Available actions depend on the server and your DAW.

- *“Build my 6-track template in REAPER with Trado, Casal and Vital, then fill it with a 112 BPM indie pop verse and chorus.”*
- *“List the FX parameters on the Bass track in REAPER, then lower the filter cutoff slightly and add a touch of resonance.”*
- *“Add a sidechain in REAPER so the bass ducks under the kick.”*
- *“Read the configured parameters on the Chords synth in Ableton and open the filter cutoff slightly.”*
- *“Read the current device parameters on my selected Lead synth in Bitwig and soften the attack.”*

## Example prompts

Adapt these freely; Pazo asks only for what is missing.

1. **A full track.** *"Make a 3-minute melodic techno track at 124 BPM in A minor for Bitwig: drums, rolling bass, stab chords, an arp and a wide pad. Build up in the first minute and leave a 2-bar break before the drop."*
2. **A sketch in your template.** *"I have the 6-track template open in Logic. Fill it with a 6-part lo-fi hip-hop sketch at 82 BPM, dusty swung drums, jazzy seventh chords and a soft Rhodes-like pad. Leave Arp empty."*
3. **Bass for your drums.** *"Read my live Trado session and write a Casal bassline in E minor that follows the same parts and bar counts, locked to the kick in the verses and walking in the chorus."*
4. **A progression with character.** *"Write a 4-part Casal song in D♭ major for a neo-soul ballad: open voicings, slow rake strums, passing chords into each turnaround, and a counter-melody only in the last part."*
5. **A custom Casal style.** *"Create a Casal arp style for 1990s trance: 16th-note gates that get busier towards the top of the XY pad, octave jumps, three Reroll variants."*
6. **A Vital preset.** *"Design a Vital bass for deep house at 122 BPM: round, rubbery, slightly detuned, short decay. CC 1 should open the filter and add drive; CC 74 adds a little room."*
7. **Presets for a song.** *"Make one Surge XT preset per track of `night-drive.casalsong`, all from the same analog-synth family but clearly different from each other, and check their levels."*
8. **From a reference.** *"Here's `pluck.wav`. Make a Vital pluck with the same brightness and decay, not a copy, and tell me how close it measures."*
9. **Drums for a track you already recorded.** *"I have a 104 BPM guitar and bass track. Verse, bars 1–8: accents on beat 1 and the 'and' of 2. Full stop on bar 16. Chorus, bars 17–24: straight eighths. Write a Trado song lined up with those bars, with the kick on the accents and bar 16 left empty."*
10. **Live tweak.** *"In the open session, make the second chorus bigger: Casal chords an octave up with a wider spread, Trado's crash on every downbeat, and a 1-bar tom fill before it."*
11. **MIDI export.** *"Export this session as MIDI files, one per track and part."*
12. **A drum kit.** *"Design a Reza kit for dusty 90s boom bap: a warm kick tuned to D, a short crisp snare with a little room, loose hats. Mix the WARM and PCM engines, validate it and tell me the peak of every voice."*
13. **A single voice.** *"Make a Reza kick voice on the WARM engine with a long sub tail, tuned to F, and save it so I can load it on any kit."*
14. **Reza on your drums.** *"For my house sketch, use Reza for the drums: pick a factory kit that fits, tune it to the song's key and leave Trado in front of it."*

15. **A drum song.** *"Write a 118 BPM Trado song in Song Mode: 4-bar intro with closed hat and rimshot, 8-bar verse with light ghost notes, 4-bar pre-chorus that builds into a one-beat stop, 8-bar chorus with a crash on bar 1, and a 4-bar outro that strips back to kick and rimshot."*
16. **A Drummer style of your own.** *"Create a Trado Drummer style with a dry snare 10 ms behind the beat, quiet sixteenth ghost notes, a minimal kick on the left of the XY pad and a busier one on the right, plus beat, half-bar and full-bar fills. Add a 4-part song to try it."*
17. **Your kit, mapped.** *"Here is a screenshot of my Drum Rack (MIDI 36 = C1). Create and validate a Trado note map for these pads, ask me if any note or channel is unclear, and stage it so I can select it under Your note maps."*

If your AI app accepts audio, you can attach a short bounce of your track to prompt 9 instead of describing it. Check the sections against the audio in your DAW afterwards.

## Tips

- **Say your DAW in the first message** and Pazo skips that question.
- **Give bar counts** for sections you care about (*8-bar intro, 16-bar verse*); otherwise Pazo picks a structure and tells you.
- **"You choose the rest"** works: Pazo decides tempo, key and sounds and lists them, so one reply can change any.
- **Reuse what you like.** Name an installed Trado song, Casal song or preset and Pazo builds around it without touching the original file.
- **Variety is tracked.** Pazo remembers what earlier sessions used and avoids repeating the same groove, progression or synth architecture — ask for *the same as last time* if you want that.
- **Iterate live, rebuild rarely.** Once a session is open, small changes are faster over Link; ask for a rebuild only for big structural changes.
- **Small local models** do better with the `trado` profile or with one task per prompt (one preset, one song).
- **Keep your session folders.** Everything under `~/Music/Pazo/` is plain files you can reopen, version or share.

## MCP tools and CLI reference

### MCP tools (`--profile full`)

| Group | Tools | Purpose |
| --- | --- | --- |
| Discovery & guides | `doctor`, `list_catalog`, `select_synth`, `format_guide` | Check what is installed, browse installed songs, styles, kits, presets and earlier sessions, rank installed synths for a role/sound, and load format guides. |
| Keeping styles | `save_style` | Add a Trado or Casal style to your own styles, when you ask. Never overwrites. |
| Workspace files | `write_workspace_file`, `read_workspace_file` | Read and write session files inside `~/Music/Pazo/`. |
| Validation | `validate_asset`, `validate_audio`, `compare_preset_audio` | Validate any song, style, kit, preset or project; render presets and kits offline to check level and response; compare a preset with a reference WAV. |
| Trado note maps | `create_trado_note_map`, `validate_trado_note_map`, `load_trado_note_map` | Build, check and stage a custom kit map. |
| Vital | `create_vital_preset`, `edit_vital_preset`, `describe_vital_preset`, `list_vital_parameters` | Design, edit and inspect `.vital` presets. |
| Surge XT | `create_surge_preset`, `edit_surge_preset`, `describe_surge_preset`, `list_surge_parameters` | Design, edit and inspect `.fxp` presets. |
| Arturia (alpha, macOS) | `list_catalog`, `list_arturia_parameters`, `create_arturia_preset`, `describe_arturia_preset`, `export_arturia_preset` | Discover local instruments and presets, inspect supported controls, author and export host presets. |
| VST3 `.vstpreset` | `init_live_session` with `sync_vstpresets: true` | Prepare standard VST3 presets for compatible installed plug-ins. |
| Audio Unit `.aupreset` (alpha, macOS) | `export_aupreset` | Convert a Vital, Surge XT, Reza, or Arturia preset into a reload-verified macOS `.aupreset` plist. |
| Projects & MIDI | `build_session_bundle`, `build_dawproject`, `build_reaper_project`, `build_morningdaw_project` | Export MIDI files (`build_session_bundle`), or build alpha project files (`.dawproject`, `.rpp`, `.mdproject`) on request. |
| Live DAW editing | `init_live_session`, `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit` | Fill an open template, read open instances, apply edits and undo them. |

### MCP tools (`--profile trado`)

The `trado` profile exposes 15 tools: `doctor`, `list_catalog`, `save_style`, `format_guide`, `write_workspace_file`, `read_workspace_file`, `generate_trado_song`, `validate_asset`, the three note-map tools, and `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit`, all limited to Trado.

### Command-line interface (`pazo`)

| Command | Purpose |
| --- | --- |
| `pazo --version` | Show the installed Pazo version. |
| `pazo doctor` | Check installed products, helpers, audio validation and workspace (`pazo --profile trado doctor` for Trado only). |
| `pazo setup --profile full [flags]` | Configure MCP clients and skills (`--dry-run`, `--clients`, `--skip-mcp`, `--surge-extra-content`, `--uninstall`). |
| `pazo validate <path>` | Validate a session, song, style, preset, note map or project. |
| `pazo build <session.pazo.json> -o <file>` | Alpha: compile a session into `.dawproject`, `.rpp` or `.mdproject` (`--daw bitwig\|reaper\|morningdaw\|cubase\|studiopro`, `--layout scenes` for MorningDAW). |
| `pazo bundle <session.pazo.json> --midi [--out DIR]` | Export the session's MIDI files without a DAW. |
| `pazo link init <session.pazo.json> [--vstpresets]` | Fill your open 6-track template over Link and optionally export standard VST3 presets. |
| `pazo trado map create\|validate\|load` | Create a note map from structured evidence, validate it, or stage it for Trado. |
| `pazo trado song generate <source> --map <kit.xml> --out <song.tradosong>` | Validate a draft song against a note map and write the `.tradosong`. |
| `pazo au-render <vital\|surge> <preset> <out.wav>` | Render a preset to WAV on macOS (`--note`, `--vel`, `--dur`). |
| `pazo au-preset <vital\|surge\|reza\|arturia> <preset> <out.aupreset>` | Alpha (macOS AU): export a preset to a reload-verified `.aupreset` (`--instrument`, `--name`, `--overwrite`). |
| `pazo install-surge-content` | Download Surge XT's free Additional Content packs (`--list`, `--packs`, `--uninstall`). |
| `pazo install-skin` | Install or update the Pazo skin for Surge XT. |
| `pazo diagnostics [--profile full\|trado] [--out FILE]` | Build a sanitized local support ZIP with `doctor` output, versions and bounded logs. |

## Privacy, offline use and diagnostics

- **100% local execution, zero telemetry:** Pazo runs directly on your machine with no Valongo Audio account, no cloud relay, and no analytics. When you use a hosted language model, your AI client handles prompts, attachments, and tool results under its provider’s terms. For offline use, configure **LM Studio** with a local model.
- **Ephemeral live snapshots:** `read_live_session` deletes temporary snapshot files from `~/Library/Application Support/Valongo Audio/live/` immediately after reading them into session memory.
- **Bounded local logs:** Pazo writes a small, size-limited diagnostic log to `~/Library/Application Support/Valongo Audio/Pazo/Logs/pazo.log`.
- **Sanitized support bundles:** run `pazo diagnostics` to create a local ZIP. Your username, home path, and credential-like tokens are stripped automatically, and no audio, MIDI, prompts, or project paths are included. Nothing is uploaded — inspect the ZIP before attaching it to a bug report.

## Troubleshooting

### My MCP client does not see Pazo

1. Run `pazo setup --profile full --dry-run` to check which clients and config files Pazo detected.
2. Restart the MCP client completely (quit and reopen desktop apps such as Claude Desktop or LM Studio).
3. If your client reports `command not found` for `pazo-mcp` or `uv`, make sure `~/.local/bin` is on your `PATH`, or replace `"command": "pazo-mcp"` with the absolute path returned by `which pazo-mcp`.
4. Verify Python 3.12+ is available and run `pazo doctor` in Terminal.

### Pazo says a product or synth is missing

Run `pazo doctor` and follow its fix hint. Pazo only builds with installed instruments; install the missing one (or tell Pazo to use another) and ask again.

### `bridge_unavailable` when using live DAW editing

1. Confirm Trado or Casal is open in your DAW with **Pazo Link** (Trado) or **Link** (Casal) enabled.
2. Run `pazo doctor` and check that `pazo-link` is found at `/Library/Application Support/Valongo Audio/bin/pazo-link` (installed by the Trado + Casal installer). You can also set `PAZO_LINK_BIN` explicitly.
3. If `doctor` reports an incompatible helper, reinstall Trado and Casal with the installer from the same release as your Pazo.
4. Make sure your MCP client is running locally on the same Mac as your DAW.

### `conflict` or `conflict_reverted` on a live edit

You edited steps or settings inside the plug-in after Pazo read the session. Pazo refuses to overwrite manual DAW edits. Ask your assistant to read the live session again and re-apply only the change you want.

### A template track stays silent after `init_live_session`

Check that the track names match the template (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`), that Link is on in each Trado and Casal instance, and that each driver's MIDI reaches its instrument. Pazo lists any slot it could not pair; it never guesses.

### Audio was not checked

`validate_audio` needs macOS and the AU versions of Vital or Surge XT. Without them Pazo still validates the files statically and says so. Listen at a low monitor level before turning it up.

### `busy` or `timeout` on a live edit

- **`busy`**: another Pazo process currently holds the live lock (`~/Library/Application Support/Valongo Audio/live/.lock`). Wait for the other command to finish and retry.
- **`timeout`**: the plug-in did not acknowledge the update in time. Some DAWs (such as Fender Studio Pro 8) only process effect plug-ins while the transport is running — start playback or check that the plug-in's track is active and not frozen/disabled.

### Generated patterns trigger the wrong pads or no sound

1. Check that **Settings → MIDI OUT → Note map** in Trado matches the drum instrument preset you actually loaded.
2. Check octave numbering (**MIDI 36 = C1** in Trado; some samplers display MIDI 36 as C2) and the output MIDI channel.
3. For DAW MIDI routing, audio/MIDI activity lights, and mute/solo checks, see [Trado User Guide — Troubleshooting](https://valongoaudio.com/docs/trado/#troubleshooting).
