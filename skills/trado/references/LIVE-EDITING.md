# Edit an open Trado song

1. Confirm the musician's active note map before introducing a role or named row. Use a confirmed route and leave the musician's current kit selection in place.
2. Call `read_live_session` and choose the intended Trado instance by its ID and track. If the pull is partial, pull again before editing. When Link is unavailable, the file tools remain available.
3. Use `read_live_part(id, part)` for the full part. Follow the returned slash-separated paths (never dots). Send `apply_live_edit` a batch of `{id, ops}` entries: `set` with `path` and `value` (e.g. `2/snare/15` → `1` for one step, `2/snare` → `{"steps": "..."}` for a row, `2/groove/swing` → `60` for a part field), `copy` with `from` and `path`, or `clear` with `path`. Use `add_part` with `from` and an optional `name` to append a copy, or `remove_part` with the part path.
4. Read the resulting views. A playing-part edit can be `queued` for a musical boundary. On a revision conflict, pull again and review the current song before retrying.
5. Call `revert_live_edit` with the returned `edit_id` to undo, newest first. For deliberate whole-song replacement, use `payload` instead of `ops` and review any `would_clear` result before setting `replace_all: true`.

The bridge views describe the song. Confirm the active map, downstream instrument and audible routing with the musician.
