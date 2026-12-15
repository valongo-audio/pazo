# Edit an open Trado song

## Never operate the DAW or plug-in UI

**NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI**: no Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, and no stopping, starting or scrubbing transport, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT).

- Change a live session **only** through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` with `styles/<id>` and `<part>/recipe`, `revert_live_edit`) or through validated files on disk.
- If a Link tool cannot do what is asked, say which limit you hit; never fall back to the UI. Do not stop playback to make an edit: a playing part's edit is queued for its boundary.
- If something truly needs a human action in the DAW (press *Reload* in Trado's Drummer browser to see a saved file, change the BPM, load a preset, insert a plug-in), **stop and ask the user for it in one short sentence**.

1. Confirm the musician's active note map before introducing a role or named row. Use a confirmed route and leave the musician's current kit selection in place.
2. Call `read_live_session` and choose the intended Trado instance by its ID and track. If the pull is partial, pull again before editing. When Link is unavailable, the file tools remain available.
3. Use `read_live_part(id, part)` for the full part. Follow the returned slash-separated paths (never dots). Send `apply_live_edit` a batch of `{id, ops}` entries: `set` with `path` and `value` (e.g. `2/snare/15` → `1` for one step, `2/snare` → `{"steps": "..."}` for a row, `2/groove/swing` → `60` for a part field), `copy` with `from` and `path`, or `clear` with `path`. Use `add_part` with `from` and an optional `name` to append a copy, or `remove_part` with the part path.
4. Read the resulting views. A playing-part edit can be `queued` for a musical boundary. On a revision conflict, pull again and review the current song before retrying.
5. Call `revert_live_edit` with the returned `edit_id` to undo, newest first. For deliberate whole-song replacement, use `payload` instead of `ops` and review any `would_clear` result before setting `replace_all: true`.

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
