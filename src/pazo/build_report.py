"""Builder results ready to copy: grouped warnings, what plays each track, a finished `report`.

SPEC 10.10. Builders keep their flat warning strings (the CLI prints them); this module
turns them into one group per code and text, lists the instrument and driver of every
track, and writes the short text an agent copies as is into its answer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .manifest import SessionManifest, TrackSpec
from .variety import session_variety

_CODE_PREFIX_RE = re.compile(r"^([a-z][a-z0-9_]+): (.*)$", re.DOTALL)
_TRACK_LIST_RE = re.compile(r"track\(s\) (.+?) \(")
_TRACK_PLACEHOLDER = "<track>"


@dataclass(frozen=True)
class WarningGroup:
    """Warnings with one code and one text once the track name is replaced by `<track>`."""

    code: str
    tracks: tuple[str, ...]
    message: str

    def as_dict(self) -> dict[str, object]:
        return {"code": self.code, "tracks": list(self.tracks), "message": self.message}


@dataclass(frozen=True)
class TrackSource:
    """What sounds on a track (`instrument`) and what plays it (`played_by`, `mode`)."""

    name: str
    chain: str
    instrument: str  # "Reza" | "Vital" | "Surge XT" | "none"
    played_by: str  # "Trado" | "Casal" | "MIDI clips" | "scene clips" | "Casal + MIDI clips" | "nothing"
    mode: str  # "plugin" | "clip" | "none"

    def as_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "chain": self.chain,
            "instrument": self.instrument,
            "played_by": self.played_by,
            "mode": self.mode,
        }


def _code_and_rest(text: str) -> tuple[str, str]:
    if "DAWproject v1.0 has no MIDI routing element" in text:
        return "midi_input_manual", text
    if text.startswith("Short Song Mode"):
        return "short_song", text
    if text.startswith("Song Mode song(s) without explicit"):
        return "missing_part_bars", text
    if text.startswith("Track '") and " has no MIDI file" in text:
        return "midi_file_missing", text
    match = _CODE_PREFIX_RE.match(text)
    if match:
        return match.group(1), match.group(2)
    return "note", text


def _single_track_patterns(name: str) -> tuple[re.Pattern[str], ...]:
    quoted = re.escape(name)
    return (
        re.compile(rf"(?<=')({quoted})(?=' |'$|'[:.,;)]| · )"),  # 'Bass', 'Bass · Inserts'
        re.compile(rf"(?<=\btrack )({quoted})(?=[.,;)]|$)"),  # "for track Bass."
        re.compile(rf"^(?:Track ')({quoted})(?=')"),  # "Track 'Pad' has no MIDI file"
    )


def classify_warning(text: str, track_names: Sequence[str]) -> tuple[str, tuple[str, ...], str]:
    """Return `(code, tracks, message)` for one builder warning; the message names no track."""
    code, message = _code_and_rest(text)

    listed = _TRACK_LIST_RE.search(message)
    if listed:
        candidates = [part.strip() for part in listed.group(1).split(",")]
        tracks = tuple(n for n in track_names if n in candidates)
        if tracks:
            return code, tracks, message

    for name in track_names:
        patterns = _single_track_patterns(name)
        if any(p.search(message) for p in patterns):
            for pattern in patterns:
                message = pattern.sub(_TRACK_PLACEHOLDER, message)
            return code, (name,), message
    return code, (), message


def group_warnings(warnings: Iterable[str], track_names: Sequence[str]) -> tuple[WarningGroup, ...]:
    """Group warnings by code and track-free text, in order of first appearance."""
    order: list[tuple[str, str]] = []
    tracks: dict[tuple[str, str], list[str]] = {}
    for text in warnings:
        code, names, message = classify_warning(text, track_names)
        key = (code, message)
        if key not in tracks:
            order.append(key)
            tracks[key] = []
        tracks[key].extend(n for n in names if n not in tracks[key])
    rank = {name: i for i, name in enumerate(track_names)}
    return tuple(
        WarningGroup(code, tuple(sorted(tracks[(code, message)], key=lambda n: rank.get(n, len(rank)))), message)
        for code, message in order
    )


def _instrument(track: TrackSpec) -> str:
    if track.reza is not None:
        return "Reza"
    if track.vital is not None:
        return "Vital"
    if track.surge is not None:
        return "Surge XT"
    return "none"


def _source(track: TrackSpec, scenes: bool, external_name: str | None = None) -> TrackSource:
    driver = "Trado" if track.trado is not None else "Casal" if track.casal is not None else None
    instrument = external_name or _instrument(track)
    if scenes and (driver or track.midi_clips):
        played_by, mode = "scene clips", "clip"
    elif driver and track.midi_clips:
        played_by, mode = f"{driver} + MIDI clips", "plugin"
    elif driver:
        played_by, mode = driver, "plugin"
    elif track.midi_clips:
        played_by, mode = "MIDI clips", "clip"
    else:
        played_by, mode = "nothing", "none"
    return TrackSource(track.name, track.chain, instrument, played_by, mode)


def track_sources(
    manifest: SessionManifest,
    *,
    scenes: bool = False,
    external: Mapping[int, str] | None = None,
) -> tuple[TrackSource, ...]:
    """Per manifest track: the instrument that sounds and what drives it (SPEC 10.10 table).

    `external` maps a track index to the name of the musician's own instrument that was added.
    """
    ext = external or {}
    return tuple(_source(track, scenes, ext.get(i)) for i, track in enumerate(manifest.tracks))


def _track_line(src: TrackSource) -> str:
    if src.mode == "none":
        if src.instrument == "none":
            return f"- {src.name}: no instrument and nothing plays it"
        return f"- {src.name}: {src.instrument}; nothing plays it (no clips, no sequencer)"
    if src.instrument == "none" and src.mode == "plugin":
        return (
            f"- {src.name}: no instrument; {src.played_by} plays live (plugin-driven): "
            "load your own instrument on the track to hear it"
        )
    if src.instrument == "none":
        return (
            f"- {src.name}: no instrument; its {src.played_by} are in the project (clip-driven): "
            "load an instrument on the track to hear them"
        )
    if src.played_by == "scene clips":
        return f"- {src.name}: {src.instrument}, played by its scene clips (clip-driven)"
    if src.played_by == "MIDI clips":
        return f"- {src.name}: {src.instrument}, played by its MIDI clips (clip-driven)"
    if src.played_by.endswith(" + MIDI clips"):
        driver = src.played_by.split(" + ")[0]
        return f"- {src.name}: {src.instrument}, played live by {driver} and by its MIDI clips (plugin-driven)"
    return f"- {src.name}: {src.instrument}, played live by {src.played_by} (plugin-driven)"


def render_report(
    project_label: str,
    output_path: Path,
    sources: Sequence[TrackSource],
    groups: Sequence[WarningGroup],
) -> str:
    """The short finished text an agent copies as is (SPEC 10.10)."""
    count = len(sources)
    lines = [f"{project_label}: {output_path} ({count} track{'s' if count != 1 else ''})", "Tracks:"]
    lines += [_track_line(src) for src in sources]
    if groups:
        lines.append("Warnings:")
        for group in groups:
            where = f" ({', '.join(group.tracks)})" if group.tracks else ""
            lines.append(f"- {group.code}{where}: {group.message}")
    else:
        lines.append("Warnings: none")
    return "\n".join(lines)


def report_fields(
    manifest: SessionManifest,
    project_label: str,
    output_path: Path,
    warnings: Sequence[str],
    *,
    scenes: bool = False,
    external: Mapping[int, str] | None = None,
) -> dict[str, object]:
    """`warning_groups`, `tracks`, `report` and `variety` (SPEC 10.11) for a builder's `BuildResult`."""
    groups = group_warnings(warnings, [t.name for t in manifest.tracks])
    sources = track_sources(manifest, scenes=scenes, external=external)
    return {
        "warning_groups": groups,
        "tracks": sources,
        "report": render_report(project_label, output_path, sources, groups),
        "variety": session_variety(manifest),
    }
