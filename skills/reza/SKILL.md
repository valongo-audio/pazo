---
name: reza
description: Author, sculpt, tune and validate Reza drum kits (.rezakit / <REZA version="1">) and single-voice presets (.rezavoice / <REZA_VOICE version="1">) on all 5 engines (CLUB, WARM, PCM, SNAP, REZA), with Kit Key tuning and Trado note-map compatibility. Use to create or customize drum voices or full kits for Reza or Pazo sessions.
---

# Reza — Drum Kit & Single-Voice Synthesis Authoring

Design pure-DSP drum kits (16 voices, `.rezakit`) or single-voice presets (`.rezavoice`) for **Reza**, laid out on Trado's 16-row note map and tuned to the song's key with Kit Key.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: `Reza VST3`. If it is missing, tell the user with `doctor`'s fix hint and stop instead of writing unusable files.
- Recommended: `Reza AU` (macOS) for offline audio checks in `validate_audio`, and `Reza/Kits` / `Reza/Voices` to reuse installed kits or voices via `list_catalog`.

## Brief & Questions

Before writing XML, get the brief: full kit (`.rezakit`) or single voice (`.rezavoice`), genre/aesthetic, engine character (CLUB, WARM, PCM, SNAP, REZA or hybrid), room/bus vibe (dry and punchy or spacious and glued), and the song key (`kit_key`) if tonal alignment matters.

- Called by another agent (such as `pazo`): ask that agent for any missing field that changes the result. Inside `/pazo`, Pazo's intake rule governs user questions.
- Called by a person: if kit vs. voice, genre/engine character or dry vs. roomy is missing, ask 1–3 closed questions in one round, each with a recommended option, before writing files.
- Minor defaults (filename, default folder, secondary percussion slots) need no question; state them in the summary.
- For a required custom kit, use `write_workspace_file` with the full XML. It creates parent directories and can replace a draft. If authoring is blocked, report the blocker and use a catalog kit only with the user's agreement.

## Five Synthesis Engines (`model`)

Decide reuse, customize or create, and pick engines, SCULPT and master per voice for the brief with `references/KIT-PALETTE.md`; never one machine by habit. Mix engines freely per voice within one kit:

| `model` | Engine | Kick A Base Pitch | Character & Best Use |
| :---: | :--- | :---: | :--- |
| `0` | **CLUB** | `52.75 Hz` | Hybrid club machine: fast kick sweep, bright snare/clap, sharp metallic hats & cymbals. |
| `1` | **WARM** | `47.70 Hz` | Warm analog sub: deep bridged-T kick, snappy electro snare, even 4-burst clap, square-bank hats/cowbell. |
| `2` | **PCM** | `64.30 Hz` | Crisp 8-bit dry PCM: 80s synthwave/pop/electro crack (`tune` shifts clock, `decay` shapes VCA). |
| `3` | **SNAP** | `55.00 Hz` | The WARM circuits with their own values: higher, shorter and tighter; lean kick, crisp hats & cymbals. |
| `4` | **REZA** | `50.00 Hz` | Free synth: body waveform (`syn_wave`), pitch mod (`syn_mod`), filtered/gated noise (`syn_noise_*`). |

## Core Sound-Design Rules

1. Complete XML: every `<REZA version="1">` has `<GLOBAL>`, `<MASTER>` (all 21 attributes) and all 16 `<VOICE index="0..15">` elements (all 50 parameter attributes plus routing attributes), as plain finite decimals with no units (`%`, `dB`, `st`, `Hz`). One missing, duplicate or out-of-range value rejects the whole file.
2. Pure DSP by default: leave `samplePath=""` and `sample_mix="0"`. Only when the user asks to layer one of their own WAV or AIFF files, set `samplePath` to its absolute path and raise `sample_mix`; say that such a kit only loads on a machine with that file.
3. Kit Key:
   - Saved `.rezakit` files keep `master_macro_tune="0"` and `master_macro_tune_scope="1"` (`Tonal`), so the kit is key-neutral on disk.
   - In a session, tune the live kit with `apply_live_edit(edits=[{"id": ..., "kit_key": "A"}])`, where the note is the song root. Pazo calculates `master/master_macro_tune` from Kick A as Reza's own Kit Key menu does; never calculate it yourself. Clap, Hats, Crash, Ride and Shaker stay unshifted. `validate_audio` with `kit_key` applies its own tuning and does not read the open kit.
4. Mix hygiene:
   - `outputBus="0"`, `mute="0"`, `solo="0"`; `chokeGroup="1"` on Closed Hat (`3`) and Open Hat (`4`).
   - `vol` around `-4..+1.5 dB` and `pan="0"` on Kick A/B and Snare A; subtle pan on hats, toms and percussion.
   - Kicks dry (`room_send="0"`); `12..35` send on snares, claps and toms into Space/Room; on `<MASTER>`, `master_room_duck` (`20..50` in club genres) plus `master_glue` / `master_drive` / `master_clip="1"` for cohesion.
   - Acoustic/pop kits (e.g. ballads): subtle `master_humanize` (`30..50`), `master_snare_buzz` (`15..30`), warm `master_room_size` (`35..50`), `master_drive_mode="0"` (Soft).
5. Format: `.rezavoice` (`<REZA_VOICE version="1">`, no routing, mixer, room, EQ or comp attributes) for one standalone voice; `.rezakit` (`<REZA version="1">`) for a full 16-voice kit.

## Deep References

Read before writing XML (also `format_guide("reza")`):

- `references/KIT-AND-VOICE-SCHEMA.md`: the 21 `<MASTER>` attributes, the 16-voice slot/MIDI map, the 50 `<VOICE>` attributes, the `<REZA_VOICE version="1">` schema, per-instrument recipes and copy-ready XML skeletons.
- `references/KIT-PALETTE.md`: reuse vs create, engines by target sound, character recipes, tuned percussion.

## Output Destination

- Always `~/Music/Pazo/<slug>/`: kits `<slug>.rezakit`, voices `<slug>.rezavoice`.
- When done, if it is reusable, ask **once** whether to keep it in Reza (not if already asked for; `pazo` asks for its whole session): `save_to_library`, then relay its `next`.
- If the user wants a host preset, convert the finished file: `export_vstpreset` (VST3, any OS) or `export_aupreset` (Audio Unit, macOS).

## Validation

1. Check schema and ranges with `validate_asset` (`.rezakit` and `.rezavoice`); fix every error until `valid: true`.
2. Check real audio with `validate_audio(items=[{"path": "<kit_or_voice>", "kit_key": "<optional tonic>"}])`. It checks that no unmuted voice is silent, reports peak and active RMS per voice, checks master combined-hit headroom (`peak < 0.98`) and, when `kit_key` is passed, that Kick A's fundamental is near the tonic. Iterate on failing voices, headroom or pitch until `status == "passed"`.
3. If `validate_audio` returns `status == "unavailable"`, tell the user that the XML passed but real audio was not checked, with the returned `reason`.
4. Never claim how a kit or voice sounds: report only measured metrics and leave the listening verdict to the user.

## Live Editing

To change an open Reza kit over Link: `read_live_session()` returns a view, not XML; call `read_live_part(id, "master" or voice index)` only if needed; `apply_live_edit` with `ops` (`voice/<index>/<attr>`, `master/<attr>`). To load a whole kit send `{"id", "path"}` with its `.rezakit` (yours, or one from `list_catalog`), plus `"kit_key"` if the song has a root. Never edit Reza's internal voice parameters through a DAW MCP's FX parameter tools; when inserting a drum track via a DAW MCP, verify that Trado sends MIDI to Reza. Follow `format_guide("live")`.

**Never operate the DAW or plug-in UI** (no Computer Use, `osascript`, Accessibility clicks; never touch transport on your own): use Link, files, or an optional DAW MCP; if a step seems to need a click, check the DAW MCP's tools first; ask in one short sentence only if none can.

## Quick Mode

An opt-in shortcut for a single asset. It applies only on an explicit request (*quick*, *fast*, *rápido*, *sin validar*, or a calling agent passing `mode=quick`); never inside a `pazo` skill session, never for factory banks, and never when audio validation is asked.

Read `references/QUICK-MODE.md` and follow it; it replaces the questions, validation and iteration steps above.
