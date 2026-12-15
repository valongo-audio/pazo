"""Differential and fuzz test: Pazo's style validators against the real `pazo-midi info --style`.

Trado and Casal accept a style when their own parser does. A style Pazo calls fine and the plugin rejects is a
false positive: the musician is told to load a file that Trado refuses. This runs

* every factory style of Trado (`pazo validate`, `pazo-midi info --style --plugin trado`) and Casal (`pazo-midi` only:
  Pazo has no validator for a standalone Casal style);
* ~130 deterministic mutations of valid styles (fixed seed) around the edges the plugin checks: `hat`/`hat_open` choke
  clashes swept over the XY pad, gaps in the coverage of `anchor`, unknown pieces and roles, invalid ASCII patterns,
  inconsistent bar counts, missing fields and size limits;

through both validators and asserts no false positive. It needs the real `pazo-midi` (`PAZO_MIDI_BIN`) and the
casal-trado checkout beside this repository (or `PAZO_CASAL_TRADO_DIR`); without them it skips.
"""

from __future__ import annotations

import copy
import json
import os
import random
from pathlib import Path
from typing import Any, Callable

import pytest
from conftest import record_stat

from pazo.builders.trado_state import validate_trado_style
from pazo.cli import detect_and_validate_asset_with_warnings
from pazo.native_check import check_style_natively

SEED = 20261215
MAX_STYLE_BYTES = 256 * 1024  # the plugin's own limit for a user style file

CASAL_TRADO = Path(os.environ.get("PAZO_CASAL_TRADO_DIR") or Path(__file__).resolve().parents[2] / "casal-trado")


def _factory(pattern: str) -> list[Path]:
    return sorted(CASAL_TRADO.glob(pattern))


# --- the base styles the mutations start from ---------------------------------------------------------

BASE: dict[str, Any] = {
    "schema": 1,
    "type": "style",
    "id": "diff-base",
    "name": "Differential base",
    "start": {"x": 0.3, "y": 0.4, "pieces": ["kick", "snare", "hihat", "ride"]},
    "choke": [["hat", "hat_open"]],
    "anchor": [
        {"id": "low", "x": [0, 0.5], "pattern": {"kick": "|O--- ---- O--- ----|", "snare": "|---- O--- ---- O---|"}},
        {"id": "high", "x": [0.5, 1], "pattern": {"kick": "|O--- ---- O-o- ----|", "snare": "|---- O--- ---- O---|"}},
    ],
    "roles": {
        "hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"}],
        "ride": [{"x": [0, 1], "y": [0.66, 1], "pattern": "|X--- x--- X--- x---|"}],
    },
}


def _style(**changes: Any) -> dict[str, Any]:
    style = copy.deepcopy(BASE)
    style.update(changes)
    return style


def _clash(x: float, y: float, step: int) -> dict[str, Any]:
    """`hat` plays every other step everywhere; `hat_open` adds `step` on a pad window around (x, y): a choke clash there."""
    pattern = ["-"] * 16
    pattern[step] = "x"
    text = "|" + " ".join("".join(pattern[i:i + 4]) for i in range(0, 16, 4)) + "|"
    lo_x, hi_x = max(0.0, x - 0.05), min(1.0, x + 0.05)
    lo_y, hi_y = max(0.0, y - 0.05), min(1.0, y + 0.05)
    style = _style(id=f"clash-{x:.2f}-{y:.2f}-{step}".replace(".", "p"))
    style["roles"]["hat_open"] = [{"x": [lo_x, hi_x], "y": [lo_y, hi_y], "pattern": text}]
    return style


def _mutations() -> list[tuple[str, dict[str, Any]]]:
    """(name, style) pairs, always the same: a fixed seed and no clock."""
    out: list[tuple[str, dict[str, Any]]] = []

    # 1. hat / hat_open choke clashes over the XY pad: the same step (0, where `hat` plays) and one `hat` does not play (1).
    for x in (0.05, 0.25, 0.5, 0.7, 0.9):
        for y in (0.1, 0.45, 0.8):
            out.append((f"choke-clash-x{x}-y{y}", _clash(x, y, 0)))
    for x in (0.2, 0.7):
        out.append((f"choke-offgrid-x{x}", _clash(x, 0.5, 1)))
    for x, y in ((0.7, 0.6), (0.0, 0.0), (1.0, 1.0)):
        style = _clash(x, y, 0)
        style.pop("choke")  # no choke group: the plugin has nothing to refuse
        out.append((f"choke-none-x{x}-y{y}", style))

    # 2. holes in the coverage of `anchor`.
    for first in (0.05, 0.1, 0.25):
        style = _style()
        style["anchor"][0]["x"] = [first, 0.5]
        out.append((f"anchor-start-{first}", style))
    for last in (0.9, 0.95, 0.99):
        style = _style()
        style["anchor"][1]["x"] = [0.5, last]
        out.append((f"anchor-end-{last}", style))
    for gap in (0.45, 0.4):
        style = _style()
        style["anchor"][0]["x"] = [0, gap]
        out.append((f"anchor-hole-{gap}", style))
    style = _style()
    style["anchor"][1]["x"] = [0.4, 1]
    out.append(("anchor-overlap", style))
    style = _style()
    style["anchor"][0]["x"] = [0.5, 0]
    out.append(("anchor-reversed-range", style))
    style = _style()
    style["anchor"] = style["anchor"][:1]
    style["anchor"][0]["x"] = [0, 1]
    out.append(("anchor-single-full", style))

    # 3. unknown pieces and roles.
    for piece in ("cowbell", "Kick", "", 7, None):
        style = _style()
        style["start"]["pieces"] = ["kick", piece]
        out.append((f"piece-{piece!r}", style))
    for role in ("banjo", "hat_closed", "snare_ghost2"):
        style = _style()
        style["roles"][role] = [{"x": [0, 1], "pattern": "|x--- ---- ---- ----|"}]
        out.append((f"role-{role}", style))
    style = _style()
    style["anchor"][0]["pattern"]["theremin"] = "|O--- ---- ---- ----|"
    style["anchor"][1]["pattern"]["theremin"] = "|O--- ---- ---- ----|"
    out.append(("anchor-role-unknown", style))
    style = _style()
    style["choke"] = [["hat", "banjo"]]
    out.append(("choke-unknown-role", style))

    # 4. invalid ASCII patterns.
    for label, text in (
        ("short-bar", "|O--- ---- O---|"),
        ("long-bar", "|O--- ---- O--- ----- |"),
        ("bad-char", "|O--- ---Z O--- ----|"),
        ("no-bars", "O--- ---- O--- ----"),
        ("one-pipe", "|O--- ---- O--- ----"),
        ("empty", ""),
        ("only-pipes", "||"),
        ("three-bars", "|O--- ---- O--- ----|O--- ---- O--- ----|O--- ---- O--- ----|"),
        ("empty-bar", "|O--- ---- O--- ----||"),
        ("unicode", "|O--- ---- O--- ---é|"),
        ("number", 7),
    ):
        style = _style()
        style["anchor"][0]["pattern"]["kick"] = text
        style["anchor"][0]["pattern"]["snare"] = text
        out.append((f"pattern-anchor-{label}", style))
        style = _style()
        style["roles"]["hat"][0]["pattern"] = text
        out.append((f"pattern-role-{label}", style))

    # 5. inconsistent lengths and bars.
    style = _style()
    style["anchor"][0]["pattern"]["kick"] = "|O--- ---- O--- ----|O--- ---- O--- ----|"
    out.append(("bars-anchor-mixed", style))
    style = _style()
    style["anchor"][0]["pattern"] = {"kick": "|O--- ---- O--- ----|O--- ---- O--- ----|", "snare": "|---- O--- ---- O---|---- O--- ---- O---|"}
    out.append(("bars-anchor-two-consistent", style))
    style = _style()
    style["roles"]["hat"][0]["pattern"] = "|x-x- x-x- x-x- x-x-|x-x- x-x- x-x- x-x-|"
    out.append(("bars-role-two", style))
    style = _style()
    style["fills"] = {"beat": [{"id": "f", "x": [0, 1], "pattern": {"snare": "|o-oO|o-oO|"}}]}
    out.append(("fills-beat-two-segments", style))
    style = _style()
    style["fills"] = {"beat": [{"id": "f", "x": [0, 1], "pattern": {"snare": "|o-oO|"}}],
                      "half": [{"id": "h", "x": [0, 1], "pattern": {"snare": "|o-oO o-oO|"}}],
                      "bar": [{"id": "b", "x": [0, 1], "pattern": {"snare": "|o-oO o-oO o-oO o-oO|"}}]}
    out.append(("fills-valid", style))
    style = _style()
    style["fills"] = {"beat": [{"id": "f", "x": [0, 1], "pattern": {"snare": "|o-o|"}}]}
    out.append(("fills-beat-short", style))
    style = _style()
    style["fills"] = {"half": "nope"}
    out.append(("fills-half-not-list", style))

    # 6. missing or mistyped fields.
    for key in ("schema", "type", "id", "name", "start", "anchor", "roles", "choke"):
        style = _style()
        del style[key]
        out.append((f"missing-{key}", style))
    for where, edit in (
        ("start.x", lambda s: s["start"].pop("x")),
        ("start.y", lambda s: s["start"].pop("y")),
        ("start.pieces", lambda s: s["start"].pop("pieces")),
        ("anchor.pattern", lambda s: s["anchor"][0].pop("pattern")),
        ("anchor.x", lambda s: s["anchor"][0].pop("x")),
        ("anchor.id", lambda s: s["anchor"][0].pop("id")),
        ("role.x", lambda s: s["roles"]["hat"][0].pop("x")),
        ("role.pattern", lambda s: s["roles"]["hat"][0].pop("pattern")),
    ):
        style = _style()
        edit(style)
        out.append((f"missing-{where}", style))
    for label, edit in (
        ("schema-3", lambda s: s.update(schema=3)),
        ("schema-str", lambda s: s.update(schema="1")),
        ("type-song", lambda s: s.update(type="song")),
        ("id-empty", lambda s: s.update(id="")),
        ("id-spaces", lambda s: s.update(id="has space")),
        ("id-upper", lambda s: s.update(id="UPPER")),
        ("id-long", lambda s: s.update(id="a" * 200)),
        ("name-number", lambda s: s.update(name=5)),
        ("start-x-high", lambda s: s["start"].update(x=1.5)),
        ("start-y-negative", lambda s: s["start"].update(y=-0.1)),
        ("start-x-str", lambda s: s["start"].update(x="0.3")),
        ("start-pieces-empty", lambda s: s["start"].update(pieces=[])),
        ("anchor-not-list", lambda s: s.update(anchor={})),
        ("anchor-empty", lambda s: s.update(anchor=[])),
        ("roles-not-object", lambda s: s.update(roles=[])),
        ("role-y-out-of-range", lambda s: s["roles"]["hat"][0].update(y=[0, 1.5])),
        ("role-x-str", lambda s: s["roles"]["hat"][0].update(x=["a", "b"])),
        ("choke-not-list", lambda s: s.update(choke="hat")),
        ("choke-single", lambda s: s.update(choke=[["hat"]])),
        ("feel-not-object", lambda s: s.update(feel=3)),
        ("flam-bad", lambda s: s.update(flam="much")),
        ("chance-bad", lambda s: s.update(chance=[1, 2])),
        ("dynamics-bad", lambda s: s.update(dynamics="loud")),
        ("suggested-bad", lambda s: s.update(suggested=[])),
    ):
        style = _style()
        edit(style)
        out.append((f"field-{label}", style))

    # 7. size limits.
    huge = _style()
    huge["description"] = "x" * (MAX_STYLE_BYTES + 1024)
    out.append(("size-over-limit", huge))
    near = _style()
    near["description"] = "x" * (MAX_STYLE_BYTES - 4096)
    out.append(("size-near-limit", near))
    many = _style()
    many["anchor"] = [
        {"id": f"l{i}", "x": [i / 100, (i + 1) / 100], "pattern": {"kick": "|O--- ---- O--- ----|", "snare": "|---- O--- ---- O---|"}}
        for i in range(100)
    ]
    out.append(("size-100-anchor-levels", many))
    layers = _style()
    layers["roles"]["hat"] = [
        {"x": [i / 200, (i + 1) / 200], "y": [0, 1], "pattern": "|x-x- x-x- x-x- x-x-|"} for i in range(200)
    ]
    out.append(("size-200-role-layers", layers))
    deep = _style()
    deep["tags"] = ["t"] * 5000
    out.append(("size-5000-tags", deep))

    # 8. random walks: a few simple mutators chained over the base, seeded.
    rng = random.Random(SEED)
    walk: list[Callable[[dict[str, Any], random.Random], None]] = [
        lambda s, r: s["anchor"][0].update(x=[round(r.choice((0, 0.02, 0.05, 0.1, 0.3)), 2), 0.5]),
        lambda s, r: s["anchor"][1].update(x=[round(r.choice((0.45, 0.5, 0.55, 0.6)), 2), round(r.choice((0.9, 0.97, 1)), 2)]),
        lambda s, r: s["roles"].setdefault("hat_open", []).append(
            {"x": [round(r.random() * 0.5, 2), round(0.5 + r.random() * 0.5, 2)],
             "y": [round(r.random() * 0.5, 2), round(0.5 + r.random() * 0.5, 2)],
             "pattern": "|" + " ".join("".join(r.choice("-x") for _ in range(4)) for _ in range(4)) + "|"}),
        lambda s, r: s["roles"]["hat"][0].update(pattern="|" + " ".join("".join(r.choice("-xX") for _ in range(4)) for _ in range(4)) + "|"),
        lambda s, r: s["start"].update(pieces=r.sample(["kick", "snare", "hihat", "ride", "crash", "toms", "bogus"], r.randint(1, 4))),
        lambda s, r: s["anchor"][0]["pattern"].update(kick="".join(r.choice("|O-xo") for _ in range(r.randint(2, 24)))),
        lambda s, r: s.update(choke=r.choice(([["hat", "hat_open"]], [], [["hat", "hat_open"], ["kick", "snare"]]))),
    ]
    for n in range(40):
        style = _style(id=f"walk-{n}")
        steps = rng.sample(range(len(walk)), rng.randint(1, 3))
        for index in steps:
            walk[index](style, rng)
        out.append((f"walk-{n:02d}-{'-'.join(map(str, steps))}", style))

    # 9. the same mutators over real factory styles, when the checkout is there.
    factory = _factory("styles/*/*.json")
    if factory:
        for n in range(12):
            source = json.loads(rng.choice(factory).read_text(encoding="utf-8"))
            source["id"] = f"factory-walk-{n}"
            for index in rng.sample(range(len(walk)), rng.randint(1, 2)):
                try:
                    walk[index](source, rng)
                except (KeyError, IndexError, TypeError):
                    continue
            out.append((f"factory-walk-{n:02d}", source))
    return out


MUTATIONS = _mutations()


def test_the_corpus_is_deterministic_and_big_enough():
    assert len(MUTATIONS) >= 120
    assert len({name for name, _ in MUTATIONS}) == len(MUTATIONS)
    again = _mutations()
    assert [json.dumps(s, sort_keys=True) for _, s in again] == [json.dumps(s, sort_keys=True) for _, s in MUTATIONS]


# --- the verdicts --------------------------------------------------------------------------------------


def _write(tmp_path: Path, name: str, style: dict[str, Any]) -> Path:
    path = tmp_path / f"{name}.style"
    path.write_text(json.dumps(style), encoding="utf-8")
    return path


def _python_verdict(path: Path) -> bool:
    """The Python validator on its own (no pazo-midi): what Pazo knows without the plugin."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return not validate_trado_style(data)


def _native_verdict(path: Path) -> str:
    check = check_style_natively(path, "trado")
    assert check.status in ("passed", "rejected"), f"pazo-midi crashed or misbehaved on {path.name}: {check}"
    return check.status


def test_every_factory_style_of_trado_passes_pazo_and_trado(real_helpers):
    styles = _factory("styles/*/*.json")
    if not styles:
        pytest.skip(f"no casal-trado checkout at {CASAL_TRADO}")
    regressions: list[str] = []
    for path in styles:
        kind, errors, warnings = detect_and_validate_asset_with_warnings(path)
        native = check_style_natively(path, "trado")
        if kind != "trado-style" or errors or native.status != "passed":
            regressions.append(f"{path.name}: pazo {kind} {errors}; pazo-midi {native}")
        assert not any("not checked" in w.lower() for w in warnings), f"{path.name}: the plugin check did not run: {warnings}"
    record_stat("differential.factory.trado", {"styles": len(styles), "regressions": len(regressions)})
    assert regressions == []
    assert len(styles) >= 80


def test_every_factory_style_of_casal_passes_pazo_midi(real_helpers):
    styles = _factory("casal/data/styles/*/*.json")
    if not styles:
        pytest.skip(f"no casal-trado checkout at {CASAL_TRADO}")
    regressions = []
    for path in styles:
        check = check_style_natively(path, "casal")
        if check.status != "passed":
            regressions.append(f"{path.name}: {check}")
    record_stat("differential.factory.casal", {"styles": len(styles), "regressions": len(regressions)})
    assert regressions == []
    assert len(styles) >= 100


def test_pazo_never_accepts_a_style_the_plugin_rejects(real_helpers, tmp_path):
    """The gate: over the whole corpus, no style is OK for `pazo validate` while `pazo-midi` rejects it."""
    rows: list[dict[str, Any]] = []
    false_positives: list[str] = []
    python_only_gaps: list[str] = []
    for name, style in MUTATIONS:
        path = _write(tmp_path, name, style)
        python_ok = _python_verdict(path)
        native = _native_verdict(path)
        kind, errors, _ = detect_and_validate_asset_with_warnings(path)
        pazo_ok = kind == "trado-style" and not errors
        rows.append({"name": name, "python_ok": python_ok, "native": native, "pazo_ok": pazo_ok})
        if pazo_ok and native == "rejected":
            false_positives.append(name)
        if python_ok and native == "rejected":
            python_only_gaps.append(name)
    summary = {
        "mutations": len(rows),
        "native_accepts": sum(r["native"] == "passed" for r in rows),
        "native_rejects": sum(r["native"] == "rejected" for r in rows),
        "pazo_accepts": sum(r["pazo_ok"] for r in rows),
        "python_only_accepts": sum(r["python_ok"] for r in rows),
        "false_positives": len(false_positives),
        "python_validator_alone_lets_through": sorted(python_only_gaps),
    }
    record_stat("differential.mutations", summary)
    assert len(rows) >= 120
    assert false_positives == [], f"Pazo OK, pazo-midi rejects: {false_positives}"
    # The corpus must exercise both sides, or it proves nothing.
    assert summary["native_accepts"] >= 10 and summary["native_rejects"] >= 40


def test_without_pazo_midi_a_style_the_plugin_would_reject_is_never_a_silent_ok(real_helpers, tmp_path, monkeypatch):
    """The Python validator alone is more permissive than Trado's parser (the summary above counts how much). So when
    the plugin cannot be asked, Pazo must say it did not check: a clean OK without a warning would be a false positive."""
    rejected = [n for n, st in MUTATIONS if _python_verdict(_write(tmp_path, n, st)) and _native_verdict(_write(tmp_path, n, st)) == "rejected"]
    assert rejected, "the corpus has no style that only the plugin rejects"
    monkeypatch.setenv("PAZO_MIDI_BIN", str(tmp_path / "nowhere" / "pazo-midi"))
    silent = []
    for name in rejected:
        kind, errors, warnings = detect_and_validate_asset_with_warnings(tmp_path / f"{name}.style")
        if kind == "trado-style" and not errors and not any("Not checked" in w for w in warnings):
            silent.append(name)
    record_stat("differential.python_alone", {"plugin_only_rejections": len(rejected), "silent_ok_without_helper": len(silent)})
    assert silent == []


def test_the_choke_and_anchor_edges_of_evidence_2_are_in_the_corpus(real_helpers, tmp_path):
    """Pin the two cases of the field report: the hat clash and an anchor that starts at 0.1."""
    by_name = dict(MUTATIONS)
    clash = _write(tmp_path, "clash", by_name["choke-clash-x0.7-y0.45"])
    gap = _write(tmp_path, "gap", by_name["anchor-start-0.1"])
    for path in (clash, gap):
        assert _native_verdict(path) == "rejected"
        kind, errors, _ = detect_and_validate_asset_with_warnings(path)
        assert kind == "trado-style" and errors and errors[0].startswith("Trado rejects this style")
