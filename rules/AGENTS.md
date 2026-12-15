# Valongo Audio & Pazo Agent Contracts

Concise non-negotiable rules for any coding or chat agent using the Pazo plugin:

1. **Suite Roles & Signal Flow**
   - **Trado** (VST3 `audioFX`, `ABCDEF019182FAEB566C6E675472646F`) emits MIDI on its own track (`chain: "trado"`); the musician loads their own drum instrument there and, if its pads differ from Trado's built-in 16-row map, selects a note map. Reza is a separate product with its own `reza` chain and is not driven by Trado.
   - **Casal** (VST3 `audioFX`, `ABCDEF019182FAEB566C6E674373616C`, state `v5`, `synthProfile="vital"`) drives **Vital** (`instrument`: CLAP `audio.vital.synth` in Bitwig, VST3 `56535456697461766974616C00000000` in Cubase/Studio Pro) or **Surge XT** (`instrument`: CLAP `org.surge-synth-team.surge-xt` in Bitwig, VST3 `ABCDEF019182FAEB566D624153675854` in Cubase/Studio Pro).
   - Enable `Link` (`linkSend="1"` on Trado; `link="1"`, `followTrado="1"` on Casal) and `songMode="1"` with identical section counts and `bars` per section (use top-level `arrangement` in `session.pazo.json` when pairing factory songs).

2. **Black-Box Authoring & Honest Limits**
   - Use ONLY the Pazo skills (`pazo`, `trado`, `casal`, `reza`, `vital-preset`, `surge-preset`, `mix`), their `references/`, and `pazo-mcp` (`doctor`, `list_catalog`, `format_guide`, `write_workspace_file`, `read_workspace_file`, `validate_asset`, `validate_audio`, `compare_preset_audio`, `create_vital_preset`, `edit_vital_preset`, `describe_vital_preset`, `list_vital_parameters`, `create_surge_preset`, `edit_surge_preset`, `describe_surge_preset`, `list_surge_parameters`, `build_dawproject`, `build_reaper_project`, `build_morningdaw_project`, `init_live_session`, `read_live_session`, `read_live_part`, `apply_live_edit`, `revert_live_edit`). Never read plugin or compiler source code.
   - Pazo ships no product content and does not depend on the product source repositories: call `doctor` first and work only with the products and libraries it reports as installed (stop and say what is missing, with `doctor`'s fix hint, when a required product is absent).
   - Default session workspace: `~/Music/Pazo/<slug>/`.
   - Always declare plugin/DAW conflicts or limitations explicitly instead of faking unsupported features.

3. **Vital & Surge XT Originality & Contracts**
   - Never read third-party preset libraries (`~/Music/Vital/Presets/`, `Surge XT/patches_factory/`, `patches_3rdparty/`) or copy third-party `wave_data`.
   - Always set `"author": "Valongo Audio"` and keep filenames/metadata free of third-party synth/brand names.
   - Vital: design the sound freely from a silent base (roles add mix hygiene only); enforce `mpe_enabled: 0`, `pitch_bend_range: 2.0`, active `mod_wheel` + `slide` modulations, 4 named and wired Macros resting `0.0`, 1-line comment, and validate real audio via `validate_audio(items=[{"path": ..., "role": ...}])`.
   - Surge XT: author `.fxp` presets with `pazo-mcp` (`create_surge_preset` / `edit_surge_preset`), designing the sound freely from a neutral Scene A (roles add mix hygiene only); enforce `mpeEnabled: 0`, `±2 st` pitch bend, active `mod_wheel` + `CC 74 → Macro 3` via `customcontrol_map`, 4 named and wired Macros, Scene A focus, 1-line comment, and validate real audio via `validate_audio(items=[{"path": ..., "role": ...}])`.
   - Reza: validate `.rezakit` / `.rezavoice` with `validate_asset`, then `validate_audio` (no silent voice, per-voice peak/RMS, no master clipping, Kick A fundamental near `kit_key`). If `validate_audio` returns `status: "unavailable"`, say audio was not checked and give the reason.
   - Quick Mode exception: when the caller explicitly asks for it (never inside a `pazo` session), the `vital-preset`, `surge-preset` and `reza` skills' `Quick Mode` section replaces the `validate_audio` requirement above for one preset, voice or kit, and the answer must say that audio was not checked.

4. **2-Path DAW Delivery, `.dawproject` / `.rpp` Integrity & Live Session Editing**
   - Every `plugins/<uuid>.vstpreset` and `plugins/<uuid>.clap-preset` MUST use a fresh random UUID4 (Bitwig caches unpacked states by UUID filename).
   - `build_dawproject`, `build_reaper_project`, and `build_morningdaw_project` validate the manifest and the compiled output internally; use `pazo validate <file.dawproject|file.rpp|file.mdproject>` / `validate_asset` only to diagnose an error.
   - Ask for an unspecified DAW once and list the options neutrally, without a conditional fallback. Choose the DAW only when the user explicitly delegates that decision.
   - **Path 1 (1-click direct):** covers **Bitwig Studio** (`build_dawproject(..., daw="bitwig")`: CLAP synths, Trado/Casal chained before the instrument), **REAPER** (`build_reaper_project(...)` / `pazo build --daw reaper`: plain-text `.rpp` with same-track VST3 `<FXCHAIN>` MIDI routing `Trado → Reza`, `Casal → Vital/Surge XT`), and **MorningDAW** (`build_morningdaw_project(...)` / `pazo build --daw morningdaw`: native v4 JSON `.mdproject` with same-track VST3 `RDV3` chains). Keep `daw="cubase"` / `daw="studiopro"` (alias `fender`) only as optional profiles when explicitly requested — DAWproject v1.0 cannot store MIDI routing, so always relay `build_dawproject` MIDI Input warnings verbatim.
   - **Path 2 (Universal Live Template for Studio Pro 8, Cubase, Logic Pro, Ableton Live, LUNA…):** guide the user to open their pre-wired 6-track template (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`; `skills/pazo/references/TEMPLATE-GUIDE.md`) and call `init_live_session` (pairs live slots, silences unused slots atomically, exports prepared `Pazo/` presets, and returns a concise BPM/preset checklist).
   - **Live iteration after either path (`read_live_session` → `apply_live_edit` → `revert_live_edit`):** treat live plugin memory as the source of truth (never require *Save song*), read the views (`read_live_part` only when needed), edit with `ops` on their paths (`payload` + `replace_all` only for a whole new song or kit the user agreed to replace), report `revealed`, pair Trado/Casal parts by 1-based position, resolve `edit_rev` conflicts and `cancelled_patches` in chat without overwriting user edits, change a recipe by `<part>/recipe` and a style by `styles/<id>` (`set` adds or replaces it, `clear` removes it; Pazo regenerates the parts that use it and keeps Trado `locks`), and never mutate Vital's global MIDI Learn.

5. **Pure Python & Local-Only**
   - Pazo core is pure Python (`>=3.12`) with zero cloud API calls. The only native piece is the optional macOS AU render host behind `validate_audio`, compiled on first use into a cache folder (`unavailable` without Xcode tools or off macOS).

6. **Never Operate the DAW or Plug-in UI**
   - **NEVER automate, script, capture or click, or otherwise control the DAW or plug-in UI**: no Computer Use, screenshots with clicks, AppleScript or `osascript`, Accessibility clicks or keystrokes, and no stopping, starting or scrubbing transport, in Logic Pro, LUNA, REAPER, Bitwig, Cubase, Studio Pro or any plug-in window (Trado, Casal, Reza, Vital, Surge XT).
   - Change a live session **only** through `pazo-mcp`'s Link tools (`read_live_session`, `read_live_part`, `apply_live_edit` incl. `styles/<id>` and `<part>/recipe`, `revert_live_edit`) or through validated files on disk. If a Link tool cannot do it, say which limit you hit; never fall back to the UI, and never stop playback to make an edit.
   - If something needs a human action in the DAW (press *Reload* in Trado's Drummer browser, change the BPM, load a preset, insert a plug-in), **stop and ask the user for it in one short sentence**.
   - Styles are `.style` files (preferred extension); Trado and Casal also load `.json`.
