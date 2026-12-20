# Edit an open Trado song

## Never operate the DAW or plug-in UI

**NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI**: no Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT).

- Change a live session **only** through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` with `styles/<id>`, `<part>/recipe`, `note_map`, `song_mode`, `revert_live_edit`), validated files on disk, or an optional DAW MCP already connected in the client.
- **Transport guardrail:** never stop, start, pause, record or scrub transport on your own initiative to make an edit (a playing part's edit queues for its boundary). Only call a DAW MCP's transport/tempo tools when the user explicitly asks.
- If a Link or DAW MCP tool cannot do what is asked, say which limit you hit; never fall back to UI clicks or shell-scanning `Application Support/Valongo Audio/`.
- If something truly needs a human action in the DAW (press *Reload* in Trado's Drummer browser to see a saved file, change the BPM without a DAW MCP, load a preset, insert a plug-in), **stop and ask the user for it in one short sentence**.

1. **Check the active note map (`note_map`) and DAW context first:** `read_live_session()` reports Trado's current `note_map` and `song_mode`. Trado embeds **10 built-in factory note maps** inside the binary (never `.xml` files in `Application Support`): `General MIDI`, `BFD (BFD Player)`, `Drumazon 2 / TR-909`, `Groove Agent`, `Logic Drum Kit Designer`, `MODO DRUM`, `MY DRUM CORE`, `Reza`, `Tekno`, `TR-808`.
   - Switch a factory or user note map live over Link with `{"op": "set", "path": "note_map", "value": "<Map Name>"}` and toggle Song Mode with `{"op": "set", "path": "song_mode", "value": true|false}`. If an older Trado build rejects or ignores `note_map`, ask the user in one short sentence to select it in **Settings → MIDI OUT → Note map**.
   - Never run `find` across `Application Support/Valongo Audio/Trado` or probe Trado's VST3 FX parameters via a DAW MCP looking for note map / Song Mode controls. For a drum plugin outside the 10 factory maps without a user map, ask the user whether it uses `General MIDI` or which mapping they want before authoring.
2. Call `read_live_session` and choose the intended Trado instance by its ID and track. If the pull is partial, pull again before editing. When Link is unavailable, the file tools remain available (prefer local stdio `pazo-mcp` over any remote/tunnel connector).
3. Use `read_live_part(id, part)` for the full part. Follow the returned slash-separated paths (never dots). Send `apply_live_edit` a batch of `{id, ops}` entries: `set` with `path` and `value` (e.g. `2/snare/15` → `1` for one step, `2/snare` → `{"steps": "..."}` for a row, `2/groove/swing` → `60` for a part field, `note_map` → `"MY DRUM CORE"`, `song_mode` → `true`), `copy` with `from` and `path`, or `clear` with `path`. Use `add_part` with `from` and an optional `name` to append a copy, or `remove_part` with the part path.
4. Read the resulting views. A playing-part edit can be `queued` for a musical boundary — do not chain a second `apply_live_edit` on the same instance while its edit is `queued`. On a revision conflict, pull again and review the current song before retrying. On `timeout`/`error`, inspect `results[id].message`.
5. Call `revert_live_edit` with the returned `edit_id` to undo, newest first (also restores `note_map` and `song_mode`). For deliberate whole-song replacement, use `payload` instead of `ops` and review any `would_clear` result before setting `replace_all: true`.
6. **Optional DAW MCPs:**
   - Discover the connected MCP's available tools and read the open project before changing anything. Follow its own documentation for connection, insertion and routing; ask the user for help if a required capability is unavailable.
   - Place Trado before the drum instrument in a MIDI-compatible chain or routing arrangement, then verify the result. After inserting Trado via DAW MCP, re-pull `read_live_session()` before editing over Link.
   - **Never bypass Trado with DAW MIDI clips** unless the user explicitly asks for raw MIDI clips; if Link fails, stop and report.
   - **Never edit Trado's internal FX parameters via DAW MCP** — use Pazo Link only. Respect the DAW's open time signature: outside `4/4`, author manual `rows` (not Drummer `recipe`).

The bridge views describe the song. Confirm the active map, downstream instrument and audible routing with the musician.

## Recipes and styles over Link

A pulled part carries its recipe **and** the steps it generated (Trado `rows`, Casal `lanes`), and the plugin keeps those steps as they are. Pazo therefore drops them when a batch changes a recipe, so the plugin generates the part again. Never rebuild a part by hand to "apply" a recipe.

- **Change a recipe.** `{"op": "set", "path": "2/recipe/x", "value": 0.9}` (Trado `x`/`y` are 0..1, Casal 0..100). Other paths: `2/recipe` (the whole recipe), `2/recipe/y|seed|style|pieces|ways|fill`, and Trado `2/fillsWheel`. The result lists the part under `regenerated`: `by: "plugin"` means its old steps were dropped and the plugin wrote new ones on this push (the `view` is read back from it); report what the new steps look like from that view.
- **Explicit steps win.** If the same batch also writes steps of that part (`2/kick/5`, `2/lanes/gate/3`, a whole row, lane or part), its rows or lanes stay as sent and nothing is regenerated. To regenerate, change only the recipe (or style).
- **Locks.** Trado `locks` are respected: Pazo rewrites the unlocked rows from the new recipe and keeps every locked row as it is (`by: "pazo"`, `kept`). A Casal pattern with locked steps is refused with the lanes named, because Pazo cannot run Casal's generator around locks: edit its lanes explicitly, or free it in the same batch (`2/lanes/gate/locks` = `[]`).
- **Read a style.** Each view lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns the whole style. Casal keeps its styles on the first track.
- **Add or replace a style.** `{"op": "set", "path": "styles/<id>", "value": <style>}`; `value.id` must equal `<id>` (1..64 of `a-z`, `0-9`, `-`, `_`). It inserts the style, or replaces the one with that id, and every part whose recipe uses it is regenerated. To put a new style to use, send in one batch the style and `{"op": "set", "path": "2/recipe/style", "value": "<id>"}`.
- **Remove a style.** `{"op": "clear", "path": "styles/<id>"}`; it is rejected while a part's recipe still uses it.
- **Checks before the push.** The style goes through Pazo's validators and, when the installed `pazo-midi` has `info --style`, through the plugin's own parser (a choke clash of two hi-hats or a gap in the coverage of `anchor` is refused with the plugin's message). Nothing is pushed on `validation_failed`.
- **Style files on disk.** Trado and Casal load `.style` (preferred) and `.json` user styles. A saved file shows up in Trado's Drummer browser only after the user presses *Reload*: ask for that in one sentence, or put the style into the open song with `styles/<id>` and skip the browser.
