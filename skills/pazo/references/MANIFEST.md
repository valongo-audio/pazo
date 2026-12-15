# Pazo Session Manifest Reference (`session.pazo.json`, Schema v1)

A Pazo session manifest describes a complete multi-track DAW session in portable JSON. Relative asset paths resolve against the manifest file's directory (`~` is expanded).

## 1. Top-Level Fields

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `schema` | int | no | `1` | Must be `1`. |
| `title` | string | yes | — | Session title (1–120 chars), written to `metadata.xml`. |
| `author` | string | no | `"Valongo Audio"` | Written to `metadata.xml` (`<Artist>`, `<Producer>`). |
| `genre` | string | no | `""` | Written to `metadata.xml` (`<Genre>`). |
| `comment` | string | no | `""` | Written to `metadata.xml` (`<Comment>`). |
| `tempo` | number | yes | — | Static project tempo in BPM (`20..666`). |
| `time_signature` | string \| object | no | `"4/4"` | `"N/D"` or `{"numerator": 1..32, "denominator": 1\|2\|4\|8\|16\|32}`. |
| `key` | string \| object | no | `null` | E.g. `"A minor"` or `{"root": "A", "scale": "Natural minor"}`. Automatically sets default `reza.kit_key` when omitted. |
| `daw` | string | no | `"bitwig"` | Read only by `build_dawproject`; omit it for REAPER and MorningDAW. `"bitwig"`, `"cubase"`, or `"studiopro"` (alias `"fender"`). Cubase/Studio Pro get all-VST3 Vital/Surge XT and need one manual MIDI Input pick per Trado/Casal track (reported in build warnings). |
| `synth_preference` | string | no | `"auto"` | `"auto"`, `"vital"`, or `"surge"` (advisory preference for multi-synth routing). |
| `song_mode` | bool | no | `true` | Default Song Mode for Trado and Casal tracks. |
| `scenes` | int | no | `8` | Bitwig Clip Launcher scenes (`1..32`). |
| `arrangement` | list | no | `[]` | Shared Song Mode section map (1–32 entries). Strongly recommended when pairing factory songs! |
| `fx_buses` | list | no | `[{"id":"fx1","name":"FX 1"}]` | Return buses (`id`, `name`, optional `color`, `volume`, `pan`, `mute`, `devices`). |
| `master` | object | no | `{}` | Master bus (`volume_db` or `volume`, `pan`, `mute`, `devices` for stock EQ/Compressor/Limiter/Gate). |
| `tracks` | list | yes | — | 1–64 track definitions. |

## 2. Shared `arrangement` (Song Mode Alignment)

Each entry in `arrangement` remaps BOTH Trado's parts and every Casal track's parts/patterns into identical synchronized slots with explicit `bars` (without modifying the source `.tradosong` or `.casalsong` files on disk), and automatically emits colored DAW timeline **Cue Markers** (`<Markers timeUnit="beats">`) in `project.xml` (falling back to Song Mode `parts[].bars` when `arrangement` is omitted):

```json
"arrangement": [
  { "name": "Intro",    "bars": 8,  "trado_part": "Intro",   "casal_part": "Intro" },
  { "name": "Groove 1", "bars": 16, "trado_part": 1,         "casal_part": "Verse" },
  { "name": "Break",    "bars": 8,  "trado_part": "Break",   "casal_part": "Break" },
  { "name": "Drop",     "bars": 16, "trado_part": "Drop",    "casal_part": "Chorus" },
  { "name": "Outro",    "bars": 8,  "trado_part": "Outro",   "casal_part": "Intro" }
]
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes | Section label (1–64 chars), written to both Trado and Casal part names. |
| `bars` | int | yes | Exact section duration in bars (`1..64`). Total 64–128 bars = ~2.5–4.5 min. |
| `trado_part` | int \| string | no | Source Trado part index (`0..31`) or exact/case-insensitive part name. Defaults to slot index `i`. |
| `casal_part` | int \| string | no | Source Casal part index (`0..31`) or exact/case-insensitive part name. Defaults to slot index `i`. |

**Validation rule:** If `song_mode: true` and `arrangement` is omitted, `validate_asset` rejects manifests where Trado and Casal have mismatched part counts or mismatched per-part `bars`, and warns if parts omit `bars` (causing short ~30–45 s loops).

## 3. Track Object & Chains

Allowed track keys: `name`, `role`, `chain`, `color`, `comment`, `volume` (`0..2`), `volume_db` (`-60..6`), `pan` (`0..1`, `0.5` = center), `mute`, `solo`, `sends`, `trado`, `reza`, `casal`, `vital`, `surge`, `insert_fx`, `midi_clips`, `instrument`.

`instrument` (only on `trado` and `midi` tracks): the name of the musician's own VST3 instrument, a string or `{"plugin": "Battery 4"}`. Pazo finds it on this machine at build time (REAPER's plugin scan or the plugin's `moduleinfo.json`); nothing is hardcoded. Bitwig, REAPER and MorningDAW add it after Trado with no state, so it loads with its own defaults and the musician picks the kit. REAPER needs the plugin scanned once. A name that is missing, ambiguous or not installed gives a warning and leaves the track MIDI only. Match the Trado note map to the kit.

Canonical roles: `drums`, `bass`, `chords`, `arpeggio`, `melody`, `pad`, `other` (aliases: `arp`, `lead`, `keys`, `piano`, `perc`, `fx`).

| `chain` | Required plugin blocks | Topology |
|---|---|---|
| `trado` | `trado` | `Trado (VST3 audioFX)` alone: it emits MIDI for the drum instrument the musician loads on the track |
| `casal_vital` | `casal`, `vital` | `Casal (VST3 audioFX) -> Vital (CLAP instrument)` |
| `casal_surge` | `casal`, `surge` | `Casal (VST3 audioFX) -> Surge XT (CLAP instrument)` |
| `vital` | `vital` | `Vital (CLAP instrument)` (+ optional `midi_clips`) |
| `surge` | `surge` | `Surge XT (CLAP instrument)` (+ optional `midi_clips`) |
| `reza` | `reza` | `Reza (VST3 instrument)` (+ optional `midi_clips`) |
| `midi` | *(none)* | Native `.dawproject` MIDI track with `midi_clips` |

`chain` may be omitted when unambiguously inferred from the plugin blocks present.

### Plugin Blocks

- **`trado`**:
  - `song` (required path to `.tradosong` — always use `.tradosong` for newly authored songs; legacy `.song` / `.json` also accepted)
  - `kit` (optional path to `<TRADOKIT>` XML; omitted = Trado's built-in 16-row note map; set it to match the musician's own drum instrument)
  - `link_send` (bool, default `true`), `song_mode` (bool, default manifest `song_mode`), `active` (`0..31`, default `0`), `channel` (`1..16`, default `1`), `sync` (bool, default `true`).
- **`reza`**:
  - `kit` (required path to `.rezakit` XML)
  - `kit_key` (pitch class e.g. `"D"`, `"F#"`, `"Bb"`; defaults to manifest `key.root` when set)
  - `tune_scope` (`"tonal"` default, or `"all"`), `kit_name` (optional display name; defaults to the manifest `title`), `midi_channel` (`0..16`, default `0` = Omni).
- **`casal`**:
  - `song` (required path to `.casalsong` / `.json`)
  - `track` (optional track name inside `.casalsong`; matched by role if omitted)
  - `synth_profile` (defaults to `"surge-xt"` for `casal_surge` and `"vital"` for `casal_vital`; `""` for Generic), `link` (bool, default `true`), `song_mode` (bool, default manifest `song_mode`), `follow_trado` (bool, default `true`), `active` (`0..31`), `own_harmony` (bool).
- **`vital`**:
  - `preset` (required path to `.vital` JSON), `role` (optional role override).
- **`surge`**:
  - `preset` (required path to Surge XT `.fxp`), `role` (optional role override).

### Portable `.dawproject` Stock FX Devices (`tracks[].insert_fx`, `fx_buses[].devices`, `master.devices`)

Portable `.dawproject` v1.0 stock DSP devices (mapped automatically to each target DAW's native stock processors):
- `{"type": "eq", "name": "EQ", "bands": [{"type": "highPass|lowPass|bandPass|lowShelf|highShelf|bell|notch", "freq": 20..20000, "gain_db": -24..24, "q": 0.1..16, "order": 1..8}], "input_gain_db": 0, "output_gain_db": 0}`
- `{"type": "compressor", "name": "Compressor", "threshold_db": -60..0, "ratio": 1..100, "attack_ms": 0.2..200, "release_ms": 10..2000, "input_gain_db": -20..20, "output_gain_db": -20..20, "auto_makeup": false}`
- `{"type": "limiter", "name": "Limiter", "ceiling_db": -36..0, "input_gain_db": -36..36, "release_ms": 10..10000}`
- `{"type": "gate", "name": "Gate", "threshold_db": -120..0, "range_db": -120..0, "attack_ms": 0.1..100, "release_ms": 1..1000}`

### Sends & Headroom Guidance

- `sends`: `[{"bus": "fx1", "level": 0.25, "enabled": true}]`
- Instrument calibration: Vital presets sit around `-14..-12 dBFS` RMS; Reza kits peak below `-0.5 dBFS`.
- Set `volume_db` and `pan` to match the musical hierarchy of the genre and instrumentation while keeping ~`-6 dBFS` pre-master headroom (pull polyphonic/supporting layers down proportionally when many tracks sound together).

## 4. Complete Minimal Example

```json
{
  "schema": 1,
  "title": "Tide Tables",
  "author": "Valongo Audio",
  "genre": "House",
  "tempo": 124,
  "time_signature": "4/4",
  "key": { "root": "A", "scale": "Natural minor" },
  "daw": "bitwig",
  "song_mode": true,
  "arrangement": [
    { "name": "Intro",   "bars": 8,  "trado_part": 0, "casal_part": 0 },
    { "name": "Groove",  "bars": 16, "trado_part": 1, "casal_part": 1 },
    { "name": "Break",   "bars": 8,  "trado_part": 2, "casal_part": 2 },
    { "name": "Drop",    "bars": 16, "trado_part": 3, "casal_part": 1 },
    { "name": "Outro",   "bars": 8,  "trado_part": 0, "casal_part": 0 }
  ],
  "tracks": [
    {
      "name": "Drums",
      "role": "drums",
      "volume_db": -0.5,
      "pan": 0.5,
      "trado": { "song": "./drums.tradosong", "link_send": true, "song_mode": true },
      "reza": { "kit": "./kit.rezakit", "kit_key": "A", "tune_scope": "tonal" }
    },
    {
      "name": "Bass",
      "role": "bass",
      "volume_db": -5.5,
      "pan": 0.5,
      "casal": { "song": "./harmony.casalsong", "track": "Bass", "synth_profile": "surge-xt" },
      "surge": { "preset": "./presets/bass.fxp", "role": "bass" }
    },
    {
      "name": "Pad",
      "role": "pad",
      "volume_db": -11.0,
      "pan": 0.5,
      "casal": { "song": "./harmony.casalsong", "track": "Pad", "synth_profile": "vital" },
      "vital": { "preset": "./presets/pad.vital", "role": "pad" }
    }
  ]
}
```
