"""Build-time variety and dynamics notes for one session (SPEC 10.11).

The builders add `variety` to their result: short notes for the agent, not for the DAW. They
flag what usually makes generated sessions sound alike or static: two synth tracks with the
same architecture, every synth track on one synth, Casal/Trado styles without real X/Y travel,
recipes that never move, stock title words, and repeats of earlier sessions found next to
this one. A note is a prompt to fix or to justify, never a build error.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .manifest import SessionManifest
from .session_history import (
    architecture_key,
    casal_summary,
    find_session_manifests,
    preset_fingerprint,
    reza_summary,
    summarize_session,
    title_words,
    trado_summary,
)

STOCK_TITLE_WORDS = frozenset(
    {
        "neon", "midnight", "pulse", "echo", "echoes", "drift", "horizon", "velvet", "nocturne", "dream",
        "dreams", "odyssey", "cosmic", "aurora", "nebula", "synth", "wave", "waves",
    }
)
CASAL_MIN_X_TRAVEL = 30.0
TRADO_MIN_X_TRAVEL = 0.3
HISTORY_SESSIONS = 12


@dataclass(frozen=True)
class VarietyNote:
    code: str
    tracks: tuple[str, ...]
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "tracks": list(self.tracks), "message": self.message}


def _synth_preset(track: Any) -> Path | None:
    if track.vital is not None:
        return Path(track.vital.preset)
    if track.surge is not None:
        return Path(track.surge.preset)
    return None


def _resolve(path: Path, base: Path | None) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() or base is None else base / p


def session_variety(manifest: SessionManifest, *, history: bool = True) -> tuple[VarietyNote, ...]:
    """Variety and dynamics notes for a validated manifest (empty when nothing stands out)."""
    base = manifest.base_dir
    notes: list[VarietyNote] = []

    # 1. Synth architectures inside the session.
    fingerprints: dict[str, dict[str, Any]] = {}
    by_arch: dict[tuple[Any, ...], list[str]] = defaultdict(list)
    by_preset: dict[Path, list[str]] = defaultdict(list)
    synths: dict[str, list[str]] = defaultdict(list)
    for track in manifest.tracks:
        preset = _synth_preset(track)
        if preset is None:
            continue
        path = _resolve(preset, base)
        synths["Vital" if track.vital is not None else "Surge XT"].append(track.name)
        by_preset[path.resolve()].append(track.name)
        fp = preset_fingerprint(path)
        if fp:
            fingerprints[track.name] = fp
            by_arch[architecture_key(fp)].append(track.name)
    for path, names in by_preset.items():
        if len(names) > 1:
            notes.append(VarietyNote("same_preset", tuple(names), f"tracks share one preset ({path.name}); give each role its own sound"))
    seen = {tuple(n) for n in by_preset.values() if len(n) > 1}
    for key, names in by_arch.items():
        if len(names) > 1 and tuple(names) not in seen:
            arch = fingerprints[names[0]]["architecture"]
            notes.append(
                VarietyNote("same_architecture", tuple(names), f"same source and filter ({arch}); change source, filter or synth so each track has its own identity")
            )
    synth_tracks = sum(len(v) for v in synths.values())
    if synth_tracks >= 3 and len(synths) == 1:
        only = next(iter(synths))
        notes.append(
            VarietyNote(
                "one_synth",
                tuple(next(iter(synths.values()))),
                f"all {synth_tracks} synth tracks use {only}; if both synths are installed, check that {only} is really the best synth for each sound",
            )
        )

    # 2. X/Y travel of embedded styles and recipes.
    casal_seen: set[tuple[Path, str]] = set()
    trado_seen: set[Path] = set()
    for track in manifest.tracks:
        if track.casal is not None:
            song = _resolve(track.casal.song, base)
            name = track.casal.track or track.name
            if (song, name) in casal_seen:
                continue
            casal_seen.add((song, name))
            summary = casal_summary(song, name)
            for line in (summary or {}).get("tracks", []):
                flat = [s["id"] for s in line["styles"] if s["weight_tiers"] < 3]
                if flat:
                    notes.append(
                        VarietyNote("flat_style", (track.name,), f"Casal style(s) {', '.join(map(str, flat))} use fewer than three gate weight tiers, so X barely changes the part")
                    )
                travel = line.get("x_travel")
                if line["recipes"] >= 3 and travel is not None and travel < CASAL_MIN_X_TRAVEL:
                    notes.append(
                        VarietyNote("static_recipes", (track.name,), f"Casal recipes move only {travel:g} in x across {line['recipes']} sections; follow the dynamics plan (at least {CASAL_MIN_X_TRAVEL:g})")
                    )
        if track.trado is not None:
            song = _resolve(track.trado.song, base)
            if song in trado_seen:
                continue
            trado_seen.add(song)
            groove = trado_summary(song)
            if groove and groove["parts"] >= 3 and groove.get("x_travel") is not None and groove["x_travel"] < TRADO_MIN_X_TRAVEL:
                notes.append(
                    VarietyNote("static_recipes", (track.name,), f"Trado recipes move only {groove['x_travel']:g} in x across the song; follow the dynamics plan (at least {TRADO_MIN_X_TRAVEL:g})")
                )

    # 3. Title.
    stock = sorted({w for w in title_words(manifest.title) if w in STOCK_TITLE_WORDS})
    if stock:
        notes.append(VarietyNote("stock_title", (), f"title uses stock word(s) {', '.join(stock)}; name the session after its own concept"))

    # 4. Earlier sessions next to this one.
    if history and base is not None:
        notes.extend(_history_notes(manifest, fingerprints, base))
    return tuple(notes)


def _history_notes(manifest: SessionManifest, fingerprints: dict[str, dict[str, Any]], base: Path) -> list[VarietyNote]:
    notes: list[VarietyNote] = []
    earlier = [
        s
        for s in (summarize_session(p) for p in find_session_manifests(base.parent, exclude=base / "session.pazo.json")[:HISTORY_SESSIONS])
        if s is not None
    ]
    if not earlier:
        return notes
    used_words: dict[str, str] = {}
    for s in earlier:
        for w in title_words(str(s.get("title") or "")):
            used_words.setdefault(w, str(s.get("title")))
    repeated = sorted(w for w in set(title_words(manifest.title)) if w in used_words)
    if repeated:
        notes.append(
            VarietyNote("repeated_title_word", (), "title repeats " + ", ".join(f"'{w}' (from '{used_words[w]}')" for w in repeated))
        )
    arch_history: dict[tuple[str, str], str] = {}
    kits: dict[str, str] = {}
    grooves: dict[str, str] = {}
    for s in earlier:
        title = str(s.get("title"))
        for tr in s.get("tracks", []):
            role = str(tr.get("role") or "").lower()
            if tr.get("architecture"):
                arch_history.setdefault((role, tr["architecture"]), title)
            kit = tr.get("kit")
            if isinstance(kit, dict):
                for k in (kit.get("path"), f"name:{kit.get('kit')}"):
                    if k:
                        kits.setdefault(str(k), title)
            groove = tr.get("groove")
            if isinstance(groove, dict):
                if groove.get("path"):
                    grooves.setdefault(str(groove["path"]), title)
                for st in groove.get("styles", []):
                    if st.get("name"):
                        grooves.setdefault(f"style:{st['name']}", title)
    for track in manifest.tracks:
        fp = fingerprints.get(track.name)
        role = (track.role or "").lower()
        if fp and (role, fp["architecture"]) in arch_history:
            notes.append(
                VarietyNote("repeated_architecture", (track.name,), f"same {role} architecture as '{arch_history[(role, fp['architecture'])]}' ({fp['architecture']})")
            )
        if track.reza is not None:
            kit = reza_summary(_resolve(track.reza.kit, base))
            if kit:
                hit = next((kits[k] for k in (kit["path"], f"name:{kit['kit']}") if k in kits), None)
                if hit:
                    notes.append(VarietyNote("repeated_kit", (track.name,), f"Reza kit '{kit['kit']}' was used in '{hit}'"))
        if track.trado is not None:
            groove = trado_summary(_resolve(track.trado.song, base))
            if groove:
                if groove["path"] in grooves:
                    notes.append(VarietyNote("repeated_groove", (track.name,), f"Trado song {groove['file']} was used in '{grooves[groove['path']]}'"))
                else:
                    for st in groove.get("styles", []):
                        key = f"style:{st.get('name')}"
                        if st.get("name") and key in grooves:
                            notes.append(VarietyNote("repeated_groove", (track.name,), f"Trado style '{st['name']}' was used in '{grooves[key]}'"))
    return notes
