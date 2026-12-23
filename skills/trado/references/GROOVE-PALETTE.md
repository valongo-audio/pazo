# Trado Techniques

How groove ideas map to Trado. The grooves are yours; this lists the means. Schema details are in `SONG-SCHEMA.md` and `STYLE-AUTHORING.md`; the `STYLE-AUTHORING.md` example is a schema demo, not a default groove.

## 1. Feel

- `groove.swing` delays every second step of `groove.rate`: `50` is straight, `64–66` close to a triplet shuffle; `rate: "1/8"` swings eighths.
- Style `feel` moves a role and symbol by milliseconds (late snares lay back, early hats push). Roles in one `choke` group share offsets.
- `humanize_velocity` and `humanize_timing_ms` loosen a part; `beat_emphasis` and `accent_velocity` shape accents.
- Per-instrument `instruments` give one piece its own loop length, rotation, direction, rate, swing or offset (polymeter).

## 2. The Whole Map

- 21 roles reach all 16 Reza slots: `kick_sub` (Kick B), `snare_alt` (Snare B), `clap` / `clap_room` / `clap_click`, `rim`, `shaker`, `perc` (conga), `cowbell`, toms `tom1..tom6`, `ride`, `crash`.
- `euclid` layers in `roles` (`{"hits": 3, "steps": 8, "rotation": 0}`) generate a pattern; rotating one against another interlocks them.
- `chance` thins hits, `repeat` (2–4) rolls, `flam` doubles an accent.
- Reza's tonal slots follow the Kit Key, so toms and conga can sit on chord tones (`reza` skill).
- Odd meters use manual `rows` (`5/4` = 20 steps, `7/8` = 14, `6/8` = 12); recipes cannot play them.

## 3. How X and Y Work

- `anchor` levels cover X from `0` to `1`; a single level gives the backbone no X travel.
- `g` ghosts in a tab enter gradually as X rises.
- `roles` entries with `x` / `y` ranges swap or add pieces as X and Y move (`hat` → `ride` at high Y, a percussion layer from mid X).
- `fills` come in three sizes (`beat`, `half`, `bar`) with `x` ranges; `fill` in a recipe needs a 32- or 64-step part. Include `kick` in a fill when the pulse must continue.
- In the song: `pieces` drop pieces (kick or hats in a break), `ways` push one piece's complexity (`{"hihat": 0.25}`), a new `seed` rerolls a repeated section.
