"""Value, name and key checks for live Casal and Trado payloads (SPEC 5.1).

The asset validators (`builders/`) stay lenient; a live payload is also held to what the
Casal and Trado song loaders accept, and what a plugin would silently ignore is an error too.
Errors start with the path an op would use. Run after the asset validators.
Custom qualities and progressions are only read for their ids. Embedded styles are checked
whole, with the asset validators, and reported by the path an op would use: `styles/<id>`.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .builders import casal_state as casal
from .builders.trado_state import PIECE_NAMES, ROLE_DEFAULTS, validate_trado_style
from .live_view import casal_patterns

CASAL_LABEL_BYTES = 32
TRADO_PART_LABEL_BYTES = 24

_SONG_KEYS = set("format version id name description use bpm energy tags key active qualities progressions styles patterns tracks parts".split())
_TRACK_KEYS = set("name ownHarmony active settings voiceLock styles patterns".split())
_PART_KEYS = set("name key chord alternatives bars".split())
_PATTERN_KEYS = set("name recipe root scale rate swing humanizeTime humanizeVelocity velocity seed pitchA pitchB voice chord lanes".split())
_VOICE_KEYS = set("mode voicing registerLow registerHigh voiceLeading strum passing".split())
_LANE_KEYS = set("length on direction rotate rate controller steps locks".split())
_BLOCK_KEYS = {
    "voicing": {"name", "indices"},
    "strum": {"name", "order", "offsetsMs", "velocity"},
    "passing": {"name", "steps", "degrees", "semitones", "quality", "chance"},
}

_TRADO_SONG_KEYS = set("schema type name description use energy bpm tags styles instruments parts".split())
_TRADO_PART_KEYS = set("name length bars recipe rows locks fillsWheel groove".split())
_TRADO_RECIPE_KEYS = set("style x y pieces ways seed fill".split())
_TRADO_RATES = ("1/4", "1/8", "1/16", "1/32", "1/8T", "1/16T", "1/32T")
_TRADO_GROOVE = {
    "swing": (50, 75),
    "humanize_velocity": (0, 30),
    "humanize_timing_ms": (0, 20),
    "accent_velocity": (1, 127),
    "beat_emphasis": (0, 20),
    "note_length": (10, 100),
    "flam_ms": (5, 50),
}
# Per-step number lists of a row: field -> (lowest, highest, most characters of the number).
_TRADO_LISTS = {"vel": (1, 127, 3), "chance": (0, 100, 3), "rep": (1, 4, 3), "cond": (0, 11, 2), "ofs": (-63, 63, 3)}
_TRADO_BITS = ("steps", "acc", "flam", "clk")
_TRADO_SETTINGS = {"dir": (0, 3), "rot": (0, 63), "choke": (0, 8), "tracklen": (0, 64), "level": (0, 150), "offset": (-63, 63), "lock": (0, 1)}


def _whole(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    return isinstance(value, int) or (isinstance(value, float) and value.is_integer())


def _ids(entries: Any) -> set[str]:
    return {e["id"] for e in entries or [] if isinstance(e, dict) and isinstance(e.get("id"), str)}


class _Check:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def styles(self, styles: Any, where: str, content: Any) -> None:
        """Each embedded style is an object with its own `id`, and `content(style)` finds nothing wrong in it."""
        if styles is None:
            return
        if not isinstance(styles, list):
            self.fail(where, "must be a list")
            return
        seen: set[str] = set()
        for index, style in enumerate(styles):
            if not isinstance(style, dict) or not isinstance(style.get("id"), str) or not style["id"]:
                self.fail(f"{where}[{index}]", "must be an object with a text 'id'")
                continue
            at = f"styles/{style['id']}"
            if style["id"] in seen:
                self.fail(at, "this id is used by more than one style")
            seen.add(style["id"])
            for error in content(style):
                self.fail(at, error)

    def fail(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}" if where else message)

    def obj(self, value: Any, where: str, keys: set[str]) -> dict[str, Any]:
        """`value` if it is an object, reporting unknown keys; `{}` otherwise."""
        if not isinstance(value, dict):
            self.fail(where, "must be an object")
            return {}
        for key in sorted(set(value) - keys):
            self.fail(where, f"unknown key {key!r} (allowed: {', '.join(sorted(keys))})")
        return value

    def integer(self, owner: dict[str, Any], key: str, low: int, high: int, where: str) -> None:
        if key in owner and not (_whole(owner[key]) and low <= owner[key] <= high):
            self.fail(f"{where}/{key}" if where else key, f"must be a whole number {low}..{high}, got {owner[key]!r}")

    def one_of(self, owner: dict[str, Any], key: str, names: tuple[str, ...], where: str) -> None:
        if key in owner and owner[key] not in names:
            self.fail(f"{where}/{key}" if where else key, f"must be one of {', '.join(names)}, got {owner[key]!r}")

    def name(self, value: Any, most: int, where: str, *, empty: bool = True) -> None:
        if isinstance(value, str) and (value or empty):
            try:
                if len(value.encode("utf-8")) <= most and not any(c < " " or c == "\x7f" for c in value):
                    return
            except UnicodeEncodeError:
                pass
        self.fail(where, f"must be {'' if empty else 'non-empty '}text of at most {most} UTF-8 bytes without control characters, got {value!r}")


def validate_live_arrangement_names(names: Iterable[str], kinds: set[str]) -> list[str]:
    """Check manifest labels against every plugin kind receiving the arrangement."""
    check = _Check()
    limits = (("Trado", TRADO_PART_LABEL_BYTES), ("Casal", CASAL_LABEL_BYTES))
    for index, name in enumerate(names):
        for plugin, limit in limits:
            if plugin.lower() in kinds:
                check.name(name, limit, f"arrangement[{index}].name ({plugin})", empty=False)
    return check.errors


# --- Casal -------------------------------------------------------------------


class _Casal(_Check):
    def __init__(self, song: dict[str, Any]) -> None:
        super().__init__()
        self.qualities = set(casal.FACTORY_QUALITIES) | _ids(song.get("qualities"))
        self.progressions = _ids(song.get("progressions"))

    def song(self, song: dict[str, Any]) -> None:
        self.obj(song, "", _SONG_KEYS)
        self.integer(song, "bpm", 30, 300, "")
        self.integer(song, "energy", 1, 5, "")
        if "use" in song and not (isinstance(song["use"], str) and 1 <= len(song["use"]) <= 24):
            self.fail("use", "must be text of 1..24 characters")
        if "key" in song:
            self.key(song["key"], "key")
        for position, part in enumerate(song.get("parts") or [], 1):
            self.part(part, str(position))
        if "tracks" not in song:
            self.styles(song.get("styles"), "styles", self.style_content)
            self.patterns(song.get("patterns"), "")
            return
        if "styles" in song:
            self.fail("styles", "in a song with tracks, each track carries its own styles")
        for index, track in enumerate(song["tracks"]):
            # Ops edit the first track, so its errors carry plain op paths.
            self.track(track, f"tracks[{index}] " if index else "")

    def style_content(self, style: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        casal._validate_style(style, "style", set(), self.qualities, errors)
        return [error.removeprefix("style.") for error in errors]

    def track(self, value: Any, prefix: str) -> None:
        where = prefix.strip() or "tracks[0]"
        track = self.obj(value, where, _TRACK_KEYS)
        self.name(track.get("name"), 32, f"{where}/name", empty=False)
        self.styles(track.get("styles"), f"{where}/styles", self.style_content)
        if "ownHarmony" in track and not isinstance(track["ownHarmony"], bool):
            self.fail(f"{where}/ownHarmony", "must be true or false")
        self.integer(track, "active", 1, casal.CASAL_NUM_PATTERNS, where)
        if "settings" in track:
            at = f"{where}/settings"
            settings = self.obj(track["settings"], at, {"advance", "slide"})
            self.one_of(settings, "advance", casal.ADVANCE_MODES, at)
            if "slide" in settings:
                slide = self.obj(settings["slide"], f"{at}/slide", {"mode", "bendRange", "portamento"})
                self.one_of(slide, "mode", casal.SLIDE_MODES, f"{at}/slide")
                self.integer(slide, "bendRange", 1, 24, f"{at}/slide")
                self.integer(slide, "portamento", 0, 127, f"{at}/slide")
        if "voiceLock" in track:
            at = f"{where}/voiceLock"
            lock = self.obj(track["voiceLock"], at, {"pitchA", "voice"})
            if "pitchA" not in lock or "voice" not in lock:
                self.fail(at, "needs 'pitchA' and 'voice'")
            self.pattern(lock, at)
        self.patterns(track.get("patterns"), prefix)

    def patterns(self, patterns: Any, prefix: str) -> None:
        for position, pattern in enumerate(patterns or [], 1):
            self.pattern(pattern, f"{prefix}{position}")

    def key(self, value: Any, where: str) -> None:
        key = self.obj(value, where, {"root", "scale"})
        if "root" not in key or "scale" not in key:
            self.fail(where, "needs both 'root' and 'scale'")
        self.one_of(key, "root", casal.ROOTS, where)
        self.one_of(key, "scale", casal.SCALES, where)

    def part(self, value: Any, where: str) -> None:
        part = self.obj(value, where, _PART_KEYS)
        if "name" in part:
            self.name(part["name"], CASAL_LABEL_BYTES, f"{where}/name")
        self.integer(part, "bars", 1, 64, where)
        if "key" in part:
            self.key(part["key"], f"{where}/key")
        if "chord" in part:
            self.chord(part["chord"], f"{where}/chord")
        if "alternatives" in part:
            ids = part["alternatives"]
            if not isinstance(ids, list) or len(ids) > 8 or any(not isinstance(i, str) or i not in self.progressions for i in ids):
                self.fail(f"{where}/alternatives", "must be up to 8 ids of the song's 'progressions'")

    def quality(self, value: Any, where: str, extra: tuple[str, ...] = ()) -> None:
        if not isinstance(value, str) or value not in self.qualities.union(extra):
            self.fail(where, f"unknown chord quality {value!r}")

    def chord(self, value: Any, where: str) -> None:
        chord = self.obj(value, where, {"harmonize", "shape", "stepsPerChord", "cells"})
        self.one_of(chord, "harmonize", casal.HARMONIZE_MODES, where)
        self.integer(chord, "stepsPerChord", 1, 64, where)
        if "shape" in chord:
            self.quality(chord["shape"], f"{where}/shape")
        if "cells" not in chord:
            return
        cells = chord["cells"]
        if not isinstance(cells, list) or not 1 <= len(cells) <= casal.CASAL_MAX_CHORDS:
            self.fail(f"{where}/cells", f"must be a list of 1..{casal.CASAL_MAX_CHORDS} chords")
            return
        for position, item in enumerate(cells, 1):
            at = f"{where}/cells/{position}"
            cell = self.obj(item, at, {"degree", "chromatic", "quality", "steps"})
            if ("degree" in cell) == ("chromatic" in cell):
                self.fail(at, "must set either 'degree' or 'chromatic'")
            self.integer(cell, "degree", 0, 11, at)
            self.integer(cell, "chromatic", 0, 11, at)
            self.integer(cell, "steps", 1, 64, at)
            if "quality" in cell:
                self.quality(cell["quality"], f"{at}/quality", ("auto",))

    def block(self, kind: str, value: Any, where: str) -> None:
        """A voicing, strum or passing chord: written inline, never by id."""
        if value == "none" and kind != "voicing":
            return
        if not isinstance(value, dict):
            wanted = "an inline object" if kind == "voicing" else "'none' or an inline object"
            self.fail(where, f"must be {wanted}, not {value!r}")
            return
        self.obj(value, where, _BLOCK_KEYS[kind])
        if not isinstance(value.get("name"), str) or not value["name"]:
            self.fail(where, "needs a 'name'")
        if kind == "voicing":
            casal._validate_inline_voicing(value, where, self.errors)
        elif kind == "strum":
            casal._validate_inline_strum(value, where, self.errors)
            for key in ("offsetsMs", "velocity"):
                if not isinstance(value.get(key), list):
                    self.fail(where, f"needs a {key!r} list")
        else:
            # The plugin defaults 'steps' to 1; the asset validator wants it written.
            casal._validate_inline_passing({"steps": 1, **value}, where, self.qualities, self.errors)
            self.integer(value, "chance", 1, 100, where)

    def voice(self, value: Any, where: str) -> None:
        voice = self.obj(value, where, _VOICE_KEYS)
        self.one_of(voice, "mode", casal.VOICE_MODES, where)
        self.integer(voice, "registerLow", 0, 126, where)
        self.integer(voice, "registerHigh", 1, 127, where)
        low, high = voice.get("registerLow", 48), voice.get("registerHigh", 72)
        if _whole(low) and _whole(high) and low >= high:
            self.fail(where, f"registerLow ({low}) must be below registerHigh ({high})")
        if "voiceLeading" in voice and not isinstance(voice["voiceLeading"], bool):
            self.fail(f"{where}/voiceLeading", "must be true or false")
        for kind in _BLOCK_KEYS:
            if kind in voice:
                self.block(kind, voice[kind], f"{where}/{kind}")

    def pattern(self, value: Any, where: str) -> None:
        pattern = self.obj(value, where, _PATTERN_KEYS)
        if "name" in pattern:
            self.name(pattern["name"], CASAL_LABEL_BYTES, f"{where}/name")
        for key, names in (("root", casal.ROOTS), ("scale", casal.SCALES), ("rate", casal.RATES)):
            self.one_of(pattern, key, names, where)
        for key in ("pitchA", "pitchB"):
            self.one_of(pattern, key, casal.PITCH_MODES, where)
        self.integer(pattern, "swing", 50, 75, where)
        self.integer(pattern, "humanizeTime", 0, 20, where)
        self.integer(pattern, "humanizeVelocity", 0, 30, where)
        self.integer(pattern, "velocity", 1, 127, where)
        self.integer(pattern, "seed", 0, 2147483647, where)
        if "voice" in pattern:
            self.voice(pattern["voice"], f"{where}/voice")
        if "chord" in pattern:
            self.chord(pattern["chord"], f"{where}/chord")
        if "lanes" not in pattern:
            return
        lanes = pattern["lanes"]
        if not isinstance(lanes, dict):
            self.fail(f"{where}/lanes", "must be an object")
            return
        for key, lane in lanes.items():
            if key not in casal.LANE_KEYS:
                self.fail(f"{where}/lanes", f"unknown lane {key!r}")
            else:
                self.lane(casal.LANE_KEYS.index(key), lane, f"{where}/lanes/{key}")

    def lane(self, index: int, value: Any, where: str) -> None:
        lane = self.obj(value, where, _LANE_KEYS)
        self.integer(lane, "length", 1, casal.CASAL_MAX_STEPS, where)
        if isinstance(lane.get("length"), float):
            self.fail(f"{where}/length", f"must be written without decimals, got {lane['length']!r}")
        self.integer(lane, "rotate", -31, 31, where)
        self.one_of(lane, "direction", casal.DIRECTIONS, where)
        if "on" in lane and (not isinstance(lane["on"], bool) or (casal._is_fixed_lane(index) and not lane["on"])):
            self.fail(f"{where}/on", "must be true or false (gate, pitchA, probAB and pitchB are always on)")
        if "rate" in lane:
            if not casal._can_rate_lane(index):
                self.fail(f"{where}/rate", "this lane has no rate of its own")
            else:
                self.one_of(lane, "rate", casal.LANE_RATES, where)
        if "controller" in lane:
            if index < casal.LANE_CC1:
                self.fail(f"{where}/controller", "only cc1, cc2 and cc3 send a controller")
            else:
                self.integer(lane, "controller", 0, 127, where)
        if "locks" in lane:
            locks = lane["locks"]
            if not isinstance(locks, list) or len(locks) > 32 or any(not (_whole(n) and 0 <= n <= 31) for n in locks):
                self.fail(f"{where}/locks", "must be a list of step numbers 0..31")
        if "steps" not in lane:
            return
        steps = lane["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= casal.CASAL_MAX_STEPS:
            self.fail(f"{where}/steps", f"must be a list of 1..{casal.CASAL_MAX_STEPS} values")
            return
        low, high = casal._lane_min(index), casal._lane_max(index)
        for position, step in enumerate(steps, 1):
            if not (_whole(step) and low <= step <= high):
                self.fail(f"{where}/{position}", f"must be a whole number {low}..{high}, got {step!r}")


def validate_casal_live(song: dict[str, Any]) -> list[str]:
    """What the Casal loader would reject or ignore in a song that passed `validate_casal_song`."""
    check = _Casal(song)
    check.song(song)
    return check.errors


def casal_overridden_edits(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Edits by path that the instance would accept and then not play.

    A song part's `key` replaces its pattern's `root` and `scale`; with own harmony the part's
    chord does not reach the track; a voice lock replaces every pattern's `voice` and `pitchA`.
    Only those fields are compared: pass `OpsResult.baseline` as `before` to allow part copies.
    """
    errors: list[str] = []
    tracks = after.get("tracks") or [{}]
    track = tracks[0] if isinstance(tracks[0], dict) else {}
    lock = track.get("voiceLock")
    old_patterns, old_parts, parts = casal_patterns(before), before.get("parts") or [], after.get("parts") or []
    for index, pattern in enumerate(casal_patterns(after)):
        old = old_patterns[index] if index < len(old_patterns) else {}
        part = parts[index] if index < len(parts) else {}
        old_part = old_parts[index] if index < len(old_parts) else {}
        position = index + 1
        key = part.get("key") or {}
        for field in ("root", "scale"):
            if field in key and pattern.get(field) != old.get(field) and pattern.get(field) != key[field]:
                errors.append(f"{position}/{field}: the song part's key overrides it; set {position}/key/{field}")
        if track.get("ownHarmony") and part.get("chord") != old_part.get("chord"):
            errors.append(f"{position}/chord: this track keeps its own chords, the song part's chord does not reach it")
        if lock:
            for field in ("voice", "pitchA"):
                if pattern.get(field) != old.get(field) and pattern.get(field) != lock.get(field):
                    errors.append(f"{position}/{field}: the track's voice lock overrides it")
    return errors


# --- Trado -------------------------------------------------------------------


def _is_tag(value: Any) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= 24 and all(c in casal._TAG_CHARS for c in value)


class _Trado(_Check):
    def instrument(self, value: Any, where: str, seen: set[str]) -> None:
        named = isinstance(value, str) and value.startswith("name:")
        if named:
            self.name(value[5:], 16, where, empty=False)
        elif not isinstance(value, str) or value not in ROLE_DEFAULTS:
            self.fail(where, f"unknown instrument {value!r}: a role ({', '.join(ROLE_DEFAULTS)}) or 'name:<row name>'")
            return
        if value.lower() in seen:
            self.fail(where, f"instrument {value!r} is listed twice")
        seen.add(value.lower())

    def song(self, song: dict[str, Any]) -> None:
        self.obj(song, "", _TRADO_SONG_KEYS)
        self.name(song.get("name"), 48, "name", empty=False)
        if song.get("use", "") != "" and not _is_tag(song["use"]):
            self.fail("use", "must be one tag of a-z, 0-9 and -, 1..24 characters")
        for key, low, high in (("energy", 1, 5), ("bpm", 30, 300)):
            if song.get(key, 0) != 0:
                self.integer(song, key, low, high, "")
        if "tags" in song:
            tags = song["tags"]
            if not isinstance(tags, list) or len(tags) > 12 or not all(map(_is_tag, tags)) or len(set(tags)) != len(tags):
                self.fail("tags", "must be up to 12 different tags of a-z, 0-9 and -")
        self.settings(song.get("instruments", []))
        self.styles(song.get("styles"), "styles", validate_trado_style)
        styles = _ids(song.get("styles"))
        for position, part in enumerate(song.get("parts") or [], 1):
            self.part(part, str(position), styles)

    def settings(self, instruments: Any) -> None:
        if not isinstance(instruments, list):
            self.fail("instruments", "must be a list")
            return
        seen: set[str] = set()
        for index, item in enumerate(instruments):
            where = f"instruments[{index}]"
            spec = self.obj(item, where, {"instrument", "rate", "len", "swing", *_TRADO_SETTINGS})
            self.instrument(spec.get("instrument"), f"{where}/instrument", seen)
            self.one_of(spec, "rate", _TRADO_RATES, where)
            for key, (low, high) in _TRADO_SETTINGS.items():
                self.integer(spec, key, low, high, where)
            if spec.get("len", 0) != 0:
                self.integer(spec, "len", 10, 100, where)
            if spec.get("swing", 0) != 0:
                self.integer(spec, "swing", 50, 75, where)

    def part(self, value: Any, where: str, styles: set[str]) -> None:
        part = self.obj(value, where, _TRADO_PART_KEYS)
        if "name" in part:
            self.name(part["name"], TRADO_PART_LABEL_BYTES, f"{where}/name")
        if "recipe" in part:
            if part.get("length") not in (16, 32, 64):
                self.fail(f"{where}/length", "a part with a recipe has 16, 32 or 64 steps")
            self.recipe(part["recipe"], f"{where}/recipe", styles)
        if "groove" in part:
            at = f"{where}/groove"
            groove = self.obj(part["groove"], at, {"rate", *_TRADO_GROOVE})
            self.one_of(groove, "rate", _TRADO_RATES, at)
            for key, (low, high) in _TRADO_GROOVE.items():
                self.integer(groove, key, low, high, at)
        if "fillsWheel" in part:
            self.number(part["fillsWheel"], 0.0, 1.0, f"{where}/fillsWheel")
        if "locks" in part:
            if not isinstance(part["locks"], list):
                self.fail(f"{where}/locks", "must be a list of instruments")
            else:
                seen: set[str] = set()
                for item in part["locks"]:
                    self.instrument(item, f"{where}/locks", seen)
        rows = part.get("rows", [])
        if not isinstance(rows, list):
            return  # reported by the asset validator
        if len(rows) > 32:
            self.fail(f"{where}/rows", "at most 32 rows")
        seen = set()
        for row in rows:
            self.row(row, where, seen)

    def number(self, value: Any, low: float, high: float, where: str) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            self.fail(where, f"must be a number {low}..{high}, got {value!r}")

    def recipe(self, value: Any, where: str, styles: set[str]) -> None:
        recipe = self.obj(value, where, _TRADO_RECIPE_KEYS)
        style = recipe.get("style")
        if not isinstance(style, str) or not style or style not in styles:
            self.fail(f"{where}/style", f"{style!r} is not one of the song's styles")
        for key in ("x", "y"):
            if key in recipe:
                self.number(recipe[key], 0.0, 1.0, f"{where}/{key}")
        pieces = recipe.get("pieces", [])
        if not isinstance(pieces, list) or any(p not in PIECE_NAMES for p in pieces) or any(pieces.count(p) > 1 for p in pieces):
            self.fail(f"{where}/pieces", f"must list different pieces of {', '.join(PIECE_NAMES)}")
        ways = self.obj(recipe.get("ways", {}), f"{where}/ways", set(PIECE_NAMES))
        for piece, way in ways.items():
            self.number(way, -0.5, 0.5, f"{where}/ways/{piece}")
        if "seed" in recipe:
            seed = recipe["seed"]
            if isinstance(seed, str):
                valid = seed.isascii() and seed.isdigit() and len(seed) <= 20 and int(seed) < 2**64
            else:
                valid = _whole(seed) and 0 <= seed < 2**53
            if not valid:
                self.fail(f"{where}/seed", f"must be a whole number 0..2^53-1 or a text of digits, got {seed!r}")
        # Not rejected on a 16-step part, though unplayed there: the plugin's own export writes it.
        self.one_of(recipe, "fill", ("none", "beat", "half", "bar"), where)

    def row(self, value: Any, part: str, seen: set[str]) -> None:
        row = self.obj(value, f"{part}/rows", {"instrument", *_TRADO_BITS, *_TRADO_LISTS})
        instrument = row.get("instrument")
        where = f"{part}/{instrument}"
        self.instrument(instrument, where, seen)
        for field in _TRADO_BITS:
            text = row.get(field, "")
            if not isinstance(text, str) or len(text) > 64 or set(text) - {"0", "1"}:
                self.fail(f"{where}/{field}", "must be a text of at most 64 characters 0 or 1")
        for field, (low, high, digits) in _TRADO_LISTS.items():
            text = row.get(field, "")
            if not isinstance(text, str):
                self.fail(f"{where}/{field}", "must be a text of numbers separated by spaces")
                continue
            tokens = [t for t in text.split(" ") if t]
            if len(tokens) > 64:
                self.fail(f"{where}/{field}", "has more than 64 values")
            for position, token in enumerate(tokens[:64], 1):
                body = token[1:] if low < 0 and token.startswith("-") else token
                if not (body.isascii() and body.isdigit() and len(body) <= digits and low <= int(token) <= high):
                    self.fail(f"{where}/{field}/{position}", f"must be a whole number {low}..{high}, got {token!r}")


def validate_trado_live(song: dict[str, Any]) -> list[str]:
    """What the Trado loader would reject or ignore in a song that passed `validate_trado_song`."""
    check = _Trado()
    check.song(song)
    return check.errors
