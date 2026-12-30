---
name: trado
description: Author, customize and validate Trado (.tradosong) drum songs and embedded Drummer styles (.style), with Reza kit compatibility and Song Mode bar alignment. Use to compose custom drum grooves, fills, odd meters or multi-part drum arrangements for Trado or Pazo sessions.
---

# Trado — Drum Song & Drummer Style Authoring

Compose playable drum parts for **Trado**: 1–32 parts per song, written either as **Drummer recipes** (embedded ASCII-tablature styles driven by `x` complexity, `y` intensity, `pieces`, `ways`, `seed` and `fill`) or as **manual step rows** (exact hits, velocities, accents, flams, repeats, chance and millisecond offsets). Save songs as `.tradosong`: `.song` still loads, but Studio Pro uses it for its projects.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: `Trado VST3` (or `Trado AU` on macOS). If it is missing, tell the user with `doctor`'s fix hint and stop instead of writing unusable files.
- Reuse first (`list_catalog`: `trado_songs`, `trado_styles`): embed a fitting style.
- The drum instrument: if it is not one of Trado's 10 factory maps and has no user map, write its note map from evidence before the song (`references/NOTE-MAPS.md`).
- The track: the wiring depends on the DAW. Before inserting Trado or its instrument with a DAW MCP, call `format_guide("live")` and follow its line for the open DAW.

## Brief & Questions

Get groove/subgenre, tempo, meter, sections (`parts` + `bars`), feel (tight or humanized/swung) and reuse-vs-scratch. Called by `pazo`, ask that agent (`pazo`'s intake rule governs). Called by a person, ask 1–3 closed questions (recommended first); state minor defaults in the summary.

## Quick Decision Rules

1. Recipe or manual:
   - A Drummer recipe (`recipe` + embedded `styles`) keeps the part playable from Trado's X/Y pad and Reroll. It needs 4/4 and a `length` of `16`, `32` or `64`; `fill` needs `32` or `64`.
   - Manual `rows` play exactly what you write, in any meter (`3/4` = 12 steps, `5/4` = 20, `6/8` = 12, `7/8` = 14, `12/8` = 24 at `1/16`).
2. Set `bars` (`1..64`) in every part: it is the section's length in Song Mode, and inside Pazo it matches Casal's `parts[i].bars`.
3. **A new section does not restart the pattern.** Steps count from bar 1 of the song, so a 2-bar part that enters after an odd number of bars starts on its second bar. To start on step 1, the bars before the part must be a multiple of its pattern length (and of each `tracklen`).
4. A song does not apply a style's `suggested` groove: write the feel you want in the part's `groove`.
5. Each instrument can have its own loop length (polymeter), rotation, direction, rate, swing and ms offset (`instruments`), and each step its own chance, repeats, flam, offset and lap condition (`SONG-SCHEMA.md`).
6. Trado follows the host's tempo and meter, and a part holds at most 64 steps (4 bars of 16ths in 4/4). If the brief needs more, say so.

## Musical Craft

The groove is yours and the brief's; Trado only has to be able to play it. `references/GROOVE-PALETTE.md` shows how groove ideas map to Trado.

## Deep References

Read before authoring (also `format_guide("trado")`):

- `references/SONG-SCHEMA.md`: the song JSON, 21 instrument roles, the Reza note map, manual rows, lap conditions and a worked example.
- `references/STYLE-AUTHORING.md`: the embedded Drummer `.style` schema, ASCII tablature rules, `anchor`, `roles`, `euclid`, `dynamics`, `feel`, `repeat`/`flam`/`chance` and `fills`.
- `references/GROOVE-PALETTE.md`: how feel, the full map and X/Y map to Trado.
- `references/NOTE-MAPS.md`: the 10 factory maps, evidence for a user map, `create_trado_note_map`, writing songs for a map and applying it.

## Output Destination

- `~/Music/Pazo/<slug>/` or the user's path: songs `<slug>.tradosong`, styles `<id>.style`, note maps `<kit>.xml`.
- When done, if it is reusable, ask **once** whether to keep it in Trado (not if already asked for; `pazo` asks for its whole session): `save_to_library` (a style adds `folder="<genre>"`; `.style`, `.json` also loads), then relay its `next`.

## Validation

1. Write strict UTF-8 JSON: no comments, no trailing commas, `schema: 1`, `type: "song"` or `type: "style"`.
2. Run `validate_asset` (or `pazo validate <file>`); it detects `.song`, `.tradosong` and `.style`. Fix every error until `valid: true`.
3. Trado is a MIDI sequencer, so audio validation does not apply to its files.

## Live Editing

Edit open Trado over Link: `read_live_session()` (`note_map`, `song_mode`), `read_live_part` if needed, `apply_live_edit` (`<part>/recipe`, `styles/<id>`, `note_map`, `song_mode`); `payload` only for a new song. Write notes in Trado, not in DAW MIDI clips, unless the user asks for clips. Follow `format_guide("live")`.

**Operate the DAW or plug-in UI only when the user asks** (Computer Use, `osascript`, Accessibility clicks or keystrokes), never on your own initiative, and never touch transport on your own: use Link, files, or an optional DAW MCP first; if a step seems to need a click, check the DAW MCP's tools first; if none can, ask in one short sentence: the user does it, or asks you to do it on screen (*Reload* in the open style browser is such a step).
