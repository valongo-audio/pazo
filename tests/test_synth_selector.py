"""Selection uses installed, usable candidates and preserves explicit constraints."""
from __future__ import annotations

import asyncio
from pathlib import Path

from pazo.arturia_catalog import ArturiaCatalog
from pazo.mcp_server import create_mcp_server, tool_select_synth
from pazo.synth_selector import _detect_vital_surge, select_synth


def catalog(instruments=(), presets=()):
    return ArturiaCatalog(list(instruments), list(presets), None)


def choose(**kwargs):
    return select_synth(
        home=Path("/nonexistent"),
        available_synths=["vital", "surge"],
        arturia_catalog=catalog(),
        vital_presets=[],
        surge_presets=[],
        **kwargs,
    )


def test_selection_and_preferences():
    result = choose(role="bass", sound="reese neuro growl", daw="bitwig")
    assert result["ok"] and result["selected"]["synth"] == "Vital"
    assert result["selected"]["score_breakdown"]["sound_fit"] > 0
    assert choose(role="bass", preference="surge")["selected"]["synth"] == "Surge XT"
    assert not choose(role="bass", preference="not installed")["ok"]
    assert choose(role="bass", exclude=["vital"])["selected"]["synth"] == "Surge XT"


def test_catalog_only_never_falls_back_to_authoring():
    result = select_synth(
        role="bass",
        strategy="catalog",
        available_synths=["vital"],
        arturia_catalog=catalog(),
        vital_presets=[{"name": "Pad", "role": "pad", "type": "pad"}],
        surge_presets=[],
    )
    assert not result["ok"] and result["selected"] is None
    assert any("catalog" in item["reason"].lower() for item in result["filtered_out"])


def test_arturia_availability_and_daw():
    inst = {"name": "Acid V", "authoring_supported": True}
    art = catalog([inst], [{"name": "Acid", "instrument": "Acid V", "type": "Bass", "id": 1}])
    args = dict(role="bass", sound="acid", available_synths=[], arturia_catalog=art, vital_presets=[], surge_presets=[])
    bitwig_res = select_synth(daw="bitwig", **args)
    assert bitwig_res["ok"] and bitwig_res["selected"]["license_status"] == "unchecked"
    assert bitwig_res["selected"]["daw_delivery"]["synth_profile"] == "arturia"
    live_res = select_synth(daw="live", **args)
    assert live_res["ok"] and live_res["selected"]["daw_delivery"]["synth_profile"] == "arturia"
    reaper_res = select_synth(daw="reaper", **args)
    assert reaper_res["ok"] and reaper_res["selected"]["daw_delivery"]["synth_profile"] == "arturia"
    assert not select_synth(daw="morningdaw", **args)["ok"]
    assert not select_synth(daw="unknown", **args)["ok"]


def test_plugin_format_matches_project_destination(monkeypatch, tmp_path):
    clap = tmp_path / "Vital.clap"
    vst3 = tmp_path / "Surge XT.vst3"
    clap.touch()
    vst3.touch()
    monkeypatch.setattr(
        "pazo.synth_selector.get_plugin_checks",
        lambda *args, **kwargs: [("Vital CLAP", [clap]), ("Surge XT VST3", [vst3])],
    )
    assert _detect_vital_surge(tmp_path, None, "bitwig") == ["vital"]
    assert _detect_vital_surge(tmp_path, None, "reaper") == ["surge"]
    assert _detect_vital_surge(tmp_path, None, "morningdaw") == ["surge"]
    assert _detect_vital_surge(tmp_path, None, "standalone") == ["vital", "surge"]
    assert _detect_vital_surge(tmp_path, None, "unknown") == []


def test_no_brief_requests_direction():
    res = choose()
    assert res["ok"] and res["needs_user_choice"]
    assert len(res["clarification_options"]) == 2


def test_bilingual_spanish_briefs_and_generic_instrument_words():
    instruments = [
        {"name": "KORG MS-20 V", "authoring_supported": True},
        {"name": "Acid V", "authoring_supported": True},
        {"name": "Stage-73 V2", "authoring_supported": False},
        {"name": "Piano V3", "authoring_supported": False},
        {"name": "B-3 V2", "authoring_supported": False},
    ]
    presets = [
        {"name": "Bad Boy", "instrument": "KORG MS-20 V", "type": "Bass", "characteristics": ["Aggressive", "Dirty"], "origin": "factory", "id": 10},
        {"name": "Classic 303", "instrument": "Acid V", "type": "Bass", "characteristics": ["Acid"], "origin": "factory", "id": 11},
        {"name": "Neo Soul Tine", "instrument": "Stage-73 V2", "type": "Electric Piano", "characteristics": ["Warm", "Electric"], "origin": "factory", "id": 12},
        {"name": "Concert Grand", "instrument": "Piano V3", "type": "Piano", "characteristics": ["Acoustic", "Warm"], "origin": "factory", "id": 13},
        {"name": "Dub Rotary", "instrument": "B-3 V2", "type": "Organ", "characteristics": ["Warm", "Vintage"], "origin": "factory", "id": 14},
    ]
    art = catalog(instruments, presets)
    base = dict(home=Path("/nonexistent"), daw="bitwig", available_synths=["vital", "surge"], arturia_catalog=art, vital_presets=[], surge_presets=[])

    ms20 = select_synth(role="bajo", sound="agresivo industrial sucio", genre="techno", **base)
    assert ms20["ok"] and ms20["selected"]["synth"] == "KORG MS-20 V"

    # Generic word "piano" must NOT let Piano V3 steal a Rhodes electric piano request from Stage-73 V2.
    rhodes = select_synth(role="acordes", sound="rhodes electric piano calido neo-soul", genre="jazz", **base)
    assert rhodes["ok"] and rhodes["selected"]["synth"] == "Stage-73 V2"
    assert rhodes["selected"]["recommended_approach"] == "catalog"

    organ = select_synth(role="acordes", sound="organo drawbar rotary dub", genre="dub", **base)
    assert organ["ok"] and organ["selected"]["synth"] == "B-3 V2"


def test_author_strategy_filters_catalog_only_arturia():
    instruments = [
        {"name": "Pigments", "authoring_supported": False},
        {"name": "CS-80 V4", "authoring_supported": True},
    ]
    presets = [
        {"name": "Evolving Shimmer", "instrument": "Pigments", "type": "Pad", "characteristics": ["Evolving", "Cinematic"], "origin": "factory", "id": 20},
    ]
    res = select_synth(
        role="pad",
        sound="evolving cinematic granular texture",
        daw="bitwig",
        strategy="author",
        available_synths=["vital", "surge"],
        arturia_catalog=catalog(instruments, presets),
        vital_presets=[],
        surge_presets=[],
    )
    assert res["ok"]
    assert all(c["authoring_supported"] for c in res["candidates"])
    assert any(item["synth"] == "Pigments" for item in res["filtered_out"])


def test_recent_synths_penalizes_repetition():
    first = choose(role="arpeggio", sound="karplus plucked harp string", daw="bitwig")
    assert first["selected"]["synth"] == "Surge XT"

    second = choose(role="bass", sound="acid squelch", daw="reaper", recent_synths=["Vital"])
    assert second["selected"]["synth"] == "Surge XT"
    vital_cand = next(c for c in second["candidates"] if c["synth"] == "Vital")
    assert vital_cand["score_breakdown"]["diversity_adjustment"] < 0


def test_close_tie_sets_needs_user_choice_with_options():
    instruments = [
        {"name": "Jun-6 V", "authoring_supported": True},
        {"name": "Jup-8 V4", "authoring_supported": True},
    ]
    res = select_synth(
        role="chords",
        sound="warm lush 80s synthwave chords",
        daw="bitwig",
        available_synths=["vital", "surge"],
        arturia_catalog=catalog(instruments, []),
        vital_presets=[],
        surge_presets=[],
    )
    assert res["ok"] and res["needs_user_choice"]
    assert len(res["clarification_options"]) >= 2
    assert "(recommended)" in res["clarification_options"][0]["label"]


def test_mcp_registers_single_select_synth_tool():
    full = create_mcp_server("full")
    names = [t.name for t in asyncio.run(full.list_tools())]
    assert names.count("select_synth") == 1
    bad = tool_select_synth(daw="unknown")
    assert not bad["ok"]
