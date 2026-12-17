# Universal 6-Track DAW Template Guide (Path 2)

Use this **one-time setup** for any DAW outside Path 1 (`Bitwig Studio` `.dawproject`, `REAPER` `.rpp`, or `MorningDAW` `.mdproject`): **Fender Studio Pro 8**, **Cubase**, **Logic Pro**, **Ableton Live**, **LUNA**, and similar hosts.

You wire MIDI routing **once**, save the project as a DAW template, and never touch MIDI routing again. When Pazo runs `init_live_session` (or `pazo link init`), one atomic `pazo-link push` loads every used **Trado**, **Reza**, and **Casal** slot, silences every unused slot automatically, exports prepared `Pazo/` synth/kit presets, and returns a short BPM + preset checklist.

---

## 1. The 6 Template Tracks

Create 6 tracks with these exact names so `pazo-link` reports clear labels for deterministic slot pairing (`Arp` pairs with `arpeggio`, `Lead` pairs with `melody`, `Chords` pairs with `chords`/`keys`):

| # | Track Name | Driver Plugin | Instrument | Pre-Wired MIDI Routing |
|---|---|---|---|---|
| 1 | `Drums` | `Trado` (`Trado MIDI` AU in Logic) | `Reza` | `Trado → Reza` (16-row Reza note map, Omni) |
| 2 | `Bass` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` (Ch 1, `±2 st` bend, `CC 1`, `CC 74`) |
| 3 | `Chords` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 4 | `Arp` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 5 | `Lead` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |
| 6 | `Pad` | `Casal` (`Casal MIDI` AU in Logic) | `Vital` or `Surge XT` | `Casal → Synth` |

### Template Rules & Flexibility

- **Dual-synth templates:** You can put **Vital** on some tracks (for example `Bass`, `Lead`) and **Surge XT** on others (for example `Chords`, `Arp`, `Pad`), or pick the generated preset from the returned checklist when swapping Vital ↔ Surge XT on a slot.
- **Unused slots are silenced automatically:** If a session uses only 3 or 4 tracks (for example `Drums`, `Bass`, `Chords`), `init_live_session` pushes a valid empty/silent `.casalsong` (all `gate` steps `0`) to `Arp`, `Lead`, and `Pad` in the **same atomic push** — and an empty `.tradosong` to `Trado` if the session has no Trado drums — so notes from a previous song never linger when you press Spacebar.
- **Adding an extra track:** Need a second `Pad`, a dedicated `FX`/`Other` synth, or an extra percussion layer? Just **Duplicate Track** on an existing `Casal` + synth track in your DAW, rename it (e.g., `FX` or `Pluck`), and run `init_live_session` (or `read_live_session` → (`read_live_part`) → `apply_live_edit` to populate it live).
- **Link & Song Mode:** Keep `Link` enabled (`linkSend` on Trado; `Link` + `Follow Trado` on Casal) so section transitions stay locked across all 6 tracks.

---

## 2. One-Time MIDI Routing by DAW

### Fender Studio Pro 8

1. Create 6 Instrument Tracks named `Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`.
2. On `Drums`, load **Reza** as the instrument and insert **Trado** (VST3) on the track's **Inserts**. In the track inspector's **In** (MIDI Input) dropdown, choose `Drums · Inserts · Trado/MIDI Output 1` (or the `Trado` MIDI output source).
3. On `Bass`, `Chords`, `Arp`, `Lead`, and `Pad`, load any instrument you like (**Vital** and **Surge XT** get Pazo's presets), insert **Casal** (VST3) on the track's **Inserts**, and set each track's MIDI **In** to `<Track> · Inserts · Casal/MIDI Output 1`.
4. Enable **Monitor** on the tracks if required by your Studio Pro monitoring preference, verify notes trigger the instruments when playing Trado/Casal, and **Save as Template**.

### Cubase

1. Create 6 Instrument Tracks (`Drums` with **Reza**; `Bass`, `Chords`, `Arp`, `Lead`, `Pad` with **Vital** or **Surge XT**).
2. Insert **Trado** (VST3) on `Drums` and **Casal** (VST3) on each melodic track (or load `Trado` / `Casal` on paired tracks whose MIDI output is exposed to the project).
3. In each track's Inspector **Input Routing**, select `Trado - MIDI Out` on `Drums` and that track's `Casal - MIDI Out` on each melodic track, with **Monitor** enabled as needed.
4. Save via **File → Save as Template**.

### Logic Pro (AU MIDI FX Slot)

Logic Pro uses the dedicated AudioUnit MIDI Effect builds (`Trado MIDI` and `Casal MIDI`):

1. Create 6 **Software Instrument** tracks named `Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`.
2. On `Drums`: load **Reza** in the **Instrument** slot, and insert **AU MIDI FX → Valongo Audio → Trado MIDI** in the **MIDI FX** slot directly above it.
3. On `Bass`–`Pad`: load **Vital** or **Surge XT** in the **Instrument** slot, and insert **AU MIDI FX → Valongo Audio → Casal MIDI** in the **MIDI FX** slot directly above it.
4. No external MIDI routing cables or buses are needed — Logic passes MIDI FX output straight into the track's instrument. Save via **File → Save as Template**.

### Ableton Live

Ableton Live routes plugin MIDI cleanly using paired MIDI tracks (or Instrument track `MIDI From` routing):

1. Create driver tracks for `Trado` (`Drums Driver`) and `Casal` (`Bass Driver`, `Chords Driver`, `Arp Driver`, `Lead Driver`, `Pad Driver`) — name the tracks clearly (`Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`) so `pazo-link` displays the role name.
2. Create the target instrument tracks hosting **Reza**, **Vital**, and **Surge XT**.
3. On each target instrument track, set **MIDI From** to the matching driver track, choose the driver plugin's MIDI output (Post FX / `Trado` / `Casal`), and set **Monitor** to **In**.
4. Save via **File → Save Live Set as Template**.

### MorningDAW

> Note: MorningDAW is supported directly in **Path 1** via native `.mdproject` export (`build_morningdaw_project` / `pazo build --daw morningdaw`), which places Trado and Casal pre-instrument (`inst_side: 1`, `on: 1`) without `.dawproject` import issues. If you still prefer a fixed 6-track live template (Path 2):

1. Create 6 tracks named `Drums`, `Bass`, `Chords`, `Arp`, `Lead`, `Pad`.
2. Load **Trado** driving **Reza** on `Drums`, and **Casal** driving **Vital** or **Surge XT** on `Bass`–`Pad` using MorningDAW's track/slot MIDI routing so MIDI flows `Trado → Reza` and `Casal → Synth`.
3. Confirm each instrument receives MIDI from its driver, then save the project as your reusable template.

---

## 3. Daily Session Flow (Bootstrapping & Live Edits)

1. **Open your saved 6-track template** in your DAW.
2. **Compose & bootstrap:** Pazo authors the session assets under `~/Music/Pazo/<slug>/` and runs `init_live_session` (MCP) or:
   ```bash
   pazo link init ~/Music/Pazo/<slug>/session.pazo.json
   ```
3. **Follow the concise checklist** printed by Pazo:
   - Set the DAW transport **BPM** (and time signature if not `4/4`).
   - Pick each generated **`Pazo/<Title> · <Track>.vital`** (Vital) or **`Pazo/<Title> · <Track>.fxp`** (Surge XT) preset inside the corresponding track's synth browser (standard `.vstpreset` copies are also written wherever the installed `.vst3` bundle provides `moduleinfo.json`).
   - If **Reza** is not yet live on `pazo-link`, load **`Reza/Kits/Pazo/<Title> · <Track>.rezakit`** (already tuned to `kit_key`).
4. **Press Spacebar** and iterate live in chat using `read_live_session` → (`read_live_part`) → `apply_live_edit` → `revert_live_edit` without touching the DAW template or saving song files first.
