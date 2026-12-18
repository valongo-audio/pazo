# Reza XML Schema & Voice Synthesis Reference

Reza uses **strict XML validation**: every required tag and attribute must be present once, finite, unit-free, and within range.

## 1. The 16 Kit Slots & Default Trado Note Map

| Bank | `index` | Slot Name | `midiNote` | `chokeGroup` | Tonal (`Kit Key`) |
| :---: | :---: | :--- | :---: | :---: | :---: |
| A | `0` | Kick A (reference pitch) | `36` | `0` | Yes |
| A | `1` | Snare A | `38` | `0` | Yes |
| A | `2` | Clap | `39` | `0` | No |
| A | `3` | Closed Hat | `42` | `1` | No |
| A | `4` | Open Hat | `46` | `1` | No |
| A | `5` | Low Tom | `45` | `0` | Yes |
| A | `6` | Rimshot | `37` | `0` | Yes |
| A | `7` | Crash | `49` | `0` | No |
| B | `8` | Kick B | `35` | `0` | Yes |
| B | `9` | Snare B | `40` | `0` | Yes |
| B | `10` | High Tom | `48` | `0` | Yes |
| B | `11` | Conga | `63` | `0` | Yes |
| B | `12` | Cowbell | `56` | `0` | Yes |
| B | `13` | Ride | `51` | `0` | No |
| B | `14` | Shaker | `70` | `0` | No |
| B | `15` | Mid Tom | `47` | `0` | Yes |

## 2. `<GLOBAL>` Attributes (3 Required)

| Attribute | Range | Default | Meaning |
|---|---|---|---|
| `midiChannel` | `0..16` | `0` | `0` = Omni, `1..16` = fixed MIDI channel. |
| `kitName` | string | — | Display name in Reza header & Preset Browser. |
| `ccvoice` | `0..15` | `0` | Always write `0` in kits. |

## 3. `<MASTER>` Attributes (All 21 Required)

| Attribute | Range | Default | Meaning |
|---|---|---|---|
| `master_glue` | `0..100` | `15` | VCA bus compressor (3:1→4.8:1, auto-makeup). |
| `master_drive` | `0..100` | `12` | Bus saturation intensity. |
| `master_drive_mode` | `0..2` | `0` | `0` Soft (tape), `1` Crunch (mid grit, clean sub), `2` Hard (club overdrive). |
| `master_transients` | `-100..100` | `0` | `<0` tight/dry tails; `>0` punchier attacks. |
| `master_boom` | `0..100` | `0` | Controlled 55 Hz resonant sub enhancer. |
| `master_tilt` | `-100..100` | `0` | ±6.5 dB tilt EQ around 950 Hz (`<0` warmer, `>0` brighter). |
| `master_mix` | `0..100` | `100` | Parallel dry/wet Drum Buss blend. |
| `master_clip` | `0\|1` | `1` | Master soft clipper (`-0.5 dBFS` ceiling). Keep `1`. |
| `master_vol` | `-60..6` | `0` | Master trim in dB (keep `0` in presets). |
| `master_humanize` | `0..100` | `20` | Global analog drift + L/R hand groove (`0` locked, `20` subtle, `40..70` organic). |
| `master_room_size` | `0..100` | `38` | Space/Room decay (`0` tight booth ~0.18 s .. `100` hall ~1.35 s). |
| `master_room_damp` | `0..100` | `45` | High-frequency damping (`0` bright plate .. `100` dark wood). |
| `master_room_hpf` | `60..1200` | `180` | Room send HPF in Hz (keeps low end clean). |
| `master_room_return` | `0..100` | `35` | Room wet return (`0` = bypass). |
| `master_room_duck` | `0..100` | `0` | Kick → Room sidechain ducking (`20..50` for club techno/house). |
| `master_snare_buzz` | `0..100` | `0` | Sympathetic snare wire buzz from kicks/toms (`15..30` for live/pop kits). |
| `master_macro_decay` | `-100..100` | `0` | Global Decay offset (keep `0` in saved kits). |
| `master_macro_tone` | `-100..100` | `0` | Global Tone offset (keep `0` in saved kits). |
| `master_macro_punch` | `-100..100` | `0` | Global Punch offset (keep `0` in saved kits). |
| `master_macro_tune` | `-12..12` | `0` | Global Kit Key offset in semitones (keep `0` on disk; Pazo sets via `kit_key`). |
| `master_macro_tune_scope` | `0\|1` | `1` | `1` = Tonal voices only (recommended), `0` = All 16 voices. |

## 4. `<VOICE>` Attributes (Routing + All 50 Required Parameters)

### Routing (5 attributes)
`index` (`0..15`), `midiNote` (`0..127`), `chokeGroup` (`0..4`; `1` for Hats `3` & `4`), `outputBus` (`0..16`, keep `0`), `samplePath` (`""` for pure DSP).

### Core Sound, Mixer, Sample Layer & Gear (25 params)
| Attribute | Range | Default | Notes |
|---|---|---|---|
| `tune` | `-12..12` | `0` | Semitones |
| `decay` | `0..100` | `50` | Decay length |
| `tone` | `0..100` | `50` | Brightness / body vs. noise |
| `punch` | `0..100` | `50` | Attack transient / pitch sweep |
| `drive` | `0..100` | `0` | Per-voice saturation |
| `filter` | `-100..100` | `0` | Bipolar DJ filter (`<0` LP, `0` bypass, `>0` HP) |
| `vol` | `-60..6` | `0` | Channel level in dB (`-4..+1.5` recommended) |
| `pan` | `-100..100` | `0` | Stereo pan (`-100` L .. `+100` R) |
| `mute` / `solo` | `0\|1` | `0` | Always `0` in presets |
| `sample_mix` | `0..100` | `0` | `0` = pure DSP |
| `sample_pitch` | `-24..24` | `0` | Sample pitch in st |
| `sample_start` | `0..90` | `0` | Sample start offset % |
| `sample_decay` | `0..100` | `80` | Sample decay envelope |
| `sample_filter` | `-100..100` | `0` | Sample bipolar DJ filter |
| `sample_reverse` | `0\|1` | `0` | Reverse sample |
| `sample_phase_invert` | `0\|1` | `0` | Sample polarity invert |
| `sample_chromatic` | `0\|1` | `0` | Chromatic MIDI pitch tracking |
| `sample_chromatic_range` | `1..24` | `12` | Chromatic range ±st |
| `humanize` | `0..100` | `20` | Per-voice micro-variation weight |
| `gear_pitch_depth` | `0..200` | `100` | Pitch-env depth % (Kick/Snare/Tom/Conga) |
| `gear_pitch_time` | `25..250` | `100` | Pitch-env time % |
| `gear_body_noise` | `-100..100` | `0` | `<0` more tonal body, `>0` more noise/wires |
| `gear_vel_curve` | `-100..100` | `0` | `<0` louder ghosts, `>0` wider dynamics |
| `room_send` | `0..100` | `0` | Space/Room send (`0` on kicks; `15..35` on snares/claps/toms) |

### Channel Strip EQ & Comp (9 params — neutral defaults shown)
`eq_hpf` (`20..400`, `20`=off), `eq_low` (`-12..12`, `0`, 95 Hz shelf), `eq_mid` (`-12..12`, `0`), `eq_mid_freq` (`250..4500`, `1000` Hz), `eq_high` (`-12..12`, `0`, 7 kHz shelf), `comp_thresh` (`-42..0`, `0`=off), `comp_ratio` (`1.5..12`, `4`), `comp_makeup` (`0..12`, `0`), `comp_mode` (`0`=Punch, `1`=Fast).

### SCULPT Layer (10 params — runs after synth/sample; `*_amt="0"` / `sculpt_filt_mode="0"` = bit-exact bypass)
| Attribute | Range | Default | Notes |
|---|---|---|---|
| `sculpt_color_mode` | `0..3` | `0` | `0` Sub, `1` Fold, `2` Metal, `3` Bits |
| `sculpt_color_amt` | `0..100` | `0` | Color amount |
| `sculpt_filt_mode` | `0..2` | `0` | `0` Off, `1` LP, `2` BP |
| `sculpt_filt_cutoff` | `80..16000` | `1200` | Cutoff Hz |
| `sculpt_filt_env` | `-100..100` | `0` | Filter envelope ±4 oct |
| `sculpt_filt_reso` | `0..100` | `20` | Filter resonance |
| `sculpt_snap_amt` | `0..100` | `0` | All-pass transient dispersion (`15..40` punch, `55..90` electro zap) |
| `sculpt_snap_freq` | `150..1000` | `400` | Snap centre Hz |
| `sculpt_excite_amt` | `0..100` | `0` | Harmonic exciter amount |
| `sculpt_excite_focus` | `500..6000` | `1400` | Exciter band Hz |

### REZA Engine & Model Selection (6 params)
`syn_wave` (`0`=Sine, `1`=Tri, `2`=Saw), `syn_mod` (`0`=Drop, `1`=Rise, `2`=Sine, `3`=Random), `syn_noise_filter` (`0`=LP, `1`=BP, `2`=HP), `syn_noise_reso` (`0..100`, `0`), `syn_noise_gate` (`0`=Off, `1`=On gated noise), `model` (`0`=CLUB, `1`=WARM, `2`=PCM, `3`=SNAP, `4`=REZA).

## 5. Voice Synthesis Recipes (Starting Points)

- **Tight Club / Trance Kick (Slot 0):** `model="0"` (CLUB), `decay="52..62"`, `tone="54..62"`, `punch="76..86"`, `drive="18..28"`, `gear_pitch_depth="120..135"`, `gear_pitch_time="80..95"`, `gear_body_noise="-15"`, `sculpt_snap_amt="15..25"`, `room_send="0"`.
- **Deep Warm Sub Kick (Slot 0 or 8):** `model="1"` (WARM), `decay="70..85"`, `tone="35..46"`, `punch="50..60"`, `drive="10..20"`, `gear_body_noise="-25"`, `room_send="0"`.
- **Warm Organic Pop / Ballad Kick (Slot 0):** `model="4"` (REZA) or `model="0"` with low `drive="6..12"`, `decay="44..54"`, `tone="42..50"`, `punch="52..62"`, `filter="-12..-6"`, `gear_pitch_depth="85..95"`, `eq_low="2"`, `eq_mid="-2"`, `eq_mid_freq="420"`, `room_send="6"`.
- **Crisp Club Snare / Clap (Slots 1, 2):** `model="0"` (CLUB) or `model="2"` (PCM), `decay="42..52"`, `tone="60..70"`, `punch="66..76"`, `gear_body_noise="15..28"`, `sculpt_excite_amt="15..25"`, `sculpt_excite_focus="2400"`, `room_send="22..34"`.
- **Warm Studio Ballad Snare (Slot 1):** `model="0"` or `model="4"` (REZA, `syn_wave="0"`, `syn_noise_filter="1"`), `tune="-0.5..0.5"`, `decay="50..58"`, `tone="48..56"`, `punch="54..62"`, `drive="6"`, `gear_body_noise="8..16"`, `humanize="30"`, `room_send="26..36"` + `<MASTER master_snare_buzz="22" .../>`.
- **Crisp Hats & Shaker (Slots 3, 4, 14):** `model="0"` or `model="3"` (SNAP), `filter="16..28"`, `decay="26..34"` (Closed) / `52..64` (Open), `vol="-2..-1"`, `pan="12..22"`, `chokeGroup="1"` on slots 3 & 4.

## 6. Single-Voice Preset Schema (`<REZA_VOICE version="1">`)

For standalone `.rezavoice` files (NO `midiNote`, `chokeGroup`, `outputBus`, `vol`, `pan`, `mute`, `solo`, `room_send`, or `eq_*`/`comp_*`):

```xml
<REZA_VOICE version="1" name="Punchy Club Kick" sourceVoice="0">
  <SYNTH model="0" tune="0" decay="56" tone="58" punch="80" drive="22" filter="0"
         syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0"/>
  <GEAR humanize="12" gear_pitch_depth="125" gear_pitch_time="88" gear_body_noise="-15" gear_vel_curve="10"/>
  <SCULPT sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200"
          sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="20" sculpt_snap_freq="380"
          sculpt_excite_amt="0" sculpt_excite_focus="1400"/>
  <SAMPLE samplePath="" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80"
          sample_filter="0" sample_reverse="0" sample_phase_invert="0"
          sample_chromatic="0" sample_chromatic_range="12"/>
</REZA_VOICE>
```

## 7. Full `<REZA version="1">` Skeleton (Copy & Customize All 16 Voices)

```xml
<REZA version="1">
  <GLOBAL midiChannel="0" kitName="Custom Kit" ccvoice="0"/>
  <MASTER master_glue="28" master_drive="20" master_drive_mode="0" master_transients="12" master_boom="12" master_tilt="0" master_mix="100" master_clip="1" master_vol="0" master_humanize="22" master_room_size="40" master_room_damp="48" master_room_hpf="200" master_room_return="30" master_room_duck="25" master_snare_buzz="0" master_macro_decay="0" master_macro_tone="0" master_macro_punch="0" master_macro_tune="0" master_macro_tune_scope="1"/>
  <VOICE index="0" midiNote="36" chokeGroup="0" outputBus="0" samplePath="" tune="0" decay="56" tone="56" punch="76" drive="20" filter="0" vol="0.5" pan="0" mute="0" solo="0" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" humanize="12" gear_pitch_depth="120" gear_pitch_time="90" gear_body_noise="-15" gear_vel_curve="10" room_send="0" sample_filter="0" sample_reverse="0" sample_phase_invert="0" sample_chromatic="0" sample_chromatic_range="12" eq_hpf="20" eq_low="0" eq_mid="0" eq_mid_freq="1000" eq_high="0" comp_thresh="0" comp_ratio="4" comp_makeup="0" comp_mode="0" sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="0" sculpt_snap_freq="400" sculpt_excite_amt="0" sculpt_excite_focus="1400" syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0" model="0"/>
  <!-- Repeat all 50 parameters + routing for indices 1..15 (chokeGroup="1" on 3 & 4) -->
</REZA>
```
