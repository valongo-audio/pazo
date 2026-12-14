# MorningDAW instruments and stock effects

Use this reference when MorningDAW is the target DAW. The official, versioned device descriptions and parameter controls live in the [MorningDAW User Manual](https://edu.morningdewmedia.com/pages/morningdaw/manual/), especially **Instruments & plugins** and **Built-in effects**. MorningDAW's own effect list can vary with installed add-ons; do not assume third-party plugins are stock devices.

## Built-in instruments

The manual lists these built-in sound sources:

- **Wyvern** — wavetable synthesizer.
- **Ember** — virtual-analog synthesizer.
- **Organ** — additive organ.
- **Drum Machine**.
- **Sampler** and **Multisampler**.
- Chip instruments: **SID**, **PSG-49**, **2A03**, and **Yamaha FM**.
- **Hardware Instr.** sends MIDI to external hardware; it is not an internal synthesizer.

MorningDAW can also host installed CLAP, VST3, AU (macOS), and LV2 plugins. Treat these as installed plugins, not built-in devices, and check the user's installation before selecting them.

## Built-in effect families

MorningDAW's manual documents more than forty built-in effects. It groups them as **Dynamics**, **EQ & Filter**, **Drive & Color**, **Modulation**, **Pitch**, **Delay**, **Reverb**, and **Utility**. Examples include:

- Dynamics: Compressor, Multiband Comp, Gate, Limiter, Maximizer, Transient Shaper, Rider, Hush, Clean Drums, Snarl.
- EQ & Filter: EQ, EQ (Linear), EQ (Graphic), Analog Filter, Halo.
- Modulation: Chorus, Phaser, Flanger, Auto Pan, Rotary, Twin.
- Pitch: Pitch Shifter, Frequency Shifter.
- Utility: Gainer, Stereo Imager, Meter, Tuner, Still, Hardware FX, Audio Routing.
- Time-based and color devices include Delay, Multi-Tap Delay, reverbs, amp/cabinet simulation, saturators, and tape-style processors; consult the manual for the exact device and controls available in the installed version.

The optional **Analog Mixer Pack** adds devices marked as such in the manual. MorningDAW also supports third-party effect plugins; keep those distinct from stock FX.

## What the builder does and does not do

`build_morningdaw_project` writes a **linear** project by default: tracks with their `Trado → Reza` / `Casal → synth` chains, section markers in order, mixer gain/pan/color and empty patterns spanning the arrangement. `layout="scenes"` adds one scene per section with the notes of every track and bypasses Trado/Casal (notes only: no CC or pitch bend). Neither layout writes folder/group routing, Reza multi-out child tracks or stock-effect devices. Never hand-edit the `.mdproject` to add them: Pazo does not emit those devices or routings.

## Manual suggestions (only when the user asks)

Use this section only when the user explicitly asks for one of the following in MorningDAW. Give it as steps for them to do in MorningDAW after opening the generated project, never as something Pazo already did.

1. **Scene view instead of the linear timeline:** rebuild with `layout="scenes"`; it needs `pazo-midi`. Without it, suggest making one scene per song part by hand, named and sized from the section map in `session.pazo.json`. Either way the scenes then hold the MIDI that plays (**workflow B** in `SKILL.md`): later Pazo Link edits to Trado or Casal are not heard until the project is rebuilt or the affected scene updated.
2. **Reza multi-out drums:** suggest a parent `DRUMS` folder with one child audio track per Reza output, each receiving its matching output, and muting the summed Reza output so the drums are not heard twice.
3. **Stock effects:** suggest a short chain for each role, with a clear reason for each device: subtractive EQ against masking, compression for control or glue, a transient shaper for drum punch, reverb or delay for space, a limiter on the master for peak safety. Do not suggest every effect on every track. Name only devices listed above; point to the manual for their controls.
