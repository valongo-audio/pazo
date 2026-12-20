# Optional Third-Party DAW MCP Servers (Experimental)

Pazo Link handles Trado, Casal and Reza. An optional DAW MCP connected to the same AI client can manage tracks, plug-in routing, exposed synth and mixer parameters, and metering according to its available tools. Follow each project's own installation and connection documentation. Pazo setup manages Pazo only; existing external MCP installations and client entries remain intact.

Examples of independent integrations:

- **REAPER:** [TwelveTake Studios REAPER MCP](https://github.com/TwelveTake-Studios/reaper-mcp) (TwelveTake Studios LLC).
- **Ableton Live:** [AbletonMCP](https://github.com/ahujasid/ableton-mcp) (Siddharth Ahuja).
- **Bitwig Studio:** [wigai-full](https://github.com/glassdimly/wigai-full) (glassdimly, fork of fabb's archived WigAI).

The assistant discovers supported operations from the connected server, reads the open project before editing, and verifies changes. Pazo Link remains responsible for generating and editing Trado and Casal patterns and Reza kits. If a necessary operation is unavailable, the assistant asks the musician for help.

Example prompts:

- “Build a three-track loop with Trado, Casal and my installed instruments.”
- “Inspect the Bass track's synth parameters and soften the filter cutoff.”
- “Measure the mix in the current playback section and adjust levels.”
