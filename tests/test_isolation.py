"""Isolation tests guaranteeing zero sibling-repo dependencies in src/pazo/.

Verifies:
1. No Python file under `src/pazo/` references `casal-trado`, `drum-synth`,
   `_sibling_roots`, `PAZO_CASAL_TRADO_DIR`, or `PAZO_DRUM_SYNTH_DIR` outside
   `#` comments.
2. Core `pazo-mcp` tools work end-to-end when `HOME` points to a clean
   temporary directory containing ONLY simulated installed product prerequisites
   (no cloned sibling repos).
3. `validate_asset` detects and validates `.fxp`, `.rezavoice`, `.style`, and
   `.tradosong` cleanly.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import tokenize
import unittest
from pathlib import Path
from unittest import mock

from synth_sketch import surge_sketch, vital_sketch
from pazo.builders.reza_state import MASTER_PARAM_SPECS, VOICE_PARAM_SPECS
from pazo.mcp_server import (
    tool_build_dawproject,
    tool_create_surge_preset,
    tool_create_vital_preset,
    tool_doctor,
    tool_format_guide,
    tool_list_catalog,
    tool_read_workspace_file,
    tool_validate_asset,
    tool_write_workspace_file,
)
from pazo.paths import (
    casal_songs_dir,
    get_au_component_checks,
    installed_product_paths,
    reza_kits_dir,
    reza_voices_dir,
    surge_pazo_bank_dir,
    trado_drummer_dir,
    trado_songs_dir,
    vital_casal_bank_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src/pazo"

_FORBIDDEN_NON_COMMENT_TOKENS = (
    "casal-trado",
    "drum-synth",
    "_sibling_roots",
    "PAZO_CASAL_TRADO_DIR",
    "PAZO_DRUM_SYNTH_DIR",
)


def _sample_trado_song() -> dict:
    return {
        "schema": 1,
        "type": "song",
        "name": "Isolated Groove",
        "bpm": 124,
        "energy": 3,
        "tags": ["house"],
        "parts": [
            {
                "name": "Groove",
                "length": 16,
                "bars": 8,
                "rows": [
                    {"instrument": "kick", "steps": "1000100010001000"},
                    {"instrument": "hat", "steps": "0010001000100010"},
                ],
            }
        ],
    }


def _sample_trado_style() -> dict:
    return {
        "schema": 1,
        "type": "style",
        "id": "isolated-house",
        "name": "Isolated House",
        "tags": ["house"],
        "start": {"x": 0.4, "y": 0.5, "pieces": ["kick", "snare", "hihat"]},
        "anchor": [
            {
                "id": "main",
                "x": [0, 1],
                "pattern": {
                    "kick": "|O--- O--- O--- O---|",
                    "snare": "|---- O--- ---- O---|",
                },
            }
        ],
        "roles": {
            "hat": [{"x": [0, 1], "y": [0, 1], "pattern": "|--x- --x- --x- --x-|"}]
        },
    }


def _sample_casal_song() -> dict:
    return {
        "format": "casal-song",
        "version": 1,
        "id": "isolated-house-song",
        "name": "Isolated House Song",
        "bpm": 124,
        "key": {"root": "A", "scale": "Natural minor"},
        "parts": [{"name": "Groove", "bars": 8}],
        "tracks": [
            {
                "name": "Bass",
                "patterns": [
                    {
                        "name": "Groove",
                        "rate": "1/16",
                        "voice": {"mode": "mono"},
                        "lanes": {
                            "gate": {"length": 16, "steps": [1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0]},
                            "pitchA": {"length": 16, "steps": [0] * 16},
                            "octave": {"length": 1, "on": True, "steps": [0]},
                            "velocity": {"length": 4, "on": True, "steps": [108, 84, 96, 80]},
                            "cc1": {"length": 1, "on": True, "controller": 1, "steps": [40]},
                            "cc2": {"length": 1, "on": True, "controller": 74, "steps": [20]},
                        },
                    }
                ],
            }
        ],
    }


def _sample_reza_kit_xml() -> str:
    master_attrs = " ".join(f'{k}="{0 if lo <= 0 <= hi else lo}"' for k, lo, hi in MASTER_PARAM_SPECS)
    voice_attrs = " ".join(f'{k}="{0 if lo <= 0 <= hi else lo}"' for k, lo, hi in VOICE_PARAM_SPECS)
    notes = (36, 35, 38, 40, 37, 39, 42, 46, 70, 45, 47, 48, 63, 56, 49, 51)
    lines = ['<REZA version="16">', '  <GLOBAL midiChannel="0" kitName="Isolated Kit" ccvoice="0"/>', f"  <MASTER {master_attrs}/>"]
    for idx, note in enumerate(notes):
        choke = 1 if idx in (3, 4) else 0
        lines.append(
            f'  <VOICE index="{idx}" midiNote="{note}" chokeGroup="{choke}" outputBus="0" samplePath="" {voice_attrs}/>'
        )
    lines.append("</REZA>\n")
    return "\n".join(lines)


def _sample_reza_voice_xml() -> str:
    return (
        '<REZA_VOICE version="5" name="Isolated Kick" sourceVoice="0">\n'
        '  <SYNTH model="0" tune="0" decay="56" tone="58" punch="80" drive="20" filter="0" '
        'syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0"/>\n'
        '  <GEAR humanize="10" gear_pitch_depth="120" gear_pitch_time="90" gear_body_noise="-15" gear_vel_curve="10"/>\n'
        '  <SCULPT sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" '
        'sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="15" sculpt_snap_freq="360" '
        'sculpt_excite_amt="0" sculpt_excite_focus="1400"/>\n'
        '  <SAMPLE samplePath="" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" '
        'sample_filter="0" sample_reverse="0" sample_phase_invert="0" '
        'sample_chromatic="0" sample_chromatic_range="12"/>\n'
        "</REZA_VOICE>\n"
    )


class IsolationAndAssetDetectionTests(unittest.TestCase):
    def test_no_sibling_repo_references_outside_comments_in_src(self) -> None:
        violations: list[str] = []
        for py_path in sorted(SRC_ROOT.rglob("*.py")):
            source = py_path.read_text(encoding="utf-8")
            for tok in tokenize.generate_tokens(io.StringIO(source).readline):
                if tok.type == tokenize.COMMENT:
                    continue
                lower = tok.string.lower()
                for forbidden in _FORBIDDEN_NON_COMMENT_TOKENS:
                    if forbidden.lower() in lower:
                        rel = py_path.relative_to(REPO_ROOT)
                        violations.append(f"{rel}:{tok.start[0]} contains {forbidden!r} in token {tok.string!r}")
        self.assertEqual(violations, [], "Forbidden sibling-repo references found:\n" + "\n".join(violations))

    def test_mcp_tools_work_with_isolated_temp_home_and_simulated_prerequisites(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            # Populate ONLY simulated installed product folders under fake_home
            tsongs = trado_songs_dir(fake_home)
            tdrum = trado_drummer_dir(fake_home)
            csongs = casal_songs_dir(fake_home)
            rkits = reza_kits_dir(fake_home)
            rvoices = reza_voices_dir(fake_home)
            vcasal = vital_casal_bank_dir(fake_home) / "Bass"
            spazo = surge_pazo_bank_dir(fake_home) / "Pad"
            for d in (
                tsongs,
                tdrum,
                csongs,
                rkits / "House",
                rvoices,
                vcasal,
                spazo,
            ):
                d.mkdir(parents=True, exist_ok=True)

            trado_song_path = tsongs / "isolated.tradosong"
            trado_song_path.write_text(json.dumps(_sample_trado_song()), encoding="utf-8")
            trado_style_path = tdrum / "isolated-house.style"
            trado_style_path.write_text(json.dumps(_sample_trado_style()), encoding="utf-8")
            casal_song_path = csongs / "isolated-house.casalsong"
            casal_song_path.write_text(json.dumps(_sample_casal_song()), encoding="utf-8")
            reza_kit_path = rkits / "House/isolated-kit.rezakit"
            reza_kit_path.write_text(_sample_reza_kit_xml(), encoding="utf-8")
            reza_voice_path = rvoices / "isolated-kick.rezavoice"
            reza_voice_path.write_text(_sample_reza_voice_xml(), encoding="utf-8")

            vital_preset_path = vcasal / "Isolated Bass.vital"
            created_v = tool_create_vital_preset(str(vital_preset_path), "Isolated Bass", "bass", **vital_sketch())
            self.assertTrue(created_v["ok"], created_v)

            surge_preset_path = spazo / "Isolated Pad.fxp"
            created_s = tool_create_surge_preset(str(surge_preset_path), "Isolated Pad", "pad", **surge_sketch("pad"))
            self.assertTrue(created_s["ok"], created_s)

            ws_dir = fake_home / "Music/Pazo"
            env_patch = {
                "HOME": str(fake_home),
                "PAZO_WORKSPACE_DIR": str(ws_dir),
            }
            with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
                Path, "home", return_value=fake_home
            ):
                doc = tool_doctor()
                self.assertIn("version", doc)
                self.assertTrue(doc["vital_banks"]["casal"]["exists"])
                self.assertTrue(doc["surge_banks"]["pazo"]["exists"])

                cat = tool_list_catalog()
                self.assertTrue(cat["ok"], cat)
                self.assertEqual(cat["counts"]["trado_songs"], 1)
                self.assertEqual(cat["counts"]["trado_styles"], 1)
                self.assertEqual(cat["counts"]["casal_songs"], 1)
                self.assertEqual(cat["counts"]["reza_kits"], 1)
                self.assertEqual(cat["counts"]["reza_voices"], 1)
                self.assertEqual(cat["counts"]["vital_presets"], 1)
                self.assertEqual(cat["counts"]["surge_presets"], 1)
                self.assertEqual(cat["items"]["vital_presets"][0]["origin"], "factory")
                self.assertEqual(cat["items"]["surge_presets"][0]["origin"], "pazo")
                self.assertEqual(cat["items"]["reza_voices"][0]["name"], "Isolated Kick")
                self.assertEqual(cat["items"]["reza_voices"][0]["origin"], "user")
                self.assertEqual(cat["items"]["casal_songs"][0]["origin"], "factory")
                # Empty category (casal_styles) reports clear notice instead of silent empty list
                self.assertIn("casal_styles", cat["empty_categories"])
                self.assertIn("Compose this part from scratch", cat["empty_categories"]["casal_styles"])

                # Validate .tradosong, .style, .rezavoice, .fxp, .vital, .casalsong, .rezakit
                expected_kinds = [
                    (trado_song_path, "trado-song"),
                    (trado_style_path, "trado-style"),
                    (casal_song_path, "casal-song"),
                    (reza_kit_path, "reza"),
                    (reza_voice_path, "reza-voice"),
                    (vital_preset_path, "vital"),
                    (surge_preset_path, "surge"),
                ]
                for asset_path, expected_kind in expected_kinds:
                    val = tool_validate_asset(str(asset_path))
                    self.assertTrue(val["valid"], f"{asset_path.name}: {val}")
                    self.assertEqual(val["kind"], expected_kind)

                # Workspace write/read + full .dawproject build using ONLY isolated paths
                manifest = {
                    "schema": 1,
                    "title": "Isolated Session",
                    "tempo": 124,
                    "key": {"root": "A", "scale": "Natural minor"},
                    "tracks": [
                        {
                            "name": "Drums",
                            "role": "drums",
                            "trado": {"song": str(trado_song_path)},
                            "reza": {"kit": str(reza_kit_path), "kit_key": "A"},
                        },
                        {
                            "name": "Bass",
                            "role": "bass",
                            "casal": {"song": str(casal_song_path), "track": "Bass"},
                            "vital": {"preset": str(vital_preset_path)},
                        },
                        {
                            "name": "Pad",
                            "role": "pad",
                            "casal": {"song": str(casal_song_path), "track": "Bass"},
                            "surge": {"preset": str(surge_preset_path)},
                        },
                    ],
                }
                w = tool_write_workspace_file("isolated/session.pazo.json", json.dumps(manifest, indent=2))
                self.assertTrue(w["ok"], w)
                r = tool_read_workspace_file("isolated/session.pazo.json")
                self.assertTrue(r["ok"], r)

                out_dp = ws_dir / "isolated/Isolated-Session.dawproject"
                built = tool_build_dawproject(output_path=str(out_dp), manifest_path=w["path"], daw="bitwig")
                self.assertTrue(built["ok"], built)
                self.assertEqual(built["track_count"], 3)
                self.assertTrue(out_dp.is_file())

                guide = tool_format_guide("pazo")
                self.assertTrue(guide["ok"])

    def test_installed_product_paths_cross_platform(self) -> None:
        fake_home = Path("/tmp/pazo-fake-home")
        mac = installed_product_paths(fake_home, platform_name="darwin")
        self.assertEqual(mac["trado_drummer"], fake_home / "Library/Application Support/Valongo Audio/Trado/Drummer")
        self.assertEqual(mac["trado_songs"], fake_home / "Library/Application Support/Valongo Audio/Trado/Songs")
        self.assertEqual(mac["casal_songs"], fake_home / "Library/Application Support/Valongo Audio/Casal/songs")
        self.assertEqual(mac["reza_kits"], fake_home / "Library/Application Support/Valongo Audio/Reza/Kits")
        self.assertEqual(mac["reza_voices"], fake_home / "Library/Application Support/Valongo Audio/Reza/Voices")
        self.assertEqual(mac["valongo_bin"], fake_home / "Library/Application Support/Valongo Audio/bin")
        self.assertEqual(mac["vital_casal_bank"], fake_home / "Music/Vital/User/Presets/Casal")
        self.assertEqual(mac["surge_user_presets"], fake_home / "Documents/Surge XT/Patches")
        self.assertEqual(set(dict(get_au_component_checks(fake_home, platform_name="darwin"))),
                         {"Trado AU", "Reza AU", "Vital AU", "Surge XT AU"})

        win = installed_product_paths(
            fake_home,
            platform_name="win32",
            env={"APPDATA": "/tmp/pazo-fake-home/AppData/Roaming"},
        )
        self.assertEqual(win["casal_songs"], Path("/tmp/pazo-fake-home/AppData/Roaming/Valongo Audio/Casal/songs"))
        self.assertEqual(win["reza_kits"], Path("/tmp/pazo-fake-home/AppData/Roaming/Valongo Audio/Reza/Kits"))
        self.assertEqual(get_au_component_checks(fake_home, platform_name="win32"), [])

        lin = installed_product_paths(
            fake_home,
            platform_name="linux",
            env={"XDG_DATA_HOME": "/tmp/pazo-fake-home/.local/share"},
        )
        self.assertEqual(lin["trado_songs"], Path("/tmp/pazo-fake-home/.local/share/Valongo Audio/Trado/Songs"))
        self.assertEqual(lin["vital_user_presets"], Path("/tmp/pazo-fake-home/.local/share/vital/User/Presets"))
        self.assertEqual(lin["surge_user_presets"], Path("/tmp/pazo-fake-home/.local/share/surge-xt/patches"))
        self.assertEqual(get_au_component_checks(fake_home, platform_name="linux"), [])


if __name__ == "__main__":
    unittest.main()
