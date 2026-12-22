# Trado Groove Palette

Trado's Drummer styles turn a groove into a playable instrument: anchors that grow with X, roles that swap with Y, fills, per-piece `ways`, feel offsets, euclidean layers and 21 roles mapped to all 16 Reza slots. Choose the groove family for the brief, then build a style with real X/Y travel. Never reuse the same backbone for every song; the `STYLE-AUTHORING.md` example is a schema demo, not a default groove.

## 1. Groove Families

Tabs use 16 characters per bar (`O`/`X` accent, `o`/`x` normal, `g` ghost that enters as X rises, `-` rest). They are starting backbones: add the genre's ornaments and variations yourself.

| Family | BPM | Backbone (kick / snare-clap-rim) | Feel and texture |
|---|---|---|---|
| Four-on-the-floor | 118–132 | kick `\|O--- O--- O--- O---\|`, clap `\|---- O--- ---- O---\|` | off-beat `hat_open`, 16th `hat` with ghosts, `swing` 54–58 for house |
| Driving techno | 128–145 | kick on every beat, `rim` or `clap` on 2 and 4 or off-beats | `ride` 8ths at high Y, `perc` euclid, `swing` 50–54, machine-tight |
| Breakbeat | 90–135 | kick `\|O--- ---- --O- ----\|`, snare `\|---- O--- ---- O--g\|` | ghosts on snare, open hat on the "and" of 4, `humanize_timing_ms` 3–6 |
| Two-step garage | 130–138 | kick `\|O--- ---o --O- ----\|`, snare `\|---- O--- ---- O---\|` | `swing` 58–64, shuffled `shaker`, rim ghosts |
| Drum and bass | 170–176 | kick `\|O--- ---- --O- ----\|`, snare `\|---- O--- ---- O---\|` | fast hats or `ride`, snare ghosts, half-time switch for breaks |
| Half-time | 70–80 (or 140–160 felt) | kick `\|O--- ---- ---- --o-\|`, snare `\|---- ---- O--- ----\|` | trap: `hat` with `repeat` 2–4 rolls and `chance`; dubstep: sparse, heavy |
| Dembow / reggaeton | 88–100 | kick on every beat, snare `\|---o --o- ---o --o-\|` | `rim` and `perc` doubling the snare, little swing |
| Boom bap | 84–96 | kick `\|O--- ---- --O- --o-\|`, snare on 2 and 4 | `swing` 56–62, snare `feel` +6..+12 ms (late), loose `humanize_velocity` 6–10 |
| Electro | 110–130 | kick `\|O--- ---o --o- ----\|`, clap on 2 and 4 | `cowbell`, 808-style hats, `rim` zaps, straight |
| Motorik | 120–150 | kick `\|O--- ---- O-O- ----\|`, snare on 2 and 4 | straight 8th hats, tiny `humanize`, hypnotic, few fills |
| Rock / pop backbeat | 90–150 | kick on 1 and 3 with pushes, snare on 2 and 4 | `hat` → `ride` and `crash` at high Y, tom fills, `humanize_timing_ms` 2–5 |
| Shuffle / blues | 70–130 | backbeat on swung 8ths | `rate: "1/8"` with `swing` 64–66, or manual rows in `12/8` (24 steps) |
| One-drop | 70–85 | kick + rim together on beat 3 only | swung hats, rim clicks, cross-stick feel, very dry |
| Afro / afro house | 100–124 | kick on every beat or `\|O--- ---- O--- ----\|` | `shaker` 16ths, `perc` euclid 5/16, `cowbell` euclid 3/8, `rim` clave |
| Latin / bossa | 120–145 | rim son clave 3-2 `\|O--O --O- --O- O---\|`, kick `\|O--o O--o O--o O--o\|` | `shaker` 16ths, conga tumbao on `perc`, brushes feel (soft Y) |
| Jungle / chopped | 160–175 | manual rows: syncopated kicks, snare rolls with `rep` 2–4 and `flam` | `ofs` push/pull per step, frequent short fills |
| Odd meter | any | manual rows: `5/4` = 20 steps, `7/8` = 14, `6/8` = 12 | group accents (`7/8` as 2+2+3), declare that recipes cannot do it |

## 2. Feel

- `groove.swing`: `50` straight, `54–58` house bounce, `58–62` garage and hip-hop, `64–66` triplet shuffle; `groove.rate` sets the swung grid (`1/8` for jazz ride and slow ballads).
- Style `feel` (ms per role and symbol): snares late (`+4..+12`) for laid-back hip-hop and soul, hats early (`-2..-5`) for urgency, kick at `0`. Roles in one `choke` group share offsets.
- `humanize_velocity` / `humanize_timing_ms`: `0–3` machine, `5–10` drummer. `beat_emphasis` for marching or rock push; `accent_velocity` for accent contrast.

## 3. Beyond Kick, Snare and Hats

- Use the full map: `kick_sub` (layer or alternate kick), `snare_alt` (ghost or second snare), `clap` / `clap_room` / `clap_click`, `rim`, `shaker`, `perc` (conga), `cowbell`, toms `tom1..tom6`, `ride`, `crash`.
- Euclidean layers in `roles` give organic percussion fast: `{"euclid": {"hits": 3, "steps": 8, "rotation": 0}}` (tresillo), `5/16` (cinquillo-like), `7/16`, `5/12`; rotate one layer against another for interlock.
- `chance` 40–80 on ghosts and percussion keeps loops alive; `repeat` 2–4 for rolls; `flam` on snare accents.
- Kit tonal slots follow the Kit Key: tune toms and conga in the Reza kit to chord tones so fills and percussion sit in the harmony.

## 4. Styles With Real X / Y Travel

- `anchor`: 2–4 levels covering X from `0` to `1`: from a bare backbone to pushed kicks and snare ghosts. A single level gives no X travel on the backbone.
- `roles`: several entries per role with `x` and `y` ranges: hats densify with X; `hat` → `ride` or `hat_open` as Y rises; `crash` only at Y ≥ `0.85`; percussion layers enter at mid X.
- `g` ghosts in tabs appear gradually as X rises: put them where a drummer would.
- `fills` at all three sizes (`beat`, `half`, `bar`) with `x` ranges, so low X gets small pickups and high X gets full breaks; include `kick` in a fill when the pulse must continue.
- In the song: recipes follow the session's dynamics plan; use `pieces` to drop kick or hats in breaks, `ways` to push one piece's complexity (e.g. `{"hihat": 0.25}`), a new `seed` on repeated sections, and `fill` on the last part before a section change.
