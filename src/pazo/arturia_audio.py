"""Offline audio checks for the Arturia presets Pazo can author (macOS Audio Units).

Arturia models free-running oscillators and voice spread, so the same note is never
rendered twice alike. Each end of a controller is therefore rendered twice, the smallest
difference between the ends is the one that counts, and it must clearly exceed the natural
variation between equal notes.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations, product
from pathlib import Path
from typing import Any

from . import audio_match
from . import audio_validate as av
from .arturia_author import (
    ADAPTERS,
    EXPRESSION_PROFILES,
    ArturiaPresetError,
    _metadata,
    _unpack_aupreset,
    _unpack_preset,
)
from .au_render import AuRenderError, ensure_au_host_binary, run_au_render_batch

# The plug-in can lose a controller that arrives while it is still loading the state.
_CC_AT_S = 0.10
_NOTE_AT_S = 0.30
_REPEATS = 3
_TAKES = 2
_ABOVE_VARIATION = 1.5
# Equal notes rendered twice, besides the repeated base. CC 74 at 0 may close the filter: no sound to compare.
_EQUAL_TAKES = ("velocity_low", "velocity_high", "cc71_low", "cc77_low", "cc1_low")
_LANES = (74, 71, 77, 1)
_THRESHOLDS = {
    "centroid_pct": av.RESP_CENTROID * 100.0,
    "hi1k_db": av.RESP_HI1K_DB,
    "level_db": av.RESP_LEVEL_DB,
    "stereo": av.RESP_STEREO,
    "tail_db": av.RESP_TAIL_DB,
    "drift_cents": av.RESP_DRIFT_CENTS,
}


def read_arturia_preset(path: str | Path) -> dict[str, Any]:
    """The instrument, metadata and component state of an Arturia `.vstpreset` or `.aupreset`."""
    src = Path(path)
    raw = src.read_bytes()
    state = _unpack_aupreset(raw) if src.suffix.lower() == ".aupreset" else _unpack_preset(raw)[1]
    for instrument, adapter in ADAPTERS.items():
        try:
            metadata, _ = _metadata(state, adapter)
        except ArturiaPresetError:
            continue
        return {"instrument": instrument, "state": state, **metadata}
    raise ArturiaPresetError("not a preset of an Arturia instrument Pazo can author")


def _drift_cents(a: dict[str, Any], b: dict[str, Any], dur_s: float) -> float:
    """Pitch drift between two takes. Analysing a take is slow, so each keeps its own analysis."""
    for take in (a, b):
        if "analysis" not in take:
            take["analysis"] = audio_match.analyse(take["mono"], take["side"], take["sr"])
    return float(audio_match.compare_features(a["analysis"], b["analysis"], dur_s)[2]["drift"])


def _audible(key: str, value: float, variation: float) -> bool:
    return value >= _THRESHOLDS[key] and value > _ABOVE_VARIATION * variation


def _jobs(role: str, quick: bool) -> list[tuple[str, list[tuple[float, int, int, int]], float, float]]:
    spec = av.ROLE_AUDIO_SPEC[role]
    note, dur, tail = spec["ref_note"], spec["dur_s"], spec["total_s"] - spec["dur_s"]

    def job(name, *, notes=(note,), vel=100, dur=dur, tail=tail, cc=None):
        events = [(_CC_AT_S, 0xB0, *cc)] if cc else []
        for pitch in notes:
            events += [(_NOTE_AT_S, 0x90, pitch, vel), (_NOTE_AT_S + dur, 0x80, pitch, 0)]
        return name, events, dur, _NOTE_AT_S + dur + tail

    if quick:
        return [job("base0")]
    jobs = [job(f"base{index}") for index in range(_REPEATS)]
    for take in range(_TAKES):
        jobs += [job(f"velocity_low{take}", vel=60), job(f"velocity_high{take}", vel=115)]
        jobs += [job(f"cc{cc}_{end}{take}", cc=(cc, value)) for cc in _LANES for end, value in (("low", 0), ("high", 127))]
    if spec["chord"]:
        chord = spec["chord"]
        jobs.append(job("chord", notes=chord["notes"], vel=chord["vel"], dur=chord["dur_s"]))
    jobs.append(job("held", dur=3.0, tail=0.1))
    return jobs


def check_arturia_preset(
    preset: dict[str, Any],
    role: str,
    *,
    sample_rate: int,
    platform_name: str | None = None,
    quick: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Render `preset` and return `(violations, warnings, metrics)`.

    Only silence fails. A lane that changes nothing audible is a warning: whether it should is the design's
    choice, and many of these synths expose no control to fix it.
    """
    instrument = preset["instrument"]
    # A controller edits the plug-in's own parameters, and a sparse state does not put the ones it
    # omits back: each lane renders in a plug-in of its own, all of them at the same time.
    groups: dict[str, list[Any]] = {}
    for job in _jobs(role, quick):
        groups.setdefault(job[0].split("_")[0] if job[0].startswith("cc") else "notes", []).append(job)

    def render(jobs):
        return zip(jobs, run_au_render_batch(
            "arturia",
            [{"state_bytes": preset["state"], "events": events, "total_s": total} for _, events, _, total in jobs],
            sample_rate=sample_rate,
            platform_name=platform_name,
            arturia_component=(instrument, ADAPTERS[instrument].au_subtype),
        ))

    ensure_au_host_binary(platform_name=platform_name)  # compiled once, before the lanes start together
    with ThreadPoolExecutor(len(groups)) as pool:
        rendered = [take for group in pool.map(render, groups.values()) for take in group]
    takes: dict[str, dict[str, Any]] = {}
    held = None
    for (name, _, dur, _), (mono, side, sr) in rendered:
        start = int(round((_NOTE_AT_S - av.LEAD_IN_S) * sr))
        mono, side = mono[start:], side[start:]
        if name == "held":
            held = av.measure_held_note(mono, side, sr, dur)
            continue
        takes[name] = av.analyse_audio_arrays(
            mono, side, sr, dur, compute_low_stereo=name == "base0" and role == "bass", spectral=name != "chord"
        )

    violations: list[str] = []
    warnings: list[str] = []
    base = takes["base0"]
    metrics: dict[str, Any] = {
        "rms_db": round(base["active_rms_db"], 2),
        "note_rms_db": round(base["note_rms_db"], 2),
        "peak": round(base["peak"], 4),
        "centroid_hz": round(base["centroid_hz"], 1) if base["centroid_hz"] > 0 else None,
        "stereo_width": round(base["stereo_mean"], 4),
    }
    if role == "bass":
        metrics["bass_low_stereo"] = round(float(base["low_stereo_120hz"] or 0.0), 4)
    if base["active_rms_db"] <= av.SILENCE_DB:
        violations.append(f"audio(base): silent output (active RMS {base['active_rms_db']:.1f} dBFS)")
    if quick:
        metrics["quick"] = True
        return violations, warnings, metrics
    if "chord" in takes:
        metrics["chord_rms_db"] = round(takes["chord"]["active_rms_db"], 2)
        metrics["chord_peak"] = round(takes["chord"]["peak"], 4)
        if takes["chord"]["active_rms_db"] <= av.SILENCE_DB:
            violations.append(f"audio(chord): 4-note chord is silent (active RMS {metrics['chord_rms_db']} dBFS)")
    metrics["held_note"] = {"natural": held}
    if violations:
        return violations, warnings, metrics  # responses of a silent sound say nothing

    dur = av.ROLE_AUDIO_SPEC[role]["dur_s"]
    bases = [takes[f"base{index}"] for index in range(_REPEATS)]
    equal = [*combinations(bases, 2), *((takes[f"{name}0"], takes[f"{name}1"]) for name in _EQUAL_TAKES)]
    pairs = [av._level_and_tone_deltas(a, b) for a, b in equal]
    variation = {key: max(pair[key] for pair in pairs) for key in _THRESHOLDS if key != "drift_cents"}

    profile = EXPRESSION_PROFILES[instrument]
    responses: dict[str, Any] = {}
    for lane in ("velocity", *(f"cc{cc}" for cc in _LANES)):
        ends = [[takes[f"{lane}_{end}{take}"] for take in range(_TAKES)] for end in ("low", "high")]
        crossed = [av._level_and_tone_deltas(low, high) for low, high in product(*ends)]
        found = {key: min(pair[key] for pair in crossed) for key in _THRESHOLDS if key != "drift_cents"}
        audible = any(_audible(key, value, variation[key]) for key, value in found.items())
        if not audible:  # a vibrato moves only the pitch
            drift = _drift_cents(ends[0][0], ends[1][0], dur)
            if drift >= _THRESHOLDS["drift_cents"]:  # worth the slower checks
                drift = min(drift, _drift_cents(ends[0][1], ends[1][1], dur))
                if "drift_cents" not in variation:
                    variation["drift_cents"] = max(_drift_cents(a, b, dur) for a, b in combinations(bases, 2))
                audible = _audible("drift_cents", drift, variation["drift_cents"])
            found["drift_cents"] = drift
        responses[lane] = {"audible": audible, **{key: round(value, 3) for key, value in found.items()}}
        if audible:
            continue
        if lane == "velocity":
            warnings.append("velocity 60->115 changes nothing audible")
        elif profile[lane]["wired"]:
            only = profile[lane].get("only")
            message = f"CC {lane[2:]} 0->127 changes nothing audible; it moves {profile[lane]['target']}"
            if only:
                message += f", {only}"
            warnings.append(message)
    metrics["responses"] = responses
    metrics["natural_variation"] = {key: round(value, 3) for key, value in variation.items()}
    return violations, warnings, metrics


def run_arturia_queue(
    queue: list[tuple[int, dict[str, Any], str]],
    results: list[dict[str, Any]],
    *,
    sample_rate: int,
    platform_name: str | None,
    quick: bool,
) -> dict[int, tuple[list[str], dict[str, Any]]]:
    """Check every queued preset; each instrument is its own Audio Unit."""
    out = {}
    for index, preset, role in queue:
        try:
            violations, warnings, metrics = check_arturia_preset(
                preset, role, sample_rate=sample_rate, platform_name=platform_name, quick=quick
            )
        except AuRenderError as exc:
            violations, warnings, metrics = [f"render: {exc}"], [], {}
        results[index]["warnings"] = warnings
        out[index] = (violations, metrics)
    return out
