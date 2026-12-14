"""Live Session Bootstrap (`init_live_session` / `pazo link init`) for Path 2 Universal Live Templates.

Pairs a validated `session.pazo.json` manifest deterministically against live plugin instances
reported by `pazo-link list`, projects single-track `.casalsong` payloads with arrangement
applied, generates valid empty/silent payloads for unused template slots, pushes all patches
in ONE atomic `pazo-link push`, exports prepared `Pazo/` presets, and returns a concise
DAW checklist.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .builders.casal_state import (
    ROOTS as CASAL_ROOTS,
    SCALES as CASAL_SCALES,
    CasalValidationError,
    _select_track as _select_casal_track,
    apply_casal_arrangement,
)
from .builders.reza_state import RezaBuildOptions, RezaValidationError, build_reza_state_xml
from .builders.trado_state import TradoValidationError, apply_trado_arrangement
from .link import (
    LinkBridgeError,
    LiveBridgeClient,
    LiveInstanceInfo,
    PushAck,
    _safe_unlink,
    validate_live_payload,
)
from .live_validate import CASAL_LABEL_BYTES, TRADO_PART_LABEL_BYTES, validate_live_arrangement_names
from .manifest import (
    ManifestValidationError,
    SessionManifest,
    TrackSpec,
    load_manifest,
    validate_manifest,
)
from .presets import PreparedPresetEntry, prepare_session_presets

# Canonical role aliases matching docs/SPEC.md §10.4 (union of manifest ROLE_ALIASES + Casal track keywords).
LIVE_ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "drums": ("drums", "drum", "percussion", "perc"),
    "bass": ("bass", "sub"),
    "chords": ("chords", "chord", "keys", "piano", "organ", "stab"),
    "arpeggio": ("arpeggio", "arp", "pluck", "seq"),
    "melody": ("melody", "lead", "riff", "solo"),
    "pad": ("pad", "pads", "strings", "atmos", "wash"),
    "other": ("other", "fx"),
}

_ALIAS_TO_CANONICAL: dict[str, str] = {
    alias: role
    for role, aliases in LIVE_ROLE_ALIASES.items()
    for alias in aliases
}
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _norm(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


def canonical_role_for_name(name: str | None) -> str | None:
    """Resolve a track name or role label to a canonical Pazo role, or None if unrecognized."""
    cleaned = _norm(name)
    if not cleaned:
        return None
    return _ALIAS_TO_CANONICAL.get(cleaned)


def _token_matches_role(inst_track: str, canonical_role: str) -> bool:
    aliases = LIVE_ROLE_ALIASES.get(canonical_role, (canonical_role,))
    tokens = set(_TOKEN_RE.findall((inst_track or "").lower()))
    return any(alias in tokens for alias in aliases)


def _format_bpm(tempo: float) -> str:
    return str(int(tempo)) if float(tempo).is_integer() else f"{tempo:g}"


def _fit_name(text: str, most: int) -> str:
    """`text` without control characters, cut to `most` UTF-8 bytes on a character boundary."""
    clean = "".join(c for c in text if c >= " " and c != "\x7f")
    return clean.encode()[:most].decode(errors="ignore").rstrip()


def _extract_reference_parts(
    spec: SessionManifest,
    trado_payloads: list[dict[str, Any]],
    casal_payloads: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Derive bar-aligned section metadata for silent unused slots."""
    if spec.arrangement:
        return [{"name": sec.name, "bars": int(sec.bars)} for sec in spec.arrangement]

    for payload in (*trado_payloads, *casal_payloads):
        raw_parts = payload.get("parts")
        if isinstance(raw_parts, list) and raw_parts:
            out: list[dict[str, Any]] = []
            for idx, part in enumerate(raw_parts):
                if isinstance(part, dict):
                    name = str(part.get("name") or f"Part {idx + 1}")
                    bars_raw = part.get("bars")
                    bars = int(bars_raw) if isinstance(bars_raw, int) and not isinstance(bars_raw, bool) and 1 <= bars_raw <= 64 else 4
                    out.append({"name": name, "bars": bars})
            if out:
                return out

    return [{"name": "Part 1", "bars": 4}]


def build_silent_casal_song(
    spec: SessionManifest,
    *,
    parts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a valid silent `.casalsong` payload for an unused live Casal template slot (§10.5)."""
    resolved_parts = parts or [{"name": "Part 1", "bars": 4}]
    bpm_val = max(30, min(300, int(round(spec.tempo))))

    song: dict[str, Any] = {
        "format": "casal-song",
        "version": 1,
        "id": "pazo-silent-slot",
        "name": f"{spec.title} (Unused)",
        "bpm": bpm_val,
    }
    if spec.key is not None and spec.key.root in CASAL_ROOTS and spec.key.scale in CASAL_SCALES:
        song["key"] = {"root": spec.key.root, "scale": spec.key.scale}

    names = [
        p["name"] if spec.arrangement else _fit_name(p["name"], CASAL_LABEL_BYTES)
        for p in resolved_parts
    ]
    song["parts"] = [{"name": n, "bars": int(p["bars"])} for n, p in zip(names, resolved_parts)]
    song["patterns"] = [
        {
            "name": name,
            "rate": "1/16",
            "lanes": {
                "gate": {
                    "length": 16,
                    "on": True,
                    "steps": [0] * 16,
                }
            },
        }
        for name in names
    ]
    return song


def build_silent_trado_song(
    spec: SessionManifest,
    *,
    parts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a valid empty/silent Trado `.tradosong` payload for an unpaired live Trado slot (§10.5)."""
    resolved_parts = parts or [{"name": "Part 1", "bars": 4}]
    bpm_val = max(30, min(300, int(round(spec.tempo))))
    return {
        "schema": 1,
        "type": "song",
        "name": f"{_fit_name(spec.title, 48 - len(' (Unused)'))} (Unused)",
        "bpm": bpm_val,
        "parts": [
            {
                "name": p["name"] if spec.arrangement else _fit_name(p["name"], TRADO_PART_LABEL_BYTES),
                "length": 16,
                "bars": int(p["bars"]),
                "rows": [],
            }
            for p in resolved_parts
        ],
    }


def project_casal_track_song(
    song_source: dict[str, Any] | str | Path,
    *,
    track_name: str | None = None,
    role: str | None = None,
    arrangement: tuple[Any, ...] | list[Any] = (),
    active: int | None = None,
    own_harmony: bool | None = None,
) -> dict[str, Any]:
    """Project a `.casalsong` to a single-track dict with optional arrangement & overrides applied."""
    if arrangement:
        song = apply_casal_arrangement(song_source, arrangement)
    elif isinstance(song_source, dict):
        song = copy.deepcopy(song_source)
    else:
        p = Path(song_source).expanduser()
        if not p.is_file():
            raise CasalValidationError([f"Casal song file not found: {p}"])
        try:
            song = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CasalValidationError([f"Invalid JSON in {p}: {exc}"]) from exc

    if not isinstance(song, dict):
        raise CasalValidationError(["Casal song root must be a JSON object."])

    if isinstance(song.get("tracks"), list) and song["tracks"]:
        selected = copy.deepcopy(_select_casal_track(song["tracks"], track_name, role))
        if active is not None:
            pat_count = len(selected.get("patterns", [])) if isinstance(selected.get("patterns"), list) else 32
            max_slot = max(1, min(32, pat_count if pat_count > 0 else 32))
            selected["active"] = max(1, min(max_slot, int(active) + 1))
        if own_harmony is not None:
            selected["ownHarmony"] = bool(own_harmony)
        projected = {k: copy.deepcopy(v) for k, v in song.items() if k != "tracks"}
        projected["tracks"] = [selected]
        return projected

    # Single-track shorthand (root `patterns`)
    projected = copy.deepcopy(song)
    if active is not None:
        pat_count = len(projected.get("patterns", [])) if isinstance(projected.get("patterns"), list) else 32
        max_slot = max(1, min(32, pat_count if pat_count > 0 else 32))
        projected["active"] = max(1, min(max_slot, int(active) + 1))
    return projected


def _load_trado_payload(track: TrackSpec, spec: SessionManifest) -> dict[str, Any]:
    assert track.trado is not None
    if spec.arrangement:
        return apply_trado_arrangement(track.trado.song, spec.arrangement)
    p = Path(track.trado.song).expanduser()
    if not p.is_file():
        raise TradoValidationError([f"Trado song file not found: {p}"])
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TradoValidationError([f"Invalid JSON in {p}: {exc}"]) from exc
    if not isinstance(data, dict):
        raise TradoValidationError(["Trado song root must be a JSON object."])
    return data


def _load_reza_payload(track: TrackSpec, spec: SessionManifest) -> str:
    assert track.reza is not None
    kit_key = track.reza.kit_key
    if kit_key is None and spec.key is not None:
        kit_key = spec.key.root
    return build_reza_state_xml(
        track.reza.kit,
        options=RezaBuildOptions(
            kit_key=kit_key,
            tune_scope=track.reza.tune_scope,
            kit_name=track.reza.kit_name,
            midi_channel=track.reza.midi_channel,
        ),
    )


def _pick_deterministic(
    candidates: list[LiveInstanceInfo],
    *,
    label: str,
    warnings: list[str],
) -> LiveInstanceInfo:
    ordered = sorted(candidates, key=lambda inst: (inst.track.lower(), inst.id))
    chosen = ordered[0]
    if len(ordered) > 1:
        ids = ", ".join(f"{inst.id} ({inst.track or inst.kind})" for inst in ordered)
        warnings.append(
            f"duplicate_live_slots: multiple live {chosen.kind} instances matched {label!r} "
            f"({ids}); paired {chosen.id!r} deterministically."
        )
    return chosen


def _build_checklist(
    spec: SessionManifest,
    preset_entries: Sequence[PreparedPresetEntry],
    reza_off_bus_track_names: set[str],
) -> list[str]:
    checklist: list[str] = []
    bpm_str = _format_bpm(spec.tempo)
    ts = spec.time_signature
    if ts.numerator == 4 and ts.denominator == 4:
        checklist.append(f"Set DAW tempo to {bpm_str} BPM.")
    else:
        checklist.append(f"Set DAW tempo to {bpm_str} BPM and time signature to {ts.numerator}/{ts.denominator}.")

    reza_entries_by_track: dict[str, PreparedPresetEntry] = {}
    for entry in preset_entries:
        if entry.plugin == "vital" and entry.native_path is not None:
            checklist.append(
                f"Track '{entry.track_name}' (Vital): load 'Pazo/{entry.preset_name}.vital' ({entry.native_path})."
            )
        elif entry.plugin == "surge" and entry.native_path is not None:
            checklist.append(
                f"Track '{entry.track_name}' (Surge XT): load 'Pazo/{entry.preset_name}.fxp' ({entry.native_path})."
            )
        elif entry.plugin == "reza":
            reza_entries_by_track[entry.track_name] = entry

    for track in spec.tracks:
        if track.reza is not None and track.name in reza_off_bus_track_names:
            entry = reza_entries_by_track.get(track.name)
            if entry is not None and entry.native_path is not None:
                checklist.append(
                    f"Track '{track.name}' (Reza): load tuned kit '{entry.native_path}'."
                )
            else:
                checklist.append(
                    f"Track '{track.name}' (Reza): Reza is not on the Link bus; load kit '{track.reza.kit}' manually."
                )

    return checklist


def init_live_session(
    manifest_path: str | Path | None = None,
    *,
    manifest: SessionManifest | dict[str, Any] | None = None,
    silence_unused: bool = True,
    sync_vstpresets: bool = False,
    prepare_presets: bool = True,
    client: LiveBridgeClient | None = None,
    home: Path | None = None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    vst3_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Bootstrap an open DAW template session from `session.pazo.json` in one atomic `pazo-link push`."""
    # Step 1: Load & validate manifest
    if (manifest_path is None) == (manifest is None):
        return {
            "ok": False,
            "status": "validation_failed",
            "error": "Provide exactly one of 'manifest_path' or 'manifest'.",
            "validation_errors": ["Provide exactly one of 'manifest_path' or 'manifest'."],
        }

    try:
        if isinstance(manifest, SessionManifest):
            spec = manifest
        elif manifest is not None:
            spec = validate_manifest(manifest, validate_paths=True)
        else:
            assert manifest_path is not None
            spec = load_manifest(manifest_path, validate_paths=True)
    except ManifestValidationError as exc:
        return {
            "ok": False,
            "status": "validation_failed",
            "error": str(exc),
            "validation_errors": list(exc.errors),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "status": "validation_failed",
            "error": str(exc),
            "validation_errors": [str(exc)],
        }

    # Step 2: Discover live instances via `pazo-link list`
    bridge = client or LiveBridgeClient()
    try:
        live_instances = bridge.list_instances()
    except LinkBridgeError as exc:
        return exc.to_dict()

    live_trados = [i for i in live_instances if i.kind == "trado"]
    live_rezas = [i for i in live_instances if i.kind == "reza"]
    live_casals = [i for i in live_instances if i.kind == "casal"]

    trado_tracks = [t for t in spec.tracks if t.trado is not None]
    reza_tracks = [t for t in spec.tracks if t.reza is not None]
    casal_tracks = [t for t in spec.tracks if t.casal is not None]

    # Step 3: Deterministic pairing (§10.4) — abort cleanly before touching `live/`
    missing_roles: list[str] = []
    if len(live_trados) < len(trado_tracks):
        missing_roles.append(
            f"trado (need {len(trado_tracks)}, found {len(live_trados)})"
        )
    if len(live_casals) < len(casal_tracks):
        missing_roles.append(
            f"casal (need {len(casal_tracks)}, found {len(live_casals)})"
        )
    if missing_roles:
        return {
            "ok": False,
            "status": "missing_instances",
            "error": (
                "Required live plugin instance(s) missing from Link bus: "
                + "; ".join(missing_roles)
                + ". Open your DAW template with Trado/Casal loaded and retry."
            ),
            "missing_roles": missing_roles,
            "live_instances": [i.to_dict() for i in live_instances],
        }

    warnings: list[str] = []
    claimed_ids: set[str] = set()
    paired_plan: list[tuple[TrackSpec, LiveInstanceInfo]] = []
    reza_off_bus_track_names: set[str] = set()

    # 3a. Pair Trado
    for track in trado_tracks:
        avail = [i for i in live_trados if i.id not in claimed_ids]
        if len(live_trados) == 1 and len(trado_tracks) == 1:
            chosen = avail[0]
            live_role = canonical_role_for_name(chosen.track)
            if chosen.track.strip() and live_role is not None and live_role != "drums":
                warnings.append(
                    f"trado_track_name_mismatch: paired sole live Trado {chosen.id!r} "
                    f"(track={chosen.track!r}, role={live_role!r}) to manifest track {track.name!r}."
                )
        else:
            exact = [i for i in avail if _norm(i.track) == _norm(track.name)]
            if exact:
                chosen = _pick_deterministic(exact, label=track.name, warnings=warnings)
            else:
                by_role = [
                    i
                    for i in avail
                    if canonical_role_for_name(i.track) == "drums" or _token_matches_role(i.track, "drums")
                ]
                chosen = _pick_deterministic(by_role or avail, label=track.name, warnings=warnings)
        claimed_ids.add(chosen.id)
        paired_plan.append((track, chosen))

    # 3b. Pair Reza (optional on bus)
    for track in reza_tracks:
        avail = [i for i in live_rezas if i.id not in claimed_ids]
        if not avail:
            reza_off_bus_track_names.add(track.name)
            warnings.append(
                f"reza_not_on_bus: no live Reza instance found on Link bus for track {track.name!r}; "
                "prepared tuned .rezakit will be exported and listed in checklist."
            )
            continue

        exact = [i for i in avail if _norm(i.track) == _norm(track.name)]
        if exact:
            chosen = _pick_deterministic(exact, label=track.name, warnings=warnings)
        else:
            by_role = [
                i
                for i in avail
                if canonical_role_for_name(i.track) == "drums" or _token_matches_role(i.track, "drums")
            ]
            if by_role:
                chosen = _pick_deterministic(by_role, label=track.name, warnings=warnings)
            elif len(avail) == 1:
                chosen = avail[0]
            else:
                chosen = _pick_deterministic(avail, label=track.name, warnings=warnings)
        claimed_ids.add(chosen.id)
        paired_plan.append((track, chosen))

    # 3c. Pair Casal (strict 4-tier priority)
    unmatched_tracks: list[TrackSpec] = []
    for track in casal_tracks:
        assert track.casal is not None
        avail = [i for i in live_casals if i.id not in claimed_ids]
        target_role = canonical_role_for_name(track.role) or _norm(track.role)
        wanted_names = {_norm(track.name)}
        if track.casal.track:
            wanted_names.add(_norm(track.casal.track))

        # Tier 1: Exact track name match
        tier1 = [i for i in avail if _norm(i.track) in wanted_names and _norm(i.track) != ""]
        if tier1:
            chosen = _pick_deterministic(tier1, label=track.name, warnings=warnings)
            claimed_ids.add(chosen.id)
            paired_plan.append((track, chosen))
            continue

        # Tier 2: Canonical role match
        tier2 = [i for i in avail if canonical_role_for_name(i.track) == target_role]
        if tier2:
            chosen = _pick_deterministic(tier2, label=f"{track.name} ({target_role})", warnings=warnings)
            claimed_ids.add(chosen.id)
            paired_plan.append((track, chosen))
            continue

        # Tier 3: Token alias match
        tier3 = [i for i in avail if _token_matches_role(i.track, target_role)]
        if tier3:
            chosen = _pick_deterministic(tier3, label=f"{track.name} ({target_role})", warnings=warnings)
            claimed_ids.add(chosen.id)
            paired_plan.append((track, chosen))
            continue

        # Tier 4: Sole-instance unlabeled fallback
        if len(casal_tracks) == 1 and len(avail) == 1 and _norm(avail[0].track) == "":
            chosen = avail[0]
            warnings.append(
                f"unlabeled_casal_fallback: paired sole unlabeled live Casal {chosen.id!r} "
                f"to manifest track {track.name!r} (name your DAW tracks Drums/Bass/Chords/Arp/Lead/Pad)."
            )
            claimed_ids.add(chosen.id)
            paired_plan.append((track, chosen))
            continue

        unmatched_tracks.append(track)

    if unmatched_tracks:
        return {
            "ok": False,
            "status": "unmatched_roles",
            "error": (
                "Could not pair manifest Casal track(s) to live Casal instances: "
                + ", ".join(f"{t.name} ({t.role})" for t in unmatched_tracks)
                + ". Name your DAW template tracks Drums, Bass, Chords, Arp, Lead, Pad."
            ),
            "unmatched_tracks": [
                {
                    "name": t.name,
                    "role": t.role,
                    "casal_track": t.casal.track if t.casal else None,
                }
                for t in unmatched_tracks
            ],
            "available_instances": [i.to_dict() for i in live_casals if i.id not in claimed_ids],
            "live_instances": [i.to_dict() for i in live_instances],
            "hint": "Name your DAW template tracks Drums, Bass, Chords, Arp, Lead, Pad (or match manifest track names/roles).",
        }

    unpaired_casals = [i for i in live_casals if i.id not in claimed_ids]
    unpaired_trados = [i for i in live_trados if i.id not in claimed_ids]

    # Step 4: Build & validate every outgoing live payload before touching `live/`
    if spec.arrangement:
        arrangement_kinds = {inst.kind for _, inst in paired_plan}
        if silence_unused:
            arrangement_kinds.update(inst.kind for inst in (*unpaired_casals, *unpaired_trados))
        name_errors = validate_live_arrangement_names(
            (section.name for section in spec.arrangement), arrangement_kinds
        )
        if name_errors:
            return {
                "ok": False,
                "status": "validation_failed",
                "error": f"{name_errors[0]}. Rename the invalid arrangement sections and retry live init.",
                "validation_errors": name_errors,
            }

    validation_errors: dict[str, list[str]] = {}
    patch_queue: list[tuple[LiveInstanceInfo, dict[str, Any] | str, bool, TrackSpec | None]] = []
    built_trado_payloads: list[dict[str, Any]] = []
    built_casal_payloads: list[dict[str, Any]] = []

    for track, inst in paired_plan:
        try:
            if inst.kind == "trado":
                payload: dict[str, Any] | str = _load_trado_payload(track, spec)
                built_trado_payloads.append(payload)
            elif inst.kind == "reza":
                payload = _load_reza_payload(track, spec)
            elif inst.kind == "casal":
                assert track.casal is not None
                payload = project_casal_track_song(
                    track.casal.song,
                    track_name=track.casal.track,
                    role=track.role,
                    arrangement=spec.arrangement,
                    active=track.casal.active,
                    own_harmony=track.casal.own_harmony,
                )
                built_casal_payloads.append(payload)
            else:
                validation_errors[inst.id] = [f"Unsupported live instance kind {inst.kind!r}."]
                continue
        except (CasalValidationError, TradoValidationError, RezaValidationError) as exc:
            validation_errors[inst.id] = list(exc.errors)
            continue
        except Exception as exc:  # noqa: BLE001
            validation_errors[inst.id] = [str(exc)]
            continue

        errs = validate_live_payload(inst.kind, payload)
        if errs:
            validation_errors[inst.id] = errs
            continue
        patch_queue.append((inst, payload, False, track))

    if silence_unused and (unpaired_casals or unpaired_trados):
        ref_parts = _extract_reference_parts(spec, built_trado_payloads, built_casal_payloads)
        for inst in unpaired_casals:
            silent_casal = build_silent_casal_song(spec, parts=ref_parts)
            errs = validate_live_payload("casal", silent_casal)
            if errs:
                validation_errors[inst.id] = errs
                continue
            patch_queue.append((inst, silent_casal, True, None))

        for inst in unpaired_trados:
            silent_trado = build_silent_trado_song(spec, parts=ref_parts)
            errs = validate_live_payload("trado", silent_trado)
            if errs:
                validation_errors[inst.id] = errs
                continue
            patch_queue.append((inst, silent_trado, True, None))

    if validation_errors:
        return {
            "ok": False,
            "status": "validation_failed",
            "error": "One or more outgoing live payloads failed Pazo validation; zero patches were written.",
            "validation_errors": validation_errors,
        }

    # Step 5: Write all patch files atomically and invoke ONE `pazo-link push`
    touched_ids = [inst.id for inst, _, _, _ in patch_queue]
    inst_by_id = {inst.id: inst for inst, _, _, _ in patch_queue}
    push_gen: int | None = None
    acks: dict[str, PushAck] = {}

    if patch_queue:
        written_files: list[Path] = []
        try:
            for inst, payload, _, _ in patch_queue:
                patch_path = bridge.write_patch_file(
                    instance_id=inst.id,
                    kind=inst.kind,
                    expected_edit_rev=inst.edit_rev,
                    payload=payload,
                )
                written_files.append(patch_path)
            push_gen, acks = bridge.push(touched_ids=touched_ids)
        except LinkBridgeError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "status": "error",
                "error": f"Failed to write or push live bootstrap patches: {exc}",
            }
        finally:
            for p in written_files:
                _safe_unlink(p)

    succeeded_ids = [i for i in touched_ids if acks[i].succeeded]
    failed_ids = [i for i in touched_ids if not acks[i].succeeded]

    if failed_ids:
        conflicts = [
            {
                "id": i,
                "kind": inst_by_id[i].kind,
                "track": inst_by_id[i].track,
                "status": acks[i].status,
                "expected_edit_rev": inst_by_id[i].edit_rev,
                "current_edit_rev": acks[i].current_edit_rev,
                "message": acks[i].message,
            }
            for i in failed_ids
        ]
        if any(acks[i].status == "conflict" for i in failed_ids):
            fail_status = "partial_conflict" if succeeded_ids else "conflict"
        elif any(acks[i].status == "timeout" for i in failed_ids):
            fail_status = "timeout"
        else:
            fail_status = "error"

        return {
            "ok": False,
            "status": fail_status,
            "gen": push_gen,
            "conflicts": conflicts,
            "results": {i: acks[i].to_dict() for i in touched_ids},
            "warnings": warnings,
            "error": (
                f"Live bootstrap push did not complete cleanly ({fail_status}) for "
                f"{len(failed_ids)} instance(s); never force-overwriting user edits. "
                "Re-run init_live_session / pazo link init to retry."
            ),
        }

    # Step 6: Export prepared presets (§10.7)
    preset_entries: tuple[PreparedPresetEntry, ...] = ()
    if prepare_presets:
        prep = prepare_session_presets(
            spec,
            home=home,
            platform_name=platform_name,
            env=env,
            vst3_dirs=vst3_dirs,
            include_vstpresets=sync_vstpresets,
            include_reza_kit=True,
            include_sequencer_songs=False,
            include_sequencer_vstpresets=False,
        )
        preset_entries = prep.entries
        warnings.extend(prep.warnings)

    # Step 7: Build structured response & concise checklist
    paired_out: list[dict[str, Any]] = []
    silenced_out: list[dict[str, Any]] = []
    for inst, _, is_silent, track in patch_queue:
        ack_status = acks[inst.id].status if inst.id in acks else "applied"
        if is_silent:
            silenced_out.append(
                {
                    "id": inst.id,
                    "kind": inst.kind,
                    "live_track": inst.track,
                    "edit_status": ack_status,
                }
            )
        else:
            assert track is not None
            paired_out.append(
                {
                    "track_name": track.name,
                    "role": track.role,
                    "id": inst.id,
                    "kind": inst.kind,
                    "live_track": inst.track,
                    "edit_status": ack_status,
                }
            )

    any_queued = any(acks[i].status == "queued" for i in touched_ids)
    overall_status = "queued" if any_queued else "applied"
    preset_dicts = [e.to_dict() for e in preset_entries]
    checklist = _build_checklist(spec, preset_entries, reza_off_bus_track_names)

    return {
        "ok": True,
        "status": overall_status,
        "gen": push_gen,
        "title": spec.title,
        "bpm": int(spec.tempo) if float(spec.tempo).is_integer() else spec.tempo,
        "time_signature": f"{spec.time_signature.numerator}/{spec.time_signature.denominator}",
        "key": f"{spec.key.root} {spec.key.scale}" if spec.key is not None else None,
        "paired": paired_out,
        "silenced": silenced_out,
        "presets": preset_dicts,
        "prepared_presets": preset_dicts,
        "results": {i: acks[i].to_dict() for i in touched_ids},
        "warnings": warnings,
        "checklist": checklist,
    }
