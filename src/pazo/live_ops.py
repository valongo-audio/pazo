"""Edits by path, change reports, and the whole-payload guard (SPEC 5.1).

Pure functions on the payloads of `live_view`: nothing touches the bus or the disk and the
payload passed in is never modified. `apply_ops` runs `set` / `copy` / `clear` in order and
`would_clear` lists the content a whole replacement payload would drop. Neither validates
that the resulting song or kit is musically valid: the caller runs the plugin validators.

Ops edit parts and patterns (Casal), parts (Trado) and `<MASTER>`/`<VOICE>` (Reza); Casal and
Trado also `styles/<id>`, the styles a song carries.
Whole-payload reports also compare song and kit settings.

A part pulled from a plugin carries its recipe *and* the steps it generated (Trado `rows`, Casal
`lanes`), and the plugin keeps those steps as they are: only a part that arrives without them runs
its recipe again. So when a batch changes a part's recipe (or a style the part uses) and does not
edit its steps, `apply_ops` drops them for the plugin to regenerate (`OpsResult.regenerated`; a Casal
lane keeps the CC number it sends, which is a setting and not one of its steps); a Trado
part with `locks` is regenerated here around its locked rows, and a Casal pattern with locked steps is
refused, because Pazo cannot run Casal's generator around locks. A regenerated Casal pattern also drops
the rate, seed, pitch modes and voice the style decides, which would override the new result.
"""

from __future__ import annotations

import copy
import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import Any

from pazo.builders.trado_drummer import GeneratedCell
from pazo.builders.trado_state import plan_trado_recipe
from pazo.live_view import (
    CASAL_NUM_STEPS,
    TRADO_BIT_FIELDS,
    TRADO_NUM_STEPS,
    TRADO_STEP_DEFAULTS,
    LivePath,
    LivePathError,
    _casal_lane_differs,
    _casal_pattern_is_empty,
    _item,
    _plain,
    _reza_element,
    _step_values,
    _trado_row,
    _walk,
    casal_empty_lane,
    casal_patterns,
    find_style,
    parse_path,
    resolve_path,
    song_styles,
)

MAX_CHANGES = 20
# Per-step strings of an empty Trado row; `clk` and `ofs` appear only when used.
_TRADO_EMPTY_FIELDS = ("steps", "acc", "flam", "vel", "rep", "chance", "cond")
_OP_KEYS = {"set": {"op", "path", "value"}, "copy": {"op", "path", "from"}, "clear": {"op", "path"}}
_COPY_LEVELS = frozenset({"part", "lane", "row", "voice"})
_STYLE_ID = re.compile(r"^[a-z0-9_-]{1,64}$")
# Keys a plugin leaves out of its export while unset, which `set` may create (the validators check them).
_CASAL_SONG_PART_KEYS = frozenset({"name", "bars", "key", "chord", "alternatives"})
_CASAL_PATTERN_KEYS = frozenset({"name", "recipe"})
_CASAL_OPTIONAL = _CASAL_SONG_PART_KEYS | _CASAL_PATTERN_KEYS
_CASAL_OPTIONAL_LANE_FIELDS = frozenset({"controller", "locks"})
_CASAL_CC_LANES = frozenset({"cc1", "cc2", "cc3"})
# What a Casal style writes in a pattern's voice besides the mode. A pattern that keeps it overrides the new result.
_CASAL_STYLE_VOICE_FIELDS = ("voicing", "voiceLeading", "strum", "passing")
_TRADO_OPTIONAL = frozenset({"name", "bars", "groove", "recipe", "locks", "fillsWheel"})
# A Reza voice slot's note and output: routing, not sound, so a voice copy leaves them.
_REZA_SLOT_ATTRS = frozenset({"index", "midiNote", "outputBus"})


class LiveOpError(ValueError):
    """An op is malformed, or its value or level does not fit its path."""

    code = "invalid_op"


class WouldClearError(LiveOpError):
    """A whole payload would drop content the snapshot holds. `paths` lists it."""

    code = "would_clear"

    def __init__(self, paths: list[str]) -> None:
        super().__init__(f"would_clear: the payload drops {', '.join(paths)}; set replace_all to do it anyway")
        self.paths = paths


@dataclass(frozen=True)
class OpsResult:
    """The outcome of `apply_ops`.

    `changes` holds at most `MAX_CHANGES` net `{path, before, after}` entries out of
    `change_count`. `revealed` holds `{path, steps}`: old content past a `length` that is
    audible now. `touched` lists the parts (`"2"`) or elements (`"voice/3"`) the ops targeted.
    `baseline` (Casal) is the old payload with the whole-part copies already made.
    `warnings` reports Casal step writes that are stored past the final lane length.
    `regenerated` lists `{path, by}` for each part whose steps follow its new recipe: `by` is `plugin`
    (the steps were dropped and the plugin generates them on the push) or `pazo` (rewritten here).
    """

    payload: Any
    changes: list[dict[str, Any]]
    change_count: int
    revealed: list[dict[str, Any]]
    touched: list[str]
    baseline: Any = None
    warnings: list[dict[str, Any]] = field(default_factory=list)
    regenerated: list[dict[str, Any]] = field(default_factory=list)


# --- value checks ------------------------------------------------------------


def _type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return {str: "string", list: "list", dict: "object", type(None): "null"}.get(type(value), type(value).__name__)


def _same_type(old: Any, new: Any, path: str) -> Any:
    if old is not None and _type_name(old) != _type_name(new):
        raise LiveOpError(f"{path!r}: expected a {_type_name(old)}, got a {_type_name(new)}")
    return copy.deepcopy(new)


def _object(value: Any, path: str) -> dict[str, Any]:
    """A `set` value for a whole element, without the `path` keys that views carry."""
    if not isinstance(value, dict):
        raise LiveOpError(f"{path!r}: the value must be an object")
    return {k: v for k, v in value.items() if k != "path"}


def _integer(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LiveOpError(f"{path!r}: expected an integer, got {value!r}")
    return value


def _set_nested(
    owner: dict[str, Any], segments: tuple[str, ...], value: Any, path: str, optional: frozenset[str] = frozenset()
) -> None:
    """Replace a value inside `owner` (lists are 1-based).

    Under a key of `optional`, a missing object key (and the objects above it) is created.
    """
    if segments[0] in optional:
        target: Any = owner
        for segment, following in zip(segments, segments[1:]):
            if isinstance(target, dict) and segment not in target and not following.isdigit():
                target[segment] = {}
            target = _walk(target, (segment,), path)
        if isinstance(target, dict) and segments[-1] not in target:
            target[segments[-1]] = copy.deepcopy(value)
            return
    old = _walk(owner, segments, path)
    container = _walk(owner, segments[:-1], path)
    key: Any = int(segments[-1]) - 1 if isinstance(container, list) else segments[-1]
    container[key] = _same_type(old, value, path)


# --- Casal -------------------------------------------------------------------


def _casal_slot(payload: dict[str, Any], position: int, path: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """(song part, pattern) as references into `payload`; the song part is `{}` past the song."""
    part, pattern = _item(payload.get("parts"), position), _item(casal_patterns(payload), position)
    if not part and not pattern:
        raise LivePathError(f"{path!r}: no part {position}")
    return part, pattern


def _casal_lanes(pattern: dict[str, Any], key: str, path: str) -> dict[str, Any]:
    lanes = pattern.get("lanes")
    if not isinstance(lanes, dict) or not isinstance(lanes.get(key), dict):
        raise LivePathError(f"{path!r}: no lane {key!r}")
    return lanes


def _casal_steps(old: list[int], value: Any, path: str) -> list[int]:
    """`value` written from step 1; the steps past it are kept."""
    if not isinstance(value, list) or len(value) > CASAL_NUM_STEPS:
        raise LiveOpError(f"{path!r}: steps must be a list of at most {CASAL_NUM_STEPS} integers")
    new = [_integer(v, path) for v in value]
    return new + old[len(new) :]


def _casal_cleared_lane(key: str, old: dict[str, Any]) -> dict[str, Any]:
    """The empty lane, keeping the CC number the lane sends: a setting, not content."""
    lane = casal_empty_lane(key)
    if "controller" in old:
        lane["controller"] = old["controller"]
    return lane


def _casal_lane_value(key: str, old: dict[str, Any], value: Any, path: str) -> dict[str, Any]:
    """A whole lane: omitted fields take their empty value, as the view omits defaults."""
    given = _object(value, path)
    lane = _casal_cleared_lane(key, old)
    unknown = sorted(set(given) - set(lane) - _CASAL_OPTIONAL_LANE_FIELDS)
    if unknown or "steps" not in given:
        detail = f"unknown lane fields {unknown}" if unknown else "a lane needs 'steps'"
        raise LiveOpError(f"{path!r}: {detail}")
    steps = given.pop("steps")
    for name, item in given.items():
        lane[name] = _same_type(lane.get(name), item, f"{path}/{name}")
    lane["steps"] = _casal_steps(list(old.get("steps") or lane["steps"]), steps, path)
    return lane


def _casal_set_part(payload: dict[str, Any], position: int, value: Any, path: str) -> None:
    part, pattern = _casal_slot(payload, position, path)
    _require_song_part(payload, position, path)
    given = _object(value, path)
    lanes = given.pop("lanes", None)
    if not isinstance(lanes, dict):
        raise LiveOpError(f"{path!r}: a whole part needs 'lanes'")
    for name, item in given.items():
        owner = _casal_owner(payload, position, part, pattern, name)
        if name not in owner and not (name in _CASAL_SONG_PART_KEYS and owner is part) and name not in _CASAL_PATTERN_KEYS:
            raise LiveOpError(f"{path!r}: unknown field {name!r}")
        owner[name] = _same_type(owner.get(name), item, f"{path}/{name}")
    if "recipe" not in given:
        pattern.pop("recipe", None)
    current = pattern.get("lanes") or {}
    unknown = sorted(set(lanes) - set(current))
    if unknown:
        raise LivePathError(f"{path!r}: no lane {unknown[0]!r}")
    pattern["lanes"] = {
        key: _casal_lane_value(key, old, lanes[key], f"{path}/lanes/{key}") if key in lanes else _casal_cleared_lane(key, old)
        for key, old in current.items()
    }


def _require_song_part(payload: dict[str, Any], position: int, path: str) -> None:
    if payload.get("parts") and position > len(payload["parts"]):
        raise LiveOpError(f"{path!r}: not a part of the song; ops cannot add parts by path, use add_part")


def _casal_owner(
    payload: dict[str, Any], position: int, part: dict[str, Any], pattern: dict[str, Any], name: str
) -> dict[str, Any]:
    """Where the field `name` lives, or belongs when neither holds it: the song part first."""
    if name in part:
        return part
    if name not in pattern and name in _CASAL_SONG_PART_KEYS and position <= len(payload.get("parts") or []):
        return part
    return pattern


def _casal_set_track_name(payload: dict[str, Any], value: Any, path: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise LiveOpError(f"{path!r}: expected a non-empty track name string")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value) or len(value.encode("utf-8")) > 32:
        raise LiveOpError(f"{path!r}: track name must be at most 32 UTF-8 bytes without control characters")
    tracks = payload.get("tracks")
    if not isinstance(tracks, list) or not tracks or not isinstance(tracks[0], dict):
        raise LivePathError(f"{path!r}: the song has no track")
    tracks[0]["name"] = value


def _casal_set(payload: dict[str, Any], p: LivePath, value: Any, path: str) -> None:
    if p.level == "part":
        _casal_set_part(payload, p.part, value, path)
        return
    part, pattern = _casal_slot(payload, p.part, path)
    if p.level == "field":
        owner = _casal_owner(payload, p.part, part, pattern, p.key)
        # A pattern slot past the song's parts is not played: nothing is created there.
        past_song = bool(payload.get("parts")) and p.part > len(payload["parts"])
        if past_song and p.key in _CASAL_SONG_PART_KEYS and p.key not in owner:
            raise LivePathError(f"{path!r}: no part {p.part}")
        _set_nested(owner, (p.key, *p.rest), value, path, frozenset() if past_song else _CASAL_OPTIONAL)
        return
    lanes = _casal_lanes(pattern, p.key, path)
    lane = lanes[p.key]
    if p.field is None:
        lanes[p.key] = _casal_lane_value(p.key, lane, value, path)
    elif p.step is not None:
        _set_nested(lane, ("steps", str(p.step)), _integer(value, path), path)
    elif p.field == "steps":
        lane["steps"] = _casal_steps(list(_walk(lane, ("steps",), path)), value, path)
    else:
        _set_nested(lane, (p.field,), value, path, _CASAL_OPTIONAL_LANE_FIELDS)


def _casal_copy(payload: dict[str, Any], source: LivePath, target: LivePath, path: str) -> None:
    source_part, source_pattern = _casal_slot(payload, source.part, str(source))
    part, pattern = _casal_slot(payload, target.part, path)
    if target.level == "part":
        _require_song_part(payload, target.part, path)
        new_part, new_pattern = copy.deepcopy((source_part, source_pattern))
        if new_part:
            part.clear()
            part.update(new_part)
        pattern.clear()
        pattern.update(new_pattern)
        return
    lane = copy.deepcopy(_casal_lanes(source_pattern, source.key, str(source))[source.key])
    lanes = _casal_lanes(pattern, target.key, path)
    if "rate" in casal_empty_lane(target.key):
        lane.setdefault("rate", "x1")
    else:
        lane.pop("rate", None)
    if target.key not in _CASAL_CC_LANES:
        lane.pop("controller", None)
    elif "controller" not in lane and "controller" in lanes[target.key]:
        lane["controller"] = lanes[target.key]["controller"]
    lanes[target.key] = lane


def _casal_clear(payload: dict[str, Any], p: LivePath, path: str) -> None:
    _, pattern = _casal_slot(payload, p.part, path)
    if p.level == "lane":
        lanes = _casal_lanes(pattern, p.key, path)
        lanes[p.key] = _casal_cleared_lane(p.key, lanes[p.key])
        return
    pattern.pop("recipe", None)
    pattern["lanes"] = {key: _casal_cleared_lane(key, old) for key, old in (pattern.get("lanes") or {}).items()}


def _casal_adopt(baseline: dict[str, Any], result: dict[str, Any], position: int) -> None:
    """Take the part at `position` of `result` as old content of `baseline`."""
    for old, new in ((baseline.get("parts"), result.get("parts")), (casal_patterns(baseline), casal_patterns(result))):
        if old and new and position <= min(len(old), len(new)):
            old[position - 1] = copy.deepcopy(new[position - 1])


# --- Trado -------------------------------------------------------------------


def _trado_part(payload: dict[str, Any], position: int, path: str) -> dict[str, Any]:
    part = _item(payload.get("parts"), position)
    if not part:
        raise LivePathError(f"{path!r}: no part {position}")
    return part


def _trado_values(row: dict[str, Any], field: str) -> list[int]:
    """The 64 values of a per-step field; a missing field or tail holds the default."""
    values = [int(v) for v in _step_values(row, field)]
    return values + [TRADO_STEP_DEFAULTS[field]] * (TRADO_NUM_STEPS - len(values))


def _trado_text(field: str, values: list[int]) -> str:
    return ("" if field in TRADO_BIT_FIELDS else " ").join(str(v) for v in values)


def _trado_write(field: str, old: list[int], value: Any, path: str) -> str:
    """`value` (the payload's string or a list) written from step 1; the steps past it are kept."""
    bits = field in TRADO_BIT_FIELDS
    try:
        if isinstance(value, str):
            new = [int(v) for v in (value if bits else value.split())]
        elif isinstance(value, list):
            new = [_integer(v, path) for v in value]
        else:
            raise ValueError
    except ValueError as exc:
        raise LiveOpError(f"{path!r}: {field!r} must be a string or list of integers") from exc
    if len(new) > TRADO_NUM_STEPS or (bits and any(v not in (0, 1) for v in new)):
        raise LiveOpError(f"{path!r}: {field!r} takes at most {TRADO_NUM_STEPS} steps{', each 0 or 1' if bits else ''}")
    return _trado_text(field, new + old[len(new) :])


def _trado_empty_row(instrument: str) -> dict[str, Any]:
    row: dict[str, Any] = {"instrument": instrument}
    row.update({f: _trado_text(f, [TRADO_STEP_DEFAULTS[f]] * TRADO_NUM_STEPS) for f in _TRADO_EMPTY_FIELDS})
    return row


def _trado_row_value(instrument: str, old: dict[str, Any] | None, value: Any, path: str) -> dict[str, Any]:
    """A whole row: omitted per-step fields take their empty value."""
    given = _object(value, path)
    if given.pop("instrument", instrument) != instrument:
        raise LiveOpError(f"{path!r}: the value names another instrument")
    unknown = sorted(set(given) - set(TRADO_STEP_DEFAULTS))
    if unknown or "steps" not in given:
        detail = f"unknown row fields {unknown}" if unknown else "a row needs 'steps'"
        raise LiveOpError(f"{path!r}: {detail}")
    row = _trado_empty_row(instrument)
    for key, item in given.items():
        row[key] = _trado_write(key, _trado_values(old or {}, key), item, path)
    return row


def _trado_put_row(part: dict[str, Any], row: dict[str, Any]) -> None:
    rows = part.setdefault("rows", [])
    old = _trado_row(part, row["instrument"])
    if old is None:
        rows.append(row)
    else:
        rows[rows.index(old)] = row


def _trado_set_part(payload: dict[str, Any], position: int, value: Any, path: str) -> None:
    part = _trado_part(payload, position, path)
    given = _object(value, path)
    rows = given.pop("rows", None)
    if isinstance(rows, list):
        rows = {r.get("instrument"): r for r in rows if isinstance(r, dict)}
    if not isinstance(rows, dict) or any(not isinstance(k, str) for k in rows):
        raise LiveOpError(f"{path!r}: a whole part needs 'rows'")
    for name, item in given.items():
        if name not in part and name not in _TRADO_OPTIONAL:
            raise LiveOpError(f"{path!r}: unknown field {name!r}")
        part[name] = _same_type(part.get(name), item, f"{path}/{name}")
    if "recipe" not in given:
        part.pop("recipe", None)
    current = [r["instrument"] for r in part.get("rows") or []]
    order = [i for i in current if i in rows] + [i for i in rows if i not in current]
    part["rows"] = [_trado_row_value(i, _trado_row(part, i), rows[i], f"{path}/{i}") for i in order]


def _trado_existing_row(part: dict[str, Any], instrument: str, path: str) -> dict[str, Any]:
    row = _trado_row(part, instrument)
    if row is None:
        raise LivePathError(f"{path!r}: the part has no {instrument!r} row")
    return row


def _trado_set(payload: dict[str, Any], p: LivePath, value: Any, path: str) -> None:
    if p.level == "part":
        _trado_set_part(payload, p.part, value, path)
        return
    part = _trado_part(payload, p.part, path)
    if p.level == "field":
        _set_nested(part, (p.key, *p.rest), value, path, _TRADO_OPTIONAL)
        return
    if p.field is None:
        _trado_put_row(part, _trado_row_value(p.key, _trado_row(part, p.key), value, path))
        return
    row = _trado_existing_row(part, p.key, path)
    if p.field not in TRADO_STEP_DEFAULTS:
        raise LivePathError(f"{path!r}: rows have no {p.field!r}")
    old = _trado_values(row, p.field)
    if p.step is None:
        row[p.field] = _trado_write(p.field, old, value, path)
    else:
        item = _integer(value, path)
        if p.field in TRADO_BIT_FIELDS and item not in (0, 1):
            raise LiveOpError(f"{path!r}: {p.field!r} steps are 0 or 1")
        old[p.step - 1] = item
        row[p.field] = _trado_text(p.field, old)


def _trado_copy(payload: dict[str, Any], source: LivePath, target: LivePath, path: str) -> None:
    source_part = _trado_part(payload, source.part, str(source))
    part = _trado_part(payload, target.part, path)
    if target.level == "part":
        new = copy.deepcopy(source_part)
        part.clear()
        part.update(new)
        return
    row = copy.deepcopy(_trado_existing_row(source_part, source.key, str(source)))
    row["instrument"] = target.key
    _trado_put_row(part, row)


def _trado_clear(payload: dict[str, Any], p: LivePath, path: str) -> None:
    part = _trado_part(payload, p.part, path)
    if p.level == "row":
        _trado_existing_row(part, p.key, path)
        _trado_put_row(part, _trado_empty_row(p.key))
        return
    part.pop("recipe", None)
    part["rows"] = []


# --- embedded styles ---------------------------------------------------------


def _styles_owner(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Where `styles` lives: the Trado song, the first Casal track, or a Casal song without tracks."""
    tracks = payload.get("tracks")
    if kind == "casal" and isinstance(tracks, list) and tracks and isinstance(tracks[0], dict):
        return tracks[0]
    return payload


def _style_set(kind: str, payload: dict[str, Any], p: LivePath, value: Any, path: str) -> None:
    """Insert the style `p.key` or replace the one with that id; the value must carry the same `id`."""
    if not isinstance(p.key, str) or not _STYLE_ID.match(p.key):
        raise LiveOpError(f"{path!r}: a style id is 1..64 characters of a-z, 0-9, '-' and '_'")
    style = copy.deepcopy(_object(value, path))
    if style.get("id") != p.key:
        raise LiveOpError(f"{path!r}: the style's 'id' must be {p.key!r}, got {style.get('id')!r}")
    owner = _styles_owner(kind, payload)
    styles = owner.setdefault("styles", [])
    if not isinstance(styles, list):
        raise LiveOpError(f"{path!r}: the song's 'styles' is not a list")
    for index, old in enumerate(styles):
        if isinstance(old, dict) and old.get("id") == p.key:
            styles[index] = style
            return
    styles.append(style)


def _style_clear(kind: str, payload: dict[str, Any], p: LivePath, path: str) -> None:
    """Remove the style `p.key`. A part that still uses it is rejected by `live_validate`."""
    owner = _styles_owner(kind, payload)
    styles = owner.get("styles")
    if find_style(kind, payload, p.key or "") is None or not isinstance(styles, list):
        raise LivePathError(f"{path!r}: the song has no style {p.key!r}")
    styles[:] = [s for s in styles if not (isinstance(s, dict) and s.get("id") == p.key)]
    if not styles:
        del owner["styles"]


def _style_changes(kind: str, before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """One change per embedded style that was added, replaced or removed (content shortened)."""
    out: list[dict[str, Any]] = []
    old = {s["id"]: s for s in song_styles(kind, before) if isinstance(s, dict) and isinstance(s.get("id"), str)}
    new = {s["id"]: s for s in song_styles(kind, after) if isinstance(s, dict) and isinstance(s.get("id"), str)}
    for style_id in {**old, **new}:
        if old.get(style_id) != new.get(style_id):
            out.append({
                "path": f"styles/{style_id}",
                "before": _compact_value(old[style_id]) if style_id in old else None,
                "after": _compact_value(new[style_id]) if style_id in new else None,
            })
    return out


# --- regenerating a part from its recipe -------------------------------------


def _row_from_cells(instrument: str, cells: list[GeneratedCell]) -> dict[str, Any]:
    """A Trado row (64 values per field, like a pulled row) from the cells of the recipe planner."""
    on = [i < len(cells) and cells[i].on for i in range(TRADO_NUM_STEPS)]
    fields: dict[str, list[int]] = {
        "steps": [int(v) for v in on],
        "acc": [0] * TRADO_NUM_STEPS,
        "flam": [int(on[i] and cells[i].flam) for i in range(TRADO_NUM_STEPS)],
        "vel": [cells[i].velocity if on[i] else TRADO_STEP_DEFAULTS["vel"] for i in range(TRADO_NUM_STEPS)],
        "rep": [cells[i].repeat if on[i] else TRADO_STEP_DEFAULTS["rep"] for i in range(TRADO_NUM_STEPS)],
        "chance": [cells[i].chance if on[i] else TRADO_STEP_DEFAULTS["chance"] for i in range(TRADO_NUM_STEPS)],
        "cond": [0] * TRADO_NUM_STEPS,
    }
    offsets = [cells[i].offset_ms if on[i] else 0 for i in range(TRADO_NUM_STEPS)]
    if any(offsets):
        fields["ofs"] = offsets
    row: dict[str, Any] = {"instrument": instrument}
    row.update({name: _trado_text(name, values) for name, values in fields.items()})
    return row


def _trado_regenerate_around_locks(payload: dict[str, Any], position: int) -> bool:
    """Rewrite the unlocked rows of a part from its recipe, keeping every locked row as it is.

    The plugin leaves a locked row empty when it regenerates a part that comes without rows, so
    a part with locks goes to it with all its rows. False: the part's style is not in the song
    (the validators report that) and nothing changed.
    """
    part = _trado_part(payload, position, str(position))
    recipe = part.get("recipe")
    style = find_style("trado", payload, recipe.get("style", "") if isinstance(recipe, dict) else "")
    if style is None:
        return False
    try:
        plan = plan_trado_recipe(style, part)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise LiveOpError(f"{position}: cannot regenerate the part from its recipe around its locks: {exc}") from exc
    locked = {i for i in part.get("locks") or [] if isinstance(i, str)}
    rows = [r for r in part.get("rows") or [] if isinstance(r, dict) and r.get("instrument") in locked]
    fresh = [_row_from_cells(role, cells) for role, cells in plan.items() if role not in locked]
    # Rows keep their place; a role that had no row yet comes after them.
    order = {r["instrument"]: n for n, r in enumerate(part.get("rows") or []) if isinstance(r, dict)}
    rows = sorted([*rows, *fresh], key=lambda r: order.get(r["instrument"], len(order)))
    part["rows"] = rows
    return True


def _casal_locked_lanes(pattern: dict[str, Any]) -> list[str]:
    return [k for k, lane in (pattern.get("lanes") or {}).items() if isinstance(lane, dict) and lane.get("locks")]


# --- Reza --------------------------------------------------------------------


def _is_number(text: str) -> bool:
    try:
        return math.isfinite(float(text))
    except ValueError:
        return False


def _xml_value(old: str, value: Any, path: str) -> str:
    if not _is_number(old):
        if isinstance(value, str):
            return value
        raise LiveOpError(f"{path!r}: expected a string")
    if isinstance(value, str) and _is_number(value):
        return value
    if isinstance(value, (int, float)) and math.isfinite(value):
        if isinstance(value, int) or (value.is_integer() and "." not in old):
            return str(int(value))
        return repr(value)
    raise LiveOpError(f"{path!r}: expected a number, got {value!r}")


def _reza_set(root: ET.Element, p: LivePath, value: Any, path: str) -> None:
    """A whole `master` or voice updates the attributes given: the XML needs all of them."""
    element = _reza_element(root, p)
    given = {p.key: value} if p.key is not None else _object(value, path)
    if p.level == "voice":
        if p.key == "index" or str(given.pop("index", p.voice)) != str(p.voice):
            raise LiveOpError(f"{path!r}: a voice index cannot change")
    for name, item in given.items():
        if name not in element.attrib:
            raise LivePathError(f"{path!r}: no attribute {name!r}")
        element.set(name, _xml_value(element.get(name), item, path))


def _reza_copy(root: ET.Element, source: LivePath, target: LivePath) -> None:
    origin, element = _reza_element(root, source), _reza_element(root, target)
    for name, value in origin.attrib.items():
        if name not in _REZA_SLOT_ATTRS:
            element.set(name, value)


def _reza_root(payload: Any) -> ET.Element:
    try:
        return ET.fromstring(payload)
    except (ET.ParseError, TypeError, ValueError) as exc:
        raise LiveOpError(f"Not a Reza XML payload: {exc}") from exc


# --- changes and revealed ----------------------------------------------------


def _diff(path: str, before: Any, after: Any, out: list[dict[str, Any]]) -> None:
    if type(before) is type(after) and before == after:
        return
    if isinstance(before, dict) and isinstance(after, dict):
        for key in {**before, **after}:
            _diff(f"{path}/{key}", before.get(key), after.get(key), out)
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for position, (old, new) in enumerate(zip(before, after), 1):
            _diff(f"{path}/{position}", old, new, out)
    else:
        out.append({"path": path, "before": before, "after": after})


def _casal_changes(before: dict[str, Any], after: dict[str, Any], *, whole: bool = False) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    count = max(len(before.get("parts") or []), len(casal_patterns(before)))
    if whole:
        count = max(count, len(after.get("parts") or []), len(casal_patterns(after)))
    for position in range(1, count + 1):
        _diff(str(position), _item(before.get("parts"), position), _item(after.get("parts"), position), out)
        old, new = (_item(casal_patterns(x), position) for x in (before, after))
        _diff(str(position), *({k: v for k, v in x.items() if k != "lanes"} for x in (old, new)), out)
        old_lanes, new_lanes = old.get("lanes") or {}, new.get("lanes") or {}
        for key in {**old_lanes, **new_lanes}:
            a, b = (dict(x.get(key) or {}) for x in (old_lanes, new_lanes))
            old_steps, new_steps = a.pop("steps", []), b.pop("steps", [])
            _diff(f"{position}/lanes/{key}", a, b, out)
            _diff(f"{position}/lanes/{key}", old_steps, new_steps, out)
    return out


def _trado_changes(before: dict[str, Any], after: dict[str, Any], *, whole: bool = False) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    a_parts, b_parts = before.get("parts") or [], after.get("parts") or []
    pairs = zip_longest(a_parts, b_parts, fillvalue={}) if whole else zip(a_parts, b_parts)
    for position, (old, new) in enumerate(pairs, 1):
        if whole and (not old or not new):
            _diff(str(position), old.get("name", "") if old else None, new.get("name", "") if new else None, out)
            continue
        _diff(str(position), *({k: v for k, v in x.items() if k != "rows"} for x in (old, new)), out)
        instruments = dict.fromkeys(r["instrument"] for x in (old, new) for r in x.get("rows") or [])
        for instrument in instruments:
            a, b = _trado_row(old, instrument), _trado_row(new, instrument)
            found = len(out)
            for key in TRADO_STEP_DEFAULTS:
                prefix = f"{position}/{instrument}" if key == "steps" else f"{position}/{instrument}/{key}"
                _diff(prefix, _trado_values(a or {}, key), _trado_values(b or {}, key), out)
            if (a is None) != (b is None) and len(out) == found:
                states = ["empty row" if r is not None else None for r in (a, b)]
                out.append({"path": f"{position}/{instrument}", "before": states[0], "after": states[1]})
    return out


def _reza_changes(before: ET.Element, after: ET.Element) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tag in ("MASTER", "VOICE"):
        for old, new in zip(before.findall(tag), after.findall(tag)):
            prefix = "master" if tag == "MASTER" else f"voice/{old.get('index')}"
            _diff(prefix, *({k: _plain(v) for k, v in x.attrib.items()} for x in (old, new)), out)
    return out


Audible = dict[tuple[str, int], int]


def _audible(kind: str, payload: Any, position: int) -> dict[str, tuple[int, list[int]]]:
    """Per lane or row of a part: (`length`, all its step values)."""
    out: dict[str, tuple[int, list[int]]] = {}
    if kind == "casal":
        for key, lane in (_item(casal_patterns(payload), position).get("lanes") or {}).items():
            steps = list(lane.get("steps") or [])
            path = f"{position}/lanes/{key}"
            out[path] = (_integer(lane.get("length", len(steps)), f"{path}/length"), steps)
    else:
        part = _item(payload.get("parts"), position)
        for row in part.get("rows") or []:
            length = _integer(part.get("length", TRADO_NUM_STEPS), f"{position}/length")
            out[f"{position}/{row['instrument']}"] = (length, _trado_values(row, "steps"))
    return out


def _newly_audible(kind: str, before: dict[str, Any], after: dict[str, Any]) -> Audible:
    """Old non-empty steps that were past a `length` before one op and are inside it after."""
    found: Audible = {}
    for path, (length, steps) in after.items():
        old_length, old_steps = before.get(path, (length, []))
        if length <= old_length:
            continue
        key = path.rsplit("/", 1)[1]
        empty = casal_empty_lane(key)["steps"][0] if kind == "casal" and "/lanes/" in path else 0
        for index in range(old_length, min(length, len(steps), len(old_steps))):
            if old_steps[index] != empty and steps[index] == old_steps[index]:
                found[(path, index + 1)] = steps[index]
    return found


def _revealed(kind: str, payload: Any, found: Audible) -> list[dict[str, Any]]:
    """The entries of `found` that are still audible in the final payload, grouped by path."""
    grouped: dict[str, list[int]] = {}
    for (path, step), value in sorted(found.items(), key=lambda item: item[0][1]):
        length, steps = _audible(kind, payload, int(path.split("/", 1)[0])).get(path, (0, []))
        if step <= min(length, len(steps)) and steps[step - 1] == value:
            grouped.setdefault(path, []).append(step)
    return [{"path": path, "steps": steps} for path, steps in grouped.items()]


def _casal_step_warnings(
    payload: dict[str, Any], edited: dict[int, tuple[dict[str, Any], dict[str, list[int]]]]
) -> list[dict[str, Any]]:
    warnings = []
    for position, pattern in enumerate(casal_patterns(payload), 1):
        if id(pattern) not in edited:
            continue
        _, before = edited[id(pattern)]
        for path, (length, values) in _audible("casal", payload, position).items():
            old = before.get(path.rsplit("/", 1)[1], [])
            steps = [
                step for step, value in enumerate(values, 1)
                if step > length and (step > len(old) or old[step - 1] != value)
            ]
            if steps:
                warnings.append({
                    "code": "inaudible_steps",
                    "path": path,
                    "steps": steps,
                    "length": length,
                    "message": f"{path}: stored steps beyond lane length {length} are inaudible ({', '.join(map(str, steps))}).",
                })
    return warnings


# --- public API --------------------------------------------------------------


def _parse_op(kind: str, op: Any) -> tuple[str, LivePath, LivePath | None]:
    if not isinstance(op, dict) or op.get("op") not in _OP_KEYS:
        raise LiveOpError(f"expected an object with 'op' set, copy or clear, got {op!r}")
    name = op["op"]
    if set(op) != _OP_KEYS[name]:
        raise LiveOpError(f"{name!r} takes exactly {sorted(_OP_KEYS[name] - {'op'})}")
    target = parse_path(kind, op["path"])
    source = parse_path(kind, op["from"]) if name == "copy" else None
    if source is not None:
        whole = all(p.field is None and not (p.level == "voice" and p.key) for p in (source, target))
        if source.level != target.level or target.level not in _COPY_LEVELS or not whole:
            raise LiveOpError(f"cannot copy {str(source)!r} onto {str(target)!r}: copy a whole part, lane, row or voice onto another")
    if name == "clear" and (target.level not in ("part", "lane", "row", "style") or target.field is not None):
        raise LiveOpError(f"{str(target)!r}: only a part, lane, row or style can be cleared")
    return name, target, source


# --- adding and removing parts -----------------------------------------------

MAX_PARTS = 32


def _song_position(parts: list[Any], value: Any) -> int:
    text = str(value)
    if not text.isdigit() or not 1 <= int(text) <= len(parts):
        raise LivePathError(f"{text!r}: no part {text} in a {len(parts)}-part song")
    return int(text)


def _casal_pattern_lists(payload: dict[str, Any]) -> list[list[Any]]:
    tracks = payload.get("tracks")
    if isinstance(tracks, list) and tracks:
        return [t["patterns"] for t in tracks if isinstance(t, dict) and isinstance(t.get("patterns"), list)]
    return [payload["patterns"]] if isinstance(payload.get("patterns"), list) else []


def _part_op(kind: str, payload: dict[str, Any], op: dict[str, Any]) -> list[str]:
    """`add_part` (a copy of part `from`, at the end) or `remove_part` (later parts move up). Returns the touched positions."""
    name = op["op"]
    allowed = {"op", "from", "name"} if name == "add_part" else {"op", "path"}
    required = "from" if name == "add_part" else "path"
    if set(op) - allowed or required not in op:
        raise LiveOpError(f"{name} takes {sorted(allowed - {'op'})} and needs {required!r}")
    parts = payload.get("parts")
    if not isinstance(parts, list) or not parts:
        raise LiveOpError(f"{name}: this instance has no song parts")
    position = _song_position(parts, op[required])
    lists = _casal_pattern_lists(payload) if kind == "casal" else []

    if name == "add_part":
        count = len(parts)
        if count >= MAX_PARTS:
            raise LiveOpError(f"add_part: the song already has {MAX_PARTS} parts")
        part = copy.deepcopy(parts[position - 1])
        parts.append(part)
        for patterns in lists:
            patterns.extend({} for _ in range(count + 1 - len(patterns)))
            patterns[count] = copy.deepcopy(patterns[position - 1])
        if "name" in op:
            part["name"] = op["name"]
            for patterns in lists:
                if "name" in patterns[count]:
                    patterns[count]["name"] = op["name"]
        return [str(count + 1)]

    if len(parts) == 1:
        raise LiveOpError("remove_part: a song keeps at least one part")
    for patterns in lists:
        if position > len(patterns):
            continue
        slots = len(patterns)
        # The slot that frees up at the end: the last unused one, or an emptied copy in a full song.
        filler = copy.deepcopy(patterns[-1])
        if len(parts) >= slots:
            filler.pop("recipe", None)
            filler.pop("name", None)
            filler["lanes"] = {k: _casal_cleared_lane(k, v) for k, v in (filler.get("lanes") or {}).items()}
        del patterns[position - 1]
        if slots == MAX_PARTS:
            patterns.append(filler)
    del parts[position - 1]
    return [str(i) for i in range(position, len(parts) + 1)]


class _Regen:
    """Which parts a batch changed the recipe of, which it edited the steps of, and which styles it changed."""

    def __init__(self) -> None:
        self.recipe: set[int] = set()
        self.steps: set[int] = set()
        self.styles: set[str] = set()
        # Casal: the recipe fields the batch set itself.
        self.pinned: set[tuple[int, str]] = set()

    def add_part(self, source: int, new: int) -> None:
        for positions in (self.recipe, self.steps):
            if source in positions:
                positions.add(new)
        self.pinned |= {(new, field) for n, field in self.pinned if n == source}

    def pin(self, target: LivePath, value: Any) -> None:
        """Record a `set` of a field the generator would otherwise decide."""
        if target.level != "field":
            return
        if target.key in ("rate", "seed", "pitchA", "pitchB"):
            self.pinned.add((target.part, target.key))
        elif target.key == "voice":
            names = target.rest[:1] or (tuple(value) if isinstance(value, dict) else ())
            self.pinned |= {(target.part, f"voice/{name}") for name in names}

    def remove_part(self, removed: int) -> None:
        for name in ("recipe", "steps"):
            setattr(self, name, {n - (n > removed) for n in getattr(self, name) if n != removed})
        self.pinned = {(n - (n > removed), field) for n, field in self.pinned if n != removed}


def _recipe_state(kind: str, payload: dict[str, Any], position: int) -> Any:
    """What the generator of a part reads from the part itself: its recipe (Trado also `fillsWheel`)."""
    if kind == "casal":
        return copy.deepcopy(_item(casal_patterns(payload), position).get("recipe"))
    part = _item(payload.get("parts"), position)
    return copy.deepcopy((part.get("recipe"), part.get("fillsWheel")))


def _edits_steps(target: LivePath) -> bool:
    """A write to the steps of a part (a whole part, a row or a lane), as opposed to a field of it.

    The `locks` of a Casal lane are not: dropping them is how a batch frees a pattern to regenerate.
    Neither is its `controller`, so choosing a CC number and changing the recipe can go in one batch.
    """
    if target.level == "field":
        return False
    return not (target.level == "lane" and target.field in ("locks", "controller"))


def _regenerate(kind: str, payload: dict[str, Any], regen: _Regen) -> tuple[list[int], list[dict[str, Any]], list[int]]:
    """Parts to run the recipe of again: `(positions, regenerated entries, positions whose steps to drop)`.

    Rewrites a Trado part with locks here; the steps to drop are left in place so the report can
    still show what the batch edited, and `_drop_steps` takes them out last.
    """
    parts = payload.get("parts") or []
    count = len(parts) if kind == "trado" else max(len(parts), len(casal_patterns(payload)))
    positions: list[int] = []
    entries: list[dict[str, Any]] = []
    drop: list[int] = []
    for position in range(1, count + 1):
        if position in regen.steps:
            continue
        holder = _item(parts, position) if kind == "trado" else _item(casal_patterns(payload), position)
        recipe = holder.get("recipe")
        if not isinstance(recipe, dict):
            continue
        if position not in regen.recipe and recipe.get("style") not in regen.styles:
            continue
        positions.append(position)
        if kind == "casal":
            locked = _casal_locked_lanes(holder)
            if locked:
                raise LiveOpError(
                    f"{position}: its recipe or style changed, but lanes {', '.join(locked)} hold locked steps, "
                    "and Pazo cannot run Casal's generator around locks. Edit its lanes explicitly "
                    f"({position}/lanes/<lane>), or free it first with {position}/lanes/<lane>/locks = []"
                )
            drop.append(position)
            entries.append({"path": str(position), "by": "plugin"})
        elif holder.get("locks"):
            if _trado_regenerate_around_locks(payload, position):
                entries.append({"path": str(position), "by": "pazo", "kept": list(holder["locks"])})
        else:
            drop.append(position)
            entries.append({"path": str(position), "by": "plugin"})
    return positions, entries, drop


def _drop_steps(kind: str, payload: dict[str, Any], positions: list[int]) -> None:
    for position in positions:
        if kind == "trado":
            _item(payload.get("parts"), position).pop("rows", None)
            continue
        pattern = _item(casal_patterns(payload), position)
        # The CC number a lane sends is a setting, not content: the plugin runs the recipe first and then applies
        # what `lanes` says, so lanes that carry only `controller` keep it without overriding any step.
        kept = {
            key: {"controller": lane["controller"]}
            for key, lane in (pattern.pop("lanes", None) or {}).items()
            if isinstance(lane, dict) and "controller" in lane
        }
        if kept:
            pattern["lanes"] = kept


def _casal_style_fields(style: dict[str, Any]) -> set[str]:
    """The recipe fields this style writes (`casal::generate` leaves the others as the pattern has them)."""
    fields = {"seed", "pitchA", "pitchB"}  # every figure writes its pitch modes
    if "rate" in style:
        fields.add("rate")
    if any(isinstance(v, dict) and "voice" in v for v in style.get("variants") or []):
        fields.add("voice/mode")
    fields |= {f"voice/{name}" for name in _CASAL_STYLE_VOICE_FIELDS if name in style}
    return fields


def _drop_casal_recipe_fields(
    original: dict[str, Any], payload: dict[str, Any], positions: list[int], regen: _Regen,
) -> None:
    """Take out what would override the regenerated recipe, so the plugin applies the whole style.

    Only what the new style writes, or the style the part had before wrote: what neither decides is the user's and stays.
    Fields the batch set stay too, and so do the voice and Pitch A of a track with a voice lock, which replaces them
    anyway.
    """
    tracks = payload.get("tracks")
    locked = isinstance(tracks, list) and bool(tracks) and isinstance(tracks[0], dict) and bool(tracks[0].get("voiceLock"))
    for position in positions:
        pattern = _item(casal_patterns(payload), position)
        recipe = pattern.get("recipe") or {}
        style = find_style("casal", payload, recipe.get("style") or "")
        if style is None:
            continue
        fields = _casal_style_fields(style)
        before = _item(casal_patterns(original), position).get("recipe") or {}
        old_style = find_style("casal", original, before.get("style") or "")
        if old_style is not None:
            fields |= _casal_style_fields(old_style)
        for field in sorted(fields):
            if (position, field) in regen.pinned or (locked and (field == "pitchA" or field.startswith("voice/"))):
                continue
            head, _, name = field.partition("/")
            if not name:
                pattern.pop(head, None)
            elif isinstance(pattern.get(head), dict):
                pattern[head].pop(name, None)


def apply_ops(kind: str, payload: Any, ops: list[dict[str, Any]]) -> OpsResult:
    """Run `ops` in order on a copy of `payload`. All or nothing: any bad op raises.

    Raises `LivePathError` (bad or missing path) or `LiveOpError` (bad op or value).
    """
    kind = (kind or "").strip().lower()
    if not isinstance(ops, list) or not ops:
        raise LiveOpError("ops must be a non-empty list")

    root: ET.Element | None = None
    if kind == "reza":
        root, result = _reza_root(payload), None
    else:
        parse_path(kind, "1")  # rejects an unsupported kind
        if not isinstance(payload, dict):
            raise LiveOpError(f"A {kind} payload must be an object")
        result = copy.deepcopy(payload)
    baseline = copy.deepcopy(payload) if kind == "casal" else None
    regenerated: list[dict[str, Any]] = []
    drop: list[int] = []

    found: Audible = {}
    touched: dict[str, None] = {}
    regen = _Regen()
    edited_patterns: dict[int, tuple[dict[str, Any], dict[str, list[int]]]] = {}
    for number, op in enumerate(ops, 1):
        try:
            if kind != "reza" and isinstance(op, dict) and op.get("op") in ("add_part", "remove_part"):
                if op["op"] == "remove_part" and found:
                    raise LiveOpError("remove_part cannot follow an edit that reveals steps; send it first")
                moved = _part_op(kind, result, op)
                if baseline is not None:
                    _part_op(kind, baseline, op)
                if op["op"] == "remove_part":
                    count = len(result["parts"])
                    touched = {
                        k: None for k in touched
                        if not k.isdigit() or (int(k) <= count and int(k) < int(op["path"]))
                    }
                    regen.remove_part(int(op["path"]))
                else:
                    regen.add_part(int(op["from"]), len(result["parts"]))
                touched.update(dict.fromkeys(moved))
                continue
            name, target, source = _parse_op(kind, op)
            text = str(target)
            if kind == "reza":
                if name == "set":
                    _reza_set(root, target, op["value"], text)
                else:
                    _reza_copy(root, source, target)
                touched["master" if target.level == "master" else f"voice/{target.voice}"] = None
                continue
            if target.level == "style":
                old_style = copy.deepcopy(find_style(kind, result, target.key or ""))
                if name == "set":
                    _style_set(kind, result, target, op["value"], text)
                else:
                    _style_clear(kind, result, target, text)
                if old_style != find_style(kind, result, target.key or ""):
                    regen.styles.add(target.key or "")
                touched[text] = None
                continue
            if target.level == "track":
                _casal_set_track_name(result, op["value"], text)
                touched[text] = None
                continue
            before = _audible(kind, result, target.part)
            recipe_before = _recipe_state(kind, result, target.part)
            if kind == "casal":
                pattern = _item(casal_patterns(result), target.part)
                # Keep the pattern alive so its identity survives moves and cannot be reused.
                edited_patterns.setdefault(id(pattern), (
                    pattern, {path.rsplit("/", 1)[1]: values for path, (_, values) in before.items()},
                ))
            if name == "set":
                (_casal_set if kind == "casal" else _trado_set)(result, target, op["value"], text)
            elif name == "copy":
                resolve_path(kind, result, source)
                (_casal_copy if kind == "casal" else _trado_copy)(result, source, target, text)
                if kind == "casal" and target.level == "part":
                    _casal_adopt(baseline, result, target.part)
            else:
                (_casal_clear if kind == "casal" else _trado_clear)(result, target, text)
            found.update(_newly_audible(kind, before, _audible(kind, result, target.part)))
            if _edits_steps(target):
                regen.steps.add(target.part)
            recipe_after = _recipe_state(kind, result, target.part)
            if recipe_after != recipe_before:
                regen.recipe.add(target.part)
            if kind == "casal" and name == "set":
                regen.pin(target, op["value"])
            touched[str(target.part)] = None
        except (LivePathError, LiveOpError) as exc:
            raise type(exc)(f"op {number}: {exc}") from exc

    if kind == "reza":
        original = _reza_root(payload)
        changes = _reza_changes(original, root)
        # ElementTree keeps attribute order but drops the declaration: put the prologue back.
        prologue = payload[: payload.index("<REZA")] if payload.lstrip().startswith("<?xml") else ""
        result = prologue + ET.tostring(root, encoding="unicode")
        revealed: list[dict[str, Any]] = []
    else:
        regenerated_at, regenerated, drop = _regenerate(kind, result, regen)
        touched.update(dict.fromkeys(str(n) for n in regenerated_at))
        changes = (_casal_changes if kind == "casal" else _trado_changes)(payload, result)
        changes.extend(_style_changes(kind, payload, result))
        if kind == "casal":
            old_tracks = payload.get("tracks")
            new_tracks = result.get("tracks")
            old_t = old_tracks[0].get("name") if isinstance(old_tracks, list) and old_tracks and isinstance(old_tracks[0], dict) else None
            new_t = new_tracks[0].get("name") if isinstance(new_tracks, list) and new_tracks and isinstance(new_tracks[0], dict) else None
            if old_t != new_t:
                changes.insert(0, {"path": "track/name", "before": old_t, "after": new_t})
        revealed = _revealed(kind, result, found)
        counts = [len(x.get("parts") or []) for x in (payload, result)]
        if counts[0] != counts[1]:
            changes.insert(0, {"path": "parts", "before": counts[0], "after": counts[1]})
    warnings = _casal_step_warnings(result, edited_patterns) if edited_patterns else []
    if kind != "reza":
        _drop_steps(kind, result, drop)
    if kind == "casal":
        _drop_casal_recipe_fields(payload, result, drop, regen)
    return OpsResult(
        result, changes[:MAX_CHANGES], len(changes), revealed, list(touched), baseline, warnings, regenerated
    )


# --- whole payloads ----------------------------------------------------------


def _reza_payload_changes(before: str, after: str, out: list[dict[str, Any]]) -> None:
    old, new = _reza_root(before), _reza_root(after)

    def attributes(node: ET.Element) -> dict[str, Any]:
        return {
            key: float(value) if key != "kitName" and _is_number(value) else value
            for key, value in node.attrib.items()
        }

    def elements(root: ET.Element) -> dict[str, Any]:
        fields = {}
        for node in root:
            path = f"voice/{node.get('index')}" if node.tag == "VOICE" else node.tag.lower()
            fields[path] = [attributes(child) for child in node] if node.tag == "CCMAP" else attributes(node)
        return fields

    a, b = elements(old), elements(new)
    for path in {**a, **b}:
        _diff(path, a.get(path), b.get(path), out)


def _compact_value(value: Any) -> Any:
    if len(json.dumps(value, ensure_ascii=False)) <= 256:
        return value
    if isinstance(value, dict):
        return {"fields": len(value)}
    if isinstance(value, list):
        return {"items": len(value)}
    return value[:255] + "…"


def _casal_track_settings(song: dict[str, Any]) -> list[dict[str, Any]]:
    # The first track's patterns are reported alongside the song parts.
    return [
        {k: v for k, v in track.items() if k != "active" and (k != "patterns" or index != 0)}
        for index, track in enumerate(song.get("tracks") or [])
    ]


def payload_changes(kind: str, before: Any, after: Any) -> tuple[list[dict[str, Any]], int, set[str]]:
    """Return bounded changes, total count, and the affected view sections."""
    changes: list[dict[str, Any]] = []
    if kind == "reza":
        _reza_payload_changes(before, after, changes)
    else:
        section_keys = {"active", "parts", "patterns", "tracks"} if kind == "casal" else {"parts"}
        for key in {**before, **after}:
            if key not in section_keys:
                _diff(key, before.get(key), after.get(key), changes)
        _diff("parts", len(before.get("parts") or []), len(after.get("parts") or []), changes)
        if kind == "casal":
            _diff("patterns", len(casal_patterns(before)), len(casal_patterns(after)), changes)
            _diff("tracks", _casal_track_settings(before), _casal_track_settings(after), changes)
            changes.extend(_casal_changes(before, after, whole=True))
        else:
            changes.extend(_trado_changes(before, after, whole=True))
    touched = set()
    for change in changes:
        head, _, tail = change["path"].partition("/")
        touched.add(f"voice/{tail.partition('/')[0]}" if head == "voice" else head)
    compact = [
        {"path": change["path"], "before": _compact_value(change["before"]), "after": _compact_value(change["after"])}
        for change in changes[:MAX_CHANGES]
    ]
    return compact, len(changes), touched


def _casal_gate_hits(pattern: dict[str, Any]) -> bool:
    return any(((pattern.get("lanes") or {}).get("gate") or {}).get("steps") or [])


def _casal_would_clear(snapshot: dict[str, Any], payload: dict[str, Any]) -> list[str]:
    old_patterns, new_patterns = casal_patterns(snapshot), casal_patterns(payload)
    old_count, new_count = len(snapshot.get("parts") or []), len(payload.get("parts") or [])
    lost: list[str] = []
    for position in range(1, max(old_count, len(old_patterns)) + 1):
        old, new = _item(old_patterns, position), _item(new_patterns, position)
        holds = not _casal_pattern_is_empty(old)
        # A missing pattern slot counts even when empty: the plugin resets its settings.
        missing = bool(old) and not new
        dropped_part = holds and new_count < position <= old_count
        if missing or dropped_part or (holds and _casal_pattern_is_empty(new)):
            lost.append(str(position))
            continue
        new_lanes = new.get("lanes") or {}
        # Other lanes may still differ from empty, but without gate hits the part plays nothing.
        if "gate" in new_lanes and "recipe" not in new and _casal_gate_hits(old) and not _casal_gate_hits(new):
            lost.append(str(position))
            continue
        lost += [
            f"{position}/lanes/{key}"
            for key, lane in (old.get("lanes") or {}).items()
            if key not in new_lanes and _casal_lane_differs(key, lane)
        ]
    return lost


def _trado_has_hit(row: Any) -> bool:
    return isinstance(row, dict) and "1" in str(row.get("steps") or "")


def _trado_would_clear(snapshot: dict[str, Any], payload: dict[str, Any]) -> list[str]:
    lost: list[str] = []
    for position, old in enumerate(snapshot.get("parts") or [], 1):
        rows = [r["instrument"] for r in old.get("rows") or [] if _trado_has_hit(r)]
        if not rows and "recipe" not in old:
            continue
        new = _item(payload.get("parts"), position)
        if not new or ("recipe" not in new and not any(_trado_has_hit(r) for r in new.get("rows") or [])):
            lost.append(str(position))
        else:
            lost += [f"{position}/{i}" for i in rows if not _trado_has_hit(_trado_row(new, i))]
    return lost


def _reza_would_clear(snapshot: str, payload: str) -> list[str]:
    old, new = _reza_root(snapshot), _reza_root(payload)
    voices = {v.get("index"): v for v in new.findall("VOICE")}
    pairs = [("master", old.find("MASTER"), new.find("MASTER"))]
    pairs += [(f"voice/{v.get('index')}", v, voices.get(v.get("index"))) for v in old.findall("VOICE")]
    return [path for path, a, b in pairs if a is not None and (b is None or set(a.attrib) - set(b.attrib))]


def would_clear(kind: str, snapshot: Any, payload: Any) -> list[str]:
    """Paths of the content `snapshot` holds that the whole `payload` drops (empty list: none).

    Casal: a part whose notes are gone (empty, or no gate hit and no recipe), a missing pattern
    slot, or a missing non-empty lane.
    Trado: a part or row that loses all its hits. Reza: a master or voice that is missing
    or lacks attributes.
    """
    kind = (kind or "").strip().lower()
    if kind == "reza":
        return _reza_would_clear(snapshot, payload)
    parse_path(kind, "1")  # rejects an unsupported kind
    if not isinstance(payload, dict):
        raise LiveOpError(f"A {kind} payload must be an object")
    return (_casal_would_clear if kind == "casal" else _trado_would_clear)(snapshot, payload)


def check_whole_payload(kind: str, snapshot: Any, payload: Any, *, replace_all: bool = False) -> None:
    """Raise `WouldClearError` unless `replace_all` or the payload keeps all the content."""
    if replace_all:
        return
    lost = would_clear(kind, snapshot, payload)
    if lost:
        raise WouldClearError(lost)
