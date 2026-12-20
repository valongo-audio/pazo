# Optional Third-Party DAW MCP Servers (Alpha)

Pazo Link handles Trado, Casal and Reza. Connecting an optional DAW MCP server to the same AI client turns Pazo from writing standalone files into a live end-to-end workflow:

1. **Design or export a verified preset** (`.vstpreset` and/or `.aupreset`) for Vital, Surge XT, Reza, or Arturia.
2. **Create tracks in your open DAW** with Trado / Casal feeding your synth plug-ins.
3. **Load the preset onto the live plug-in** — directly by file path in REAPER (`set_fx_preset`), or by dragging/loading the `.aupreset` onto an AU instance in Ableton Live on macOS.
4. **Sculpt synth parameters live from chat** while the session plays, plus manage routing, mixer levels and metering.

Follow each project's own installation and connection documentation. Pazo setup manages Pazo only; existing external MCP installations and client entries remain intact.

## Examples of independent integrations

- **REAPER — [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp)** (TwelveTake Studios LLC):
  - Loads `.vstpreset` files directly onto a live VST3 instance via `set_fx_preset(track_index, fx_index, preset_name="<full_path.vstpreset>")`.
  - Automatically exposes every parameter of any loaded VST3 or AU plug-in (`get_fx_params` / `set_fx_param`) with no manual DAW mapping — including advanced panels and synths not mapped by Pazo for offline authoring.
- **Ableton Live — [AbletonMCP](https://github.com/ahujasid/ableton-mcp)** (Siddharth Ahuja):
  - On macOS, drag or load a Pazo-generated `.aupreset` directly onto an AU instance (or place it in `~/Library/Audio/Presets/...`).
  - By default, an `AuPluginDevice` exposes only `Device On` to the MCP until you click **Configure** on the device and map the controls you want exposed.
- **Bitwig Studio — [wigai-full](https://github.com/glassdimly/wigai-full)** (glassdimly, fork of fabb's archived WigAI):
  - Reads and edits exposed device parameters on the selected track/device and pairs with Bitwig's Plug-in Presets browser for `.vstpreset` files.

The assistant discovers supported operations from the connected server, reads the open project before editing, and verifies changes. Pazo Link remains responsible for generating and editing Trado and Casal patterns and Reza kits. If a necessary operation is unavailable, the assistant asks the musician for help.

## Example prompts

- “Build my 6-track template in REAPER with Trado, Casal and Vital, then fill it with a 112 BPM indie pop verse and chorus.”
- “Design a warm bass preset for Arturia Mini V4 as a `.vstpreset`, load it onto my Mini V4 track in REAPER, then sweep the filter cutoff and tweak parameters in the Advanced panel live.”
- “Create a deep house bass in Vital and an analog pad in Surge XT, export both as `.vstpreset`, add tracks in REAPER with Casal feeding each synth, and load both presets.”
- “Browse my installed Arturia Pigments catalog, export a lush pad as a `.vstpreset`, load it on a new REAPER track after Casal, and soften the attack live.”
- “Generate an acid bass `.aupreset` for Arturia Acid V so I can drag it onto the AU instance in Ableton Live, then tweak the configured cutoff and resonance while it plays.”
- “Add a sidechain in REAPER so the bass ducks under the kick.”
- “Read the current device parameters on my selected Lead synth in Bitwig and soften the attack.”
- “Measure the mix in the current playback section and adjust levels.”
