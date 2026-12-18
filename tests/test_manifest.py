"""Unit tests for Pazo session manifest schema and validator."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pazo.manifest import (
    DAW_CHOICES,
    SUPPORTED_DAWS,
    ManifestValidationError,
    inspect_manifest_warnings,
    load_manifest,
    normalize_daw,
    validate_manifest,
)


def _sample_full_manifest() -> dict:
    return {
        "schema": 1,
        "title": "Chicago Terrace Session",
        "author": "Valongo Audio",
        "genre": "House",
        "tempo": 124,
        "time_signature": "4/4",
        "key": "A minor",
        "daw": "bitwig",
        "tracks": [
            {
                "name": "Drums",
                "role": "drums",
                "trado": {"song": "drums.song", "link_send": True, "song_mode": True},
                "volume": 0.95,
                "pan": 0.5,
            },
            {
                "name": "Bass",
                "role": "bass",
                "casal": {"song": "song.casalsong", "track": "Bass", "synth_profile": "vital"},
                "vital": {"preset": "bass.vital"},
                "volume_db": -3.0,
            },
            {
                "name": "Chords",
                "role": "chords",
                "casal": {"song": "song.casalsong", "track": "Chords"},
                "vital": {"preset": "chords.vital"},
                "pan": 0.4,
                "sends": [{"bus": "fx1", "level": 0.25, "enabled": True}],
            },
        ],
    }


class ManifestTest(unittest.TestCase):
    def test_valid_full_suite_manifest_inferred_chains(self) -> None:
        m = validate_manifest(_sample_full_manifest(), validate_paths=False)
        self.assertEqual(m.title, "Chicago Terrace Session")
        self.assertEqual(m.tempo, 124.0)
        self.assertEqual(m.time_signature.numerator, 4)
        self.assertEqual(m.time_signature.denominator, 4)
        self.assertIsNotNone(m.key)
        assert m.key is not None
        self.assertEqual(m.key.root, "A")
        self.assertEqual(m.key.pitch_class, 9)
        self.assertEqual(len(m.tracks), 3)
        self.assertEqual(m.tracks[0].chain, "trado")
        self.assertIsNone(m.tracks[0].reza)
        self.assertEqual(m.tracks[1].chain, "casal_vital")
        self.assertAlmostEqual(m.tracks[1].volume, 10 ** (-3.0 / 20.0), places=5)
        self.assertEqual(m.tracks[2].sends[0].bus, "fx1")
        self.assertTrue(m.tracks[2].sends[0].enabled)

    def test_trado_track_is_its_own_chain_without_reza(self) -> None:
        track = {"name": "Drums", "role": "drums", "trado": {"song": "drums.song"}}
        m = validate_manifest({"title": "T", "tempo": 120, "tracks": [track]}, validate_paths=False)
        self.assertEqual(m.tracks[0].chain, "trado")
        explicit = validate_manifest({"title": "T", "tempo": 120, "tracks": [dict(track, chain="trado")]}, validate_paths=False)
        self.assertEqual(explicit.tracks[0].chain, "trado")

    def test_trado_goes_in_front_of_any_drum_instrument(self) -> None:
        def track(**extra):
            return {"name": "Drums", "role": "drums", "trado": {"song": "d.song"}, **extra}

        def chain_of(t):
            return validate_manifest({"title": "T", "tempo": 120, "tracks": [t]}, validate_paths=False).tracks[0]

        with_reza = chain_of(track(reza={"kit": "k.rezakit"}))
        self.assertEqual((with_reza.chain, with_reza.reza is not None), ("trado", True))
        self.assertEqual(chain_of(track(chain="trado", reza={"kit": "k.rezakit"})).chain, "trado")
        other = chain_of(track(instrument="Battery 4"))
        self.assertEqual((other.chain, other.instrument), ("trado", "Battery 4"))
        with self.assertRaises(ManifestValidationError) as ctx:
            chain_of(track(reza={"kit": "k.rezakit"}, instrument="Battery 4"))
        self.assertIn("one drum instrument per track", str(ctx.exception))

    def test_reza_is_its_own_chain_independent_of_trado(self) -> None:
        track = {"name": "Kit", "role": "drums", "reza": {"kit": "house.rezakit", "kit_key": "A"}}
        data = {"title": "Chicago Terrace Session", "tempo": 120, "tracks": [track]}
        m = validate_manifest(data, validate_paths=False)
        self.assertEqual(m.tracks[0].chain, "reza")
        self.assertIsNone(m.tracks[0].trado)
        assert m.tracks[0].reza is not None
        self.assertEqual(m.tracks[0].reza.kit_name, "Chicago Terrace Session")

        data["tracks"][0]["reza"]["kit_name"] = "House Kit"
        m = validate_manifest(data, validate_paths=False)
        assert m.tracks[0].reza is not None
        self.assertEqual(m.tracks[0].reza.kit_name, "House Kit")

    def test_partial_casal_vital_plus_native_midi_fallback(self) -> None:
        data = {
            "title": "Casal Plus MIDI Drums",
            "tempo": 120,
            "tracks": [
                {
                    "name": "Kick MIDI",
                    "role": "drums",
                    "chain": "midi",
                    "midi_clips": [
                        {
                            "name": "4x4",
                            "time": 0.0,
                            "duration": 4.0,
                            "notes": [
                                {"time": 0.0, "duration": 0.25, "key": 36, "velocity": 110},
                                {"time": 1.0, "duration": 0.25, "key": 36, "velocity": 0.85},
                            ],
                        }
                    ],
                },
                {
                    "name": "Lead",
                    "role": "lead",
                    "casal": {"song": "melody.casalsong", "track": "Lead"},
                    "vital": {"preset": "lead.vital"},
                },
            ],
        }
        m = validate_manifest(data, validate_paths=False)
        self.assertEqual(m.tracks[0].chain, "midi")
        self.assertEqual(len(m.tracks[0].midi_clips[0].notes), 2)
        self.assertAlmostEqual(m.tracks[0].midi_clips[0].notes[0].velocity, 110 / 127.0, places=5)
        self.assertEqual(m.tracks[1].role, "melody")

    def test_daw_profiles_and_aliases_normalize(self) -> None:
        self.assertEqual(SUPPORTED_DAWS, ("bitwig", "cubase", "studiopro"))
        self.assertIn("fender", DAW_CHOICES)
        self.assertEqual(normalize_daw("Fender"), "studiopro")
        self.assertEqual(normalize_daw("studio-pro"), "studiopro")
        self.assertEqual(normalize_daw("CUBASE"), "cubase")
        with self.assertRaises(ValueError):
            normalize_daw("protools")
        for raw, expected in (("cubase", "cubase"), ("fender", "studiopro"), ("StudioPro", "studiopro")):
            data = _sample_full_manifest()
            data["daw"] = raw
            self.assertEqual(validate_manifest(data, validate_paths=False).daw, expected)

    def test_rejects_unknown_keys_and_bad_values(self) -> None:
        bad = {
            "schema": 99,
            "title": "",
            "tempo": 5,
            "daw": "protools",
            "extra_key": 123,
            "tracks": [
                {
                    "name": "Broken",
                    "role": "kazoo",
                    "chain": "casal_vital",
                    "color": "red",
                    "volume": 5.0,
                    "pan": 2.0,
                    "sends": [{"bus": "missing_bus", "level": 0.5}],
                }
            ],
        }
        with self.assertRaises(ManifestValidationError) as ctx:
            validate_manifest(bad, validate_paths=False)
        msg = str(ctx.exception)
        self.assertIn("extra_key", msg)
        self.assertIn("schema", msg)
        self.assertIn("tempo", msg)
        self.assertIn("daw", msg)
        self.assertIn("missing required block", msg)
        self.assertIn("missing_bus", msg)

    def test_load_manifest_resolves_relative_paths_and_checks_existence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "song.casalsong").write_text("{}", encoding="utf-8")
            (root / "bass.vital").write_text("{}", encoding="utf-8")
            manifest_path = root / "session.pazo.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "title": "Disk Test",
                        "tempo": 128,
                        "tracks": [
                            {
                                "name": "Bass",
                                "role": "bass",
                                "casal": {"song": "song.casalsong"},
                                "vital": {"preset": "bass.vital"},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            m = load_manifest(manifest_path, validate_paths=True)
            assert m.tracks[0].casal is not None
            assert m.tracks[0].vital is not None
            self.assertEqual(m.tracks[0].casal.song, (root / "song.casalsong").resolve())
            self.assertEqual(m.tracks[0].vital.preset, (root / "bass.vital").resolve())

            # Missing asset file fails with actionable error
            (root / "bass.vital").unlink()
            with self.assertRaises(ManifestValidationError) as ctx:
                load_manifest(manifest_path, validate_paths=True)
            self.assertIn("does not exist", str(ctx.exception))

    def test_song_mode_part_mismatch_rejected_and_arrangement_resolves_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trado_song = {
                "type": "song",
                "version": 1,
                "name": "Five Part Drums",
                "bpm": 124,
                "parts": [
                    {"name": "Intro", "length": 16, "rows": []},
                    {"name": "Groove A", "length": 16, "rows": []},
                    {"name": "Break", "length": 16, "rows": []},
                    {"name": "Drop", "length": 16, "rows": []},
                    {"name": "Outro", "length": 16, "rows": []},
                ],
            }
            casal_song = {
                "format": "casal-song",
                "version": 1,
                "name": "Three Part Harmony",
                "parts": [
                    {"name": "Intro"},
                    {"name": "Main"},
                    {"name": "Break"},
                ],
                "tracks": [{"name": "Bass", "patterns": [{}, {}, {}]}],
            }
            (root / "drums.song").write_text(json.dumps(trado_song), encoding="utf-8")
            (root / "harm.casalsong").write_text(json.dumps(casal_song), encoding="utf-8")
            (root / "kit.rezakit").write_text("<REZA/>", encoding="utf-8")
            (root / "bass.vital").write_text("{}", encoding="utf-8")

            base_manifest = {
                "title": "House Align Test",
                "tempo": 124,
                "tracks": [
                    {
                        "name": "Drums",
                        "role": "drums",
                        "trado": {"song": "drums.song"},
                    },
                    {
                        "name": "Bass",
                        "role": "bass",
                        "casal": {"song": "harm.casalsong", "track": "Bass"},
                        "vital": {"preset": "bass.vital"},
                    },
                ],
            }
            # Without arrangement, 5 vs 3 parts MUST fail with an actionable error.
            with self.assertRaises(ManifestValidationError) as ctx:
                validate_manifest(base_manifest, base_dir=root, validate_paths=True)
            self.assertIn("part count mismatch", str(ctx.exception))
            self.assertIn("arrangement", str(ctx.exception))

            # With arrangement mapping parts by name and explicit bars, it passes cleanly.
            aligned = dict(base_manifest)
            aligned["arrangement"] = [
                {"name": "Intro", "bars": 8, "trado_part": "Intro", "casal_part": "Intro"},
                {"name": "Groove", "bars": 16, "trado_part": "Groove A", "casal_part": "Main"},
                {"name": "Break", "bars": 8, "trado_part": "Break", "casal_part": "Break"},
                {"name": "Drop", "bars": 16, "trado_part": "Drop", "casal_part": "Main"},
                {"name": "Outro", "bars": 8, "trado_part": "Outro", "casal_part": "Intro"},
            ]
            spec = validate_manifest(aligned, base_dir=root, validate_paths=True)
            self.assertEqual(len(spec.arrangement), 5)
            self.assertEqual(inspect_manifest_warnings(spec), [])

            # Unknown part selector fails with available parts list.
            bad_ref = dict(base_manifest)
            bad_ref["arrangement"] = [
                {"name": "Intro", "bars": 8, "trado_part": "DoesNotExist", "casal_part": "Intro"}
            ]
            with self.assertRaises(ManifestValidationError) as ctx2:
                validate_manifest(bad_ref, base_dir=root, validate_paths=True)
            self.assertIn("DoesNotExist", str(ctx2.exception))

            # Short arrangement (< 60s) emits a warning.
            short = dict(base_manifest)
            short["arrangement"] = [
                {"name": "Intro", "bars": 4, "trado_part": 0, "casal_part": 0},
                {"name": "Drop", "bars": 4, "trado_part": 3, "casal_part": 1},
            ]
            spec_short = validate_manifest(short, base_dir=root, validate_paths=True)
            warns = inspect_manifest_warnings(spec_short)
            self.assertTrue(any("Short Song Mode arrangement" in w for w in warns))

    def test_stock_fx_validation_on_tracks_and_master(self) -> None:
        raw = _sample_full_manifest()
        raw["tracks"][0]["insert_fx"] = [
            {
                "type": "eq",
                "name": "Track EQ",
                "bands": [
                    {"type": "hpf", "freq": 80.0, "q": 0.707},
                    {"type": "bell", "freq": 300.0, "gain_db": -2.5, "q": 1.5},
                ],
            },
            {
                "type": "compressor",
                "threshold_db": -16.0,
                "ratio": 4.0,
                "attack_ms": 15.0,
                "release_ms": 120.0,
            },
            {"type": "gate", "threshold_db": -45.0, "range_db": -60.0},
        ]
        raw["master"] = {
            "volume_db": 0.0,
            "devices": [
                {"type": "limiter", "ceiling_db": -1.0, "input_gain_db": 2.0, "release_ms": 150.0}
            ],
        }
        spec = validate_manifest(raw, validate_paths=False)
        self.assertEqual(len(spec.tracks[0].insert_fx), 3)
        self.assertEqual(spec.tracks[0].insert_fx[0].bands[0].band_type, "highPass")
        self.assertEqual(spec.tracks[0].insert_fx[0].bands[0].order, 2)
        self.assertEqual(len(spec.master.devices), 1)
        self.assertEqual(spec.master.devices[0].threshold_db, -1.0)

        # Reject invalid FX type and out-of-range ratio
        bad = _sample_full_manifest()
        bad["tracks"][0]["insert_fx"] = [{"type": "reverb"}]
        with self.assertRaises(ManifestValidationError) as ctx:
            validate_manifest(bad, validate_paths=False)
        self.assertIn("insert_fx[0].type", str(ctx.exception))

    def test_casal_synth_profile_defaults_by_chain_and_allows_override(self) -> None:
        data = {
            "title": "Hybrid Profile Defaults",
            "tempo": 124,
            "tracks": [
                {
                    "name": "Vital Bass",
                    "role": "bass",
                    "casal": {"song": "song.casalsong", "track": "Bass"},
                    "vital": {"preset": "bass.vital"},
                },
                {
                    "name": "Surge Pad",
                    "role": "pad",
                    "casal": {"song": "song.casalsong", "track": "Pad"},
                    "surge": {"preset": "pad.fxp"},
                },
                {
                    "name": "Surge Generic",
                    "role": "lead",
                    "casal": {"song": "song.casalsong", "track": "Lead", "synth_profile": ""},
                    "surge": {"preset": "lead.fxp"},
                },
            ],
        }
        m = validate_manifest(data, validate_paths=False)
        self.assertEqual(m.tracks[0].chain, "casal_vital")
        self.assertEqual(m.tracks[0].casal.synth_profile, "vital")
        self.assertEqual(m.tracks[1].chain, "casal_surge")
        self.assertEqual(m.tracks[1].casal.synth_profile, "surge-xt")
        self.assertEqual(m.tracks[2].chain, "casal_surge")
        self.assertEqual(m.tracks[2].casal.synth_profile, "")


if __name__ == "__main__":
    unittest.main()
