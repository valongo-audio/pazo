---
name: trado
description: Author, customize and validate Trado (.tradosong) drum songs and embedded Drummer styles (.style), with Reza kit compatibility and Song Mode bar alignment. Use to compose custom drum grooves, fills, odd meters or multi-part drum arrangements for Trado or Pazo sessions.
---

# Trado — Drum Song & Drummer Style Authoring

Compose playable drum parts for **Trado**: 1–32 parts per song, written either as **Drummer recipes** (embedded ASCII-tablature styles driven by `x` complexity, `y` intensity, `pieces`, `ways`, `seed` and `fill`) or as **manual step rows** (exact hits, velocities, accents, flams, repeats, chance and millisecond offsets). Always save songs as `.tradosong`, never `.song`, which collides with Studio Pro project files; legacy `.song` files still load.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: `Trado VST3` (or `Trado AU` on macOS). If it is missing, tell the user with `doctor`'s fix hint and stop instead of writing unusable files.
- Reuse first (`list_catalog`: `trado_songs`, `trado_styles`): embed a fitting style.
- The drum instrument: if it is not one of Trado's 10 factory maps and has no user map, write its note map from evidence before the song (`references/NOTE-MAPS.md`).

## Brief & Questions

Get groove/subgenre, tempo, meter, sections (`parts` + `bars`), feel (tight or humanized/swung) and reuse-vs-scratch. Called by `pazo`, ask that agent (`pazo`'s intake rule governs). Called by a person, ask 1–3 closed questions (recommended first); state minor defaults in the summary.

## Quick Decision Rules

1. Recipe or manual:
   - Drummer recipes (`recipe` + embedded `styles`) for repeating 4/4 grooves that evolve across sections; `length` must be `16`, `32` or `64`.
   - Manual parts (`rows`) for exact hits, stops, breaks, intros, one-bar custom fills and any non-4/4 meter (`3/4` = 12 steps, `5/4` = 20, `6/8` = 12, `7/8` = 14, `12/8` = 24 at `1/16`).
   - `fill` (`beat`, `half`, `bar`) needs `length` `32` or `64` and matching `fills` in the style; 16-step parts ignore it.
2. Every part has `bars` (`1..64`), so Song Mode plays full sections; inside Pazo it must equal Casal's `parts[i].bars`. Every part also has an explicit `groove` object (`swing`, `humanize_velocity`, `humanize_timing_ms`, `accent_velocity`, `beat_emphasis`, `note_length`, `rate`): a song does not apply a style's `suggested` groove.
3. Every `recipe.style` names an `id` from the same song's top-level `styles` array.
4. Each instrument can have its own loop length (polymeter), rotation, direction, rate, swing and ms offset (`instruments`, `SONG-SCHEMA.md`): use them when the groove asks.
5. Trado cannot change host tempo or switch time signature mid-part, and a part holds at most 64 steps (4 bars of 16ths in 4/4). Declare these limits instead of faking a mid-song tempo change.

## Musical Craft

The user's prompt wins: keep grooves minimal or hypnotic when asked. Pick the groove family, feel and percussion layers from `references/GROOVE-PALETTE.md` for this brief, never one backbone by habit, and build styles with real X/Y travel (2–4 anchor levels, roles with `x`/`y` ranges, fills of every size).

- Main grooves: prefer `length: 32` or `64` (2–4 bars) over `16`, so bar 4 can carry turnaround kicks, ghost-note variations or Drummer `fills` (`beat`, `half`, `bar`).
- Transitions: short aligned parts of 1–4 bars (`Pre-Drop`, `Build A/B`, `Turnaround`, `Break Fill`) with `vel` ramps, `rep` (`2`–`4`) snare/tom rolls, 1–2 beat silences (`0000`) before a drop, and a `crash` on the downbeat of bar 1 of a new section.
- Dynamics across the song: contrast `velocity` accents and ghosts, `beat_emphasis`, `humanize_velocity`, `humanize_timing_ms` and cymbal texture (closed hat → open hat / ride) between intros, verses, builds and climaxes.

## Deep References

Read before authoring (also `format_guide("trado")`):

- `references/SONG-SCHEMA.md`: the `.song` / `.tradosong` JSON schema, 21 instrument roles, the Reza 16-row note map, manual row encoding and a worked example.
- `references/STYLE-AUTHORING.md`: the embedded Drummer `.style` schema, ASCII tablature rules, `anchor`, `roles`, `euclid`, `dynamics`, `feel`, `repeat`/`flam`/`chance` and `fills`.
- `references/GROOVE-PALETTE.md`: groove families with backbones and feel, percussion layers, X/Y-ready styles.
- `references/NOTE-MAPS.md`: the 10 factory maps, evidence for a user map, `create_trado_note_map`, writing songs for a map and applying it.

## Output Destination

- Always `~/Music/Pazo/<slug>/`: songs `<slug>.tradosong`, styles `<id>.style`, note maps `<kit>.xml`.
- When done, if it is reusable, ask **once** whether to keep it in Trado (not if already asked for; `pazo` asks for its whole session): `save_to_library` (a style adds `folder="<genre>"`; `.style`, `.json` also loads), then relay its `next`.

## Validation

1. Write strict UTF-8 JSON: no comments, no trailing commas, `schema: 1`, `type: "song"` or `type: "style"`.
2. Run `validate_asset` (or `pazo validate <file>`); it detects `.song`, `.tradosong` and `.style`. Fix every error until `valid: true`.
3. Trado is a MIDI sequencer, so audio validation does not apply to its files.

## Live Editing

Edit open Trado over Link: `read_live_session()` (`note_map`, `song_mode`), `read_live_part` if needed, `apply_live_edit` (`<part>/recipe`, `styles/<id>`, `note_map`, `song_mode`); `payload` only for a new song. Never bypass Trado with DAW MIDI clips; use manual `rows` outside `4/4`. Follow `format_guide("live")`.

**Never operate the DAW or plug-in UI** (no Computer Use, `osascript`, Accessibility clicks; never touch transport on your own): use Link, files, or an optional DAW MCP; if a step seems to need a click, check the DAW MCP's tools first; ask in one short sentence only if none can (*Reload* always needs the user).
