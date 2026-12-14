"""Unit tests for PZ.LIVE.1: cross-platform VST3 preset paths, moduleinfo.json, and prepared presets."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from synth_sketch import surge_sketch, vital_sketch
from pazo.builders.reza_state import MASTER_PARAM_SPECS, VOICE_PARAM_SPECS, compute_macro_tune_for_key
from pazo.dawproject import build_dawproject
from pazo.manifest import validate_manifest
from pazo.paths import (
    installed_product_paths,
    vst3_search_dirs,
    vst3_user_presets_dir,
)
from pazo.presets import (
    find_vst3_moduleinfo,
    prepare_session_presets,
    prepared_preset_stem,
    read_vst3_moduleinfo,
)
from pazo.state_packers import (
    CASAL_VST3_ID,
    REZA_VST3_ID,
    SURGE_XT_VST3_ID,
    TRADO_VST3_ID,
    VITAL_VST3_ID,
    unpack_surge_fxp_full,
    unpack_vst3_preset,
)
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset


def _sample_trado_song() -> dict:
    return {
        "schema": 1,
        "type": "song",
        "name": "Prep Groove",
        "bpm": 124,
        "energy": 3,
        "tags": ["house"],
        "parts": [
            {
                "name": "Intro",
                "length": 16,
                "bars": 4,
                "rows": [
                    {"instrument": "kick", "steps": "1000100010001000"},
                ],
            },
            {
                "name": "Main",
                "length": 16,
                "bars": 8,
                "rows": [
                    {"instrument": "kick", "steps": "1000100010001000"},
                    {"instrument": "hat", "steps": "0010001000100010"},
                ],
            },
        ],
    }


def _sample_casal_song() -> dict:
    return {
        "format": "casal-song",
        "version": 1,
        "id": "prep-song",
        "name": "Prep Song",
        "bpm": 124,
        "key": {"root": "F#", "scale": "Natural minor"},
        "parts": [
            {"name": "Intro", "bars": 4},
            {"name": "Main", "bars": 8},
        ],
        "tracks": [
            {
                "name": "Bass",
                "patterns": [
                    {
                        "name": "Intro",
                        "rate": "1/16",
                        "voice": {"mode": "mono"},
                        "lanes": {
                            "gate": {"length": 16, "steps": [1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]},
                            "pitchA": {"length": 16, "steps": [0] * 16},
                        },
                    },
                    {
                        "name": "Main",
                        "rate": "1/16",
                        "voice": {"mode": "mono"},
                        "lanes": {
                            "gate": {"length": 16, "steps": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]},
                            "pitchA": {"length": 16, "steps": [0] * 16},
                        },
                    },
                ],
            }
        ],
    }


def _sample_reza_kit_xml() -> str:
    master_attrs = " ".join(f'{k}="{0 if lo <= 0 <= hi else lo}"' for k, lo, hi in MASTER_PARAM_SPECS)
    voice_attrs = " ".join(f'{k}="{0 if lo <= 0 <= hi else lo}"' for k, lo, hi in VOICE_PARAM_SPECS)
    notes = (36, 35, 38, 40, 37, 39, 42, 46, 70, 45, 47, 48, 63, 56, 49, 51)
    lines = [
        '<REZA version="16">',
        '  <GLOBAL midiChannel="0" kitName="Prep Kit" ccvoice="0"/>',
        f"  <MASTER {master_attrs}/>",
    ]
    for idx, note in enumerate(notes):
        lines.append(
            f'  <VOICE index="{idx}" midiNote="{note}" chokeGroup="0" outputBus="0" samplePath="" {voice_attrs}/>'
        )
    lines.append("</REZA>\n")
    return "\n".join(lines)


def _write_juce8_moduleinfo(bundle_dir: Path, *, vendor: str, name: str, cid: str) -> Path:
    """Write a realistic JUCE 8 moduleinfo.json with trailing commas."""
    mi = bundle_dir / "Contents/Resources/moduleinfo.json"
    mi.parent.mkdir(parents=True, exist_ok=True)
    # Intentionally includes JUCE 8 trailing commas to verify relaxed JSON parsing.
    mi.write_text(
        f"""{{
  "Name": "{name}",
  "Version": "1.0.0",
  "Factory Info": {{
    "Vendor": "{vendor}",
    "URL": "",
    "Flags": {{
      "Unicode": true,
    }},
  }},
  "Classes": [
    {{
      "CID": "{cid}",
      "Category": "Audio Module Class",
      "Name": "{name}",
      "Vendor": "{vendor}",
      "Sub Categories": [
        "Fx",
      ],
    }},
    {{
      "CID": "ABCDEF011234ABCD566C6E675472646F",
      "Category": "Component Controller Class",
      "Name": "{name}",
      "Vendor": "{vendor}",
    }},
  ],
}}
""",
        encoding="utf-8",
    )
    return mi


def _build_full_session_manifest(work: Path, *, title: str = "Salt: Marsh/1", vital_comment: str = "Warm synth") -> object:
    trado_path = work / "drums.song"
    trado_path.write_text(json.dumps(_sample_trado_song()), encoding="utf-8")

    casal_path = work / "bass.casalsong"
    casal_path.write_text(json.dumps(_sample_casal_song()), encoding="utf-8")

    reza_path = work / "kit.rezakit"
    reza_path.write_text(_sample_reza_kit_xml(), encoding="utf-8")

    vital_path = work / "keys.vital"
    sketch_v = vital_sketch("chords")
    sketch_v["comments"] = vital_comment
    create_vital_preset(vital_path, "Glass Keys", "chords", **sketch_v)

    surge_path = work / "bass.fxp"
    sketch_s = surge_sketch("bass")
    sketch_s["params"] = {**sketch_s["params"], "osc1_type": "wavetable"}
    sketch_s["wavetables"] = {1: {"name": "PrepWT", "frames": [{"shape": "saw"}, {"shape": "square"}]}}
    create_surge_preset(surge_path, "Prep Bass", "bass", **sketch_s)

    return validate_manifest(
        {
            "title": title,
            "tempo": 124,
            "daw": "cubase",
            "key": {"root": "F#", "scale": "Natural minor"},
            "arrangement": [
                {"name": "Main", "bars": 8},
                {"name": "Intro", "bars": 4},
            ],
            "tracks": [
                {
                    "name": "Drums",
                    "role": "drums",
                    "trado": {"song": str(trado_path), "song_mode": True},
                    "reza": {"kit": str(reza_path), "tune_scope": "tonal"},
                },
                {
                    "name": "Bass",
                    "role": "bass",
                    "casal": {"song": str(casal_path), "track": "Bass", "song_mode": True, "synth_profile": "surge-xt"},
                    "surge": {"preset": str(surge_path)},
                },
                {
                    "name": "Keys",
                    "role": "chords",
                    "vital": {"preset": str(vital_path)},
                },
            ],
        },
        validate_paths=True,
    )


def test_cross_platform_vst3_preset_paths(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    assert vst3_user_presets_dir(fake_home, platform_name="darwin") == fake_home / "Library/Audio/Presets"
    assert vst3_user_presets_dir(fake_home, platform_name="win32") == fake_home / "Documents/VST3 Presets"
    assert vst3_user_presets_dir(fake_home, platform_name="linux") == fake_home / ".vst3/presets"

    win_env = {"USERPROFILE": str(tmp_path / "win_user")}
    assert vst3_user_presets_dir(None, platform_name="win32", env=win_env) == (
        tmp_path / "win_user/Documents/VST3 Presets"
    )

    assert vst3_search_dirs(fake_home, platform_name="darwin")[0] == fake_home / "Library/Audio/Plug-Ins/VST3"
    assert vst3_search_dirs(fake_home, platform_name="linux")[0] == fake_home / ".vst3"
    win_dirs = vst3_search_dirs(
        fake_home,
        platform_name="win32",
        env={"COMMONPROGRAMFILES": str(tmp_path / "CommonFiles"), "LOCALAPPDATA": str(tmp_path / "Local")},
    )
    assert win_dirs == [tmp_path / "CommonFiles/VST3", tmp_path / "Local/Programs/Common/VST3"]

    for plat, expected in (
        ("darwin", fake_home / "Library/Audio/Presets"),
        ("win32", fake_home / "Documents/VST3 Presets"),
        ("linux", fake_home / ".vst3/presets"),
    ):
        assert installed_product_paths(fake_home, platform_name=plat)["vst3_user_presets"] == expected


def test_read_moduleinfo_juce8_and_edge_cases(tmp_path: Path) -> None:
    # 1. Valid JUCE 8 moduleinfo.json with trailing commas in Contents/Resources/
    trado_bundle = tmp_path / "Trado.vst3"
    _write_juce8_moduleinfo(trado_bundle, vendor="Valongo Audio", name="Trado", cid=TRADO_VST3_ID)
    info = read_vst3_moduleinfo(trado_bundle, class_id=TRADO_VST3_ID)
    assert info is not None
    assert info.vendor == "Valongo Audio"
    assert info.plugin == "Trado"
    assert info.class_id == TRADO_VST3_ID

    # 2. Bundle root fallback
    root_bundle = tmp_path / "Root.vst3"
    root_bundle.mkdir()
    (root_bundle / "moduleinfo.json").write_text(
        json.dumps({"Name": "Reza", "Factory Info": {"Vendor": "Valongo Audio"}}),
        encoding="utf-8",
    )
    info2 = read_vst3_moduleinfo(root_bundle)
    assert info2 is not None
    assert (info2.vendor, info2.plugin) == ("Valongo Audio", "Reza")

    # 3. Missing moduleinfo.json -> None (never guess)
    vital_bundle = tmp_path / "Vital.vst3"
    vital_bundle.mkdir()
    assert read_vst3_moduleinfo(vital_bundle) is None

    # 4. Malformed JSON -> None
    bad_bundle = tmp_path / "Bad.vst3"
    (bad_bundle / "Contents/Resources").mkdir(parents=True)
    (bad_bundle / "Contents/Resources/moduleinfo.json").write_text("{not valid json", encoding="utf-8")
    assert read_vst3_moduleinfo(bad_bundle) is None

    # 5. Path traversal vendor/name rejected -> None
    evil_bundle = tmp_path / "Evil.vst3"
    _write_juce8_moduleinfo(evil_bundle, vendor="../escape", name="Plugin", cid=TRADO_VST3_ID)
    assert read_vst3_moduleinfo(evil_bundle) is None

    # 6. find_vst3_moduleinfo searches provided directories
    found = find_vst3_moduleinfo("trado", vst3_dirs=[tmp_path])
    assert found is not None and found.vendor == "Valongo Audio" and found.plugin == "Trado"
    assert find_vst3_moduleinfo("vital", vst3_dirs=[tmp_path]) is None


def test_prepared_preset_stem_sanitization() -> None:
    assert prepared_preset_stem("Salt Marsh", "Bass") == "Salt Marsh · Bass"
    assert prepared_preset_stem("Salt: Marsh/1*", "Lead? <A>") == "Salt Marsh 1 · Lead A"
    assert prepared_preset_stem("...", "   ") == "Session · Track"


def test_prepare_presets_built_state_and_overwrite(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    work = tmp_path / "work"
    work.mkdir()
    vst3_dir = tmp_path / "vst3"
    vst3_dir.mkdir()

    # Only Trado/Reza/Casal have moduleinfo.json; Vital & Surge XT omit it (matches real 1.6.4 / 1.3.4).
    _write_juce8_moduleinfo(vst3_dir / "Trado.vst3", vendor="Valongo Audio", name="Trado", cid=TRADO_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Reza.vst3", vendor="Valongo Audio", name="Reza", cid=REZA_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Casal.vst3", vendor="Valongo Audio", name="Casal", cid=CASAL_VST3_ID)
    (vst3_dir / "Vital.vst3").mkdir()
    (vst3_dir / "Surge XT.vst3").mkdir()

    manifest = _build_full_session_manifest(work, title="Salt: Marsh/1", vital_comment="Pass 1")
    res = prepare_session_presets(
        manifest,
        home=fake_home,
        platform_name="darwin",
        vst3_dirs=[vst3_dir], include_vstpresets=True,
    )

    # Native Vital preset written with built author='Valongo Audio'
    vital_native = fake_home / "Music/Vital/User/Presets/Pazo/Salt Marsh 1 · Keys.vital"
    assert vital_native.is_file()
    vital_data = json.loads(vital_native.read_text(encoding="utf-8"))
    assert vital_data["author"] == "Valongo Audio"
    assert vital_data["comments"] == "Pass 1"

    # Native Surge XT .fxp written with author='Valongo Audio' AND embedded .wt wavetable preserved
    surge_native = fake_home / "Documents/Surge XT/Patches/Pazo/Salt Marsh 1 · Bass.fxp"
    assert surge_native.is_file()
    surge_xml, surge_wts = unpack_surge_fxp_full(surge_native.read_bytes())
    assert 'author="Valongo Audio"' in surge_xml
    assert 0 in surge_wts and surge_wts[0].startswith(b"vawt")

    # Native Reza .rezakit written with Kit Key F# tuning applied (not raw untuned 0.0)
    reza_native = fake_home / "Library/Application Support/Valongo Audio/Reza/Kits/Pazo/Salt Marsh 1 · Drums.rezakit"
    assert reza_native.is_file()
    reza_root = ET.fromstring(reza_native.read_text(encoding="utf-8"))
    assert reza_root.tag == "REZA" and reza_root.attrib["version"] == "16"
    expected_tune = compute_macro_tune_for_key(0, 0.0, 6)  # F# = pitch class 6
    assert abs(float(reza_root.find("MASTER").attrib["master_macro_tune"]) - expected_tune) < 1e-3
    assert float(reza_root.find("MASTER").attrib["master_macro_tune_scope"]) == pytest.approx(1.0)

    # Native Trado & Casal songs written with arrangement applied (Main first, Intro second)
    trado_native = fake_home / "Library/Application Support/Valongo Audio/Trado/Songs/Pazo/Salt Marsh 1 · Drums.tradosong"
    casal_native = fake_home / "Library/Application Support/Valongo Audio/Casal/songs/Pazo/Salt Marsh 1 · Bass.casalsong"
    assert [p["name"] for p in json.loads(trado_native.read_text(encoding="utf-8"))["parts"]] == ["Main", "Intro"]
    assert [p["name"] for p in json.loads(casal_native.read_text(encoding="utf-8"))["parts"]] == ["Main", "Intro"]

    # Standard .vstpreset written ONLY for plugins with moduleinfo.json
    vst_root = fake_home / "Library/Audio/Presets"
    assert (vst_root / "Valongo Audio/Trado/Pazo/Salt Marsh 1 · Drums.vstpreset").is_file()
    assert (vst_root / "Valongo Audio/Reza/Pazo/Salt Marsh 1 · Drums.vstpreset").is_file()
    assert (vst_root / "Valongo Audio/Casal/Pazo/Salt Marsh 1 · Bass.vstpreset").is_file()
    assert sorted(p.name for p in vst_root.iterdir()) == ["Valongo Audio"]

    # Missing moduleinfo.json emitted non-fatal vstpreset_skipped warnings for Vital & Surge XT
    assert any("vstpreset_skipped" in w and "Vital.vst3" in w for w in res.warnings)
    assert any("vstpreset_skipped" in w and "Surge XT.vst3" in w for w in res.warnings)

    # Rebuild with updated comment overwrites cleanly in place
    manifest2 = _build_full_session_manifest(work, title="Salt: Marsh/1", vital_comment="Pass 2")
    prepare_session_presets(manifest2, home=fake_home, platform_name="darwin", vst3_dirs=[vst3_dir])
    assert json.loads(vital_native.read_text(encoding="utf-8"))["comments"] == "Pass 2"
    assert list(vital_native.parent.glob("*.vital")) == [vital_native]


def test_vstpresets_byte_identical_to_dawproject_states(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    work = tmp_path / "work"
    work.mkdir()
    vst3_dir = fake_home / "Library/Audio/Plug-Ins/VST3"
    vst3_dir.mkdir(parents=True)

    # Provide moduleinfo.json for ALL five plugins to verify byte-for-byte equality on every single one.
    _write_juce8_moduleinfo(vst3_dir / "Trado.vst3", vendor="Valongo Audio", name="Trado", cid=TRADO_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Reza.vst3", vendor="Valongo Audio", name="Reza", cid=REZA_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Casal.vst3", vendor="Valongo Audio", name="Casal", cid=CASAL_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Vital.vst3", vendor="Vital Audio", name="Vital", cid=VITAL_VST3_ID)
    _write_juce8_moduleinfo(vst3_dir / "Surge XT.vst3", vendor="Surge Synth Team", name="Surge XT", cid=SURGE_XT_VST3_ID)

    manifest = _build_full_session_manifest(work, title="Byte Check")
    out = work / "byte_check.dawproject"

    with (
        mock.patch("pazo.presets.Path.home", return_value=fake_home),
        mock.patch("pazo.paths.Path.home", return_value=fake_home),
        mock.patch("pazo.paths.sys.platform", "darwin"),
        mock.patch("pazo.presets.vst3_search_dirs", return_value=[vst3_dir]),
    ):
        build_res = build_dawproject(manifest, out, daw="cubase", sync_vstpresets=True)

    assert not any("vstpreset_skipped" in w for w in build_res.warnings)

    # Extract packed .vstpreset blobs by ClassID from the compiled .dawproject archive
    packed_by_cid: dict[str, bytes] = {}
    with zipfile.ZipFile(out) as z:
        for name in z.namelist():
            if name.endswith(".vstpreset"):
                blob = z.read(name)
                cid, _ = unpack_vst3_preset(blob)
                packed_by_cid[cid] = blob

    vst_root = fake_home / "Library/Audio/Presets"
    expected_files = {
        TRADO_VST3_ID: vst_root / "Valongo Audio/Trado/Pazo/Byte Check · Drums.vstpreset",
        REZA_VST3_ID: vst_root / "Valongo Audio/Reza/Pazo/Byte Check · Drums.vstpreset",
        CASAL_VST3_ID: vst_root / "Valongo Audio/Casal/Pazo/Byte Check · Bass.vstpreset",
        VITAL_VST3_ID: vst_root / "Vital Audio/Vital/Pazo/Byte Check · Keys.vstpreset",
        SURGE_XT_VST3_ID: vst_root / "Surge Synth Team/Surge XT/Pazo/Byte Check · Bass.vstpreset",
    }
    for cid, preset_path in expected_files.items():
        assert preset_path.is_file(), f"Missing {preset_path}"
        assert preset_path in build_res.synced_files
        assert preset_path.read_bytes() == packed_by_cid[cid]


def test_vstpresets_are_opt_in_and_never_fatal(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    work = tmp_path / "work"
    vst3_dir = tmp_path / "vst3"
    work.mkdir()
    _write_juce8_moduleinfo(vst3_dir / "Reza.vst3", vendor="Valongo Audio", name="Reza", cid=REZA_VST3_ID)
    manifest = _build_full_session_manifest(work, title="Opt In")
    kwargs = {"home": fake_home, "platform_name": "darwin", "vst3_dirs": [vst3_dir]}
    vst_root = fake_home / "Library/Audio/Presets"

    prepare_session_presets(manifest, **kwargs)
    assert not vst_root.exists()

    # A file where the vendor folder should go makes the write fail, like an unwritable root.
    vst_root.mkdir(parents=True)
    (vst_root / "Valongo Audio").write_text("", encoding="utf-8")
    res = prepare_session_presets(manifest, include_vstpresets=True, **kwargs)
    assert any(w.startswith("vstpreset_failed:") for w in res.warnings)
    assert (fake_home / "Library/Application Support/Valongo Audio/Reza/Kits/Pazo/Opt In · Drums.rezakit").is_file()


def test_prepare_presets_standalone_live_mode_options(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    work = tmp_path / "work"
    work.mkdir()
    manifest = _build_full_session_manifest(work, title="Live Prep")

    # Simulate PZ.LIVE.2 where Trado/Casal/Reza were pushed over Link and VST3 presets are disabled.
    res = prepare_session_presets(
        manifest,
        home=fake_home,
        platform_name="linux",
        vst3_dirs=[],
        include_vstpresets=False,
        include_reza_kit=False,
        include_sequencer_songs=False,
    )
    assert res.warnings == ()
    assert [(e.plugin, e.track_name) for e in res.entries] == [("surge", "Bass"), ("vital", "Keys")]
    dicts = [e.to_dict() for e in res.entries]
    assert dicts[0]["preset_name"] == "Live Prep · Bass"
    assert dicts[0]["path"].endswith("surge-xt/patches/Pazo/Live Prep · Bass.fxp")
    assert "vstpreset_path" not in dicts[0]
    assert dicts[1]["path"].endswith("vital/User/Presets/Pazo/Live Prep · Keys.vital")
