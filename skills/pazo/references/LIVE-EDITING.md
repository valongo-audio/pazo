# Live Session Editing (Any Open DAW Over Link)

## Operate the DAW or plug-in UI only when the user asks

**Operate the DAW or plug-in UI only when the user explicitly asks you to, never on your own initiative**: Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT, Arturia). A model with UI automation once stopped the DAW and clicked Trado unasked.

- Change a live session through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` with `styles/<id>`, `<part>/recipe`, `note_map`, `song_mode`, `synth_profile`, `track/name`, `revert_live_edit`), validated files on disk, or an optional DAW MCP already connected in the client (see §7 below). The UI is the last resort, and only on request.
- When the user asks for an on-screen step, say what you will click or type, do only that step, and verify the result (`read_live_session` or the DAW MCP). On screen as everywhere: no transport change the user did not ask for, and mixer or sound changes only as *Mix and sound on demand* (§7) says.
- **Transport guardrail:** never stop, start, pause, record or scrub transport on your own initiative to make an edit (a playing part's edit queues cleanly for its boundary). Only change transport, tempo or meter when the user **explicitly asks**, and never record without explicit consent.
- If a Link or DAW MCP tool cannot do what is asked, say which limit you hit; never fall back to UI clicks unasked, and never shell-scan `Application Support/Valongo Audio/`.
- If a step seems to need a human action in the DAW, **first look through the connected DAW MCP's tools** (every name and description, not only the obvious ones) for one that does it; use it and verify the result. Only if no tool can (or no DAW MCP is connected) **stop and ask the user for it in one short sentence**: they do it, or ask you to do it on screen (*Reload* in Trado's open style browser is such a step). Never call a step manual without that check.

The user adds the tracks they need, in any number and with any names. To fill or edit that **open DAW session** (without saving song files first), use Pazo's in-memory **Pull/Push** bridge tools:

1. **Pull live state first (`read_live_session`):**
   - Pulls every open **Casal**, **Trado**, and **Reza** instance from plugin memory (unsaved tweaks included). Each instance comes as a compact `view`, never a payload: Pazo keeps the payloads. Every part, lane, row and voice carries its `path`; `hidden` counts content that is stored but not shown.
   - If `status == "bridge_unavailable"`, tell the user `pazo-link` or an open Link session is not available and ask the user to restore Link. If `status == "busy"`, ask to retry once the other Pazo session finishes.
   - If `cancelled_patches` is non-empty, say a queued part edit was cancelled because the user edited that part before its boundary, and offer to reapply it.
2. **Confirm the playback workflow:**
   - **A, plugin-driven** (the default in every DAW): Trado and Casal play their parts, so a Link edit is heard. **B, clip-driven** (MIDI the user recorded or exported to clips): the clips play and the sequencers are bypassed.
   - If unsure whether the session is A or B (e.g. the user may have rebuilt it with scenes), ask once. In B, warn up front that the edit is not heard until the scene or clip is updated.
3. **Pair parts by position (`1..32`):**
   - Inspect `part_alignment` from `read_live_session()`. Trado and Casal follow each other by part index, not name. Always pair parts by position and treat names as labels; if names or `bars` differ at a position you need to edit, point out the mismatch to the user instead of guessing.
   - Work from the view. Call `read_live_part(id, part)` only when it is not enough (all lanes or rows uncut; for Reza, `part` is `"master"` or a voice index `0..15`). It reads memory, not the plugin: `not_pulled` means call `read_live_session` first; `invalid_path`, that the part does not exist.
4. **Edit by path (`apply_live_edit`):**
   - Send every touched instance in **one** call: `apply_live_edit(edits=[{"id": ..., "ops": [...]}, ...])`. Copy paths from the views.
     - `{"op": "set", "path": P, "value": V}`: a field, step, lane, row, voice, whole part, or instance setting:
       - Musical paths: `2/lanes/gate/3`, `1/kick`, `voice/0/tune`, `master/<attr>`.
       - **Instance settings over Link:**
         - Trado: `note_map` (switches the active note map — factory or user map name, e.g. `"MY DRUM CORE"`, `"Reza"`, `"General MIDI"`), `song_mode` (`true` = Song, `false` = Loop).
         - Casal: `track/name` (renames the active track label, e.g. `"Bass"`), `song_mode` (`true` = Song, `false` = Loop), `synth_profile` (`"vital"`, `"surge-xt"`, `"arturia"`, or `""` for Generic).
     - `{"op": "copy", "from": P1, "path": P2}`: part, lane, row or voice onto another of the same kind in that instance (a voice keeps its MIDI note and output).
     - `{"op": "clear", "path": P}`: empty a part, lane or row (CC lanes keep their `controller`).
     - Trado and Casal also take `styles/<id>` (`set` adds or replaces a style, `clear` removes it) and `<part>/recipe`: see *Recipes and styles over Link* below.
   - `set` also creates fields the views omit while unset: `<part>/name`, `bars`, `groove/swing` (Trado), `locks`, a CC lane's `controller`…
   - To change Casal `voice/strum` or `voice/passing` from `"none"` to an object, set the whole voice object (path `<part>/voice`).
   - To add or remove a song part use `{"op": "add_part", "from": "2", "name": "Bridge"}` (a copy of that part, appended; then `set` its content) or `{"op": "remove_part", "path": "2"}` (later parts move up), in every Trado and Casal instance in the same call. Never rebuild a payload to change part of a song or kit, and never shell-write `.casalsong`/`.tradosong` into `Application Support/Valongo Audio/` to push as `payload` when `ops` work.
   - The result gives `edit_id`, the `changes`, and the new `view` of the touched parts, so several edits in a row need no new read. Say which instances applied at once and which are `queued` for the next boundary. `unchanged` means the ops changed nothing and nothing was pushed for that instance.
   - **Queued edits & errors:** when an instance returns `queued` while playing, **do not** immediately fire a second `apply_live_edit` on that same instance in the same turn (and never follow a `recipe` edit with manual lane steps that overwrite it). If `apply_live_edit` returns `status: "timeout"` or `"error"`, inspect `results[id].message` (e.g. unknown note map or rejected patch) instead of assuming Link is down or retrying blindly.
   - **Always report** `revealed` (a longer `length` made old hidden steps audible) and `cancelled_patches` (a queued edit was dropped because the user edited that part); offer to fix or reapply.
   - **Whole song or kit from a file:** send `{"id": ..., "path": ...}`. The path is relative to `~/Music/Pazo/`, or the absolute `path` that `list_catalog` returns; other folders are refused. Pazo reads and validates the file, so never read it only to send its content. For a Casal song with several tracks add `"track"` (name, or position from 1); without it Pazo takes the track named like the open instance, or asks you to choose.
   - **Kit Key (Reza):** `{"id": ..., "kit_key": "A"}` sets the Global Tune that puts Kick A on that note, alone or together with `ops`, `path` or `payload`. Never calculate it yourself.
   - **Replacing content:** use `{"id": ..., "payload": ...}` only when the content is not in a file. For `path` and `payload` alike, add `"replace_all": true` only after the user agrees to replace what the instance holds. Without `replace_all`, a song or kit that drops live content fails with `would_clear`. A new Casal song always needs it, because Pazo's songs have one pattern per part. A Casal payload carries one track: the one for that instance.
   - **Workflow B reminder:** after every successful `apply_live_edit` / `revert_live_edit`, list the scenes or clips to update, with track and part (e.g. *"Update scene 3 `Drop 1A` on Bass and Chords"*).
5. **Resolve conflicts in chat:**
   - Nothing is pushed on `validation_failed` or `would_clear`. On `conflict` or `conflict_reverted`, never force-overwrite: report which instance the user edited, then offer to re-pull (`read_live_session`) and reapply. On `partial_rollback_failed`, re-pull and tell the user what state each instance is in.
6. **Multi-instance undo (`revert_live_edit` & dual undo with DAW MCP):**
   - Each Link push is 1 undo step per plugin (`Cmd+Z` only undoes the focused one). When the user says *"undo that"*, call `revert_live_edit(edit_id)` (newest first; also restores `note_map`, `song_mode`, and `synth_profile`). Instances the user or a later edit changed are left as they are.
   - If the turn also changed the DAW via an optional DAW MCP (track insert/rename, synth parameter tweak, mixer/FX), `revert_live_edit` only reverts Trado/Casal/Reza: also undo the relevant DAW changes using the connected MCP if available, or ask the user to undo them in the DAW. Report both sides clearly.
7. **Synths, new tracks, mixing on request & optional DAW MCPs:**
   - Pazo has **no internal dependency** on any DAW MCP and never mutates the DAW project directly or Vital's MIDI Learn.
   - **Server priority:** if the client exposes both the local stdio `pazo-mcp` server and a remote/tunnel Pazo connector, **always use local `pazo-mcp`**. For Vital/Surge/Arturia preset authoring in Pazo sessions, prefer `pazo-mcp` over any standalone third-party synth MCP so the synth profile Casal plays (its CC lanes and `±2 st` bend) and `validate_audio` stay enforced.
   - **If no DAW MCP is connected:** for a brand-new track, ask the user to insert the plug-in (*Wiring a new track* below), then pull and fill it. To update a Vital or Surge XT patch, edit its `.vital`/`.fxp` file via `edit_vital_preset`/`edit_surge_preset` + `validate_audio` and tell the user to re-select it in the synth. For Arturia, `.vstpreset` files do not load inside Arturia's own preset browser.
   - **If an optional DAW MCP is connected:** consult its own documentation and discover its available operations; do not assume tool names, routing, preset access, or metering capabilities. Check the available insertion and routing options before asking for a manual action. Wire each Trado or Casal to its instrument as the open host requires (*Wiring a new track* below). Verify the resulting track, device order and routing by reading them back through the DAW MCP before calling the wiring done: check every element of that host's line, or, for a host not listed, that the instrument's track receives the sequencer's MIDI output. Then prove each track sounds, one at a time, as soon as its part is pushed over Link: render a few bars of that track with the DAW MCP, or read its meter if the transport is already playing. Silence means the wiring is wrong (most often the sequencer after the instrument or on another track): fix it before the next track. With no render or meter, report the track as wired, not heard, and ask the user to press play. If discovery is incomplete, check other documented discovery or insertion operations before declaring a plugin unavailable.
     - After adding, deleting or moving tracks, read the project again and address each track by the name or id from that read, never by an index returned earlier (a new track can land before return tracks and shift every index; a sequencer or instrument on a return track is the usual sign).
     - Read the project's tempo, time signature, markers and tracks, and pull Link instances before composing or adding tracks. Align parts and musical settings with the existing session; Trado Drummer recipes require 4/4, so use manual rows for other meters.
     - After inserting, deleting or renaming a Trado, Casal or Reza track, pull `read_live_session()` again before editing. Set a new Trado instance's `note_map` to match the drum instrument; set a new Casal instance's `track/name` and `synth_profile`. Enable `song_mode` when the song has more than one part. Trado and Casal generate MIDI live and do not need a MIDI clip.
     - Never bypass Trado or Casal with DAW MIDI clips unless the user explicitly asks for raw MIDI. If Link fails, stop and report the error. Edit Trado, Casal and Reza internal parameters exclusively through Pazo Link; use the DAW MCP for track and chain management, mixer effects and supported synth parameters.
     - **Mix and sound on demand:** change the mixer (volume, pan, sends, inserts, EQ, dynamics, master), an open Reza's levels, pan, room or master, or an open synth's parameters when the user asks. When you think one would help (a clipping peak, a part masking another, a level out of balance), say what and why in one line and wait for the OK; do not apply it first. A DAW MCP's own advice to mix or master is not a request.
     - Live synth edits change plugin memory; editing a preset file does not reload it in the plugin. Do not claim a preset was loaded unless the connected tool confirms access to that preset and the result.
     - Report only audio actually heard or measured. When metering is available, measure the relevant section, report the results and verify each adjustment the user asked for or accepted; otherwise explain the limitation and ask for listening feedback.
     - Do not delete user tracks or media, remove effects with user state, or overwrite or render project files without confirmation.

## Wiring a new track

Trado and Casal drive their instrument through the host's MIDI routing, and the wiring depends on the host. Use the line for the open DAW both when you wire tracks with a DAW MCP and when the user adds them (give the user only that line). One sequencer per sound, with Link on; a clear track name helps to tell instances apart.

- **Bitwig Studio:** Trado or Casal (VST3) directly before the instrument on the same track (Bitwig loads no AU, and Trado and Casal ship no CLAP).
  - Insert the instrument, insert Trado or Casal after it, then move Trado or Casal to the start of the chain. Bitwig lists them as **Audio FX**, not Note FX.
  - Bitwig names a new instrument track after its instrument; `read_live_session` reports that name as the instance's `track`.
- **REAPER:** Trado or Casal (VST3) directly before the instrument on the same track.
- **MorningDAW:** Trado or Casal (VST3) directly before the instrument on the same track. The `Trado MIDI` and `Casal MIDI` AU play in `render_audio` but not in live playback: do not use them here.
  - With its MCP: `add_device` appends at the end of the chain and `set_instrument` replaces the instrument where it stands. Wire on a track whose `instrument` is empty in `get_project` (a new project's tracks, or `add_track` with kind `audio`): `add_device` Trado or Casal first, then `set_instrument`. A track that already has an instrument (`add_track` with kind `fm`, for example) leaves the VST3 after it, silent. Changing the instrument later with `set_instrument` keeps Trado or Casal before it.
  - `list_devices` lists the instrument apart from the chain and does not show the order: prove each track with a short `render_audio` once its part is pushed (silent means the sequencer is after the instrument).
  - A Trado or Casal just added can take about 15 seconds to appear in `read_live_session`.
- **Logic Pro, UA LUNA:** the `Trado MIDI` or `Casal MIDI` AU in the **MIDI FX** slot of the instrument's track.
- **Ableton Live:** the VST3 (Live takes no MIDI from the AU); sequencer and instrument on separate tracks; on the instrument's track set **MIDI From** to the sequencer's track and plug-in, and **Monitor** to **In**.
- **Cubase, Fender Studio Pro:** insert Trado or Casal (VST3) and choose its MIDI output as the MIDI input of the instrument's track.
- **Any other host:** route the sequencer's MIDI output to the instrument with the host's own MIDI routing (if you do not know how, look it up in the host's official manual on the web), verify it, and tell the user this host has not been checked with Trado and Casal.
- **Not possible:** Trado and Casal are VST3 and AU only, and need a host that takes MIDI from a plug-in. If the host's manual shows it lacks either, say so before building.

## New sections, tracks and sounds

A live request for an intro, a build, a new part or a preset is composition, not a small edit: read `CREATIVE-DIRECTION.md` first (`format_guide("pazo")`), above all §3 *Instruments & Integration Modes* and *Tension and release*. Start from the part the user already likes and leave it untouched unless asked.

## Save and export

**What the DAW keeps.** Trado, Casal and Reza hold their songs and kits inside the DAW project, so they last only if the user saves it. A save can also miss Link edits: in Bitwig, Trado and Casal parts changed over Link came back in an older version after saving and reopening. Until the files below exist, do not tell the user the work is safe. If they ask whether closing the DAW loses the work, answer that first, then export.

1. **Folder:** the session's `~/Music/Pazo/<slug>/`. Only for a project Pazo did not start, ask once for the DAW project's name and take the slug from it.
2. **Export** after each large change the user accepts and before they close the DAW. Wait until no edit is `queued`, call `read_live_session`, then `read_live_part` for every part, every `styles/<id>` and, for Reza, `"master"` and voices `0..15`. Drop every `path` key and write with `write_workspace_file`:
   - **Casal**, one `.casalsong` per instance: each part's `name`, `bars`, `key` and `chord` go to `parts[]`; the rest of it (`recipe`, `rate`, `voice`, `lanes`…) to the pattern at the same position in `tracks[0].patterns[]` (without `root` and `scale`, which repeat `key`); styles to `tracks[0].styles`. A CC lane that is off and has no `controller` takes `0`.
   - **Trado**, one `.tradosong`: parts as read, with `rows` turned from an object into a list of `{"instrument": <row>, ...}`; styles to the top-level `styles`.
   - **Reza**, one `.rezakit`: `master` and the 16 voices as the attributes of `<MASTER>` and `<VOICE>` (`format_guide("reza")` has the full file).
   - **Presets:** copy the `.vital` / `.fxp` files you made. Link cannot read a synth: what the user changed in its window is only in the DAW project.
3. **Check:** `validate_asset` on every file, and the same part count and `bars` as the live view. Give the full path of the folder and remind the user to save the project too.
4. **After a reopen**, `read_live_session` and compare with the export. If an instance came back older, say which and offer to restore it (`payload` with `replace_all: true`, or the user opens the file in the plug-in).

## Recipes and styles over Link

**Steps written by hand do not survive the recipe.** While a part has a `recipe`, moving X/Y or pressing Reroll, in the plug-in or by a Link edit, writes its steps again. Put a change the user wants to keep into the style (`styles/<id>`), or drop the recipe by sending the whole part (`set` on its path) without `recipe`. If a pull shows that steps the user had approved are gone, say so and offer to put them back before building on that part.

A pulled part carries its recipe **and** the steps it generated (Trado `rows`, Casal `lanes`), and the plugin keeps those steps as they are. Pazo therefore drops them when a batch changes a recipe, so the plugin generates the part again. Never rebuild a part by hand to "apply" a recipe.

- **Change a recipe.** `{"op": "set", "path": "2/recipe/x", "value": 0.9}` (Trado `x`/`y` are 0..1, Casal 0..100). Other paths: `2/recipe` (the whole recipe), `2/recipe/y|seed|style|pieces|ways|fill`, and Trado `2/fillsWheel`. The result lists the part under `regenerated`: `by: "plugin"` means its old steps were dropped and the plugin wrote new ones on this push (the `view` is read back from it); report what the new steps look like from that view. A Casal CC lane keeps its `controller`, which may be set in the same batch.
- **Explicit steps win.** If the same batch also writes steps of that part (`2/kick/5`, `2/lanes/gate/3`, a whole row, lane or part), its rows or lanes stay as sent and nothing is regenerated. To regenerate, change only the recipe (or style).
- **Locks.** Trado `locks` are respected: Pazo rewrites the unlocked rows from the new recipe and keeps every locked row as it is (`by: "pazo"`, `kept`). A Casal pattern with locked steps is refused with the lanes named, because Pazo cannot run Casal's generator around locks: edit its lanes explicitly, or free it in the same batch (`2/lanes/gate/locks` = `[]`).
- **Read a style.** Each view lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns the whole style. Casal keeps its styles on the first track.
- **Add or replace a style.** `{"op": "set", "path": "styles/<id>", "value": <style>}`; `value.id` must equal `<id>` (1..64 of `a-z`, `0-9`, `-`, `_`). It inserts the style, or replaces the one with that id, and every part whose recipe uses it is regenerated. To put a new style to use, send in one batch the style and `{"op": "set", "path": "2/recipe/style", "value": "<id>"}`.
- **Remove a style.** `{"op": "clear", "path": "styles/<id>"}`; it is rejected while a part's recipe still uses it.
- **Checks before the push.** The style goes through Pazo's validators and, when the installed `pazo-midi` has `info --style`, through the plugin's own parser (a choke clash of two hi-hats or a gap in the coverage of `anchor` is refused with the plugin's message). A Casal style is checked inside its whole song, as Casal's Link reads it, so its own voicings, strums and passing chords are accepted. Nothing is pushed on `validation_failed`.
- **Style files on disk.** Trado and Casal load `.style` (preferred) and `.json` user styles. `save_to_library` puts one there when the user wants to keep it; an open instance lists it the next time its style browser opens (if Trado's is already open, the user presses *Reload*). To use a style now, put it into the open song with `styles/<id>`: no file needed.
