# Live Session Editing (Any Open DAW Over Link)

After delivering via **either Path 1 or Path 2**, when the user asks to edit or iterate on the **already-open DAW session** (without regenerating a `.dawproject`/`.rpp`/`.mdproject` or saving song files first), use Pazo's in-memory **Pull/Push** bridge tools:

1. **Pull live state first (`read_live_session`):**
   - Pulls every open **Casal**, **Trado**, and **Reza** instance from plugin memory (unsaved tweaks included). Each instance comes as a compact `view`, never a payload: Pazo keeps the payloads. Every part, lane, row and voice carries its `path`; `hidden` counts content that is stored but not shown.
   - If `status == "bridge_unavailable"`, tell the user `pazo-link` or an open Link session is not available and fall back to `.dawproject`/`.rpp`/`.mdproject` mode. If `status == "busy"`, ask to retry once the other Pazo session finishes.
   - If `cancelled_patches` is non-empty, say a queued part edit was cancelled because the user edited that part before its boundary, and offer to reapply it.
2. **Confirm the playback workflow (see Playback Workflows in the `pazo` skill):**
   - If unsure whether the session is A or B (e.g. the user may have rebuilt it with scenes), ask once. In B, warn up front that the edit is not heard until the scene or clip is updated.
3. **Pair parts by position (`1..32`):**
   - Inspect `part_alignment` from `read_live_session()`. Trado and Casal follow each other by part index, not name. Always pair parts by position and treat names as labels; if names or `bars` differ at a position you need to edit, point out the mismatch to the user instead of guessing.
   - Work from the view. Call `read_live_part(id, part)` only when it is not enough (all lanes or rows uncut; for Reza, `part` is `"master"` or a voice index `0..15`). It reads memory, not the plugin: `not_pulled` means call `read_live_session` first; `invalid_path`, that the part does not exist.
4. **Edit by path (`apply_live_edit`):**
   - Send every touched instance in **one** call: `apply_live_edit(edits=[{"id": ..., "ops": [...]}, ...])`. Copy paths from the views.
     - `{"op": "set", "path": P, "value": V}`: a field, step, lane, row, voice or whole part (`2/lanes/gate/3`, `1/kick`, `voice/0/tune`, `master/<attr>`).
     - `{"op": "copy", "from": P1, "path": P2}`: part, lane, row or voice onto another of the same kind in that instance (a voice keeps its MIDI note and output).
     - `{"op": "clear", "path": P}`: empty a part, lane or row (CC lanes keep their `controller`).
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
7. **Synths & new tracks:**
   - Pazo never edits the open DAW project or mutates Vital's MIDI Learn. For a brand-new track, ask the user to insert the plugin in their DAW and then pull/push into it. To update a Vital or Surge XT patch, edit its `.vital`/`.fxp` file via `edit_vital_preset`/`edit_surge_preset` + `validate_audio` and tell the user to re-select it in the synth.
