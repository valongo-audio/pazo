# Trado Embedded Drummer Style Reference (Schema v1)

Styles live inside a `.tradosong`'s top-level `"styles": [...]` array and are played by `parts[].recipe`.

## 1. Style Object Structure

A schema demo, not a default groove: choose the groove family and build X/Y travel with `GROOVE-PALETTE.md`.

```json
{
  "schema": 1,
  "type": "style",
  "id": "steady-rock-8ths",
  "name": "Steady Rock Eighths",
  "description": "Tight backbeat that grows from plain verse pulse to pushed chorus kicks, switching from closed hat to ride and crash at high intensity.",
  "tags": ["rock", "mid", "straight"],
  "start": { "x": 0.35, "y": 0.5, "pieces": ["kick", "snare", "hihat", "ride", "crash"] },
  "suggested": { "swing": 50, "humanize_velocity": 6, "humanize_timing_ms": 3 },
  "choke": [["hat", "hat_open"]],
  "dynamics": {
    "y_scale": [0.72, 1.0],
    "default": { "accent": [105, 124], "normal": [74, 98], "ghost": [28, 48] },
    "roles": {
      "kick":  { "accent": [112, 126], "normal": [88, 108], "ghost": [45, 62] },
      "snare": { "accent": [110, 125], "normal": [82, 104], "ghost": [26, 44] }
    }
  },
  "feel": {
    "default": { "ghost": 3 },
    "roles": {
      "snare": { "normal": 4, "accent": 4 },
      "hat": { "normal": -2 },
      "hat_open": { "normal": -2 }
    }
  },
  "chance": { "default": { "ghost": 75 } },
  "anchor": [
    {
      "id": "plain",
      "x": [0, 0.5],
      "pattern": {
        "kick":  "|O--- ---- O--- ----|",
        "snare": "|---- O--- ---- O---|"
      }
    },
    {
      "id": "pushed",
      "x": [0.5, 1],
      "pattern": {
        "kick":  "|O--- ---- O-o- ----|O--- --o- O--- -o--|",
        "snare": "|---- O--- ---- O---|---- O--- --g- O---|"
      }
    }
  ],
  "roles": {
    "hat": [
      { "x": [0, 0.5], "y": [0, 0.7], "pattern": "|X-x- x-x- X-x- x-x-|" },
      { "x": [0.5, 1], "y": [0, 0.7], "pattern": "|X-x- x-xg X-x- x-xg|" }
    ],
    "ride": [
      { "x": [0, 1], "y": [0.7, 1], "pattern": "|X-x- x-x- X-x- x-x-|" }
    ],
    "crash": [
      { "x": [0, 1], "y": [0.85, 1], "pattern": "|X--- ---- ---- ----|" }
    ]
  },
  "fills": {
    "beat": [
      { "id": "snare-pick", "x": [0, 1], "pattern": { "snare": "|o-OO|" } }
    ],
    "half": [
      { "id": "tom-desc", "x": [0, 1], "pattern": { "snare": "|O-o- ----|", "tom2": "|---- O-o-|", "tom4": "|---- --OO|" } }
    ],
    "bar": [
      { "id": "full-break", "x": [0, 1], "weight": 2, "pattern": { "snare": "|O-o- O-o- ---- ----|", "tom1": "|---- ---- O-o- ----|", "tom4": "|---- ---- ---- O-O-|" } }
    ]
  }
}
```

## 2. Hard Style Validation Rules

1. **ASCII Tablature:**
   - Delimited by `|` at start, end, and between bars. Spaces are ignored (group by 4 for readability).
   - **Exactly 16 characters per bar**, and **at most 2 bars** (1 bar = 16 chars, 2 bars = 32 chars) in both `anchor` and `roles`.
   - Valid symbols ONLY: `-` (rest), `O`/`X` (accent), `o`/`x` (normal hit), `g` (optional ghost note that enters gradually as `x` rises).
   - Fills use **4** (`beat`), **8** (`half`), or **16** (`bar`) characters between `|...|` (1 segment only).
2. **Anchor Coverage:**
   - `anchor` holds the backbone (`kick` + `snare`/`clap`/`rim`), 1–4 levels covering `x` continuously from `0` to `1` without gaps (`[min, max)` intervals; `1` is inclusive).
   - Every role inside an anchor level must have the same number of bars (1 or 2). Trado rejects patterns longer than **2 bars** in both `anchor` and `roles` — for a 4-bar phrase, use manual `rows` or separate parts.
   - A role present in `anchor` MUST NOT also appear in `roles`.
3. **Choke Safety:**
   - Never write hits on two roles of the same `choke` group (e.g. `hat` and `hat_open`) on the same step!
   - Roles sharing a `choke` group must share the same `feel` offset per symbol.
4. **Euclidean Patterns (alternative to `pattern` in `roles`):**
   - `"euclid": { "hits": 5, "steps": 16, "rotation": 0 }, "hit": "normal"` (`steps` 1–16, `rotation` 0–15, `hit` in `accent`/`normal`/`ghost`).
5. **Fills Replace Everything:**
   - A fill mutes every role it does NOT write on its steps (including `kick`!). If you want a four-on-the-floor kick to continue under a fill, include `"kick"` inside the fill's `pattern`.
6. **Optional Modifiers:**
   - `feel`: integers `-30..30` ms (`default` + `roles`, per `accent`/`normal`/`ghost`).
   - `repeat`: integers `1..4`.
   - `flam`: booleans `true`/`false`.
   - `chance`: integers `1..100` %.
   - `start.pieces`: every piece listed must have material in `anchor` or `roles`.
