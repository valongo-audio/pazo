---
name: surge-preset
description: "Open-ended sound design, reference matching and audio validation of original Surge XT (.fxp) synth presets: any timbre the brief calls for, with zero-config MIDI expression and mix-hygiene checks. Works on its own or delegated by Pazo."
---

# Surge XT Preset Authoring

Design original `.fxp` presets from scratch with `pazo-mcp` (`create_surge_preset`, `edit_surge_preset`, `describe_surge_preset`, `list_surge_parameters`, `validate_asset`, `validate_audio`, `compare_preset_audio`), standalone or for Pazo, with no external repository. The sound is yours to invent; validation checks only integration and mix health.

## Prerequisites

Call `doctor` first unless the environment was already checked in this conversation.

- Required: Surge XT (`"surge"` in `doctor().available_synths`). If it is missing, tell the user with `doctor`'s fix hint and stop.
- Recommended: `Surge XT AU` on macOS for offline audio checks in `validate_audio` and `compare_preset_audio` (on Linux and Windows audio checks report `status: "unavailable"`; static checks still run), and `Surge XT User Patches` for reuse via `list_catalog(category="surge_presets")`.
- Optional: Additional Content for `list_catalog(category="surge_wavetables")`, installed on request (`pazo install-surge-content` or `pazo setup --surge-extra-content`) into Surge XT's user data folder. Pazo works without it (built-in `.wt` wavetables).
- On an audio-validation notice from `doctor`, note whether audio validation is available.

## Brief & Questions

Before any parameter or file, get from the request:

- Role: `bass`, `chords`, `arpeggio`, `melody` or `pad`.
- Genre and tempo (envelope timing, delay feel, filter bite).
- Character: 3–4 concrete adjectives (*warm, woody, resonant, intimate*, not *nice*).
- Movement over a note and a phrase, from the brief, not habit.
- Dynamics: what soft notes and accents do (level, timbre, attack, or nothing).
- Space: how much and what kind; fully dry is valid.
- Reference: none, a WAV path, a local AU synth (only on macOS, through `pazo au-render`), or a described hardware family.
- Destination and count (one patch, a pack, or one per `.casalsong` track).

If role, character, or description-vs-reference is unclear, clarify before writing files. Called by another agent (such as `pazo`), ask that agent: it holds the session context, and inside `/pazo` Pazo's intake rule governs user questions. Called by a person, ask one round of 1–3 closed questions, each with a recommended option. Minor defaults (destination folder, filename, preset name) need no question; state them in the summary.

## Three Modes

In every mode, pick the output path and each patch's identity first, then author all patches in parallel with `create_surge_preset` and validate them together.

### Mode 1 — From a Musical Description

1. Check `list_catalog(category="surge_presets")` (or `"surge_wavetables"` for installed tables) only when reuse makes sense; for custom sound design, synthesize patches and mathematical `.wt` wavetables from scratch.
2. Decide each sound's identity: its source (one of 11 oscillator algorithms: `classic`, `modern`, `wavetable`, `window`, `fm2`, `fm3`, `string`, `twist`, `alias`, `sh_noise`, `sine`; scene FM, ring modulators, noise), whether it needs a filter and which model, the waveshaper, and its envelope. In a set, every track gets a clearly different architecture unless the brief asks otherwise. If the other synth clearly suits the sound better (a Karplus pluck, a formant vocal), say so first.
3. `list_surge_parameters()` lists unit suffixes (`_hz`, `_ms`, `_s`, `_pct`, `_db`), oscillator/filter/waveshaper/FX enums, `.wt` specs, role hygiene and layout conventions.
4. Author with `create_surge_preset(output_path=..., preset_name=..., role=..., comments=..., params=..., wavetables=..., fx=..., modulations=..., macro_names=...)`. Unmute the oscillators you want and turn on only the filters and FX the sound needs.

### Mode 2 — From a Reference (WAV, Local AU, or Hardware Family)

Capture the recognizable timbral DNA of a reference without cloning or sampling it. Read `references/REFERENCE-MATCHING.md` and follow it, including its iteration rules.

### Mode 3 — For a `.casalsong`

1. Read its `name`, `bpm`, `key`, `description`/`tags`/`energy`, and each track's `name`, `voice` and actual MIDI note range.
2. Make one preset per track, not per part. Take the role from name and voice (`Bass` → `bass`, `Chords` → `chords`, `Arp` → `arpeggio`, `Melody`/`Lead` → `melody`, `Pad` → `pad`) and state any ambiguous call.
3. Fit octave, low cut (`lowcut_hz`) and Conditioner side low-cut to the track's note range, and make `CC 1`, `CC 74`, velocity and `±2 st` pitch bend do something musical where the song uses them.

## Quality Bar

Valid is not enough. An excellent preset:

- Sounds full and intentional at rest (`CC 1 = 0`, `CC 74 = 0`, Macros at `0.0`).
- Follows from the brief: source, filter (or none), envelope and space fit the genre, character and role.
- Has clear `CC 1` and `CC 74` travel with `peak < 0.98` throughout: `CC 1` adds intensity in whatever way suits (FM depth, shape, drive, cutoff, vibrato, unison, level…); `CC 74` changes character or space.
- Responds to velocity as the part needs: timbre, level, attack, or deliberately nothing.
- Names each Macro for what it audibly does.
- Uses Surge XT's depth when it helps: embedded `.wt` wavetables (custom harmonic, formant, pulse or sample frames, smooth `Morph` modulation), the oscillator algorithms of Mode 1, scene FM, ring mod, noise colour, dual filters with feedback, 40+ waveshapers, the full FX rack.
- Is mix-ready: tight mono low end on `bass`, Scene low cut `~80–130 Hz` on poly roles, safe soft-clip and Conditioner headroom, resting RMS inside the `validate_audio` window.

## Synth Strengths & UI Organization

Every parameter is open. `create_surge_preset` / `edit_surge_preset` enforce only these conventions (details in `references/CONTRACT.md`):

- Neutral start: Scene A only (`scene_active = 0`; Scene B is unused), no filter, no waveshaper. The role adds only mix hygiene (play mode, polyphony, `vca_velsense`, Scene low cut, bass width, safety chain).
- Every unmuted oscillator needs `oscN_type` in the call, or `wavetables={N: ...}` (embeds a pure-math `.wt`; `oscN_type` defaults to `wavetable`, an explicit `window` is kept). Noise and ring modulators count as sources.
- Macros 1–4: free names (`macro_names`), each wired to something audible, resting at `0.0`. Macros 5–8 are optional and named only when wired.
- FX rack: `Send 1` (`fx5`) Reverb 2 and `Send 2` (`fx6`) Delay, silent until you raise `send1`/`send2`; `Global 1` (`fx7`) transparent soft-clip ceiling; `Global 2` (`fx8`) Conditioner (side low-cut). `A1`/`A2` and the rest are yours.
- `comment`: one line on the sound and what each Macro does.

## Output Destination

- Standalone default: Surge XT's user patches folder (`~/Documents/Surge XT/Patches/Pazo/<Role>/` on macOS/Windows, `~/.local/share/surge-xt/patches/Pazo/<Role>/` on Linux).
- Delegated by `pazo`: `~/Music/Pazo/<slug>/presets/`.
- Factory or custom bank: the exact directory the caller passes.

## Validation

- Use `validate_asset` for static `.fxp` checks after hand edits. Always validate all authored presets in one `validate_audio(items=[{"path": "...", "role": "<role>"}, ...])` call, so Surge XT AU is reused across the batch.
- Fix only failing presets (RMS, peak, bass `< 120 Hz` mono ratio, velocity, `CC 1` or `CC 74` delta, 4-note chord peak) with `edit_surge_preset`, and re-run `validate_audio` on those until `status == "passed"`.
- If `validate_audio` returns `status == "unavailable"`, tell the user that static checks passed but audio was not checked, with the returned `reason`.
- You do not hear audio: never claim how a preset sounds. Report output paths and only measured metrics from `validate_audio` and `compare_preset_audio` (RMS, peak, centroid/band/stereo/tail deltas, distance terms) and leave the listening verdict to the user.

## Non-Negotiable Rules

1. Synthesize from scratch: never read, edit or copy factory or third-party Surge XT libraries (`patches_factory/`, `patches_3rdparty/`).
2. Set `author="Valongo Audio"`. No third-party synth, brand, artist or album names in filenames, `preset_name`, `category`, `comments`.
3. Zero-config MIDI (`mpeEnabled = 0`): Channel 1 only; pitch bend `±2 st` (`a_pbrange_up = 2`, `a_pbrange_dn = 2`); active `mod_wheel` (`CC 1`, Casal's intensity lane) and `Macro 3` (`CC 74`, Casal's character lane) modulations, routed wherever suits the sound.
4. With `mpeEnabled = 0` the `Timbre` modsource ignores `CC 74`, so Pazo maps `CC 74` to `Macro 3` in `<customcontrol_map>`. State any MIDI or contract conflict with the request up front; never work around it silently.
5. Tidy patch: mute unused oscillators and switch off unused filters and FX slots, so it opens legible.

## Deep References

Read before authoring or troubleshooting (also `format_guide("surge")`):

- `references/CONTRACT.md`: Casal ↔ Surge XT v1 MIDI contract, UI Organization Standard, modsource IDs, per-role bounds, audio thresholds.
- `references/AUTHORING.md`: parameter scales, `a_vca_velsense` polarity, `CC 74 → Macro 3`, headroom and gain staging, the synthesis palette, mix frequency rules.
- `references/QUICK-MODE.md` only when Quick Mode applies; `references/REFERENCE-MATCHING.md` only when the brief gives a reference or names a hardware family (it holds the hardware-family DNA tables).

## Quick Mode

An opt-in shortcut for a single asset. It applies only on an explicit request (*quick*, *fast*, *rápido*, *sin validar*, or a calling agent passing `mode=quick`); never inside a `pazo` skill session, never for factory banks, and never when audio validation is asked.

Read `references/QUICK-MODE.md` and follow it; it replaces the questions, validation and iteration steps above.
