"""Compact views and `/`-separated paths over live plugin payloads (SPEC 5.1).

Pure functions: nothing here touches the bus, the disk or the payload passed in.
Casal and Trado payloads are the parsed JSON dicts, Reza's is the `<REZA>` XML string.

Paths (parts and steps are 1-based, Reza voices use their XML `index`):

- Casal: `P`, `P/<field>[/...]`, `P/lanes/<lane>[/<field>]`, `P/lanes/<lane>[/steps]/<n>`.
  A field is looked up in the song part first (`name`, `bars`, `chord`, `key`), then in
  its pattern. Lanes sit under `lanes/` because `velocity` is both a field and a lane.
- Trado: `P`, `P/<field>[/...]` (`TRADO_PART_FIELDS`), `P/<instrument>[/<field>]`,
  `P/<instrument>[/<field>]/<n>` (without a field, `<n>` is a step of `steps`).
- Casal and Trado: `styles/<id>`, one embedded style of the song (Casal: of its first track).
- Reza: `master[/<attr>]`, `voice/<index>[/<attr>]`.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

NUM_PARTS = 32
CASAL_NUM_STEPS = 32
TRADO_NUM_STEPS = 64
REZA_NUM_VOICES = 16

TRADO_PART_FIELDS = frozenset({"name", "length", "bars", "groove", "recipe", "locks", "fillsWheel"})
# Value of a step without a hit, per per-step string of a Trado row.
TRADO_STEP_DEFAULTS = {"steps": 0, "acc": 0, "flam": 0, "clk": 0, "vel": 100, "rep": 1, "chance": 100, "cond": 0, "ofs": 0}
TRADO_BIT_FIELDS = frozenset({"steps", "acc", "flam", "clk"})

# Engine (`model`) and the four sound-shaping values shown per Reza voice.
REZA_VIEW_ATTRS = ("model", "tune", "decay", "tone", "punch")

# lane key -> (`on`, step value, has `rate`) in an empty pattern of the plugin's export.
_CASAL_EMPTY_LANES: dict[str, tuple[bool, int, bool]] = {
    "gate": (True, 0, False),
    "pitchA": (True, 0, True),
    "probAB": (True, 0, True),
    "pitchB": (True, 0, True),
    "hold": (False, 0, False),
    "slide": (False, 0, False),
    "length": (False, 80, False),
    "ratchet": (False, 1, False),
    "chance": (False, 100, False),
    "octave": (False, 2, True),
    "transpose": (False, 24, True),
    "velocity": (False, 100, True),
    "offset": (False, 63, True),
    "bend": (False, 63, True),
    "cc1": (False, 0, True),
    "cc2": (False, 0, True),
    "cc3": (False, 0, True),
}


class LivePathError(ValueError):
    """A path is malformed for its plugin kind, or does not exist in the payload."""


@dataclass(frozen=True)
class LivePath:
    """A parsed path. `str()` gives the canonical spelling.

    `level` is `part`, `field`, `lane` (Casal), `row` (Trado), `style` (Casal, Trado),
    `track` (Casal), `master` or `voice` (Reza).
    `key` is the field, lane key, instrument, style id or XML attribute; `field` and `step` address
    inside a lane or row; `rest` addresses inside a nested part field (lists 1-based).
    """

    kind: str
    level: str
    part: int | None = None
    voice: int | None = None
    key: str | None = None
    field: str | None = None
    step: int | None = None
    rest: tuple[str, ...] = ()

    def __str__(self) -> str:
        if self.level == "style":
            segments: list[Any] = ["styles", self.key]
        elif self.level == "track":
            segments = ["track", self.key]
        elif self.level == "master":
            segments = ["master", self.key]
        elif self.level == "voice":
            segments = ["voice", self.voice, self.key]
        else:
            segments = [self.part, "lanes" if self.level == "lane" else None, self.key, self.field, self.step, *self.rest]
        return "/".join(str(s) for s in segments if s is not None)


def _number(segment: str, low: int, high: int, what: str, path: str) -> int:
    if not (segment.isascii() and segment.isdigit()) or not low <= int(segment) <= high:
        raise LivePathError(f"{path!r}: {what} must be {low}..{high}, got {segment!r}")
    return int(segment)


def _normalize_kind(kind: str) -> str:
    norm = (kind or "").strip().lower()
    if norm not in ("casal", "trado", "reza"):
        raise LivePathError(f"Unsupported live plugin kind {kind!r}")
    return norm


def parse_path(kind: str, path: str) -> LivePath:
    """Parse `path` for a plugin kind. Syntax and ranges only; no payload is needed."""
    kind = _normalize_kind(kind)
    if not isinstance(path, str) or not path:
        raise LivePathError(f"Path must be a non-empty string, got {path!r}")
    seg = path.split("/")
    if any(not s for s in seg):
        raise LivePathError(f"{path!r}: empty path segment")

    if kind == "reza":
        if seg[0] == "master" and len(seg) <= 2:
            return LivePath(kind, "master", key=seg[1] if len(seg) == 2 else None)
        if seg[0] == "voice" and len(seg) in (2, 3):
            voice = _number(seg[1], 0, REZA_NUM_VOICES - 1, "voice index", path)
            return LivePath(kind, "voice", voice=voice, key=seg[2] if len(seg) == 3 else None)
        raise LivePathError(f"{path!r}: Reza paths are master[/<attr>] or voice/<index>[/<attr>]")

    if seg[0] == "styles":
        if len(seg) != 2:
            raise LivePathError(f"{path!r}: a style is addressed as styles/<id>")
        return LivePath(kind, "style", key=seg[1])

    if kind == "casal" and seg[0] == "track":
        if seg != ["track", "name"]:
            raise LivePathError(f"{path!r}: only 'track/name' is supported")
        return LivePath(kind, "track", key="name")

    part = _number(seg[0], 1, NUM_PARTS, "part", path)
    tail = seg[1:]
    if not tail:
        return LivePath(kind, "part", part=part)

    if kind == "casal":
        if tail[0] != "lanes":
            return LivePath(kind, "field", part=part, key=tail[0], rest=tuple(tail[1:]))
        level, key, inner, max_steps = "lane", tail[1] if len(tail) > 1 else None, tail[2:], CASAL_NUM_STEPS
        if key is None:
            raise LivePathError(f"{path!r}: name a lane after 'lanes'")
    else:
        if tail[0] in TRADO_PART_FIELDS:
            return LivePath(kind, "field", part=part, key=tail[0], rest=tuple(tail[1:]))
        if tail[0] == "rows" or tail[0].isdigit():
            raise LivePathError(f"{path!r}: address a Trado row by its instrument")
        level, key, inner, max_steps = "row", tail[0], tail[1:], TRADO_NUM_STEPS

    field: str | None = None
    step: int | None = None
    if len(inner) == 1 and inner[0].isdigit():
        inner = ["steps", inner[0]]
    if len(inner) > 2:
        raise LivePathError(f"{path!r}: path is too deep")
    if inner:
        field = inner[0]
    if len(inner) == 2:
        per_step = field == "steps" if kind == "casal" else field in TRADO_STEP_DEFAULTS
        if not per_step:
            raise LivePathError(f"{path!r}: {field!r} has no steps")
        step = _number(inner[1], 1, max_steps, "step", path)
    return LivePath(kind, level, part=part, key=key, field=field, step=step)


# --- payload access --------------------------------------------------------


def casal_patterns(payload: dict[str, Any]) -> list[Any]:
    """The pattern list of a Casal payload: `tracks[0].patterns`, or `patterns` in a single-track file."""
    tracks = payload.get("tracks")
    if isinstance(tracks, list) and tracks and isinstance(tracks[0], dict):
        return tracks[0].get("patterns") or []
    return payload.get("patterns") or []


def song_styles(kind: str, payload: dict[str, Any]) -> list[Any]:
    """The embedded styles of a Trado song, or of the first track of a Casal song (`[]` when none)."""
    if kind == "casal":
        tracks = payload.get("tracks")
        owner = tracks[0] if isinstance(tracks, list) and tracks and isinstance(tracks[0], dict) else payload
    else:
        owner = payload
    styles = owner.get("styles")
    return styles if isinstance(styles, list) else []


def find_style(kind: str, payload: dict[str, Any], style_id: str) -> dict[str, Any] | None:
    for style in song_styles(kind, payload):
        if isinstance(style, dict) and style.get("id") == style_id:
            return style
    return None


def casal_empty_lane(key: str) -> dict[str, Any]:
    """A fresh copy of the lane `key` as it is in an empty pattern."""
    if key not in _CASAL_EMPTY_LANES:
        raise LivePathError(f"Unknown Casal lane {key!r}")
    on, value, has_rate = _CASAL_EMPTY_LANES[key]
    lane: dict[str, Any] = {"length": 16, "on": on, "direction": "forward", "rotate": 0}
    if has_rate:
        lane["rate"] = "x1"
    lane["steps"] = [value] * CASAL_NUM_STEPS
    return lane


def _item(items: Any, position: int) -> dict[str, Any]:
    if isinstance(items, list) and 1 <= position <= len(items) and isinstance(items[position - 1], dict):
        return items[position - 1]
    return {}


def _casal_part(payload: dict[str, Any], position: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """(song part, pattern) at a position; either is `{}` when the payload lacks it."""
    return _item(payload.get("parts"), position), _item(casal_patterns(payload), position)


def _trado_row(part: dict[str, Any], instrument: str) -> dict[str, Any] | None:
    for row in part.get("rows") or []:
        if isinstance(row, dict) and row.get("instrument") == instrument:
            return row
    return None


def _step_values(row: dict[str, Any], field: str) -> list[str]:
    raw = row.get(field) or ""
    return list(raw) if field in TRADO_BIT_FIELDS else raw.split()


def _reza_element(root: ET.Element, path: LivePath) -> ET.Element:
    if path.level == "master":
        element = root.find("MASTER")
    else:
        element = next((v for v in root.findall("VOICE") if v.get("index") == str(path.voice)), None)
    if element is None:
        raise LivePathError(f"{str(path)!r}: not in the kit")
    return element


def _walk(value: Any, segments: tuple[str, ...], path: str) -> Any:
    for segment in segments:
        if isinstance(value, dict) and segment in value:
            value = value[segment]
        elif isinstance(value, list) and segment.isdigit() and 1 <= int(segment) <= len(value):
            value = value[int(segment) - 1]
        else:
            raise LivePathError(f"{path!r}: {segment!r} does not exist")
    return value


def resolve_path(kind: str, payload: Any, path: str | LivePath) -> Any:
    """The value at `path`, as stored (a copy). Raises `LivePathError` if it does not exist.

    A Casal part is `{"part": ..., "pattern": ...}`, a Trado step is an int and a Reza
    element is its attribute dict (XML values stay strings).
    """
    p = path if isinstance(path, LivePath) else parse_path(kind, path)
    text = str(p)

    if p.kind == "reza":
        attrs = dict(_reza_element(ET.fromstring(payload), p).attrib)
        return attrs if p.key is None else _walk(attrs, (p.key,), text)

    if p.level == "style":
        style = find_style(p.kind, payload, p.key or "")
        if style is None:
            raise LivePathError(f"{text!r}: the song has no style {p.key!r}")
        return copy.deepcopy(style)

    if p.level == "track":
        tracks = payload.get("tracks")
        if not isinstance(tracks, list) or not tracks or not isinstance(tracks[0], dict):
            raise LivePathError(f"{text!r}: the song has no track")
        return copy.deepcopy(_walk(tracks[0], (p.key,), text))

    assert p.part is not None
    if p.kind == "casal":
        part, pattern = _casal_part(payload, p.part)
        if not part and not pattern:
            raise LivePathError(f"{text!r}: no part {p.part}")
        if p.level == "part":
            return copy.deepcopy({"part": part, "pattern": pattern})
        if p.level == "field":
            owner = part if p.key in part else pattern
            return copy.deepcopy(_walk(owner, (p.key, *p.rest), text))
        value = _walk(pattern, ("lanes", p.key), text)
        if p.field is not None:
            value = _walk(value, (p.field,), text)
        if p.step is not None:
            value = _walk(value, (str(p.step),), text)
        return copy.deepcopy(value)

    part = _item(payload.get("parts"), p.part)
    if not part:
        raise LivePathError(f"{text!r}: no part {p.part}")
    if p.level == "part":
        return copy.deepcopy(part)
    if p.level == "field":
        return copy.deepcopy(_walk(part, (p.key, *p.rest), text))
    row = _trado_row(part, p.key)
    if row is None:
        raise LivePathError(f"{text!r}: part {p.part} has no {p.key!r} row")
    if p.field is None:
        return copy.deepcopy(row)
    if p.step is None:
        return copy.deepcopy(_walk(row, (p.field,), text))
    values = _step_values(row, p.field)
    if p.step > len(values):
        raise LivePathError(f"{text!r}: no step {p.step}")
    return int(values[p.step - 1])


# --- embedded styles ---------------------------------------------------------


def _add_styles(view: dict[str, Any], kind: str, payload: dict[str, Any]) -> None:
    """`styles`: the embedded styles as `{path, id, name}` (their content is `read_live_part('styles/<id>')`)."""
    styles = []
    for style in song_styles(kind, payload):
        if isinstance(style, dict) and isinstance(style.get("id"), str):
            entry = {"path": f"styles/{style['id']}", "id": style["id"]}
            if isinstance(style.get("name"), str):
                entry["name"] = style["name"]
            styles.append(entry)
    if styles:
        view["styles"] = styles


# --- Casal -----------------------------------------------------------------


def _casal_lane_differs(key: str, lane: Any) -> bool:
    if key not in _CASAL_EMPTY_LANES or not isinstance(lane, dict):
        return True
    empty = casal_empty_lane(key)
    filled = {**empty, **lane}
    steps = list(filled["steps"])
    filled["steps"] = steps + empty["steps"][len(steps) :]
    return filled != empty


def _casal_pattern_is_empty(pattern: Any) -> bool:
    """No lane differs and no recipe: pattern fields alone (key, swing...) play nothing."""
    if not isinstance(pattern, dict):
        return True
    lanes = pattern.get("lanes") or {}
    return "recipe" not in pattern and not any(_casal_lane_differs(k, v) for k, v in lanes.items())


def _casal_head(payload: dict[str, Any], position: int) -> dict[str, Any]:
    part, pattern = _casal_part(payload, position)
    fields = {k: v for k, v in pattern.items() if k != "lanes"}
    return {"path": str(position), **copy.deepcopy({**fields, **part})}


def _summarize_casal(payload: dict[str, Any]) -> dict[str, Any]:
    song_parts = payload.get("parts") or []
    patterns = casal_patterns(payload)
    count = len(song_parts) if song_parts else len(patterns if "patterns" in payload else [])
    hidden_steps = 0
    parts = []
    for position in range(1, count + 1):
        entry = _casal_head(payload, position)
        lanes: dict[str, Any] = {}
        for key, lane in (_casal_part(payload, position)[1].get("lanes") or {}).items():
            if not _casal_lane_differs(key, lane):
                continue
            steps = lane.get("steps") or []
            length = lane.get("length", len(steps))
            default = _CASAL_EMPTY_LANES.get(key, (False, 0, False))[1]
            hidden_steps += sum(1 for value in steps[length:] if value != default)
            shown: dict[str, Any] = {"path": f"{position}/lanes/{key}"}
            for name, value in lane.items():
                if name != "steps" and (name, value) not in (("direction", "forward"), ("rotate", 0), ("rate", "x1")):
                    shown[name] = value
            shown["steps"] = copy.deepcopy(steps[:length])
            lanes[key] = shown
        entry["lanes"] = lanes
        parts.append(entry)

    view: dict[str, Any] = {k: copy.deepcopy(payload[k]) for k in ("name", "bpm", "key") if k in payload}
    view["parts"] = parts
    _add_styles(view, "casal", payload)
    hidden: dict[str, Any] = {}
    later = [str(n) for n, pat in enumerate(patterns, 1) if n > count and not _casal_pattern_is_empty(pat)]
    if later:
        hidden["patterns"] = later
    if hidden_steps:
        hidden["steps"] = hidden_steps
    tracks = payload.get("tracks")
    if isinstance(tracks, list) and len(tracks) > 1:
        hidden["tracks"] = len(tracks) - 1
    view["hidden"] = hidden
    return view


# --- Trado -----------------------------------------------------------------


def _summarize_trado(payload: dict[str, Any]) -> dict[str, Any]:
    hidden_steps = 0
    parts = []
    for position, part in enumerate(payload.get("parts") or [], 1):
        entry: dict[str, Any] = {"path": str(position)}
        entry.update({k: copy.deepcopy(v) for k, v in part.items() if k != "rows"})
        length = part.get("length", TRADO_NUM_STEPS)
        rows: dict[str, Any] = {}
        for row in part.get("rows") or []:
            hits = _step_values(row, "steps")
            hidden_steps += hits[length:].count("1")
            if "1" not in hits[:length]:
                continue
            instrument = row["instrument"]
            shown: dict[str, Any] = {"path": f"{position}/{instrument}"}
            for field, value in row.items():
                if field == "instrument":
                    continue
                separator = "" if field in TRADO_BIT_FIELDS else " "
                shown[field] = separator.join(_step_values(row, field)[:length])
            rows[instrument] = shown
        entry["rows"] = rows
        parts.append(entry)

    view: dict[str, Any] = {k: payload[k] for k in ("name",) if k in payload}
    view["parts"] = parts
    _add_styles(view, "trado", payload)
    view["hidden"] = {"steps": hidden_steps} if hidden_steps else {}
    return view


# --- Reza ------------------------------------------------------------------


def _plain(value: str) -> Any:
    """An XML attribute as a JSON number when it round-trips, else the string."""
    for cast in (int, float):
        try:
            number = cast(value)
        except ValueError:
            continue
        if str(number) == value:
            return number
    return value


def _summarize_reza(payload: str) -> dict[str, Any]:
    root = ET.fromstring(payload)
    glob = root.find("GLOBAL")
    master = root.find("MASTER")
    return {
        "name": glob.get("kitName", "") if glob is not None else "",
        "master": {"path": "master", **{k: _plain(v) for k, v in (master.attrib if master is not None else {}).items()}},
        "voices": [
            {
                "path": f"voice/{voice.get('index')}",
                **{k: _plain(voice.attrib[k]) for k in REZA_VIEW_ATTRS if k in voice.attrib},
            }
            for voice in root.findall("VOICE")
        ],
        "hidden": {},
    }


# --- public views ------------------------------------------------------------


def summarize(kind: str, payload: Any) -> dict[str, Any]:
    """The compact view of one instance, with a `path` on every element and `hidden`."""
    kind = _normalize_kind(kind)
    if kind == "casal":
        return _summarize_casal(payload)
    if kind == "trado":
        return _summarize_trado(payload)
    return _summarize_reza(payload)


def part_detail(kind: str, payload: Any, part: int | str) -> dict[str, Any]:
    """One whole part: every Casal lane or Trado row uncut; for Reza `master` or a voice index.

    `styles/<id>` (Casal, Trado) gives one embedded style with all its content.
    """
    kind = _normalize_kind(kind)
    text = str(part)

    if kind == "reza":
        parsed = parse_path(kind, text if text == "master" or text.startswith("voice/") else f"voice/{text}")
        if parsed.key is not None:
            raise LivePathError(f"{text!r}: ask for 'master' or a voice index")
        return {"path": str(parsed), **{k: _plain(v) for k, v in resolve_path(kind, payload, parsed).items()}}

    parsed = parse_path(kind, text)
    if parsed.level == "style":
        return {"path": str(parsed), **resolve_path(kind, payload, parsed)}
    if parsed.level != "part":
        raise LivePathError(f"{text!r}: ask for a part position or styles/<id>")
    value = resolve_path(kind, payload, parsed)
    position = parsed.part
    if kind == "casal":
        lanes = value["pattern"].get("lanes") or {}
        entry = _casal_head(payload, position)
        entry["lanes"] = {k: {"path": f"{position}/lanes/{k}", **v} for k, v in lanes.items()}
        return entry

    rows = value.pop("rows", None) or []
    return {
        "path": str(position),
        **value,
        "rows": {
            row["instrument"]: {"path": f"{position}/{row['instrument']}", **{k: v for k, v in row.items() if k != "instrument"}}
            for row in rows
        },
    }
