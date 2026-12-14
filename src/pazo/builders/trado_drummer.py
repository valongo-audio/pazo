"""Pure-Python port of Trado's Drummer generator.

Used by `trado_state.build_trado_state_xml` to pre-render `recipe`-only Trado song
parts into `<ROW steps="..."/>` cell buffers so that Trado loads immediately with
playable patterns in Bitwig `.dawproject` and REAPER `.rpp` without requiring the
user to touch Drummer in the UI (Trado's `setStateInformation` intentionally never
regenerates cells from `<RECIPE>` on load).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

K_BAR_STEPS = 16
K_KEYS = 2 * K_BAR_STEPS  # 32
K_MAX_STEPS = 64
K_RANGE_EPS = 1e-9
K_NO_THRESHOLD = 2.0
K_MANNER_RANGE = 0.5
K_FILLS_BEAT_MAX = 0.33
K_FILLS_HALF_MAX = 0.66
K_MASK64 = (1 << 64) - 1

ROLE_NAMES: tuple[str, ...] = (
    "kick",
    "snare",
    "rim",
    "clap",
    "hat",
    "hat_open",
    "ride",
    "crash",
    "tom1",
    "tom2",
    "tom3",
    "tom4",
    "tom5",
    "tom6",
    "kick_sub",
    "snare_alt",
    "clap_room",
    "clap_click",
    "shaker",
    "perc",
    "cowbell",
)
K_NUM_ROLES = len(ROLE_NAMES)
K_NUM_DRUM_ROLES = 14
ROLE_INDEX: dict[str, int] = {name: i for i, name in enumerate(ROLE_NAMES)}

PIECE_NAMES: tuple[str, ...] = (
    "kick",
    "snare",
    "clap",
    "rim",
    "hihat",
    "ride",
    "crash",
    "toms",
    "perc",
)
PIECE_INDEX: dict[str, int] = {name: i for i, name in enumerate(PIECE_NAMES)}

ROLE_TO_PIECE: dict[str, str] = {
    "kick": "kick",
    "kick_sub": "kick",
    "snare": "snare",
    "snare_alt": "snare",
    "clap": "clap",
    "clap_room": "clap",
    "clap_click": "clap",
    "rim": "rim",
    "hat": "hihat",
    "hat_open": "hihat",
    "shaker": "hihat",
    "ride": "ride",
    "crash": "crash",
    "tom1": "toms",
    "tom2": "toms",
    "tom3": "toms",
    "tom4": "toms",
    "tom5": "toms",
    "tom6": "toms",
    "perc": "perc",
    "cowbell": "perc",
}

DEFAULT_STRONG = (100, 127)
DEFAULT_NORMAL = (70, 100)
DEFAULT_GHOST = (25, 50)


# --- 64-bit deterministic hash (matches Drummer.h::hash) ---


def _hash_mix(z: int) -> int:
    z = (z + 0x9E3779B97F4A7C15) & K_MASK64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & K_MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & K_MASK64
    return (z ^ (z >> 31)) & K_MASK64


def _hash_text(s: str) -> int:
    h = 0xCBF29CE484222325
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x100000001B3) & K_MASK64
    return h


def _hash_combine(h: int, v: int) -> int:
    return _hash_mix((h ^ _hash_mix(v & K_MASK64)) & K_MASK64)


def _hash_salt(h: int, s: str) -> int:
    return _hash_combine(h, _hash_text(s))


def _hash_unit(h: int) -> float:
    return ((h >> 12) + 0.5) * (1.0 / 4503599627370496.0)


def _role_seed(seed: int, role_name: str) -> int:
    return _hash_salt(_hash_salt(seed, "role"), role_name)


def _stable_key(h: int, weight: float) -> float:
    return math.log(_hash_unit(h)) / (weight if weight > 0.0 else 1.0)


# --- Pattern decoding & Euclidean rhythm (matches Style.cpp / Generate.h) ---


def decode_pattern(text: str, bar_length: int = K_BAR_STEPS) -> tuple[list[str], int] | None:
    """Decode an ASCII drum tab into (symbols, bars) where symbols use '.', 'X', 'x', 'o'."""
    clean = "".join(c for c in text if c not in " \t\n\r")
    if len(clean) < 2 or clean[0] != "|" or clean[-1] != "|":
        return None
    steps: list[str] = []
    bars = 0
    in_bar = 0
    for c in clean[1:]:
        if c == "|":
            if in_bar == 0 or in_bar != bar_length:
                return None
            bars += 1
            in_bar = 0
            continue
        if c == "-":
            sym = "."
        elif c == "g":
            sym = "o"
        elif c in ("O", "X"):
            sym = "X"
        elif c in ("o", "x"):
            sym = "x"
        else:
            return None
        steps.append(sym)
        in_bar += 1
    if bars < 1:
        return None
    return steps, bars


def euclid_rhythm(hits: int, steps: int, rotation: int) -> list[bool]:
    """Bjorklund's algorithm matching Trado's euclidean rhythm generator."""
    if not (1 <= steps <= K_MAX_STEPS and 0 <= hits <= steps):
        return [False] * max(0, steps)
    if hits == steps:
        base = [True] * steps
    elif hits == 0:
        base = [False] * steps
    else:
        a: list[list[bool]] = [[True] for _ in range(hits)]
        b: list[list[bool]] = [[False] for _ in range(steps - hits)]
        while len(b) > 1:
            m = min(len(a), len(b))
            rest = a[m:] if len(a) > len(b) else b[m:]
            a = [a[i] + b[i] for i in range(m)]
            b = rest
        base = [bit for seq in a for bit in seq] + [bit for seq in b for bit in seq]

    shift = ((rotation % steps) + steps) % steps
    out = [False] * steps
    for i in range(steps):
        out[(i + shift) % steps] = base[i]
    return out


def _hit_symbol(name: str) -> str:
    if name == "accent":
        return "X"
    if name == "ghost":
        return "o"
    return "x"


# --- Span & Level helpers ---


@dataclass(frozen=True)
class _Span:
    lo: float = 0.0
    hi: float = 1.0

    def contains(self, v: float) -> bool:
        return v >= self.lo and (v < self.hi or (self.hi >= 1.0 and v <= 1.0))


def _parse_span(raw: Any, default: _Span | None = None) -> _Span | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return _Span(float(raw[0]), float(raw[1]))
    return default


@dataclass
class _Level:
    x: _Span = field(default_factory=_Span)
    y: _Span | None = None
    weight: float = 1.0
    sym: list[str] = field(default_factory=lambda: ["."] * K_KEYS)
    bars: int = 1
    euclid: bool = False
    key: str = ""

    def any_hit(self) -> bool:
        return any(c != "." for c in self.sym)


@dataclass
class _CompiledStyle:
    lines: list[list[_Level]]
    anchor_roles: set[int]
    anchor_levels: int


@dataclass
class GeneratedCell:
    on: bool = False
    velocity: int = 100
    symbol: str = "."
    offset_ms: int = 0
    repeat: int = 1
    chance: int = 100
    flam: bool = False


def _compile_style(style: dict[str, Any]) -> _CompiledStyle:
    lines: list[list[_Level]] = [[] for _ in range(K_NUM_ROLES)]
    anchor_list = style.get("anchor", [])
    anchor_roles: set[int] = set()

    for a in anchor_list:
        pat = a.get("pattern", {}) if isinstance(a, dict) else {}
        if isinstance(pat, dict):
            for rname in pat:
                if rname in ROLE_INDEX:
                    anchor_roles.add(ROLE_INDEX[rname])

    for ridx in sorted(anchor_roles):
        rname = ROLE_NAMES[ridx]
        for a in anchor_list:
            lvl = _Level(x=_parse_span(a.get("x"), _Span()) or _Span())
            pat = a.get("pattern", {})
            if isinstance(pat, dict) and rname in pat and isinstance(pat[rname], str):
                dec = decode_pattern(pat[rname], K_BAR_STEPS)
                if dec is not None and 1 <= dec[1] <= 2:
                    steps, bars = dec
                    lvl.bars = bars
                    lvl.sym = [steps[k % (bars * K_BAR_STEPS)] for k in range(K_KEYS)]
                    lvl.key = pat[rname]
            lines[ridx].append(lvl)

    roles_obj = style.get("roles", {})
    if isinstance(roles_obj, dict):
        for rname, rlevels in roles_obj.items():
            if rname not in ROLE_INDEX or ROLE_INDEX[rname] in anchor_roles:
                continue
            if not isinstance(rlevels, list):
                continue
            ridx = ROLE_INDEX[rname]
            for rl in rlevels:
                if not isinstance(rl, dict):
                    continue
                lvl = _Level(
                    x=_parse_span(rl.get("x"), _Span()) or _Span(),
                    y=_parse_span(rl.get("y"), None),
                    weight=float(rl.get("weight", 1.0)),
                )
                ok = False
                if isinstance(rl.get("pattern"), str):
                    dec = decode_pattern(rl["pattern"], K_BAR_STEPS)
                    if dec is not None and 1 <= dec[1] <= 2:
                        steps, bars = dec
                        lvl.bars = bars
                        lvl.sym = [steps[k % (bars * K_BAR_STEPS)] for k in range(K_KEYS)]
                        lvl.key = rl["pattern"]
                        ok = True
                elif isinstance(rl.get("euclid"), dict):
                    e = rl["euclid"]
                    e_steps = int(e.get("steps", 16))
                    e_hits = int(e.get("hits", 0))
                    e_rot = int(e.get("rotation", 0))
                    hit_name = str(rl.get("hit", "normal"))
                    if 1 <= e_steps <= K_BAR_STEPS:
                        bits = euclid_rhythm(e_hits, e_steps, e_rot)
                        sym = _hit_symbol(hit_name)
                        bar_syms = [sym if bits[i % e_steps] else "." for i in range(K_BAR_STEPS)]
                        lvl.bars = 1
                        lvl.euclid = True
                        lvl.sym = [bar_syms[k % K_BAR_STEPS] for k in range(K_KEYS)]
                        lvl.key = f"euclid:{e_hits}/{e_steps}/{e_rot}{hit_name}"
                        ok = True
                if not ok:
                    lvl = _Level(x=_Span(2.0, 2.0))
                lines[ridx].append(lvl)

    return _CompiledStyle(lines=lines, anchor_roles=anchor_roles, anchor_levels=len(anchor_list))


def _pick_level(levels: list[_Level], c: float, y: float, use_y: bool, seed: int) -> int:
    def matches(l: _Level) -> bool:
        return l.x.contains(c) and (not use_y or l.y is None or l.y.contains(y))

    best_min = -1.0
    for l in levels:
        if matches(l):
            best_min = max(best_min, l.x.lo)

    best = -1
    best_key = 0.0
    for i, l in enumerate(levels):
        if not matches(l) or best_min - l.x.lo > K_RANGE_EPS:
            continue
        key = _stable_key(_hash_salt(_hash_salt(seed, "level"), l.key), l.weight)
        if best < 0 or key > best_key:
            best = i
            best_key = key
    return best


def _schedule_thresholds_range(
    comp: _CompiledStyle,
    seed: int,
    first_role: int,
    end_role: int,
) -> tuple[list[list[float]], list[list[list[float]]]]:
    elements: list[dict[str, Any]] = []

    for i in range(first_role, end_role):
        lines = comp.lines[i]
        rname = ROLE_NAMES[i]
        owned: list[tuple[int, int]] = []
        for k in range(K_KEYS):
            owner = -1
            for li, l in enumerate(lines):
                if l.euclid or l.sym[k] != "o" or (k >= K_BAR_STEPS and l.bars < 2):
                    continue
                if owner < 0 or l.x.lo < lines[owner].x.lo - K_RANGE_EPS:
                    owner = li
            if owner >= 0:
                owned.append((owner, k))

        owners: list[int] = []
        for o_lvl, _ in owned:
            if o_lvl not in owners:
                owners.append(o_lvl)

        for owner in owners:
            elements.append(
                {
                    "span": lines[owner].x,
                    "steps": [k for o_lvl, k in owned if o_lvl == owner],
                    "key_seed": _hash_salt(_role_seed(seed, rname), "ghost"),
                    "role": i,
                    "level": owner,
                    "euclid": False,
                    "slots": [],
                }
            )

        for li, l in enumerate(lines):
            if not l.euclid:
                continue
            elements.append(
                {
                    "span": l.x,
                    "steps": [p for p in range(K_BAR_STEPS) if l.sym[p] != "."],
                    "key_seed": _hash_salt(_hash_salt(_role_seed(seed, rname), "euclid"), l.key),
                    "role": i,
                    "level": li,
                    "euclid": True,
                    "slots": [],
                }
            )

    elements.sort(key=lambda e: (round((e["span"].hi - e["span"].lo) / K_RANGE_EPS), round(e["span"].lo / K_RANGE_EPS)))

    walls: list[float] = [0.0, 1.0]
    for i in range(first_role, end_role):
        for l in comp.lines[i]:
            if l.x.lo <= 1.0:
                walls.append(l.x.lo)
                walls.append(l.x.hi)
    walls.sort()
    dedup_walls: list[float] = []
    for w in walls:
        if not dedup_walls or abs(w - dedup_walls[-1]) > K_RANGE_EPS:
            dedup_walls.append(w)

    segments: list[list[Any]] = [[dedup_walls[j - 1], dedup_walls[j], 0] for j in range(1, len(dedup_walls))]
    slots: list[dict[str, Any]] = []
    most = max((len(e["steps"]) for e in elements), default=0)

    for k in range(most):
        for ei, e in enumerate(elements):
            if k >= len(e["steps"]):
                continue
            best = -1
            room = -1.0
            for si, seg in enumerate(segments):
                if min(e["span"].hi, seg[1]) - max(e["span"].lo, seg[0]) <= K_RANGE_EPS:
                    continue
                r = (seg[1] - seg[0]) / (seg[2] + 1)
                if r > room + K_RANGE_EPS:
                    best = si
                    room = r
            if best < 0:
                best = 0
            segments[best][2] += 1
            slots.append(
                {
                    "element": ei,
                    "k": k,
                    "segment": best,
                    "lo": max(e["span"].lo, segments[best][0]),
                    "hi": min(e["span"].hi, segments[best][1]),
                }
            )

    for si, seg in enumerate(segments):
        seg_lo, seg_hi, _ = seg
        in_seg: list[dict[str, Any]] = []
        for sl in slots:
            if sl["segment"] != si:
                continue
            if sl["hi"] - sl["lo"] <= K_RANGE_EPS:
                elements[sl["element"]]["slots"].append(sl["lo"])
            else:
                in_seg.append(sl)
        if not in_seg:
            continue

        pos = [0.0] * len(in_seg)

        def place(d: float) -> bool:
            done = [False] * len(in_seg)
            t = seg_lo + 0.5 * d
            placed = 0
            while placed < len(in_seg):
                picked = -1
                next_lo = 2.0
                for j, sl in enumerate(in_seg):
                    if done[j]:
                        continue
                    next_lo = min(next_lo, sl["lo"])
                    if sl["lo"] <= t + K_RANGE_EPS and (
                        picked < 0
                        or sl["hi"] < in_seg[picked]["hi"] - K_RANGE_EPS
                        or (abs(sl["hi"] - in_seg[picked]["hi"]) <= K_RANGE_EPS and sl["k"] < in_seg[picked]["k"])
                    ):
                        picked = j
                if picked < 0:
                    t = next_lo
                    continue
                if t > min(in_seg[picked]["hi"], seg_hi - 0.5 * d) + K_RANGE_EPS:
                    return False
                pos[picked] = t
                done[picked] = True
                t += d
                placed += 1
            return True

        lo_d, hi_d = 0.0, seg_hi - seg_lo
        for _ in range(20):
            mid = 0.5 * (lo_d + hi_d)
            if place(mid):
                lo_d = mid
            else:
                hi_d = mid
        place(lo_d)
        for j, sl in enumerate(in_seg):
            elements[sl["element"]]["slots"].append(pos[j])

    ghost_th = [[K_NO_THRESHOLD] * K_KEYS for _ in range(K_NUM_ROLES)]
    euclid_th = [
        [[K_NO_THRESHOLD] * K_BAR_STEPS for _ in range(len(comp.lines[i]))]
        for i in range(K_NUM_ROLES)
    ]

    for e in elements:
        e_slots = sorted(e["slots"])
        order = sorted(
            e["steps"],
            key=lambda s: (_hash_combine(e["key_seed"], s), s),
        )
        for k in range(min(len(order), len(e_slots))):
            if e["euclid"]:
                euclid_th[e["role"]][e["level"]][order[k]] = e_slots[k]
            else:
                ghost_th[e["role"]][order[k]] = e_slots[k]

    return ghost_th, euclid_th


def _schedule_thresholds(comp: _CompiledStyle, seed: int) -> tuple[list[list[float]], list[list[list[float]]]]:
    g_drum, e_drum = _schedule_thresholds_range(comp, seed, 0, K_NUM_DRUM_ROLES)
    g_layer, e_layer = _schedule_thresholds_range(comp, seed, K_NUM_DRUM_ROLES, K_NUM_ROLES)
    for i in range(K_NUM_DRUM_ROLES, K_NUM_ROLES):
        g_drum[i] = g_layer[i]
        e_drum[i] = e_layer[i]
    return g_drum, e_drum


# --- Dynamics, Feel, Repeat, Chance, Flam resolvers ---


def _symbol_key(symbol: str) -> str:
    return "accent" if symbol == "X" else ("normal" if symbol == "x" else "ghost")


def _resolve_vel_span(style: dict[str, Any], role_name: str, symbol: str) -> tuple[int, int]:
    dyn = style.get("dynamics")
    skey = _symbol_key(symbol)
    if isinstance(dyn, dict):
        roles_dyn = dyn.get("roles")
        if isinstance(roles_dyn, dict) and isinstance(roles_dyn.get(role_name), dict):
            span = roles_dyn[role_name].get(skey)
            if isinstance(span, (list, tuple)) and len(span) == 2:
                return int(span[0]), int(span[1])
        default_dyn = dyn.get("default")
        if isinstance(default_dyn, dict):
            span = default_dyn.get(skey)
            if isinstance(span, (list, tuple)) and len(span) == 2:
                return int(span[0]), int(span[1])
    if symbol == "X":
        return DEFAULT_STRONG
    if symbol == "x":
        return DEFAULT_NORMAL
    return DEFAULT_GHOST


def _sweep_lanes(lanes: list[list[int]]) -> None:
    for k in range(3):
        bottom = 1 if k == 0 else lanes[k - 1][1] + 1
        ceiling = 125 + k
        lanes[k][0] = max(1 + k, min(ceiling, max(lanes[k][0], bottom)))
        lanes[k][1] = max(lanes[k][0], min(ceiling, lanes[k][1]))


def _compute_velocity(style: dict[str, Any], role_name: str, symbol: str, bar_step: int, role_seed: int, intensity: float) -> int:
    lanes = [
        list(_resolve_vel_span(style, role_name, "o")),
        list(_resolve_vel_span(style, role_name, "x")),
        list(_resolve_vel_span(style, role_name, "X")),
    ]
    for k in range(2):
        if lanes[k][1] >= lanes[k + 1][0]:
            mid = (lanes[k][1] + lanes[k + 1][0]) // 2
            lanes[k][1] = mid
            lanes[k + 1][0] = mid + 1
    _sweep_lanes(lanes)

    dyn = style.get("dynamics") if isinstance(style.get("dynamics"), dict) else {}
    y_scale = dyn.get("y_scale")
    if isinstance(y_scale, (list, tuple)) and len(y_scale) == 2:
        y_lo, y_hi = float(y_scale[0]), float(y_scale[1])
    else:
        y_lo, y_hi = 0.75, 1.0
    y = max(0.0, min(1.0, intensity))
    f = y_lo + (y_hi - y_lo) * y

    for lane in lanes:
        lane[0] = int(round(lane[0] * f))
        lane[1] = int(round(lane[1] * f))
    _sweep_lanes(lanes)

    idx = 0 if symbol == "o" else (1 if symbol == "x" else 2)
    lo, hi = lanes[idx]
    w = hi - lo
    p = ((bar_step % K_BAR_STEPS) + K_BAR_STEPS) % K_BAR_STEPS
    band_lo, band_hi = lo, hi
    if w > 0:
        split = lo + (w + 1) // 2
        if p % 4 == 0:
            band_lo = split
        elif p % 2 == 0:
            band_lo = lo + w // 4
            band_hi = hi - w // 4
        else:
            band_hi = split - 1

    u = _hash_unit(_hash_combine(_hash_salt(role_seed, "velocity"), p))
    v = min(band_hi, band_lo + int(u * (band_hi - band_lo + 1)))
    return max(lo, min(hi, v))


def _resolve_by_role(style: dict[str, Any], field_name: str, role_name: str, symbol: str, default: Any) -> Any:
    block = style.get(field_name)
    if not isinstance(block, dict):
        return default
    skey = _symbol_key(symbol)
    roles_map = block.get("roles")
    if isinstance(roles_map, dict) and isinstance(roles_map.get(role_name), dict):
        val = roles_map[role_name].get(skey)
        if val is not None:
            return val
    def_map = block.get("default")
    if isinstance(def_map, dict):
        val = def_map.get(skey)
        if val is not None:
            return val
    return default


# --- Public entry point ---


def generate_recipe_plan(
    style: dict[str, Any],
    *,
    x: float,
    y: float,
    seed: int,
    length: int = 16,
    pieces: list[str] | None = None,
    ways: dict[str, float] | None = None,
    fills_wheel: float = 0.0,
) -> dict[str, list[GeneratedCell]]:
    """Generate a Drummer plan for a validated style dict.

    Returns a dict mapping role name -> list[GeneratedCell] of length `K_MAX_STEPS`.
    Only roles with at least one hit are included.
    """
    eff_len = length if length in (16, 32, 48, 64) else 16
    x = max(0.0, min(1.0, float(x)))
    y = max(0.0, min(1.0, float(y)))
    seed_u64 = int(seed) & K_MASK64

    # Enabled pieces: recipe pieces > style.start.pieces > all pieces
    if pieces is not None:
        enabled_pieces = {p for p in pieces if p in PIECE_INDEX}
    elif isinstance(style.get("start"), dict) and isinstance(style["start"].get("pieces"), list):
        enabled_pieces = {p for p in style["start"]["pieces"] if p in PIECE_INDEX}
    else:
        enabled_pieces = set(PIECE_NAMES)

    ways_map = ways or {}

    def is_role_on(rname: str) -> bool:
        return ROLE_TO_PIECE.get(rname, "toms") in enabled_pieces

    def role_c(rname: str) -> float:
        piece = ROLE_TO_PIECE.get(rname, "toms")
        manner = float(ways_map.get(piece, 0.0)) if is_role_on(rname) else 0.0
        manner = max(-K_MANNER_RANGE, min(K_MANNER_RANGE, manner))
        return max(0.0, min(1.0, x + manner))

    # Choose anchor
    anchor_list = style.get("anchor", [])
    anchor_seed = _hash_salt(seed_u64, "anchor")
    best_anchor = -1
    best_anchor_key = 0.0
    for i, a in enumerate(anchor_list):
        if not isinstance(a, dict):
            continue
        span = _parse_span(a.get("x"), _Span()) or _Span()
        if not span.contains(x):
            continue
        key = _stable_key(_hash_salt(anchor_seed, str(a.get("id", ""))), float(a.get("weight", 1.0)))
        if best_anchor < 0:
            best_anchor = i
            best_anchor_key = key
            continue
        best_min = (_parse_span(anchor_list[best_anchor].get("x"), _Span()) or _Span()).lo
        if span.lo > best_min + K_RANGE_EPS or (abs(span.lo - best_min) <= K_RANGE_EPS and key > best_anchor_key):
            best_anchor = i
            best_anchor_key = key

    if best_anchor < 0:
        return {}

    comp = _compile_style(style)
    ghost_th, euclid_th = _schedule_thresholds(comp, seed_u64)

    # Choose levels per role
    chosen_levels: list[int] = [-1] * K_NUM_ROLES
    hat_on = "hihat" in enabled_pieces
    ride_on = "ride" in enabled_pieces

    for i in range(K_NUM_ROLES):
        rname = ROLE_NAMES[i]
        if not is_role_on(rname):
            continue
        lines = comp.lines[i]
        if i in comp.anchor_roles:
            if 0 <= best_anchor < len(lines) and lines[best_anchor].any_hit():
                chosen_levels[i] = best_anchor
            continue
        c = role_c(rname)
        rs = _role_seed(seed_u64, rname)
        lv = _pick_level(lines, c, y, True, rs)
        alone = (not ride_on) if rname in ("hat", "hat_open") else ((not hat_on) if rname == "ride" else False)
        if lv < 0 and alone:
            lv = _pick_level(lines, c, y, False, rs)
        chosen_levels[i] = lv

    # Build phrase symbols
    phrase: list[list[str]] = [["."] * eff_len for _ in range(K_NUM_ROLES)]
    num_bars = eff_len // K_BAR_STEPS
    for b in range(num_bars):
        for i in range(K_NUM_ROLES):
            lv = chosen_levels[i]
            if lv < 0:
                continue
            rname = ROLE_NAMES[i]
            level = comp.lines[i][lv]
            c = role_c(rname)
            lbar = b % level.bars
            for p in range(K_BAR_STEPS):
                key = lbar * K_BAR_STEPS + p
                ch = level.sym[key]
                if ch == ".":
                    continue
                if level.euclid:
                    if c < euclid_th[i][lv][p] - K_RANGE_EPS:
                        continue
                elif ch == "o" and c < ghost_th[i][key] - K_RANGE_EPS:
                    continue
                phrase[i][b * K_BAR_STEPS + p] = ch

    # Optional fill (only when length >= 32 and fills_wheel > 0)
    wanted = 0
    if eff_len >= 32 and fills_wheel > 0.0:
        wanted = 4 if fills_wheel <= K_FILLS_BEAT_MAX else (8 if fills_wheel <= K_FILLS_HALF_MAX else 16)

    if wanted > 0 and isinstance(style.get("fills"), dict):
        fills_obj = style["fills"]
        fill_seed = _hash_salt(seed_u64, "fill")
        length_keys = ((16, "bar"), (8, "half"), (4, "beat"))
        chosen_fill: tuple[dict[str, Any], int] | None = None
        for flen, fkey in length_keys:
            if flen > wanted:
                continue
            flist = fills_obj.get(fkey, [])
            if not isinstance(flist, list):
                continue
            best_f = -1
            best_fk = 0.0
            for fi, fill in enumerate(flist):
                if not isinstance(fill, dict):
                    continue
                fx = _parse_span(fill.get("x"), _Span()) or _Span()
                fy = _parse_span(fill.get("y"), None)
                if not fx.contains(x) or (fy is not None and not fy.contains(y)):
                    continue
                pat = fill.get("pattern", {})
                if not isinstance(pat, dict):
                    continue
                # Fill playable check
                playable = True
                for rname, rtext in pat.items():
                    dec = decode_pattern(str(rtext), flen)
                    if dec is not None and any(s != "." for s in dec[0]):
                        if rname not in ROLE_INDEX or not is_role_on(rname):
                            playable = False
                            break
                if not playable:
                    continue
                key = _stable_key(_hash_salt(fill_seed, str(fill.get("id", ""))), float(fill.get("weight", 1.0)))
                best_min = (_parse_span(flist[best_f].get("x"), _Span()) or _Span()).lo if best_f >= 0 else -1.0
                if best_f < 0 or fx.lo > best_min + K_RANGE_EPS or (abs(fx.lo - best_min) <= K_RANGE_EPS and key > best_fk):
                    best_f = fi
                    best_fk = key
            if best_f >= 0:
                chosen_fill = (flist[best_f], flen)
                break

        if chosen_fill is not None:
            fill_dict, flen = chosen_fill
            start = eff_len - flen
            for i in range(K_NUM_ROLES):
                for st in range(start, eff_len):
                    phrase[i][st] = "."
            for rname, rtext in fill_dict.get("pattern", {}).items():
                if rname not in ROLE_INDEX or not is_role_on(rname):
                    continue
                dec = decode_pattern(str(rtext), flen)
                if dec is None or dec[1] != 1:
                    continue
                ridx = ROLE_INDEX[rname]
                for k, sym in enumerate(dec[0][:flen]):
                    if sym != ".":
                        phrase[ridx][start + k] = sym

    # Materialize GeneratedCells with velocity, feel, repeat, chance, flam
    result: dict[str, list[GeneratedCell]] = {}
    for i in range(K_NUM_ROLES):
        rname = ROLE_NAMES[i]
        if not any(s != "." for s in phrase[i]):
            continue
        rs = _role_seed(seed_u64, rname)
        cells = [GeneratedCell() for _ in range(K_MAX_STEPS)]
        for s in range(eff_len):
            sym = phrase[i][s]
            if sym == ".":
                continue
            vel = _compute_velocity(style, rname, sym, s, rs, y)
            ofs = int(_resolve_by_role(style, "feel", rname, sym, 0))
            rep = max(1, min(4, int(_resolve_by_role(style, "repeat", rname, sym, 1))))
            chc = max(1, min(100, int(_resolve_by_role(style, "chance", rname, sym, 100))))
            flm = bool(_resolve_by_role(style, "flam", rname, sym, False))
            cells[s] = GeneratedCell(
                on=True,
                velocity=max(1, min(127, vel)),
                symbol=sym,
                offset_ms=max(-63, min(63, ofs)),
                repeat=rep,
                chance=chc,
                flam=flm,
            )
        result[rname] = cells

    return result
