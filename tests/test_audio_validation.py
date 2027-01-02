"""Tests for unified audio matching, macOS AU rendering, and Vital/Surge/Reza validate_audio.

Includes:
- Fast synthetic WAV unit tests (identical-WAV distance == 0, bright vs dark deltas,
  Vital/Surge role checks, Reza 16-voice/Kick A pitch checks, and graceful
  `status="unavailable"` on non-macOS or missing toolchain).
- Live macOS AudioUnit integration tests validating `.vital` (5 roles), `.fxp` (5 roles),
  `.rezakit` (with `kit_key`), `.rezavoice`, and `compare_preset_audio` when installed.
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from synth_sketch import surge_sketch, vital_sketch
from pazo.au_render import check_au_availability
from pazo.audio_match import compare_wavs, read_wav, write_wav
from pazo.audio_validate import (
    LEAD_IN_S,
    analyse_audio_arrays,
    analyse_wav,
    clear_audio_cache,
    evaluate_reza_kit_audio,
    evaluate_reza_voice_audio,
    evaluate_role_audio,
    measure_kick_fundamental_hz,
    read_output_volume_db,
    validate_audio_items,
)
from pazo.builders.reza_state import MASTER_PARAM_SPECS, VOICE_PARAM_SPECS
from pazo.mcp_server import tool_compare_preset_audio, tool_validate_audio
from pazo.surge_author import create_surge_preset
from pazo.vital_author import create_vital_preset

SR = 44100


def _synth_tone(
    *,
    f0_hz: float = 220.0,
    dur_s: float = 0.60,
    total_s: float = 1.15,
    lead_in_s: float = LEAD_IN_S,
    amp: float = 0.30,
    harmonics: tuple[tuple[int, float], ...] = ((1, 1.0), (2, 0.25)),
    stereo_pan_side: float = 0.0,
    tail_amp: float = 0.0,
    vibrato_cents: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate a deterministic stereo float64 note for synthetic WAV tests."""
    n = int(round(total_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    t_note = t - lead_in_s

    env = np.zeros(n, dtype=np.float64)
    in_note = (t_note >= 0.0) & (t_note < dur_s)
    env[in_note] = 1.0
    atk_n = int(0.005 * SR)
    i0 = int(round(lead_in_s * SR))
    i1 = min(n, int(round((lead_in_s + dur_s) * SR)))
    if i0 + atk_n < i1:
        env[i0 : i0 + atk_n] = np.linspace(0.0, 1.0, atk_n)
    if i1 > i0 + atk_n:
        rel_n = min(int(0.030 * SR), n - i1)
        if rel_n > 0:
            env[i1 : i1 + rel_n] = np.linspace(1.0, 0.0, rel_n)
    if tail_amp > 0.0 and i1 < n:
        tail_t = np.arange(n - i1, dtype=np.float64) / SR
        env[i1:] = np.maximum(env[i1:], tail_amp * np.exp(-tail_t / 0.25))

    if vibrato_cents > 0.0:
        vib_ratio = 2.0 ** ((vibrato_cents / 1200.0) * np.sin(2.0 * math.pi * 5.5 * np.maximum(0.0, t_note)))
        phase = 2.0 * math.pi * np.cumsum(f0_hz * vib_ratio) / SR
    else:
        phase = 2.0 * math.pi * f0_hz * np.maximum(0.0, t_note)

    sig = np.zeros(n, dtype=np.float64)
    for k, w in harmonics:
        sig += w * np.sin(k * phase)
    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak) * amp * env

    mid = sig * (1.0 - stereo_pan_side)
    side = sig * stereo_pan_side
    if stereo_pan_side > 0.0:
        side = np.roll(side, 7)
    left = mid + side
    right = mid - side
    return left, right


def _minimal_reza_kit_xml() -> str:
    m_vals = {k: (0 if lo <= 0 <= hi else lo) for k, lo, hi in MASTER_PARAM_SPECS}
    m_vals.update({"master_mix": 100, "master_clip": 1, "master_room_hpf": 200, "master_macro_tune_scope": 1})
    v_vals = {k: (0 if lo <= 0 <= hi else lo) for k, lo, hi in VOICE_PARAM_SPECS}
    v_vals.update(
        {
            "decay": 50,
            "tone": 55,
            "punch": 65,
            "vol": -2,
            "gear_pitch_depth": 100,
            "gear_pitch_time": 100,
            "eq_hpf": 20,
            "eq_mid_freq": 1000,
            "comp_ratio": 4,
            "sculpt_filt_cutoff": 1200,
            "sculpt_snap_freq": 400,
            "sculpt_excite_focus": 1400,
            "sample_decay": 80,
            "sample_chromatic_range": 12,
        }
    )
    notes = (36, 35, 38, 40, 37, 39, 42, 46, 70, 45, 47, 48, 63, 56, 49, 51)
    master_str = " ".join(f'{k}="{m_vals[k]}"' for k, _, _ in MASTER_PARAM_SPECS)
    voice_str = " ".join(f'{k}="{v_vals[k]}"' for k, _, _ in VOICE_PARAM_SPECS)
    lines = ['<REZA version="1">', '  <GLOBAL midiChannel="0" kitName="Test Synth Kit" ccvoice="0"/>', f"  <MASTER {master_str}/>"]
    for idx, note in enumerate(notes):
        choke = 1 if idx in (3, 4) else 0
        lines.append(
            f'  <VOICE index="{idx}" midiNote="{note}" chokeGroup="{choke}" outputBus="0" samplePath="" {voice_str}/>'
        )
    lines.append("</REZA>\n")
    return "\n".join(lines)


def _minimal_reza_voice_xml() -> str:
    return (
        '<REZA_VOICE version="1" name="Test Club Kick" sourceVoice="0">\n'
        '  <SYNTH model="0" tune="0" decay="56" tone="58" punch="80" drive="18" filter="0" '
        'syn_wave="0" syn_mod="0" syn_noise_filter="1" syn_noise_reso="0" syn_noise_gate="0"/>\n'
        '  <GEAR humanize="0" gear_pitch_depth="120" gear_pitch_time="90" gear_body_noise="-15" gear_vel_curve="10"/>\n'
        '  <SCULPT sculpt_color_mode="0" sculpt_color_amt="0" sculpt_filt_mode="0" sculpt_filt_cutoff="1200" '
        'sculpt_filt_env="0" sculpt_filt_reso="20" sculpt_snap_amt="15" sculpt_snap_freq="360" '
        'sculpt_excite_amt="0" sculpt_excite_focus="1400"/>\n'
        '  <SAMPLE samplePath="" sample_mix="0" sample_pitch="0" sample_start="0" sample_decay="80" '
        'sample_filter="0" sample_reverse="0" sample_phase_invert="0" '
        'sample_chromatic="0" sample_chromatic_range="12"/>\n'
        "</REZA_VOICE>\n"
    )


# Per render job: harmonics and tail of the synthetic bass of the role tests (amp is relative).
_FAKE_JOBS = {
    "base": dict(amp=1.0, harmonics=((1, 1.0), (2, 0.35), (4, 0.12))),
    "vel_low": dict(amp=0.73, harmonics=((1, 1.0), (2, 0.12))),
    "vel_high": dict(amp=1.2, harmonics=((1, 1.0), (2, 0.5), (6, 0.3), (18, 0.25))),
    "cc1_high": dict(amp=1.17, harmonics=((1, 1.0), (4, 0.5), (12, 0.4), (22, 0.35))),
    "cc74_high": dict(amp=1.0, harmonics=((1, 1.0), (2, 0.35), (8, 0.25)), tail_amp=0.35),
}


class _FakeAu:
    """Renders a bass as a linear gain of the preset's output `volume` (no AU needed).

    `base_amp` is the base-note amplitude at `ref_db`; `vel_high_boost` scales the v=115 note.
    """

    def __init__(self, ref_db: float, base_amp: float, vel_high_boost: float = 1.0) -> None:
        self.ref_db, self.base_amp, self.vel_high_boost = ref_db, base_amp, vel_high_boost
        self.renders = 0
        self.phase_modes = []

    def prepare(self, preset_path, deterministic_render=True, platform_name=None):  # noqa: ANN001
        self.phase_modes.append(deterministic_render)
        return str(preset_path).encode()

    def run(self, synth, jobs, sample_rate=44100, platform_name=None):  # noqa: ANN001
        out = []
        names = list(_FAKE_JOBS)
        for i, job in enumerate(jobs):
            self.renders += 1
            path = Path(job["state_bytes"].decode())
            gain = 10 ** ((read_output_volume_db(path) - self.ref_db) / 20)
            kw = dict(_FAKE_JOBS[names[i % len(names)]])
            boost = self.vel_high_boost if names[i % len(names)] == "vel_high" else 1.0
            kw["amp"] = kw["amp"] * self.base_amp * gain * boost
            left, right = _synth_tone(f0_hz=65.4, dur_s=0.60, total_s=job["total_s"], **kw)
            out.append((0.5 * (left + right), 0.5 * (left - right), SR))
        return out


class LevelFixAndCacheTests(unittest.TestCase):
    """Level and peaks are data; validated files are cached and never rendered twice."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        clear_audio_cache()
        self.addCleanup(clear_audio_cache)
        self.vital = self.root / "hot.vital"
        create_vital_preset(self.vital, "Hot Bass", "bass", **vital_sketch("bass"))
        self.surge = self.root / "hot.fxp"
        create_surge_preset(self.surge, "Hot Bass", "bass", **surge_sketch("bass"))

    def _run(self, fake: _FakeAu, items, **kwargs):  # noqa: ANN001
        with mock.patch.multiple(
            "pazo.audio_validate",
            run_au_render_batch=fake.run,
            prepare_vital_au_state=fake.prepare,
            prepare_surge_au_state=fake.prepare,
        ):
            return validate_audio_items(items, **kwargs)

    def test_level_and_peaks_are_data_never_a_failure(self) -> None:
        for path in (self.vital, self.surge):
            for amp in (1.6, 0.03):  # hot (peaks over 0 dBFS) and quiet: both the DAW fader's job
                with self.subTest(path.suffix, amp=amp):
                    clear_audio_cache()
                    start_db = read_output_volume_db(path)
                    res = self._run(_FakeAu(ref_db=start_db, base_amp=amp), [{"path": str(path), "role": "bass"}])
                    item = res["results"][0]
                    self.assertEqual(res["status"], "passed", item)
                    self.assertEqual(item["violations"], [])
                    self.assertNotIn("fix", item)
                    self.assertIn("rms_db", item["metrics"])
                    self.assertIn("peak", item["metrics"])
                    self.assertEqual(read_output_volume_db(path), start_db)  # the file is never changed
        hot = self._run(_FakeAu(ref_db=read_output_volume_db(self.vital), base_amp=1.6), [{"path": str(self.vital), "role": "bass"}])
        self.assertGreater(hot["results"][0]["metrics"]["peak"], 0.98)

    def test_passed_unchanged_file_is_not_rendered_again(self) -> None:
        start_db = read_output_volume_db(self.vital)
        fake = _FakeAu(ref_db=start_db, base_amp=0.30)
        first = self._run(fake, [{"path": str(self.vital), "role": "bass"}])
        self.assertEqual(first["status"], "passed", first)
        self.assertNotIn("fix", first["results"][0])
        self.assertEqual(fake.phase_modes, [True, False])
        self.assertEqual(set(first["results"][0]["metrics"]["held_note"]), {"deterministic", "natural"})
        renders = fake.renders
        second = self._run(fake, [{"path": str(self.vital), "role": "bass"}])
        self.assertEqual(fake.renders, renders)
        self.assertTrue(second["results"][0]["cached"])
        self.assertEqual(second["results"][0]["metrics"], first["results"][0]["metrics"])
        # A different role or a changed file renders again.
        self._run(fake, [{"path": str(self.vital), "role": "melody"}])
        self.assertGreater(fake.renders, renders)
        renders = fake.renders
        self.vital.write_text(self.vital.read_text(encoding="utf-8").replace('"Hot Bass"', '"Hot Bass 2"'), encoding="utf-8")
        third = self._run(fake, [{"path": str(self.vital), "role": "bass"}])
        self.assertGreater(fake.renders, renders)
        self.assertFalse(third["results"][0].get("cached", False))

    def test_failed_results_are_never_cached(self) -> None:
        fake = _FakeAu(ref_db=read_output_volume_db(self.vital), base_amp=1e-4)  # silent
        self.assertEqual(self._run(fake, [{"path": str(self.vital), "role": "bass"}])["status"], "failed")
        renders = fake.renders
        self._run(fake, [{"path": str(self.vital), "role": "bass"}])
        self.assertGreater(fake.renders, renders)


class SyntheticAudioMetricsTests(unittest.TestCase):
    def test_wav_roundtrip_and_self_match_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wav_a = Path(td) / "ref.wav"
            wav_b = Path(td) / "bright.wav"
            l_a, r_a = _synth_tone(f0_hz=261.63, amp=0.30, harmonics=((1, 1.0), (2, 0.3), (3, 0.1)))
            l_b, r_b = _synth_tone(
                f0_hz=261.63,
                amp=0.30,
                harmonics=((1, 1.0), (2, 0.8), (4, 0.6), (6, 0.5), (8, 0.4)),
                stereo_pan_side=0.35,
            )
            write_wav(wav_a, l_a, r_a, sr=SR)
            write_wav(wav_b, l_b, r_b, sr=SR)

            mono, side, sr = read_wav(wav_a)
            self.assertEqual(sr, SR)
            self.assertEqual(len(mono), len(l_a))
            self.assertLess(float(np.max(np.abs(side))), 1e-5)

            same = compare_wavs(wav_a, wav_a, off_s=0.60)
            self.assertAlmostEqual(same["distance"], 0.0, places=4)

            diff = compare_wavs(wav_a, wav_b, off_s=0.60)
            self.assertGreater(diff["distance"], 3.0)
            self.assertGreater(diff["terms"]["bands"], 2.0)
            self.assertGreater(diff["terms"]["stereo"], 0.15)

            mcp_res = tool_compare_preset_audio(reference_wav=str(wav_a), render_wav=str(wav_b), off_s=0.60)
            self.assertTrue(mcp_res["ok"])
            self.assertAlmostEqual(mcp_res["distance"], diff["distance"], places=3)

    def test_evaluate_role_audio_synthetic_bass_pass_and_failures(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            dur_s = 0.60
            specs = {
                "base": dict(f0_hz=65.4, amp=0.30, harmonics=((1, 1.0), (2, 0.35), (4, 0.12))),
                "vel_low": dict(f0_hz=65.4, amp=0.22, harmonics=((1, 1.0), (2, 0.12))),
                "vel_high": dict(f0_hz=65.4, amp=0.36, harmonics=((1, 1.0), (2, 0.5), (6, 0.3), (18, 0.25))),
                "cc1_high": dict(f0_hz=65.4, amp=0.35, harmonics=((1, 1.0), (4, 0.5), (12, 0.4), (22, 0.35))),
                "cc74_high": dict(f0_hz=65.4, amp=0.30, harmonics=((1, 1.0), (2, 0.35), (8, 0.25)), tail_amp=0.35),
            }
            analysed = {}
            for name, kw in specs.items():
                wp = td_p / f"{name}.wav"
                l, r = _synth_tone(dur_s=dur_s, **kw)
                write_wav(wp, l, r, sr=SR)
                analysed[name] = analyse_wav(wp, dur_s, compute_low_stereo=(name == "base"))

            violations, warnings, metrics = evaluate_role_audio("bass", analysed, dur_s)
            self.assertEqual((violations, warnings), ([], []))
            self.assertLess(metrics["bass_low_stereo"], 0.05)
            self.assertGreater(metrics["vel_centroid_pct"], 10.0)
            self.assertGreater(metrics["cc1_centroid_pct"], 12.0)
            self.assertGreater(metrics["cc74_tail_db"], 1.5)

            bad_stereo = dict(analysed)
            wp_wide = td_p / "wide_bass.wav"
            l_w, r_w = _synth_tone(f0_hz=65.4, dur_s=dur_s, amp=0.30, stereo_pan_side=0.50)
            write_wav(wp_wide, l_w, r_w, sr=SR)
            bad_stereo["base"] = analyse_wav(wp_wide, dur_s, compute_low_stereo=True)
            v_wide, w_wide, m_wide = evaluate_role_audio("bass", bad_stereo, dur_s)
            self.assertFalse(any("bass" in v for v in v_wide + w_wide), v_wide + w_wide)  # a wide bass is a mix choice
            self.assertGreater(m_wide["bass_low_stereo"], 0.20)

            bad_clip = dict(analysed)
            wp_clip = td_p / "clip.wav"
            l_c, r_c = _synth_tone(f0_hz=65.4, dur_s=dur_s, amp=1.05)
            write_wav(wp_clip, l_c, r_c, sr=SR)
            bad_clip["cc1_high"] = analyse_wav(wp_clip, dur_s)
            v_clip, w_clip, m_clip = evaluate_role_audio("bass", bad_clip, dur_s)
            self.assertFalse(any("peak" in v or "clip" in v for v in v_clip + w_clip), v_clip + w_clip)  # peaks are data
            self.assertGreater(m_clip["cc1_peak"], 0.98)

            bad_vel = dict(analysed)
            bad_vel["vel_high"] = analysed["vel_low"]
            v_vel, w_vel, m_vel = evaluate_role_audio("bass", bad_vel, dur_s)
            self.assertEqual(v_vel, [])  # whether a lane should respond is the design's choice
            self.assertTrue(w_vel[0].startswith("velocity 60->115 changes nothing audible"), w_vel)
            self.assertEqual(m_vel["responses"], {"velocity": {"audible": False}, "cc1": {"audible": True}, "cc74": {"audible": True}})

            bad_cc74 = dict(analysed)
            bad_cc74["cc74_high"] = analysed["base"]
            v_cc74, w_cc74, m_cc74 = evaluate_role_audio("bass", bad_cc74, dur_s)
            self.assertEqual(v_cc74, [])
            self.assertTrue(w_cc74[0].startswith("CC 74 0->127 changes nothing audible"), w_cc74)
            self.assertFalse(m_cc74["responses"]["cc74"]["audible"])

    def test_evaluate_role_audio_melody_vibrato_and_chord_peak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            dur_s = 0.60
            specs = {
                "base": dict(f0_hz=261.63, amp=0.30, harmonics=((1, 1.0), (2, 0.3))),
                "vel_low": dict(f0_hz=261.63, amp=0.22, harmonics=((1, 1.0), (2, 0.15))),
                "vel_high": dict(f0_hz=261.63, amp=0.35, harmonics=((1, 1.0), (2, 0.5), (5, 0.4), (9, 0.3))),
                "cc1_high": dict(f0_hz=261.63, amp=0.30, harmonics=((1, 1.0), (2, 0.3)), vibrato_cents=35.0),
                "cc74_high": dict(f0_hz=261.63, amp=0.30, harmonics=((1, 1.0), (2, 0.3)), stereo_pan_side=0.25),
            }
            analysed = {}
            for name, kw in specs.items():
                wp = td_p / f"{name}.wav"
                l, r = _synth_tone(dur_s=dur_s, **kw)
                write_wav(wp, l, r, sr=SR)
                analysed[name] = analyse_wav(wp, dur_s)

            violations, warnings, metrics = evaluate_role_audio("melody", analysed, dur_s)
            self.assertEqual((violations, warnings), ([], []))
            self.assertGreaterEqual(metrics["cc1_drift_cents"], 8.0)

            bad_ch = dict(analysed)
            l_ch, r_ch = _synth_tone(f0_hz=130.8, dur_s=0.80, total_s=1.65, amp=1.02)
            bad_ch["chord"] = analyse_audio_arrays(0.5 * (l_ch + r_ch), 0.5 * (l_ch - r_ch), SR, 0.80, spectral=False)
            v_ch, w_ch, m_ch = evaluate_role_audio("chords", bad_ch, 0.80)
            self.assertFalse(any("audio(chord)" in v for v in v_ch + w_ch), v_ch + w_ch)
            self.assertGreater(m_ch["chord_peak"], 0.98)

    def test_the_kick_note_is_where_its_sweep_comes_to_rest(self) -> None:
        t = np.arange(int(0.9 * SR), dtype=np.float64) / SR - LEAD_IN_S

        def kick(start_hz: float, sweep_s: float, decay_s: float, note_hz: float = 65.41) -> np.ndarray:
            on = np.clip(t, 0.0, None)
            phase = 2 * math.pi * (note_hz * on + (start_hz - note_hz) * sweep_s * (1.0 - np.exp(-on / sweep_s)))
            return np.where(t >= 0.0, np.sin(phase) * np.exp(-on / decay_s), 0.0)

        # A short sweep and one that is still a whole tone high 200 ms after the hit.
        for sweep_s, decay_s in ((0.020, 0.30), (0.070, 0.50)):
            with self.subTest(sweep_s=sweep_s):
                hz = measure_kick_fundamental_hz(kick(260.0, sweep_s, decay_s), SR)
                self.assertLess(abs(1200 * math.log2(hz / 65.41)), 40.0)
        # A rumble a fourth below, louder than what is left of the kick later on, is not its note.
        rumble = 0.8 * np.sin(2 * math.pi * 49.0 * t) * np.clip((t - 0.20) / 0.10, 0.0, 1.0)
        hz = measure_kick_fundamental_hz(kick(200.0, 0.015, 0.15) + rumble, SR)
        self.assertLess(abs(1200 * math.log2(hz / 65.41)), 40.0)
        self.assertIsNone(measure_kick_fundamental_hz(np.zeros_like(t), SR))

    def test_evaluate_reza_kit_and_voice_synthetic(self) -> None:
        voices_meta = [{"index": i, "midi_note": 36 + i, "mute": 0} for i in range(4)]
        l_kick, r_kick = _synth_tone(f0_hz=55.0, dur_s=0.25, total_s=0.60, amp=0.45, harmonics=((1, 1.0),))
        l_hit, r_hit = _synth_tone(f0_hz=220.0, dur_s=0.12, total_s=0.60, amp=0.35)
        l_master, r_master = _synth_tone(f0_hz=110.0, dur_s=0.20, total_s=0.60, amp=0.70)

        kick_an = analyse_audio_arrays(0.5 * (l_kick + r_kick), 0.5 * (l_kick - r_kick), SR, 0.25, spectral=False)
        hit_an = analyse_audio_arrays(0.5 * (l_hit + r_hit), 0.5 * (l_hit - r_hit), SR, 0.12, spectral=False)
        master_an = analyse_audio_arrays(0.5 * (l_master + r_master), 0.5 * (l_master - r_master), SR, 0.20, spectral=False)

        # Passing kit tuned to A (55 Hz)
        v_ok, m_ok = evaluate_reza_kit_audio(voices_meta, [kick_an, hit_an, hit_an, hit_an], master_an, kit_key="A")
        self.assertEqual(v_ok, [], v_ok)
        self.assertAlmostEqual(m_ok["kick_a_f0_hz"], 55.0, delta=1.5)
        self.assertLess(abs(m_ok["kick_a_cents_error"]), 30.0)

        # Wrong kit_key (D# is 6 semitones away from A) fails kick pitch check
        v_pitch, _ = evaluate_reza_kit_audio(voices_meta, [kick_an, hit_an, hit_an, hit_an], master_an, kit_key="D#")
        self.assertTrue(any("kick-pitch" in v for v in v_pitch), v_pitch)

        # Silent voice fails
        zeros = np.zeros_like(l_hit)
        silent_an = analyse_audio_arrays(zeros, zeros, SR, 0.12, spectral=False)
        v_sil, _ = evaluate_reza_kit_audio(voices_meta, [kick_an, silent_an, hit_an, hit_an], master_an)
        self.assertTrue(any("voice 1" in v and "silent" in v for v in v_sil), v_sil)

        # A hot combined hit is data, not a failure
        l_clip, r_clip = _synth_tone(f0_hz=110.0, dur_s=0.20, total_s=0.60, amp=1.05)
        clip_an = analyse_audio_arrays(0.5 * (l_clip + r_clip), 0.5 * (l_clip - r_clip), SR, 0.20, spectral=False)
        v_mclip, m_mclip = evaluate_reza_kit_audio(voices_meta, [kick_an, hit_an, hit_an, hit_an], clip_an)
        self.assertEqual(v_mclip, [], v_mclip)
        self.assertGreater(m_mclip["master_peak"], 0.98)

        # Single voice check passes
        vv_ok, mv_ok = evaluate_reza_voice_audio({"index": 0, "midi_note": 36}, kick_an, kit_key="A")
        self.assertEqual(vv_ok, [], vv_ok)
        self.assertLess(abs(mv_ok["kick_a_cents_error"]), 30.0)

    def test_validate_audio_returns_unavailable_cleanly_on_non_macos(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vp = Path(td) / "bass.vital"
            create_vital_preset(vp, "Non Mac Bass", "bass", **vital_sketch())
            res = validate_audio_items([{"path": str(vp), "role": "bass"}], render=True, platform_name="linux")
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["status"], "unavailable")
            self.assertEqual(res["unavailable"], 1)
            self.assertIn("macOS-only", res["reason"])


class LiveAuValidationTests(unittest.TestCase):
    @unittest.skipUnless(
        all(check_au_availability(k)[0] for k in ("vital", "surge", "reza")),
        "macOS AU host or Vital/Surge XT/Reza AU components not installed",
    )
    def test_unified_validate_audio_batch_vital_surge_reza_and_wav_match(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            items: list[dict[str, str]] = []

            for role in ("bass", "chords", "arpeggio", "melody", "pad"):
                vp = td_p / f"vital_{role}.vital"
                create_vital_preset(vp, f"AU Vital {role.title()}", role, **vital_sketch(role))
                items.append({"path": str(vp), "role": role})

                sp = td_p / f"surge_{role}.fxp"
                create_surge_preset(sp, f"AU Surge {role.title()}", role, **surge_sketch(role))
                items.append({"path": str(sp), "role": role})

            kit_p = td_p / "test.rezakit"
            kit_p.write_text(_minimal_reza_kit_xml(), encoding="utf-8")
            items.append({"path": str(kit_p), "kit_key": "A"})

            voice_p = td_p / "kick.rezavoice"
            voice_p.write_text(_minimal_reza_voice_xml(), encoding="utf-8")
            items.append({"path": str(voice_p), "kit_key": "A"})

            res = tool_validate_audio(items=items, render=True)
            self.assertTrue(res["ok"], f"Unified AU validation failed: {res}")
            self.assertEqual(res["status"], "passed")
            self.assertEqual(res["exit_code"], 0)
            self.assertEqual(res["total"], 12)
            self.assertEqual(res["failed"], 0)

            by_kind = {r["kind"]: r for r in res["results"]}
            self.assertIn("vital", by_kind)
            self.assertIn("surge", by_kind)
            self.assertIn("reza_kit", by_kind)
            self.assertIn("reza_voice", by_kind)
            self.assertEqual(len(by_kind["reza_kit"]["metrics"]["voices"]), 16)
            self.assertLess(abs(by_kind["reza_kit"]["metrics"]["kick_a_cents_error"]), 100.0)

            # Verify compare_preset_audio via unified AU engine for Vital and Surge XT
            ref_wav = td_p / "ref_bass.wav"
            l, r = _synth_tone(f0_hz=65.4, dur_s=0.60, amp=0.30)
            write_wav(ref_wav, l, r, sr=SR)

            cmp_v = tool_compare_preset_audio(
                reference_wav=str(ref_wav),
                preset_path=str(td_p / "vital_bass.vital"),
                note=36,
                dur_s=0.60,
            )
            self.assertTrue(cmp_v["ok"], cmp_v)
            self.assertEqual(cmp_v["synth"], "vital")
            self.assertIn("bands", cmp_v["terms"])

            cmp_s = tool_compare_preset_audio(
                reference_wav=str(ref_wav),
                preset_path=str(td_p / "surge_bass.fxp"),
                note=36,
                dur_s=0.60,
            )
            self.assertTrue(cmp_s["ok"], cmp_s)
            self.assertEqual(cmp_s["synth"], "surge")
            self.assertIn("centroid", cmp_s["terms"])


if __name__ == "__main__":
    unittest.main()


def test_held_note_reports_width_and_timbre_without_quality_thresholds():
    from pazo.audio_validate import measure_held_note

    t = np.arange(int(SR * 3.15)) / SR
    mid = 0.2 * np.sin(2 * np.pi * 220 * t)
    side = np.zeros_like(mid)
    static = measure_held_note(mid, side, SR, 3.0)
    assert static["stereo_width"] == 0
    assert static["centroid_span_semitones"] < 0.01
    moving = mid + 0.2 * (t / 3.15) * np.sin(2 * np.pi * 3300 * t)
    wide = measure_held_note(moving, 0.5 * moving, SR, 3.0)
    assert wide["side_mid_ratio"] == 0.5
    assert wide["centroid_span_semitones"] > 1
    assert wide["high_band_span_db"] > 1
    short = mid.copy()
    short[t > 0.2] = 0
    assert measure_held_note(short, side, SR, 3.0)["centroid_span_semitones"] is None


def test_zero_lfo_magnitude_warns_on_existing_patch(tmp_path):
    from pazo.surge_author import edit_surge_preset

    path = tmp_path / "Motion.fxp"
    create_surge_preset(path, "Motion", "pad", **surge_sketch("pad"))
    edit_surge_preset(path, params={"lfo1_amp": 0}, modulations=[
        {"source": "lfo1", "destination": "osc1_param0", "depth": 0.2},
    ])
    result = validate_audio_items([{"path": str(path), "role": "pad"}], render=False)
    assert result["status"] == "passed"
    assert "magnitude is zero" in result["results"][0]["warnings"][0]
    edit_surge_preset(path, params={"lfo1_amp": 1})
    result = validate_audio_items([{"path": str(path), "role": "pad"}], render=False)
    assert not result["results"][0]["warnings"]
