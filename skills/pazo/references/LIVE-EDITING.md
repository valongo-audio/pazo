# Live Session Editing (Any Open DAW Over Link)

The user adds the tracks they need, in any number and with any names. Pazo reads and edits the open Trado, Casal and Reza instances in memory: no song file has to be saved first.

## Operate the DAW or plug-in UI only when the user asks

**Operate the DAW or plug-in UI only when the user explicitly asks you to, never on your own initiative**: Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT, Arturia).

- **Order of means:** Pazo's Link tools, validated files on disk, then an optional DAW MCP already connected in the client. If none can do what is asked, say which limit you hit.
- **A step that seems to need a person:** first look through the connected DAW MCP's tools (every name and description, not only the obvious ones) for one that does it; use it and verify the result. Only if none can, or no DAW MCP is connected, stop and ask the user for it in one short sentence: they do it, or ask you to do it on screen (*Reload* in Trado's open style browser is such a step).
- **When the user asks for an on-screen step:** say what you will click or type, do only that step, and verify the result (`read_live_session` or the DAW MCP).
- **Transport:** never stop, start, pause, record or scrub it to make an edit (an edit to the playing part waits for its boundary). Change transport, tempo or meter only when the user explicitly asks, and never record without their consent.
- Never scan `Application Support/Valongo Audio/` or write there from a shell.

## Read the session

Call `read_live_session` first. It returns each open instance, unsaved changes included, as a compact `view`: every part, lane, row and voice carries its `path`, and `hidden` counts content that is stored but not shown.

- **`status`:** `partial`: read again before editing (edits are refused until then). `bridge_unavailable`: `pazo-link` or an open Link instance is missing; ask the user to restore Link. `busy`: another Pazo session is using Link; retry when it finishes.
- **More detail:** `read_live_part(id, part)` returns every lane or row uncut (Reza: `"master"` or a voice index `0..15`; a style: `"styles/<id>"`). Call it only when the view is not enough. It reads memory, not the plugin: `not_pulled` means call `read_live_session` first; `invalid_path`, that the part does not exist.
- **Pair parts by position (`1..32`), not by name:** Trado and Casal follow each other by part index. If `part_alignment` shows other names or `bars` at a position you will edit, tell the user instead of guessing.
- **Instances with the same `track`** (several `Drums`, or several named after the same sound): tell them apart by content, then give each Casal its role with `track/name` (`"Bass"`, `"Lead"`…) and say which got which; if the user says they are the wrong way round, swap them. Trado cannot be renamed over Link: ask when it is unclear which one is meant.
- **Who plays the notes:** normally Trado and Casal do, so a Link edit is heard. If the user recorded or exported their MIDI to clips, the clips play instead. When unsure, ask once. With clips, warn before editing that the change is not heard until they are updated, and after each edit or revert list the scenes or clips to update, with track and part (*"Update scene 3 `Drop 1A` on Bass and Chords"*).

## Edit by path

Send every touched instance in **one** call, with paths copied from the views: `apply_live_edit(edits=[{"id": ..., "ops": [...]}, ...])`.

- `{"op": "set", "path": P, "value": V}`: a field, step, lane, row, voice or whole part (`2/lanes/gate/3`, `1/kick`, `voice/0/tune`, `master/<attr>`). It also creates fields the views omit while unset: `<part>/name`, `bars`, `groove/swing` (Trado), `locks`, a CC lane's `controller`…
- `{"op": "copy", "from": P1, "path": P2}`: a part, lane, row or voice onto another of the same kind in that instance (a voice keeps its MIDI note and output).
- `{"op": "clear", "path": P}`: empties a part, lane or row (CC lanes keep their `controller`).
- `{"op": "add_part", "from": "2", "name": "Bridge"}` appends a copy of that part (then `set` its content); `{"op": "remove_part", "path": "2"}` moves later parts up. Send the same one to every Trado and Casal in the same call.
- **Instance settings** are `set` ops too:
  - Trado: `note_map` (a factory or user map name: `"General MIDI"`, `"Reza"`, `"MY DRUM CORE"`…) and `song_mode` (`true` = Song, `false` = Loop).
  - Casal: `track/name` (up to 32 bytes), `song_mode` and `synth_profile` (`"vital"`, `"surge-xt"`, `"arturia"`, or `""` for Generic).
- To change Casal `voice/strum` or `voice/passing` from `"none"` to an object, set the whole `<part>/voice`.
- `<part>/recipe` and `styles/<id>`: see *Recipes and styles over Link*.

### A whole song or kit

- **From a file:** `{"id": ..., "path": ...}`, relative to `~/Music/Pazo/` or the absolute `path` that `list_catalog` returns; other folders are refused. Pazo reads and validates it: never read a file only to send its content.
- **A Casal song with several tracks:** add `"track"` (name, or position from 1); without it Pazo takes the track named like the instance, or asks you to choose. The instance takes that track's name.
- **Not in a file:** `{"id": ..., "payload": ...}`, with one track for a Casal. Never rebuild a payload to change part of a song or kit: use `ops`.
- **`"replace_all": true`**, in the entry with `path` or `payload`, replaces what the instance holds; without it, dropping live content fails with `would_clear`. A whole Casal song needs it even in an empty instance. Get the user's OK before replacing their content; the defaults of a new instance need none.
- **Kit Key (Reza):** `{"id": ..., "kit_key": "A"}` tunes the kit so Kick A sits on that note, alone or with `ops`, `path` or `payload`. Never calculate it yourself.
- Settings go in a second call after a `path` or `payload` entry; entries reject unknown keys.

### Read the result

- On success you get `edit_id`, the `changes` and the new `view` of the touched parts, so the next edit needs no new read. Say which instances are `applied` and which `queued` (the playing part changes at its next boundary). You can edit a `queued` instance again: both edits are kept. `unchanged`: the ops changed nothing.
- **Always report** `revealed` (a longer `length` made old hidden steps audible), `warnings` (steps written past a lane's `length` are not heard) and `cancelled_patches` (the user edited a part before its queued edit landed, so that edit was dropped); offer to fix or reapply.
- `validation_failed` or `would_clear`: nothing was pushed; fix the entry.
- `conflict` or `conflict_reverted`: an instance changed or closed since the read. Never force it: say which one, then offer to read again and reapply.
- `error`: the plugin rejected a value (an unknown note map, for example); read `results[id].message` and fix it. `timeout`: the instance did not answer; check that it is still open. Do not retry blindly.
- `partial_rollback_failed`: read again and tell the user what state each instance is in.

### Undo

- *"Undo that"*: `revert_live_edit(edit_id)`, newest first. It undoes the edit in every instance, settings included (except a `Custom` note map, which has no name to go back to), and leaves alone the ones the user or a later edit changed. `Cmd+Z` in a plug-in undoes only that plug-in.
- If the same turn also changed the DAW through its MCP, undo that part with the MCP, or ask the user to. Report both sides.

## Recipes and styles over Link

**Steps written by hand do not survive the recipe.** While a part has a `recipe`, moving X/Y or pressing Reroll, in the plug-in or by a Link edit, writes its steps again. Put a change the user wants to keep into the style (`styles/<id>`), or drop the recipe by sending the whole part (`set` on its path) without `recipe`. For the same reason, do not follow a recipe change with hand-written steps over its result. If a pull shows that steps the user had approved are gone, say so and offer to put them back before building on that part.

A pulled part carries its recipe **and** the steps it generated (Trado `rows`, Casal `lanes`), and the plugin keeps those steps as they are. Pazo therefore drops them when a batch changes a recipe, so the plugin generates the part again. Never rebuild a part by hand to "apply" a recipe.

- **Change a recipe.** `{"op": "set", "path": "2/recipe/x", "value": 0.9}` (Trado `x`/`y` are 0..1, Casal 0..100). Other paths: `2/recipe` (the whole recipe), `2/recipe/y|seed|style|pieces|ways|fill`, and Trado `2/fillsWheel`. The result lists the part under `regenerated`: `by: "plugin"` means its old steps were dropped and the plugin wrote new ones on this push (the `view` is read back from it); report what the new steps look like from that view. A Casal CC lane keeps its `controller`, which may be set in the same batch.
- **Explicit steps win.** If the same batch also writes steps of that part (`2/kick/5`, `2/lanes/gate/3`, a whole row, lane or part), its rows or lanes stay as sent and nothing is regenerated. To regenerate, change only the recipe (or style).
- **Locks.** Trado `locks` are respected: Pazo rewrites the unlocked rows from the new recipe and keeps every locked row as it is (`by: "pazo"`, `kept`). A Casal pattern with locked steps is refused with the lanes named, because Pazo cannot run Casal's generator around locks: edit its lanes explicitly, or free it in the same batch (`2/lanes/gate/locks` = `[]`).
- **Read a style.** Each view lists `styles` as `{path, id, name}`; `read_live_part(id, "styles/<id>")` returns the whole style. Casal keeps its styles on the first track.
- **Add or replace a style.** `{"op": "set", "path": "styles/<id>", "value": <style>}`; `value.id` must equal `<id>` (1..64 of `a-z`, `0-9`, `-`, `_`). It inserts the style, or replaces the one with that id, and every part whose recipe uses it is regenerated. To put a new style to use, send in one batch the style and `{"op": "set", "path": "2/recipe/style", "value": "<id>"}`.
- **Remove a style.** `{"op": "clear", "path": "styles/<id>"}`; it is rejected while a part's recipe still uses it.
- **Checks before the push.** The style goes through Pazo's validators and, when the installed `pazo-midi` has `info --style`, through the plugin's own parser (a choke clash of two hi-hats or a gap in the coverage of `anchor` is refused with the plugin's message). A Casal style is checked inside its whole song, as Casal's Link reads it, so its own voicings, strums and passing chords are accepted. Nothing is pushed on `validation_failed`.
- **Style files on disk.** Trado and Casal load `.style` (preferred) and `.json` user styles. `save_to_library` puts one there when the user wants to keep it; an open instance lists it the next time its style browser opens (if Trado's is already open, the user presses *Reload*). To use a style now, put it into the open song with `styles/<id>`: no file needed.

## Synths and the DAW

Pazo depends on no DAW MCP, and never changes the DAW project itself or Vital's MIDI Learn.

- **Which server:** if the client shows both the local `pazo-mcp` and a remote Pazo connector, always use the local one. Use `pazo-mcp` for native preset authoring and MIDI contract validation. For a requested live sound edit, an already connected synth or DAW MCP may control the open instance if it exposes the required parameters.
- **Presets:** editing a preset file does not reload it in the synth. Edit it (`edit_vital_preset`, `edit_surge_preset`), run `validate_audio` and tell the user to re-select it. Arturia's own browser does not open `.vstpreset` files: load them from the host's preset menu. Do not claim a preset was loaded unless a tool confirms it.
- **Without a DAW MCP:** for a new track, ask the user to insert the plug-ins (*Wiring a new track*, only the line for their DAW), then read the session and fill it.

### With a DAW MCP

Read its own documentation and discover its available operations: do not assume tool names, routing, preset access or metering. If a plugin seems unavailable, check its other discovery or insertion operations first.

1. **Read the project** (tempo, time signature, markers, tracks) and the Link instances before composing or adding tracks, and align parts and settings with them.
2. **Add and wire** each track as the open host requires (*Wiring a new track*). After adding, deleting, moving or renaming tracks, read the project again and address each track by the name or id from that read, never by an earlier index: a new track can land before the return tracks and shift them all.
3. **Verify the resulting track, device order and routing** by reading them back: check every element of that host's line or, for a host not listed, that the instrument's track receives the sequencer's MIDI output.
4. **Read the session again** after those same changes, and set each new instance: Trado's `note_map` to match its drum instrument; Casal's `track/name` and `synth_profile`; `song_mode` when the song has more than one part. Trado and Casal play live and need no MIDI clip.
5. **Prove that each track sounds**, one at a time, as soon as its part is pushed: render a few bars of it with the DAW MCP, or read its meter if the transport is already playing. Silence means the wiring is wrong (most often the sequencer is after the instrument or on another track): fix it before the next track. With no render or meter, report the track as wired, not heard, and ask the user to press play.

Limits:

- Never bypass Trado or Casal with DAW MIDI clips unless the user explicitly asks for raw MIDI. If Link fails, stop and report the error.
- Edit what is inside Trado, Casal and Reza only over Link; the DAW MCP is for tracks, chains, mixer effects and synth parameters.
- Do not delete user tracks or media, remove effects with user state, or overwrite or render project files without confirmation.

### Mix and sound on demand

For live synth edits, find the actual track and device or synth OSC endpoint, then query its parameter names, current values, ranges and units. Capture the old values or a restorable host snapshot before writing. Apply the smallest requested change, read it back, and measure audio when available. Keep the MIDI contract and unmentioned controls intact. Restore captured values when asked to undo, checking they have not changed since the edit. Parameter access varies by host and plugin version, including modulations, wavetables and FX. If needed controls are unavailable, edit the user's original preset offline with Pazo, validate it and explain how to reload. Live memory changes persist in a project only after the host saves it. Export a native preset only when the connected tool can actually save its current state or Pazo can reproduce and validate the changes in the original file.

- Change the mixer (volume, pan, sends, inserts, EQ, dynamics, master), an open Reza's levels, pan, room or master, or an open synth's parameters when the user asks. When you think one would help (a clipping peak, a part masking another, a level out of balance), say what and why in one line and wait for the OK. A DAW MCP's own advice to mix or master is not a request.
- Report only audio actually heard or measured. When metering is available, measure the section and verify each adjustment the user asked for or accepted; otherwise say so and ask them to listen.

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

A live request for an intro, a build, a new part or a preset is composition, not a small edit: read `CREATIVE-DIRECTION.md` first (`format_guide("pazo")`), above all §3 *Instruments & Integration Modes* and §6 *Sections, X / Y and Transitions*. Start from the part the user already likes and leave it untouched unless asked.

## Save and export

**What the DAW keeps.** Trado, Casal and Reza hold their songs and kits inside the DAW project, so they last only if the user saves it. A save can also miss Link edits: in Bitwig, Trado and Casal parts changed over Link came back in an older version after saving and reopening. Until the files below exist, do not tell the user the work is safe. If they ask whether closing the DAW loses the work, answer that first, then export.

1. **Folder:** the session's `~/Music/Pazo/<slug>/`. Only for a project Pazo did not start, ask once for the DAW project's name and take the slug from it.
2. **Export** after each large change the user accepts and before they close the DAW. Wait until no edit is `queued`, call `read_live_session`, then `read_live_part` for every part, every `styles/<id>` and, for Reza, `"master"` and voices `0..15`. Drop every `path` key and write with `write_workspace_file` (`overwrite=true` only for your own earlier export):
   - **Casal**, one `.casalsong` per instance: each part's `name`, `bars`, `key` and `chord` go to `parts[]`; the rest of it (`recipe`, `rate`, `voice`, `lanes`…) to the pattern at the same position in `tracks[0].patterns[]` (without `root` and `scale`, which repeat `key`); styles to `tracks[0].styles`. A CC lane that is off and has no `controller` takes `0`.
   - **Trado**, one `.tradosong`: parts as read, with `rows` turned from an object into a list of `{"instrument": <row>, ...}`; styles to the top-level `styles`.
   - **Reza**, one `.rezakit`: `master` and the 16 voices as the attributes of `<MASTER>` and `<VOICE>` (`format_guide("reza")` has the full file).
   - **Presets:** copy the `.vital` / `.fxp` files you made. Link cannot read a synth: what the user changed in its window is only in the DAW project.
3. **Check:** `validate_asset` on every file, and the same part count and `bars` as the live view. Give the full path of the folder and remind the user to save the project too.
4. **MIDI files.** When the user asks for `.mid` files, or to turn Trado or Casal tracks into editable MIDI clips, export as above and call `export_midi` on the `.tradosong` / `.casalsong` (a Casal song with several tracks: once per `track`). Never approximate the notes by hand or run `pazo-midi` from a shell.
5. **After a reopen**, `read_live_session` and compare with the export. If an instance came back older, say which and offer to restore it (its exported file as `path`, with `"replace_all": true`).
