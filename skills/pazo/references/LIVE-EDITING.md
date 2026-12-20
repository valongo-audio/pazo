# Live Session Editing (Any Open DAW Over Link)

## Never operate the DAW or plug-in UI

**NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI**: no Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, and no stopping, starting or scrubbing transport, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT).

- Change a live session **only** through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` with `styles/<id>` and `<part>/recipe`, `revert_live_edit`), validated files on disk, or an optional DAW MCP already connected in the client (see §7 below).
- If a Link tool cannot do what is asked, say which limit you hit; never fall back to the UI. Do not stop playback to make an edit: a playing part's edit is queued for its boundary.
- If something truly needs a human action in the DAW (press *Reload* in Trado's Drummer browser to see a saved file, change the BPM, load a preset, insert a plug-in), **stop and ask the user for it in one short sentence**.

After delivering via **either Path 1 or Path 2**, when the user asks to edit or iterate on the **already-open DAW session** (without regenerating a `.dawproject`/`.rpp`/`.mdproject` or saving song files first), use Pazo's in-memory **Pull/Push** bridge tools:

1. **Pull live state first (`read_live_session`):**
   - Pulls every open **Casal**, **Trado**, and **Reza** instance from plugin memory (unsaved tweaks included). Each instance comes as a compact `view`, never a payload: Pazo keeps the payloads. Every part, lane, row and voice carries its `path`; `hidden` counts content that is stored but not shown.
   - If `status == "bridge_unavailable"`, tell the user `pazo-link` or an open Link session is not available and fall back to `.dawproject`/`.rpp`/`.mdproject` mode. If `status == "busy"`, ask to retry once the other Pazo session finishes.
   - If `cancelled_patches` is non-empty, say a queued part edit was cancelled because the user edited that part before its boundary, and offer to reapply it.
2. **Confirm the playback workflow:**
   - **A, plugin-driven** (the default in every DAW): Trado and Casal play their parts, so a Link edit is heard. **B, clip-driven** (MorningDAW `layout="scenes"`, or MIDI the user recorded or exported to clips): the clips play and the sequencers are bypassed.
   - If unsure whether the session is A or B (e.g. the user may have rebuilt it with scenes), ask once. In B, warn up front that the edit is not heard until the scene or clip is updated.
3. **Pair parts by position (`1..32`):**
   - Inspect `part_alignment` from `read_live_session()`. Trado and Casal follow each other by part index, not name. Always pair parts by position and treat names as labels; if names or `bars` differ at a position you need to edit, point out the mismatch to the user instead of guessing.
   - Work from the view. Call `read_live_part(id, part)` only when it is not enough (all lanes or rows uncut; for Reza, `part` is `"master"` or a voice index `0..15`). It reads memory, not the plugin: `not_pulled` means call `read_live_session` first; `invalid_path`, that the part does not exist.
4. **Edit by path (`apply_live_edit`):**
   - Send every touched instance in **one** call: `apply_live_edit(edits=[{"id": ..., "ops": [...]}, ...])`. Copy paths from the views.
     - `{"op": "set", "path": P, "value": V}`: a field, step, lane, row, voice or whole part (`2/lanes/gate/3`, `1/kick`, `voice/0/tune`, `master/<attr>`).
     - `{"op": "copy", "from": P1, "path": P2}`: part, lane, row or voice onto another of the same kind in that instance (a voice keeps its MIDI note and output).
     - `{"op": "clear", "path": P}`: empty a part, lane or row (CC lanes keep their `controller`).
     - Trado and Casal also take `styles/<id>` (`set` adds or replaces a style, `clear` removes it) and `<part>/recipe`: see *Recipes and styles over Link* below.
   - `set` also creates fields the views omit while unset: `<part>/name`, `bars`, `groove/swing` (Trado), `locks`, a CC lane's `controller`…
   - To change Casal `voice/strum` or `voice/passing` from `"none"` to an object, set the whole voice object (path `<part>/voice`).
   - To add or remove a song part use `{"op": "add_part", "from": "2", "name": "Bridge"}` (a copy of that part, appended; then `set` its content) or `{"op": "remove_part", "path": "2"}` (later parts move up), in every Trado and Casal instance in the same call. Never rebuild a payload to change part of a song or kit.
   - The result gives `edit_id`, the `changes`, and the new `view` of the touched parts, so several edits in a row need no new read. Say which instances applied at once and which are `queued` for the next boundary. `unchanged` means the ops changed nothing and nothing was pushed for that instance.
   - **Always report** `revealed` (a longer `length` made old hidden steps audible) and `cancelled_patches` (a queued edit was dropped because the user edited that part); offer to fix or reapply.
   - **Whole new song or kit only:** send `{"id": ..., "payload": ..., "replace_all": true}`, and only after the user agrees to replace what the instance holds. Without `replace_all`, a payload that drops live content fails with `would_clear`. A new Casal song always needs it, because Pazo's songs have one pattern per part.
   - **Workflow B reminder:** after every successful `apply_live_edit` / `revert_live_edit`, list the scenes or clips to update, with track and part (e.g. *"Update scene 3 `Drop 1A` on Bass and Chords"*).
5. **Resolve conflicts in chat:**
   - Nothing is pushed on `validation_failed` or `would_clear`. On `conflict` or `conflict_reverted`, never force-overwrite: report which instance the user edited, then offer to re-pull (`read_live_session`) and reapply. On `partial_rollback_failed`, re-pull and tell the user what state each instance is in.
6. **Multi-instance undo (`revert_live_edit`):**
   - Each push is 1 undo step per plugin (`Cmd+Z` only undoes the focused one). When the user says *"undo that"*, call `revert_live_edit(edit_id)`. Only the latest edit of an instance can be reverted; after that the one before is the latest, so undo several newest first. Instances the user or a later edit changed are left as they are.
7. **Synths, new tracks & optional DAW MCPs:**
   - Pazo has **no internal dependency** on any DAW MCP and never mutates the DAW project directly or Vital's MIDI Learn.
   - **If no DAW MCP is connected:** for a brand-new track, ask the user to insert the plugin in their DAW and then pull/push into it. To update a Vital or Surge XT patch, edit its `.vital`/`.fxp` file via `edit_vital_preset`/`edit_surge_preset` + `validate_audio` and tell the user to re-select it in the synth. For Arturia, `.vstpreset` files do not load inside Arturia's own preset browser.
   - **If an optional DAW MCP is connected in the client (experimental — e.g. Ableton Live, Bitwig Studio, REAPER):**
     - Prefer **live parameter editing on the already-open synth** over regenerating project files (`.dawproject`/`.rpp`/`.mdproject`).
     - Discover the connected DAW MCP's track, device, and parameter tools dynamically (never assume fixed tool names).
     - Always **inspect the device's exposed parameters first** before writing, and prefer **VST3** instances (unit-aware values) over AU (`0..1` unitless). Map musical tweaks (cutoff, resonance, envelopes, LFO, chorus/drive, macros) to those exposed parameters while Trado/Casal/Reza play over Link.
     - Respect each DAW's API limit: Ableton and Bitwig MCPs only adjust **exposed DAW parameters** (they cannot load arbitrary `.vstpreset` paths from disk or edit unexposed mod matrices/wavetables). Only REAPER's ReaScript MCP supports direct FX preset/state injection if exposed.
     - Never fall back to UI clicking, `osascript`, or Computer Use; use only `pazo-mcp` and connected DAW MCP tools.

## New sections, tracks and sounds

A live request for an intro, a build, a new part or a preset is composition, not a small edit: read `CREATIVE-DIRECTION.md` first (`format_guide("pazo")`), above all *Best Synth per Sound* and *Tension and release*. Start from the part the user already likes and leave it untouched unless asked.

## Save and export

**What the DAW keeps.** Trado, Casal and Reza hold their songs and kits inside the DAW project, so they last only if the user saves it. A save can also miss Link edits: in Bitwig, Trado and Casal parts changed over Link came back in an older version after saving and reopening. Until the files below exist, do not tell the user the work is safe. If they ask whether closing the DAW loses the work, answer that first, then export.

1. **Ask once**, after the first large edit: the DAW project's name and folder. Use that name for the folder, songs and kit; never invent one. Without an answer, use `~/Music/Pazo/<slug>/`.
2. **Export** after each large change the user accepts and before they close the DAW. Wait until no edit is `queued`, call `read_live_session`, then `read_live_part` for every part, every `styles/<id>` and, for Reza, `"master"` and voices `0..15`. Drop every `path` key and write with `write_workspace_file`:
   - **Casal**, one `.casalsong` per instance: each part's `name`, `bars`, `key` and `chord` go to `parts[]`; the rest of it (`recipe`, `rate`, `voice`, `lanes`…) to the pattern at the same position in `tracks[0].patterns[]` (without `root` and `scale`, which repeat `key`); styles to `tracks[0].styles`. A CC lane that is off and has no `controller` takes `0`.
   - **Trado**, one `.tradosong`: parts as read, with `rows` turned from an object into a list of `{"instrument": <row>, ...}`; styles to the top-level `styles`.
   - **Reza**, one `.rezakit`: `master` and the 16 voices as the attributes of `<MASTER>` and `<VOICE>` (`format_guide("reza")` has the full file).
   - **Presets:** copy the `.vital` / `.fxp` files you made. Link cannot read a synth: what the user changed in its window is only in the DAW project.
3. **Check:** `validate_asset` on every file, and the same part count and `bars` as the live view. Then copy the folder next to the DAW project if the client can write there, give the full path, and remind the user to save the project too.
4. **After a reopen**, `read_live_session` and compare with the export. If an instance came back older, say which and offer to restore it (`payload` with `replace_all: true`, or the user opens the file in the plug-in).

## Recipes and styles over Link

**Steps written by hand do not survive the recipe.** While a part has a `recipe`, moving X/Y or pressing Reroll, in the plug-in or by a Link edit, writes its steps again. Put a change the user wants to keep into the style (`styles/<id>`), or drop the recipe by sending the whole part (`set` on its path) without `recipe`. If a pull shows that steps the user had approved are gone, say so and offer to put them back before building on that part.

A pulled part carries its recipe **and** the steps it generated (Trado `rows`, Casal `lanes`), and the plugin keeps those steps as they are. Pazo therefore drops them when a batch changes a recipe, so the plugin generates the part again. Never rebuild a part by hand to "apply" a recipe.

- **Change a recipe.** `{"op": "set", "path": "2/recipe/x", "value": 0.9}` (Trado `x`/`y` are 0..1, Casal 0..100). Other paths: `2/recipe` (the whole recipe), `2/recipe/y|seed|style|pieces|ways|fill`, and Trado `2/fillsWheel`. The result lists the part under `regenerated`: `by: "plugin"` means its old steps were dropped and the plugin wrote new ones on this push (the `view` is read back from it); report what the new steps look like from that view.
- **Explicit steps win.** If the same batch also writes steps of that part (`2/kick/5`, `2/lanes/gate/3`, a whole row, lane or part), its rows or lanes stay as sent and nothing is regenerated. To regenerate, change only the recipe (or style).
- **Locks.** Trado `locks` are respected: Pazo rewrites the unlocked rows from the new recipe and keeps every locked row as it is (`by: "pazo"`, `kept`). A Casal pattern with locked steps is refused with the lanes named, because Pazo cannot run Casal's generator around locks: edit its lanes explicitly, or free it in the same batch (`2/lanes/gate/locks` = `[]`).
- **Read a style.** Each view lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns the whole style. Casal keeps its styles on the first track.
- **Add or replace a style.** `{"op": "set", "path": "styles/<id>", "value": <style>}`; `value.id` must equal `<id>` (1..64 of `a-z`, `0-9`, `-`, `_`). It inserts the style, or replaces the one with that id, and every part whose recipe uses it is regenerated. To put a new style to use, send in one batch the style and `{"op": "set", "path": "2/recipe/style", "value": "<id>"}`.
- **Remove a style.** `{"op": "clear", "path": "styles/<id>"}`; it is rejected while a part's recipe still uses it.
- **Checks before the push.** The style goes through Pazo's validators and, when the installed `pazo-midi` has `info --style`, through the plugin's own parser (a choke clash of two hi-hats or a gap in the coverage of `anchor` is refused with the plugin's message). Nothing is pushed on `validation_failed`.
- **Style files on disk.** Trado and Casal load `.style` (preferred) and `.json` user styles. A saved file shows up in Trado's Drummer browser only after the user presses *Reload*: ask for that in one sentence, or put the style into the open song with `styles/<id>` and skip the browser.
