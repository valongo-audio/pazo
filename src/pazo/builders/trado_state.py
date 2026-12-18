"""Pure-Python state builder and validator for Trado (.tradosong + <TRADOKIT> XML -> <TRADO> XML -> .vstpreset)."""

from __future__ import annotations

import copy
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..state_packers import pack_trado_vstpreset
from .trado_drummer import GeneratedCell, decode_pattern, generate_recipe_plan

TRADO_STATE_VERSION = 1
TRADO_SONG_SCHEMA_VERSION = 1
TRADO_STYLE_SCHEMA_VERSION = 1
TRADO_STYLE_MAX_BARS = 2
TRADO_MAX_STEPS = 64
TRADO_NUM_PATTERNS = 32
TRADO_MAX_ROWS = 32

# Exact 21 roles from casal-trado/Source/Roles.h -> (default_row_id, default_choke, default_icon, default_label)
ROLE_DEFAULTS: dict[str, tuple[int, int, str, str]] = {
    "kick": (36, 0, "kick", "BD"),
    "snare": (38, 0, "snare", "SD"),
    "rim": (37, 0, "rimshot", "RS"),
    "clap": (39, 0, "clap", "CP"),
    "hat": (42, 1, "hatClosed", "CH"),
    "hat_open": (46, 1, "hatOpen", "OH"),
    "ride": (51, 0, "ride", "Ride"),
    "crash": (49, 0, "crash", "Crash"),
    "tom1": (50, 0, "tomHigh", "Tom H"),
    "tom2": (48, 0, "tomHighMid", "Tom HM"),
    "tom3": (47, 0, "tomLowMid", "Tom LM"),
    "tom4": (45, 0, "tomLow", "Tom L"),
    "tom5": (43, 0, "tomFloorHigh", "Tom HF"),
    "tom6": (41, 0, "tomFloorLow", "Tom LF"),
    "kick_sub": (200, 0, "kick", "Kick Sub"),
    "snare_alt": (201, 0, "snare", "Snare Alt"),
    "clap_room": (202, 0, "clap", "Clap Room"),
    "clap_click": (203, 0, "clap", "Clap Click"),
    "shaker": (204, 0, "hatClosed", "Shaker"),
    "perc": (205, 0, "rimshot", "Percussion"),
    "cowbell": (206, 0, "rimshot", "Cowbell"),
}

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

VALID_RATES = ("1/4", "1/8", "1/16", "1/32", "1/8T", "1/16T")
VALID_ICONS = (
    "kick",
    "snare",
    "rimshot",
    "clap",
    "hatClosed",
    "hatOpen",
    "tomFloorLow",
    "tomFloorHigh",
    "tomHigh",
    "tomHighMid",
    "tomLowMid",
    "tomLow",
    "crash",
    "ride",
)

# Built-in Reza 16-row note map matching casal-trado/kits/reza.xml.
DEFAULT_REZA_TRADOKIT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<TRADOKIT version="1" name="Reza">
  <ROW out="36" name="Kick A" role="kick" icon="kick"/>
  <ROW out="35" name="Kick B" role="kick_sub" icon="kick"/>
  <ROW out="38" name="Snare A" role="snare" icon="snare"/>
  <ROW out="40" name="Snare B" role="snare_alt" icon="snare"/>
  <ROW out="37" name="Rimshot" role="rim" icon="rimshot"/>
  <ROW out="39" name="Clap" role="clap clap_room clap_click" icon="clap"/>
  <ROW out="42" name="Closed Hat" role="hat" icon="hatClosed"/>
  <ROW out="46" name="Open Hat" role="hat_open" icon="hatOpen"/>
  <ROW out="70" name="Shaker" role="shaker" icon="hatClosed"/>
  <ROW out="45" name="Low Tom" role="tom6 tom5" icon="tomLow"/>
  <ROW out="47" name="Mid Tom" role="tom3 tom4" icon="tomLowMid"/>
  <ROW out="48" name="High Tom" role="tom2 tom1" icon="tomHigh"/>
  <ROW out="63" name="Conga" role="perc" icon="tomLowMid"/>
  <ROW out="56" name="Cowbell" role="cowbell" icon="rimshot"/>
  <ROW out="49" name="Crash" role="crash" icon="crash"/>
  <ROW out="51" name="Ride" role="ride" icon="ride"/>
</TRADOKIT>
"""


class TradoValidationError(ValueError):
    """Raised when a Trado .tradosong or <TRADOKIT> fails validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__(
            f"Invalid Trado asset ({len(self.errors)} error(s)):\n"
            + "\n".join(f"  - {e}" for e in self.errors)
        )


@dataclass(frozen=True)
class TradoKitRow:
    row_id: int
    note: int
    name: str
    icon: str
    roles: tuple[str, ...]
    choke: int
    channel: int = 0


@dataclass(frozen=True)
class TradoBuildOptions:
    link_send: bool = True
    song_mode: bool = True
    active: int = 0
    channel: int = 1
    sync: bool = True
    song_factory: bool = False


@dataclass
class _RowCellBuffer:
    steps: list[int]
    vel: list[int]
    chance: list[int]
    rep: list[int]
    acc: list[int]
    flam: list[int]
    cond: list[int]
    ofs: list[int]
    clk: list[int]

    @classmethod
    def empty(cls) -> _RowCellBuffer:
        return cls(
            steps=[0] * TRADO_MAX_STEPS,
            vel=[100] * TRADO_MAX_STEPS,
            chance=[100] * TRADO_MAX_STEPS,
            rep=[1] * TRADO_MAX_STEPS,
            acc=[0] * TRADO_MAX_STEPS,
            flam=[0] * TRADO_MAX_STEPS,
            cond=[0] * TRADO_MAX_STEPS,
            ofs=[0] * TRADO_MAX_STEPS,
            clk=[0] * TRADO_MAX_STEPS,
        )


def _escape_xml_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _escape_xml_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _format_double(v: float) -> str:
    if abs(v) < 1e-9:
        return "0.0"
    s = f"{v:.6f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s


def _kit_int(raw: str, label: str, low: int, high: int) -> int:
    if not (1 <= len(raw) <= 4 and raw.isascii() and raw.isdecimal() and low <= int(raw) <= high):
        raise TradoValidationError([f"<TRADOKIT> invalid {label} {raw!r}; expected {low}–{high}"])
    return int(raw)


def parse_tradokit_xml(xml_text: str) -> tuple[list[TradoKitRow], int]:
    """Parse a <TRADOKIT version="1"> XML note map into (rows, optional_channel)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise TradoValidationError([f"Malformed <TRADOKIT> XML: {exc}"]) from exc

    if root.tag != "TRADOKIT" or root.attrib.get("version") != "1":
        raise TradoValidationError([f"Expected <TRADOKIT version='1'>, got <{root.tag} version={root.attrib.get('version')!r}>"])

    if "name" in root.attrib and not 1 <= len(root.attrib["name"].strip()) <= 48:
        raise TradoValidationError(["<TRADOKIT> name must contain 1–48 characters when present"])
    if root.attrib.keys() - {"version", "name", "channel"} or (root.text or "").strip():
        raise TradoValidationError(["<TRADOKIT> expected only version, name, channel and ROW elements"])
    kit_channel = _kit_int(root.attrib["channel"], "channel", 1, 16) if "channel" in root.attrib else 0

    rows: list[TradoKitRow] = []
    used_ids: set[int] = set()
    used_roles: set[str] = set()
    next_free_id = 207

    for el in root:
        if (el.tag != "ROW" or len(el) or (el.text or "").strip() or (el.tail or "").strip()
                or el.attrib.keys() - {"out", "name", "role", "icon", "ch"}):
            raise TradoValidationError(["<TRADOKIT> expected an empty ROW with out, name, role, icon or ch attributes"])
        if len(rows) >= TRADO_MAX_ROWS:
            raise TradoValidationError([f"<TRADOKIT> exceeds max {TRADO_MAX_ROWS} rows"])
        note = _kit_int(el.attrib.get("out", ""), "row 'out' note", 0, 127)

        roles = tuple(el.attrib["role"].split(" ")) if "role" in el.attrib else ()
        for r in roles:
            if r not in ROLE_DEFAULTS:
                raise TradoValidationError([f"<TRADOKIT> unknown role {r!r}"])
            if r in used_roles:
                raise TradoValidationError([f"<TRADOKIT> repeated role {r!r}"])
            used_roles.add(r)

        primary = roles[0] if roles else None
        if primary is not None:
            def_id, def_choke, def_icon, def_label = ROLE_DEFAULTS[primary]
            row_id = def_id
            while row_id in used_ids:
                row_id = next_free_id
                next_free_id += 1
        else:
            def_choke, def_icon, def_label = 0, "tomLow", f"Row {len(rows) + 1}"
            row_id = next_free_id
            next_free_id += 1
        used_ids.add(row_id)

        name = el.attrib.get("name", def_label).strip()
        if not 1 <= len(name.encode("utf-8")) <= 16:
            raise TradoValidationError(["<TRADOKIT> ROW name must contain 1–16 UTF-8 bytes when present"])
        icon = el.attrib.get("icon", def_icon)
        if icon not in VALID_ICONS:
            raise TradoValidationError([f"<TRADOKIT> invalid ROW icon {icon!r}"])
        ch = _kit_int(el.attrib["ch"], "row channel", 1, 16) if "ch" in el.attrib else 0

        rows.append(
            TradoKitRow(
                row_id=row_id,
                note=note,
                name=name,
                icon=icon,
                roles=roles,
                choke=def_choke,
                channel=ch,
            )
        )

    if not rows:
        raise TradoValidationError(["<TRADOKIT> must contain at least one <ROW>"])
    return rows, kit_channel


def validate_trado_style(data: dict[str, Any]) -> list[str]:
    """Validate a parsed Trado Drummer .style JSON dictionary; returns a list of errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Trado style root must be a JSON object"]
    schema = data.get("schema")
    if schema != TRADO_STYLE_SCHEMA_VERSION or isinstance(schema, bool):
        errors.append(f"schema must be {TRADO_STYLE_SCHEMA_VERSION}, got {schema!r}")
    if data.get("type") != "style":
        errors.append(f"type must be 'style', got {data.get('type')!r}")
    sid = data.get("id")
    if not isinstance(sid, str) or not sid.strip():
        errors.append("id must be a non-empty string")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name must be a non-empty string")
    start = data.get("start")
    if not isinstance(start, dict):
        errors.append("start must be an object with x, y, and pieces")
    else:
        for k in ("x", "y"):
            v = start.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0.0 <= float(v) <= 1.0):
                errors.append(f"start.{k} must be a number in [0, 1], got {v!r}")
        pieces = start.get("pieces")
        if not isinstance(pieces, list) or not pieces:
            errors.append("start.pieces must be a non-empty list")
        else:
            for p in pieces:
                if p not in PIECE_NAMES:
                    errors.append(f"start.pieces contains unknown piece {p!r}")
    anchor = data.get("anchor")
    if not isinstance(anchor, list) or not anchor:
        errors.append("anchor must be a non-empty list")
    else:
        for aidx, level in enumerate(anchor):
            if not isinstance(level, dict):
                errors.append(f"anchor[{aidx}] must be an object")
                continue
            pattern = level.get("pattern")
            if not isinstance(pattern, dict) or not pattern:
                errors.append(f"anchor[{aidx}].pattern must be a non-empty object")
                continue
            bar_counts: set[int] = set()
            for role_name, text in pattern.items():
                where = f"anchor[{aidx}].pattern.{role_name}"
                if not isinstance(text, str):
                    errors.append(f"{where} must be an ASCII tab string")
                    continue
                decoded = decode_pattern(text, 16)
                if decoded is None:
                    errors.append(f"{where} is not a valid 16-step-per-bar ASCII tab pattern")
                    continue
                _, bars = decoded
                if bars > TRADO_STYLE_MAX_BARS:
                    errors.append(f"{where} has {bars} bars; maximum is {TRADO_STYLE_MAX_BARS}")
                else:
                    bar_counts.add(bars)
            if len(bar_counts) > 1:
                errors.append(f"anchor[{aidx}].pattern: all roles in an anchor level must have the same number of bars")
    roles = data.get("roles")
    if not isinstance(roles, dict):
        errors.append("roles must be an object")
    else:
        for role_name, levels in roles.items():
            if not isinstance(levels, list):
                errors.append(f"roles.{role_name} must be a list")
                continue
            for lidx, level in enumerate(levels):
                if not isinstance(level, dict):
                    errors.append(f"roles.{role_name}[{lidx}] must be an object")
                    continue
                if "pattern" in level and level["pattern"] is not None:
                    where = f"roles.{role_name}[{lidx}].pattern"
                    text = level["pattern"]
                    if not isinstance(text, str):
                        errors.append(f"{where} must be an ASCII tab string")
                        continue
                    decoded = decode_pattern(text, 16)
                    if decoded is None:
                        errors.append(f"{where} is not a valid 16-step-per-bar ASCII tab pattern")
                        continue
                    _, bars = decoded
                    if bars > TRADO_STYLE_MAX_BARS:
                        errors.append(f"{where} has {bars} bars; maximum is {TRADO_STYLE_MAX_BARS}")
    fills = data.get("fills")
    if fills is not None:
        if not isinstance(fills, dict):
            errors.append("fills must be an object")
        else:
            for key, expected_steps in (("beat", 4), ("half", 8), ("bar", 16)):
                options = fills.get(key)
                if options is None:
                    continue
                if not isinstance(options, list):
                    errors.append(f"fills.{key} must be a list")
                    continue
                for fidx, fill in enumerate(options):
                    if not isinstance(fill, dict):
                        errors.append(f"fills.{key}[{fidx}] must be an object")
                        continue
                    pattern = fill.get("pattern")
                    if not isinstance(pattern, dict) or not pattern:
                        errors.append(f"fills.{key}[{fidx}].pattern must be a non-empty object")
                        continue
                    for role_name, text in pattern.items():
                        where = f"fills.{key}[{fidx}].pattern.{role_name}"
                        if not isinstance(text, str):
                            errors.append(f"{where} must be an ASCII tab string")
                            continue
                        decoded = decode_pattern(text, expected_steps)
                        if decoded is None:
                            errors.append(f"{where} is not a valid {expected_steps}-step ASCII tab pattern")
                            continue
                        _, bars = decoded
                        if bars > 1:
                            errors.append(f"{where} has {bars} segments; fills allow at most 1")
    return errors


def validate_trado_song(data: dict[str, Any]) -> list[str]:
    """Validate a parsed Trado .tradosong JSON dictionary; returns a list of errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Trado song root must be a JSON object"]
    if data.get("schema") != 1:
        errors.append(f"schema must be 1, got {data.get('schema')!r}")
    if data.get("type") != "song":
        errors.append(f"type must be 'song', got {data.get('type')!r}")
    parts = data.get("parts")
    if not isinstance(parts, list) or not (1 <= len(parts) <= TRADO_NUM_PATTERNS):
        errors.append(f"parts must be a list of 1..{TRADO_NUM_PATTERNS} parts")
        return errors

    style_ids: set[str] = set()
    styles = data.get("styles", [])
    if not isinstance(styles, list):
        errors.append("styles must be a list")
        styles = []
    for sidx, st in enumerate(styles):
        if not isinstance(st, dict) or not isinstance(st.get("id"), str) or not st["id"]:
            errors.append(f"styles[{sidx}]: must be an object with non-empty string 'id'")
        else:
            if st["id"] in style_ids:
                errors.append(f"styles[{sidx}]: duplicate style id {st['id']!r}")
            style_ids.add(st["id"])
            for st_err in validate_trado_style(st):
                errors.append(f"styles[{sidx}]: {st_err}")

    for pidx, part in enumerate(parts):
        where = f"parts[{pidx}]"
        if not isinstance(part, dict):
            errors.append(f"{where}: must be an object")
            continue
        length = part.get("length")
        if not isinstance(length, int) or isinstance(length, bool) or not (1 <= length <= TRADO_MAX_STEPS):
            errors.append(f"{where}.length must be integer 1..{TRADO_MAX_STEPS}, got {length!r}")
        if "bars" in part:
            bars = part["bars"]
            if not isinstance(bars, int) or isinstance(bars, bool) or not (1 <= bars <= 64):
                errors.append(f"{where}.bars must be integer 1..64, got {bars!r}")
        if "rows" not in part and "recipe" not in part:
            errors.append(f"{where}: must specify 'rows' or 'recipe'")
        if "rows" in part:
            rows = part["rows"]
            if not isinstance(rows, list):
                errors.append(f"{where}.rows must be a list")
            else:
                for ridx, row in enumerate(rows):
                    rwhere = f"{where}.rows[{ridx}]"
                    if not isinstance(row, dict):
                        errors.append(f"{rwhere}: must be an object")
                        continue
                    inst = row.get("instrument")
                    if not isinstance(inst, str) or not inst:
                        errors.append(f"{rwhere}.instrument must be a non-empty string")
                    for bit_key in ("steps", "acc", "flam", "clk"):
                        if bit_key in row:
                            val = row[bit_key]
                            if not isinstance(val, str) or len(val) > TRADO_MAX_STEPS or any(c not in "01" for c in val):
                                errors.append(f"{rwhere}.{bit_key} must be a '0'/'1' string up to {TRADO_MAX_STEPS} chars")
        if "recipe" in part and isinstance(part["recipe"], dict):
            st_id = part["recipe"].get("style", "")
            if isinstance(st_id, str) and st_id and style_ids and st_id not in style_ids:
                errors.append(f"{where}.recipe.style {st_id!r} not found in song styles")
    return errors


def _parse_song_row_cells(row_obj: dict[str, Any]) -> _RowCellBuffer:
    buf = _RowCellBuffer.empty()
    bits = row_obj.get("steps", "")
    for i, ch in enumerate(bits[:TRADO_MAX_STEPS]):
        buf.steps[i] = 1 if ch == "1" else 0
    for key, target in (("acc", buf.acc), ("flam", buf.flam), ("clk", buf.clk)):
        s = row_obj.get(key, "")
        for i, ch in enumerate(s[:TRADO_MAX_STEPS]):
            target[i] = 1 if ch == "1" else 0
    for key, target in (
        ("vel", buf.vel),
        ("chance", buf.chance),
        ("rep", buf.rep),
        ("cond", buf.cond),
        ("ofs", buf.ofs),
    ):
        raw = row_obj.get(key, "")
        if raw:
            for i, tok in enumerate(raw.split()[:TRADO_MAX_STEPS]):
                target[i] = int(tok)
    return buf


def _merge_cells(dest: _RowCellBuffer, src: _RowCellBuffer) -> None:
    """Fold a secondary role into a shared kit row (e.g. clap_room -> clap); louder hit wins on collisions."""
    for s in range(TRADO_MAX_STEPS):
        if src.steps[s] == 0:
            continue
        if dest.steps[s] == 0 or src.vel[s] > dest.vel[s]:
            dest.steps[s] = 1
            dest.vel[s] = src.vel[s]
            dest.chance[s] = src.chance[s]
            dest.rep[s] = src.rep[s]
            dest.acc[s] = src.acc[s]
            dest.flam[s] = src.flam[s]
            dest.cond[s] = src.cond[s]
            dest.ofs[s] = src.ofs[s]
            dest.clk[s] = src.clk[s]


def _cell_attrs(buf: _RowCellBuffer) -> str:
    parts = [
        f'steps="{"".join(str(x) for x in buf.steps)}"',
        f'vel="{" ".join(str(x) for x in buf.vel)}"',
        f'chance="{" ".join(str(x) for x in buf.chance)}"',
        f'rep="{" ".join(str(x) for x in buf.rep)}"',
        f'acc="{"".join(str(x) for x in buf.acc)}"',
        f'flam="{"".join(str(x) for x in buf.flam)}"',
        f'cond="{" ".join(str(x) for x in buf.cond)}"',
    ]
    if any(x != 0 for x in buf.ofs):
        parts.append(f'ofs="{" ".join(str(x) for x in buf.ofs)}"')
    if any(x != 0 for x in buf.clk):
        parts.append(f'clk="{"".join(str(x) for x in buf.clk)}"')
    return " ".join(parts)


def _generated_cells_to_buffer(cells: list[GeneratedCell]) -> _RowCellBuffer:
    buf = _RowCellBuffer.empty()
    for i, cell in enumerate(cells[:TRADO_MAX_STEPS]):
        if not cell.on:
            continue
        buf.steps[i] = 1
        buf.vel[i] = cell.velocity
        buf.chance[i] = cell.chance
        buf.rep[i] = cell.repeat
        buf.flam[i] = 1 if cell.flam else 0
        buf.ofs[i] = cell.offset_ms
    return buf


def _recipe_fills_wheel(part: dict[str, Any], rec: dict[str, Any]) -> float:
    fw = part.get("fillsWheel")
    if isinstance(fw, (int, float)) and not isinstance(fw, bool) and float(fw) > 0.0:
        return float(fw)
    fill_name = str(rec.get("fill", "")).strip().lower()
    if fill_name == "beat":
        return 0.25
    if fill_name == "half":
        return 0.5
    if fill_name == "bar":
        return 0.85
    return 0.0


def plan_trado_recipe(style: dict[str, Any], part: dict[str, Any]) -> dict[str, list[GeneratedCell]]:
    """Plan a song part with the same recipe settings as the state builder."""
    recipe = part["recipe"]
    pieces = recipe.get("pieces")
    ways = recipe.get("ways")
    seed = recipe.get("seed", 0)
    return generate_recipe_plan(
        style,
        x=float(recipe.get("x", 0.5)),
        y=float(recipe.get("y", 0.5)),
        seed=int(seed) if isinstance(seed, int) else int(str(seed)),
        length=int(part.get("length", 16)),
        pieces=pieces if isinstance(pieces, list) else None,
        ways=ways if isinstance(ways, dict) else None,
        fills_wheel=_recipe_fills_wheel(part, recipe),
    )


def build_trado_state_xml(
    song_source: dict[str, Any] | str | Path,
    *,
    kit_source: str | Path | None = None,
    options: TradoBuildOptions | None = None,
) -> str:
    """Convert a Trado .tradosong + <TRADOKIT> XML into a valid single-line <TRADO version="1"> XML string."""
    opts = options or TradoBuildOptions()

    if isinstance(song_source, dict):
        song = song_source
    else:
        p = Path(song_source).expanduser()
        if not p.is_file():
            raise TradoValidationError([f"Trado song file not found: {p}"])
        try:
            song = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise TradoValidationError([f"Invalid JSON in {p}: {exc}"]) from exc

    errors = validate_trado_song(song)
    if errors:
        raise TradoValidationError(errors)

    if kit_source is None:
        kit_xml = DEFAULT_REZA_TRADOKIT_XML
    elif isinstance(kit_source, str) and kit_source.lstrip().startswith("<"):
        kit_xml = kit_source
    else:
        kp = Path(kit_source).expanduser()
        if not kp.is_file():
            raise TradoValidationError([f"Trado kit file not found: {kp}"])
        kit_xml = kp.read_text(encoding="utf-8")

    kit_rows, kit_channel = parse_tradokit_xml(kit_xml)
    midi_channel = kit_channel if kit_channel > 0 else opts.channel
    if not (1 <= midi_channel <= 16):
        raise TradoValidationError([f"MIDI channel must be 1..16, got {midi_channel}"])

    # Build lookup from role name -> index in kit_rows
    role_to_row: dict[str, int] = {}
    name_to_row: dict[str, int] = {}
    for ridx, krow in enumerate(kit_rows):
        for r in krow.roles:
            role_to_row[r] = ridx
        name_to_row[krow.name.lower()] = ridx

    # Optional per-instrument track settings from song["instruments"]
    row_settings: dict[int, dict[str, Any]] = {}
    for inst_spec in song.get("instruments", []):
        if not isinstance(inst_spec, dict):
            continue
        key = inst_spec.get("instrument", "")
        ridx = role_to_row.get(key)
        if ridx is None and key.startswith("name:"):
            ridx = name_to_row.get(key[5:].lower())
        if ridx is not None:
            row_settings[ridx] = inst_spec

    parts_list: list[dict[str, Any]] = song["parts"]
    num_parts = len(parts_list)
    active = max(0, min(opts.active, num_parts - 1))

    # Populate cells per (slot, row_idx) and track unmapped instruments
    part_cells: list[list[_RowCellBuffer]] = [
        [_RowCellBuffer.empty() for _ in kit_rows] for _ in range(num_parts)
    ]
    unmapped_parts: dict[str, list[tuple[int, _RowCellBuffer]]] = {}

    embedded_styles = song.get("styles", [])
    embedded_styles_by_id: dict[str, dict[str, Any]] = {
        st["id"]: st
        for st in embedded_styles
        if isinstance(st, dict) and isinstance(st.get("id"), str) and st["id"]
    }

    for slot, part in enumerate(parts_list):
        explicit_rows = part.get("rows")
        if isinstance(explicit_rows, list) and explicit_rows:
            for row_obj in explicit_rows:
                inst = row_obj.get("instrument", "")
                buf = _parse_song_row_cells(row_obj)
                ridx = role_to_row.get(inst)
                if ridx is None and inst.startswith("name:"):
                    ridx = name_to_row.get(inst[5:].lower())
                if ridx is not None:
                    _merge_cells(part_cells[slot][ridx], buf)
                else:
                    unmapped_parts.setdefault(inst, []).append((slot, buf))
        elif isinstance(part.get("recipe"), dict):
            rec = part["recipe"]
            st_id = str(rec.get("style", ""))
            st = embedded_styles_by_id.get(st_id)
            if st is not None:
                plan = plan_trado_recipe(st, part)
                for rname, gen_cells in plan.items():
                    buf = _generated_cells_to_buffer(gen_cells)
                    ridx = role_to_row.get(rname)
                    if ridx is not None:
                        _merge_cells(part_cells[slot][ridx], buf)
                    else:
                        unmapped_parts.setdefault(rname, []).append((slot, buf))

    part0_steps = int(parts_list[0].get("length", 16))
    part0_name = str(parts_list[0].get("name", ""))
    song_name = str(song.get("name", ""))[:256]

    root_attrs = [
        f'version="{TRADO_STATE_VERSION}"',
        f'numSteps="{part0_steps}"',
        f'channel="{midi_channel}"',
        f'sync="{1 if opts.sync else 0}"',
        'inenabled="1"',
        'inchannel="0"',
        'inbase="52"',
        f'active="{active}"',
        f'parts="{num_parts}"',
        'switch="0"',
        f'songMode="{1 if opts.song_mode else 0}"',
        f'linkSend="{1 if opts.link_send else 0}"',
    ]

    # Part bars for Song mode
    part_bars = [int(p.get("bars", 0)) for p in parts_list]
    last_with_bars = max((i for i, b in enumerate(part_bars) if b > 0), default=-1)
    if last_with_bars >= 0:
        bars_str = ",".join(str(part_bars[i]) for i in range(last_with_bars + 1))
        root_attrs.append(f'bars="{bars_str}"')

    if part0_name:
        root_attrs.append(f'name="{_escape_xml_attr(part0_name)}"')
    if song_name:
        root_attrs.append(f'song="{_escape_xml_attr(song_name)}"')
        root_attrs.append(f'songFactory="{1 if opts.song_factory else 0}"')
        root_attrs.append('songSaved="0"')

    chunks: list[str] = [f"<TRADO {' '.join(root_attrs)}>"]

    # Part 0 rows live directly under <TRADO>
    for ridx, krow in enumerate(kit_rows):
        ts = row_settings.get(ridx, {})
        choke = int(ts.get("choke", krow.choke))
        row_attrs = [
            f'id="{krow.row_id}"',
            f'note="{krow.note}"',
        ]
        if krow.name:
            row_attrs.append(f'name="{_escape_xml_attr(krow.name)}"')
        row_attrs.append(f'icon="{krow.icon}"')
        if krow.roles:
            row_attrs.append(f'role="{" ".join(krow.roles)}"')
        row_attrs.append('mute="0"')
        row_attrs.append('solo="0"')
        if "rate" in ts and ts["rate"] in VALID_RATES:
            row_attrs.append(f'rate="{ts["rate"]}"')
        row_attrs.append(f'dir="{int(ts.get("dir", 0))}"')
        row_attrs.append(f'rot="{int(ts.get("rot", 0))}"')
        row_attrs.append('hidden="0"')
        row_attrs.append(f'choke="{choke}"')
        if "len" in ts and int(ts["len"]) != 0:
            row_attrs.append(f'len="{int(ts["len"])}"')
        if "tracklen" in ts and int(ts["tracklen"]) != 0:
            row_attrs.append(f'tracklen="{int(ts["tracklen"])}"')
        if "level" in ts and int(ts["level"]) != 100:
            row_attrs.append(f'level="{int(ts["level"])}"')
        if "swing" in ts and int(ts["swing"]) != 0:
            row_attrs.append(f'swing="{int(ts["swing"])}"')
        if "offset" in ts and int(ts["offset"]) != 0:
            row_attrs.append(f'offset="{int(ts["offset"])}"')
        if krow.channel > 0:
            row_attrs.append(f'ch="{krow.channel}"')
        if int(ts.get("lock", 0)) != 0:
            row_attrs.append('lock="1"')
        row_attrs.append(_cell_attrs(part_cells[0][ridx]))
        chunks.append(f"<ROW {' '.join(row_attrs)}/>")

    # Parts 1..N-1 as <PATTERN slot="...">
    for slot in range(1, num_parts):
        part = parts_list[slot]
        p_steps = int(part.get("length", 16))
        p_name = str(part.get("name", ""))
        pat_attrs = [f'slot="{slot}"', f'numSteps="{p_steps}"']
        if p_name:
            pat_attrs.append(f'name="{_escape_xml_attr(p_name)}"')
        chunks.append(f"<PATTERN {' '.join(pat_attrs)}>")
        for ridx, krow in enumerate(kit_rows):
            chunks.append(f'<ROW id="{krow.row_id}" {_cell_attrs(part_cells[slot][ridx])}/>')
        chunks.append("</PATTERN>")

    # <GROOVE slot="..."> for any part with non-default groove settings
    for slot, part in enumerate(parts_list):
        g = part.get("groove")
        if not isinstance(g, dict) or not g:
            continue
        swing = int(g.get("swing", 50))
        humvel = int(g.get("humanize_velocity", 0))
        humtime = int(g.get("humanize_timing_ms", 0))
        accvel = int(g.get("accent_velocity", 120))
        beatemph = int(g.get("beat_emphasis", 0))
        notelen = int(g.get("note_length", 50))
        flamtime = int(g.get("flam_ms", 25))
        rate = str(g.get("rate", "1/16"))
        if rate not in VALID_RATES:
            rate = "1/16"
        chunks.append(
            f'<GROOVE slot="{slot}" swing="{swing}" humvel="{humvel}" humtime="{humtime}" '
            f'accvel="{accvel}" beatemph="{beatemph}" notelen="{notelen}" flamtime="{flamtime}" rate="{rate}"/>'
        )

    # <DRUMMER> if song has embedded styles, recipes, or unmapped instruments
    has_recipes = any(isinstance(p.get("recipe"), dict) for p in parts_list)
    if embedded_styles or has_recipes or unmapped_parts:
        drummer_attrs = ['advanced="0"']
        for slot, part in enumerate(parts_list):
            fw = part.get("fillsWheel")
            if isinstance(fw, (int, float)) and float(fw) > 0.0:
                drummer_attrs.append(f'fills{slot}="{_format_double(float(fw))}"')
        chunks.append(f"<DRUMMER {' '.join(drummer_attrs)}>")

        style_ids_present = set(embedded_styles_by_id)
        for slot, part in enumerate(parts_list):
            rec = part.get("recipe")
            if not isinstance(rec, dict):
                continue
            st_id = str(rec.get("style", ""))
            # PatternState.cpp requires every recipe's style to appear in <STYLE> children
            if st_id and st_id not in style_ids_present:
                continue
            x = float(rec.get("x", 0.5))
            y = float(rec.get("y", 0.5))
            seed = int(rec.get("seed", 0)) if isinstance(rec.get("seed", 0), int) else int(str(rec.get("seed", "0")))
            pieces_mask = 0
            raw_pieces = rec.get("pieces")
            if not isinstance(raw_pieces, list):
                st_obj = embedded_styles_by_id.get(st_id)
                if isinstance(st_obj, dict) and isinstance(st_obj.get("start"), dict):
                    start_pieces = st_obj["start"].get("pieces")
                    if isinstance(start_pieces, list):
                        raw_pieces = start_pieces
            if isinstance(raw_pieces, list):
                for pname in raw_pieces:
                    if pname in PIECE_NAMES:
                        pieces_mask |= 1 << PIECE_NAMES.index(pname)
            else:
                pieces_mask = (1 << len(PIECE_NAMES)) - 1
            ways = rec.get("ways", {}) if isinstance(rec.get("ways"), dict) else {}
            r_attrs = [f'slot="{slot}"']
            if st_id:
                r_attrs.append(f'style="{_escape_xml_attr(st_id)}"')
            r_attrs.extend(
                [
                    f'complexity="{_format_double(x)}"',
                    f'intensity="{_format_double(y)}"',
                    f'seed="{seed}"',
                    f'pieces="{pieces_mask}"',
                ]
            )
            for pname in PIECE_NAMES:
                mval = float(ways.get(pname, 0.0))
                r_attrs.append(f'manner_{pname}="{_format_double(mval)}"')
            chunks.append(f"<RECIPE {' '.join(r_attrs)}/>")

        for st in embedded_styles:
            if not isinstance(st, dict):
                continue
            st_json = json.dumps(st, separators=(",", ":"), ensure_ascii=False)
            chunks.append(f'<STYLE kept="1">{_escape_xml_text(st_json)}</STYLE>')

        for inst_key, slot_bufs in unmapped_parts.items():
            chunks.append(f'<UNMAPPED instrument="{_escape_xml_attr(inst_key)}">')
            for slot, buf in slot_bufs:
                chunks.append(f'<PART slot="{slot}" {_cell_attrs(buf)}/>')
            chunks.append("</UNMAPPED>")

        chunks.append("</DRUMMER>")

    chunks.append("</TRADO>")
    return "".join(chunks)


def apply_trado_arrangement(
    song_source: dict[str, Any] | str | Path,
    arrangement: tuple[Any, ...] | list[Any],
) -> dict[str, Any]:
    """Return a deep-copied Trado song dict remapped to the given shared arrangement sections."""
    from ..manifest import resolve_part_index

    if isinstance(song_source, dict):
        song = copy.deepcopy(song_source)
    else:
        p = Path(song_source).expanduser()
        if not p.is_file():
            raise TradoValidationError([f"Trado song file not found: {p}"])
        song = json.loads(p.read_text(encoding="utf-8"))

    src_parts = song.get("parts")
    if not isinstance(src_parts, list) or not src_parts:
        raise TradoValidationError(["Trado song has no 'parts' list to remap"])

    new_parts: list[dict[str, Any]] = []
    for idx, sec in enumerate(arrangement):
        sec_name = sec.name if hasattr(sec, "name") else str(sec["name"])
        sec_bars = int(sec.bars if hasattr(sec, "bars") else sec["bars"])
        selector = sec.trado_part if hasattr(sec, "trado_part") else sec.get("trado_part")
        src_idx = resolve_part_index(src_parts, selector, idx)
        if src_idx is None:
            avail = [f"{i}:{p.get('name', f'Part {i + 1}')}" for i, p in enumerate(src_parts)]
            raise TradoValidationError(
                [f"arrangement[{idx}] ({sec_name!r}): trado_part {selector if selector is not None else idx!r} not found (available: {avail})"]
            )
        remapped = copy.deepcopy(src_parts[src_idx])
        remapped["name"] = sec_name
        remapped["bars"] = sec_bars
        new_parts.append(remapped)

    song["parts"] = new_parts
    return song


def build_trado_vstpreset(
    song_source: dict[str, Any] | str | Path,
    *,
    kit_source: str | Path | None = None,
    options: TradoBuildOptions | None = None,
) -> tuple[str, bytes]:
    """Return (xml_text, vstpreset_bytes) for a Trado song + kit."""
    xml_text = build_trado_state_xml(song_source, kit_source=kit_source, options=options)
    return xml_text, pack_trado_vstpreset(xml_text)
