"""Unified standalone offline audio validator for Vital, Surge XT, and Reza.

Detects asset type strictly by file extension:
  - `.vital`     -> Vital preset (JSON contract + AU audio thresholds)
  - `.fxp`       -> Surge XT preset (XML/UI contract + AU audio thresholds)
  - `.rezakit`   -> Reza 16-voice drum kit (XML contract + 16-voice/master/Kick A pitch checks)
  - `.rezavoice` -> Reza single-voice preset (XML contract + voice health/headroom checks)

Enforces identical per-role audio thresholds for Vital and Surge XT. They check mix
health and that the MIDI lanes are audible, never which timbre the author chose:
  1. Health: active RMS in [-18.0, -9.0] dBFS ([-24.0, -10.0] for chords/pad, which play
     stacked), peak < 0.98, non-silent (> -40 dBFS)
  2. Bass low-end mono (< 120 Hz): S / (M + S) < 0.20
  3. Velocity response (v=60 -> v=115): any audible change (level, timbre, stereo, tail)
  4. CC 1 response (0 -> 127): any audible change (level, timbre, stereo, tail, or pitch)
  5. CC 74 response (0 -> 127): any audible change (level, timbre, stereo, tail, or pitch)
  6. 4-note chord headroom (chords & pad, v=120): non-silent and peak < 0.98

Enforces Reza audio checks:
  1. No unmuted voice is silent (active RMS > -45 dBFS and peak > 0.01)
  2. Per-voice peak (< 0.98) and active RMS reported
  3. Combined master hit (Kick A + Snare A + Clap + Open Hat) does not saturate/clip (peak < 0.98)
  4. Kick A fundamental within +/- 100 cents of `kit_key` tonic when `kit_key` is provided

Uses Pazo's single optional macOS AudioUnit offline host (`src/pazo/au_render.py`).
When unavailable (non-macOS, missing Xcode CLT / `swiftc`, or missing AU component),
returns `status="unavailable"` with an explicit reason without failing.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

from . import audio_match
from .au_render import (
    AuRenderError,
    AuUnavailableError,
    DEFAULT_SAMPLE_RATE,
    prepare_reza_kit_au_state,
    prepare_reza_voice_au_state,
    prepare_surge_au_state,
    prepare_vital_au_state,
    render_preset_note,
    run_au_render_batch,
)
from .builders.reza_state import (
    PITCH_CLASS_MAP,
    validate_reza_voice_xml,
    validate_reza_xml,
)
from .builders.surge_state import (
    infer_surge_role,
    load_surge_xml,
    normalize_surge_role,
    validate_surge_patch,
)
from .builders.vital_state import (
    infer_vital_role,
    normalize_vital_role,
    validate_vital_preset,
)

LEAD_IN_S = 0.050
ACTIVE_RMS_DROP_DB = 20.0
SILENCE_DB = -40.0
REZA_VOICE_SILENCE_DB = -45.0
REZA_VOICE_MIN_PEAK = 0.01
REZA_KICK_MAX_CENTS_ERROR = 100.0
PEAK_LIMIT = 0.98
RMS_MIN_DB = -18.0
RMS_MAX_DB = -9.0
# Chords and pads are heard stacked: a single note sits lower so the 4-note chord keeps headroom.
ROLE_RMS_RANGE_DB: dict[str, tuple[float, float]] = {"chords": (-24.0, -10.0), "pad": (-24.0, -10.0)}

# "Audible change" thresholds shared by velocity, CC 1 and CC 74 checks.
RESP_CENTROID = 0.05
RESP_HI1K_DB = 1.0
RESP_LEVEL_DB = 1.5
RESP_STEREO = 0.03
RESP_TAIL_DB = 1.5
RESP_DRIFT_CENTS = 8.0
BASS_LOW_STEREO_MAX = 0.20

ROLE_AUDIO_SPEC: dict[str, dict[str, Any]] = {
    "bass": {
        "ref_note": 36,
        "dur_s": 0.60,
        "total_s": 1.10,
        "chord": None,
    },
    "melody": {
        "ref_note": 60,
        "dur_s": 0.60,
        "total_s": 1.10,
        "chord": None,
    },
    "arpeggio": {
        "ref_note": 60,
        "dur_s": 0.25,
        "total_s": 0.85,
        "chord": None,
    },
    "chords": {
        "ref_note": 48,
        "dur_s": 0.80,
        "total_s": 1.60,
        "chord": {"notes": (48, 55, 59, 64), "vel": 120, "dur_s": 0.90, "total_s": 1.80},
    },
    "pad": {
        "ref_note": 48,
        "dur_s": 1.80,
        "total_s": 2.80,
        "chord": {"notes": (48, 55, 59, 64), "vel": 120, "dur_s": 2.00, "total_s": 3.00},
    },
}

SUPPORTED_AUDIO_EXTENSIONS: dict[str, str] = {
    ".vital": "vital",
    ".fxp": "surge",
    ".rezakit": "reza_kit",
    ".rezavoice": "reza_voice",
}


# ---------------------------------------------------------------------------
# Low-level signal measurement helpers (shared by WAV tests & AU validator)
# ---------------------------------------------------------------------------


def _stereo_rms_db(mono: np.ndarray, side: np.ndarray) -> float:
    if len(mono) == 0:
        return audio_match.FLOOR_DB
    rms = math.sqrt(float(np.mean(mono * mono + side * side)))
    return float(audio_match.db(rms))


def _low_band_stereo_ratio(mono: np.ndarray, side: np.ndarray, sr: int, cutoff_hz: float = 120.0) -> float:
    """Compute side_rms / (mid_rms + side_rms) strictly below cutoff_hz via windowed FFT."""
    n = len(mono)
    if n < 16:
        return 0.0
    win = np.hanning(n)
    m_spec = np.fft.rfft(mono * win)
    s_spec = np.fft.rfft(side * win)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    mask = (freqs > 0.0) & (freqs < cutoff_hz)
    if not mask.any():
        return 0.0
    m_rms = math.sqrt(float(np.sum(np.abs(m_spec[mask]) ** 2)))
    s_rms = math.sqrt(float(np.sum(np.abs(s_spec[mask]) ** 2)))
    denom = m_rms + s_rms
    return (s_rms / denom) if denom > 1e-12 else 0.0


def measure_kick_fundamental_hz(
    mono: np.ndarray,
    sr: int,
    *,
    lead_in_s: float = LEAD_IN_S,
    win_start_s: float = 0.035,
    win_end_s: float = 0.220,
) -> float | None:
    """Estimate Kick A body fundamental frequency in Hz (28..130 Hz) after the attack transient."""
    mono = np.asarray(mono, dtype=np.float64)
    i0 = min(len(mono), int(round((lead_in_s + win_start_s) * sr)))
    i1 = min(len(mono), int(round((lead_in_s + win_end_s) * sr)))
    if i1 - i0 < 256:
        return None
    seg = mono[i0:i1]
    if float(np.max(np.abs(seg))) < 1e-5:
        return None
    windowed = seg * np.hanning(len(seg))
    nfft = 65536
    spec = np.abs(np.fft.rfft(windowed, nfft))
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    mask = (freqs >= 28.0) & (freqs <= 130.0)
    if not mask.any():
        return None
    sub_spec = spec[mask]
    peak_idx = int(np.argmax(sub_spec))
    if float(sub_spec[peak_idx]) <= 0.0:
        return None
    return float(freqs[mask][peak_idx])


def pitch_class_cents_error(f0_hz: float, kit_key: str) -> float | None:
    """Return signed pitch-class error in cents [-600, +600] between `f0_hz` and `kit_key`."""
    norm_key = kit_key.strip()
    if not norm_key:
        return None
    norm_key = norm_key[0].upper() + norm_key[1:]
    target_pc = PITCH_CLASS_MAP.get(norm_key)
    if target_pc is None or f0_hz <= 0.0:
        return None
    midi = 69.0 + 12.0 * math.log2(f0_hz / 440.0)
    delta_st = ((midi % 12.0) - float(target_pc) + 6.0) % 12.0 - 6.0
    return delta_st * 100.0


def analyse_audio_arrays(
    mono: np.ndarray,
    side: np.ndarray,
    sr: int,
    dur_s: float,
    *,
    lead_in_s: float = LEAD_IN_S,
    compute_low_stereo: bool = False,
    spectral: bool = True,
) -> dict[str, Any]:
    """Vectorized measurement of peak, active/note/tail RMS, centroid, >1 kHz energy, and stereo."""
    mono = np.asarray(mono, dtype=np.float64)
    side = np.asarray(side, dtype=np.float64)
    left = mono + side
    right = mono - side
    peak = float(max(np.max(np.abs(left)), np.max(np.abs(right)))) if len(mono) else 0.0

    env = np.sqrt(mono * mono + side * side)
    env_peak = float(np.max(env)) if len(env) else 0.0
    if env_peak <= 0.0:
        x = np.zeros(int(sr * audio_match.WIN_S), dtype=np.float64)
        s = np.zeros(int(sr * audio_match.WIN_S), dtype=np.float64)
    else:
        start = int(np.argmax(env >= env_peak * (10.0 ** (audio_match.ONSET_DB / 20.0))))
        x = mono[start:]
        s = side[start:]

    hop = int(round(audio_match.HOP_S * sr))
    win = int(round(audio_match.WIN_S * sr))
    nfr = max(1, int(math.ceil(len(x) / hop)))
    xp = np.concatenate((np.zeros(win // 2), x, np.zeros(win)))
    sp = np.concatenate((np.zeros(win // 2), s, np.zeros(win)))

    c0 = win // 2 - hop // 2
    c_end = c0 + nfr * hop
    cx = xp[c0:c_end].reshape(nfr, hop)
    cs = sp[c0:c_end].reshape(nfr, hop)
    m_rms = np.sqrt(np.mean(cx * cx, axis=1))
    s_rms = np.sqrt(np.mean(cs * cs, axis=1))
    tot_rms = np.sqrt(m_rms * m_rms + s_rms * s_rms)
    rms_db = audio_match.db(tot_rms)
    denom = m_rms + s_rms
    stereo_frames = np.where(denom > 1e-12, s_rms / np.where(denom > 1e-12, denom, 1.0), math.nan)

    peak_frame_db = float(np.max(rms_db)) if len(rms_db) else audio_match.FLOOR_DB
    if peak_frame_db <= audio_match.FLOOR_DB + 1.0:
        active_rms_db = audio_match.FLOOR_DB
        centroid_hz = math.nan
        stereo_mean = 0.0
        hi1k_db = audio_match.BAND_FLOOR_DB
    else:
        act = rms_db >= peak_frame_db - ACTIVE_RMS_DROP_DB
        active_rms_db = float(10.0 * math.log10(float(np.mean(10.0 ** (rms_db[act] / 10.0)))))
        weights = np.where(act, 10.0 ** ((rms_db - peak_frame_db) / 20.0), 0.0)
        stereo_mean = audio_match.wmean(stereo_frames, weights)

        if spectral:
            act_idx = np.nonzero(act)[0]
            window = np.hanning(win)
            nfft = 1 << int(math.ceil(math.log2(win * 4)))
            freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
            hi_mask = freqs >= 1000.0
            offsets = act_idx[:, None] * hop + np.arange(win)[None, :]
            segs_m = xp[offsets] * window
            segs_s = sp[offsets] * window
            spec_m = np.abs(np.fft.rfft(segs_m, nfft, axis=1))
            spec_s = np.abs(np.fft.rfft(segs_s, nfft, axis=1))
            power = spec_m * spec_m + spec_s * spec_s
            total = power.sum(axis=1)
            safe_tot = np.where(total > 0.0, total, 1.0)
            c_act = np.where(total > 0.0, (power @ freqs) / safe_tot, math.nan)
            hi_ratio = np.where(total > 0.0, power[:, hi_mask].sum(axis=1) / safe_tot, 0.0)
            hi_act = np.where(
                total > 0.0,
                np.maximum(10.0 * np.log10(np.maximum(hi_ratio, 1e-30)), audio_match.BAND_FLOOR_DB),
                math.nan,
            )
            w_act = weights[act_idx]
            centroid_hz = audio_match.wmean(c_act, w_act)
            hi1k_db = audio_match.wmean(hi_act, w_act)
        else:
            centroid_hz = math.nan
            hi1k_db = audio_match.BAND_FLOOR_DB

    i_on = min(int(round(lead_in_s * sr)), len(mono))
    i_off = min(int(round((lead_in_s + dur_s) * sr)), len(mono))
    note_rms_db = _stereo_rms_db(mono[i_on:i_off], side[i_on:i_off])

    i_tail = min(int(round((lead_in_s + dur_s + 0.050) * sr)), len(mono))
    tail_rms_db = _stereo_rms_db(mono[i_tail:], side[i_tail:])

    low_stereo = _low_band_stereo_ratio(mono[i_on:], side[i_on:], sr, 120.0) if compute_low_stereo else None

    return {
        "mono": mono,
        "side": side,
        "sr": sr,
        "rms_db_frames": rms_db,
        "stereo_frames": stereo_frames,
        "peak_frame_db": peak_frame_db,
        "peak": peak,
        "active_rms_db": active_rms_db,
        "note_rms_db": note_rms_db,
        "centroid_hz": centroid_hz,
        "hi1k_db": hi1k_db,
        "stereo_mean": stereo_mean,
        "tail_rms_db": tail_rms_db,
        "low_stereo_120hz": low_stereo,
    }


def analyse_wav(
    wav_path: str | Path,
    dur_s: float,
    *,
    lead_in_s: float = LEAD_IN_S,
    compute_low_stereo: bool = False,
    spectral: bool = True,
) -> dict[str, Any]:
    mono, side, sr = audio_match.read_wav(wav_path)
    return analyse_audio_arrays(
        mono,
        side,
        sr,
        dur_s,
        lead_in_s=lead_in_s,
        compute_low_stereo=compute_low_stereo,
        spectral=spectral,
    )


def _stereo_frame_delta(res_a: dict[str, Any], res_b: dict[str, Any]) -> float:
    ra, rb = res_a["rms_db_frames"], res_b["rms_db_frames"]
    sa, sb = res_a["stereo_frames"], res_b["stereo_frames"]
    n = max(len(ra), len(rb))
    if len(ra) < n:
        ra = np.concatenate((ra, np.full(n - len(ra), audio_match.FLOOR_DB)))
        sa = np.concatenate((sa, np.full(n - len(sa), math.nan)))
    if len(rb) < n:
        rb = np.concatenate((rb, np.full(n - len(rb), audio_match.FLOOR_DB)))
        sb = np.concatenate((sb, np.full(n - len(sb), math.nan)))
    top = max(res_a["peak_frame_db"], res_b["peak_frame_db"])
    lvl = np.maximum(ra, rb)
    act = lvl > top + audio_match.ACTIVE_DB
    w = np.where(act, 10.0 ** ((lvl - top) / 20.0), 0.0)
    return audio_match.wmean(np.abs(sa - sb), w)


def _compute_pitch_drift_cents(res_a: dict[str, Any], res_b: dict[str, Any], dur_s: float) -> float:
    fa = audio_match.analyse(res_a["mono"], res_a["side"], res_a["sr"])
    fb = audio_match.analyse(res_b["mono"], res_b["side"], res_b["sr"])
    _, _, terms, _, _ = audio_match.compare_features(fa, fb, dur_s)
    return float(terms["drift"])


def build_role_render_jobs(role: str) -> tuple[list[tuple[str, tuple[int, ...], float, float, int, int, int]], float]:
    spec = ROLE_AUDIO_SPEC[role]
    note = int(spec["ref_note"])
    dur_s = float(spec["dur_s"])
    total_s = float(spec["total_s"]) + LEAD_IN_S
    jobs: list[tuple[str, tuple[int, ...], float, float, int, int, int]] = [
        ("base", (note,), dur_s, total_s, 100, 0, 0),
        ("vel_low", (note,), dur_s, total_s, 60, 0, 0),
        ("vel_high", (note,), dur_s, total_s, 115, 0, 0),
        ("cc1_high", (note,), dur_s, total_s, 100, 127, 0),
        ("cc74_high", (note,), dur_s, total_s, 100, 0, 127),
    ]
    if spec["chord"] is not None:
        ch = spec["chord"]
        jobs.append(
            ("chord", tuple(ch["notes"]), float(ch["dur_s"]), float(ch["total_s"]) + LEAD_IN_S, int(ch["vel"]), 0, 0)
        )
    return jobs, dur_s


# ---------------------------------------------------------------------------
# Role evaluation (Vital & Surge XT) and Drum Kit / Voice evaluation (Reza)
# ---------------------------------------------------------------------------


def _response_deltas(base: dict[str, Any], other: dict[str, Any], dur_s: float) -> dict[str, float]:
    """Measure how much `other` differs audibly from `base` (any direction)."""
    if base["centroid_hz"] > 0 and other["centroid_hz"] > 0:
        c_chg = max(other["centroid_hz"] / base["centroid_hz"], base["centroid_hz"] / other["centroid_hz"]) - 1.0
    else:
        c_chg = 0.0
    if max(other["tail_rms_db"], base["tail_rms_db"]) > -65.0:
        tail = abs(other["tail_rms_db"] - base["tail_rms_db"])
    else:
        tail = 0.0
    deltas = {
        "centroid_pct": c_chg * 100.0,
        "hi1k_db": abs(other["hi1k_db"] - base["hi1k_db"]),
        "level_db": abs(other["active_rms_db"] - base["active_rms_db"]),
        "stereo": max(abs(other["stereo_mean"] - base["stereo_mean"]), _stereo_frame_delta(base, other)),
        "tail_db": tail,
        "drift_cents": 0.0,
    }
    if not _is_audible(deltas):
        deltas["drift_cents"] = _compute_pitch_drift_cents(base, other, dur_s)
    return deltas


def _is_audible(d: dict[str, float]) -> bool:
    return (
        d["centroid_pct"] >= RESP_CENTROID * 100.0
        or d["hi1k_db"] >= RESP_HI1K_DB
        or d["level_db"] >= RESP_LEVEL_DB
        or d["stereo"] >= RESP_STEREO
        or d["tail_db"] >= RESP_TAIL_DB
        or d["drift_cents"] >= RESP_DRIFT_CENTS
    )


def _describe_deltas(d: dict[str, float]) -> str:
    return (
        f"centroid {d['centroid_pct']:.1f}%, |Δ>1kHz| {d['hi1k_db']:.2f} dB, level {d['level_db']:.2f} dB, "
        f"Δstereo {d['stereo']:.3f}, Δtail {d['tail_db']:.2f} dB, drift {d['drift_cents']:.1f} cents"
    )


def evaluate_role_audio(
    role: str,
    res: dict[str, dict[str, Any]],
    dur_s: float,
    *,
    quick: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """Evaluate mix-health and MIDI-audibility thresholds on analysed job dicts."""
    violations: list[str] = []
    metrics: dict[str, Any] = {}

    base = res["base"]

    # 1. Base health (v=100, CC1=0, CC74=0)
    metrics["rms_db"] = round(base["active_rms_db"], 2)
    metrics["note_rms_db"] = round(base["note_rms_db"], 2)
    metrics["peak"] = round(base["peak"], 4)
    metrics["centroid_hz"] = round(base["centroid_hz"], 1) if not math.isnan(base["centroid_hz"]) else None

    rms_lo, rms_hi = ROLE_RMS_RANGE_DB.get(role, (RMS_MIN_DB, RMS_MAX_DB))
    if base["active_rms_db"] <= SILENCE_DB:
        violations.append(
            f"audio(base): silent output (active RMS {base['active_rms_db']:.1f} dBFS <= {SILENCE_DB:.0f} dBFS)"
        )
    elif not (rms_lo <= base["active_rms_db"] <= rms_hi):
        violations.append(
            f"audio(base): active RMS {base['active_rms_db']:.2f} dBFS out of range "
            f"[{rms_lo:.1f}, {rms_hi:.1f}] dBFS (note RMS {base['note_rms_db']:.2f} dBFS)"
        )
    if base["peak"] >= PEAK_LIMIT:
        violations.append(f"audio(base): clipping peak {base['peak']:.4f} >= {PEAK_LIMIT:.2f}")

    if role == "bass":
        low_st = float(base["low_stereo_120hz"] or 0.0)
        metrics["bass_low_stereo"] = round(low_st, 4)
        if low_st >= BASS_LOW_STEREO_MAX:
            violations.append(
                f"audio(bass-mono): <120 Hz stereo ratio S/(M+S)={low_st:.3f} >= {BASS_LOW_STEREO_MAX:.2f}"
            )

    if quick:
        metrics["quick"] = True
        return violations, metrics

    vlo = res["vel_low"]
    vhi = res["vel_high"]
    cc1 = res["cc1_high"]
    cc74 = res["cc74_high"]

    # 2-4. Velocity, CC 1 and CC 74 must each change the sound audibly (how is the author's choice)
    metrics["vel_low_rms_db"] = round(vlo["active_rms_db"], 2)
    metrics["vel_high_peak"] = round(vhi["peak"], 4)
    if vlo["active_rms_db"] <= SILENCE_DB:
        violations.append(
            f"audio(velocity): v=60 is silent (active RMS {vlo['active_rms_db']:.1f} dBFS <= {SILENCE_DB:.0f} dBFS)"
        )
    if vhi["peak"] >= PEAK_LIMIT:
        violations.append(f"audio(velocity): v=115 clipping peak {vhi['peak']:.4f} >= {PEAK_LIMIT:.2f}")

    for name, label, clip_label, lo, hi in (
        ("vel", "velocity v60->v115", "", vlo, vhi),
        ("cc1", "CC 1 0->127", "CC 1=127", base, cc1),
        ("cc74", "CC 74 0->127", "CC 74=127", base, cc74),
    ):
        d = _response_deltas(lo, hi, dur_s)
        metrics[f"{name}_centroid_pct"] = round(d["centroid_pct"], 1)
        metrics[f"{name}_hi1k_db"] = round(hi["hi1k_db"] - lo["hi1k_db"], 2)
        metrics[f"{name}_level_db"] = round(hi["active_rms_db"] - lo["active_rms_db"], 2)
        metrics[f"{name}_stereo_delta"] = round(d["stereo"], 4)
        metrics[f"{name}_tail_db"] = round(d["tail_db"], 2)
        metrics[f"{name}_drift_cents"] = round(d["drift_cents"], 1)
        if name != "vel":
            metrics[f"{name}_peak"] = round(hi["peak"], 4)
            if hi["peak"] >= PEAK_LIMIT:
                violations.append(f"audio({name}): {clip_label} clipping peak {hi['peak']:.4f} >= {PEAK_LIMIT:.2f}")
        if not _is_audible(d):
            tag = "velocity" if name == "vel" else name
            violations.append(f"audio({tag}): {label} changes nothing audible ({_describe_deltas(d)})")

    # 5. 4-note chord headroom (chords & pad)
    if "chord" in res:
        ch_res = res["chord"]
        metrics["chord_rms_db"] = round(ch_res["active_rms_db"], 2)
        metrics["chord_peak"] = round(ch_res["peak"], 4)
        if ch_res["active_rms_db"] <= SILENCE_DB:
            violations.append(
                f"audio(chord): 4-note chord is silent (active RMS {ch_res['active_rms_db']:.1f} dBFS)"
            )
        if ch_res["peak"] >= PEAK_LIMIT:
            violations.append(
                f"audio(chord): 4-note chord at v=120 clips (peak {ch_res['peak']:.4f} >= {PEAK_LIMIT:.2f})"
            )

    return violations, metrics


def evaluate_reza_kit_audio(
    voices_meta: list[dict[str, Any]],
    voice_analyses: list[dict[str, Any]],
    master_analysis: dict[str, Any],
    *,
    kit_key: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Evaluate Reza 16-voice kit audio: no silent voice, per-voice peak/RMS, master headroom, Kick A pitch."""
    violations: list[str] = []
    voice_metrics: list[dict[str, Any]] = []

    for vm, an in zip(voices_meta, voice_analyses):
        idx = int(vm["index"])
        muted = bool(vm.get("mute", 0))
        pk = float(an["peak"])
        rms_db = float(an["active_rms_db"])
        entry: dict[str, Any] = {
            "index": idx,
            "midi_note": int(vm["midi_note"]),
            "muted": muted,
            "peak": round(pk, 4),
            "active_rms_db": round(rms_db, 2),
        }
        voice_metrics.append(entry)
        if not muted:
            if rms_db <= REZA_VOICE_SILENCE_DB or pk < REZA_VOICE_MIN_PEAK:
                violations.append(
                    f"audio(voice {idx}): silent output (peak {pk:.4f}, active RMS {rms_db:.1f} dBFS)"
                )
            if pk >= PEAK_LIMIT:
                violations.append(f"audio(voice {idx}): clipping peak {pk:.4f} >= {PEAK_LIMIT:.2f}")

    master_pk = float(master_analysis["peak"])
    master_rms = float(master_analysis["active_rms_db"])
    if master_rms <= SILENCE_DB:
        violations.append(f"audio(master): combined hit is silent (active RMS {master_rms:.1f} dBFS)")
    if master_pk >= PEAK_LIMIT:
        violations.append(f"audio(master): combined hit clips (peak {master_pk:.4f} >= {PEAK_LIMIT:.2f})")

    metrics: dict[str, Any] = {
        "master_peak": round(master_pk, 4),
        "master_active_rms_db": round(master_rms, 2),
        "voices": voice_metrics,
    }

    if kit_key and voice_analyses:
        kick_an = voice_analyses[0]
        f0 = measure_kick_fundamental_hz(kick_an["mono"], kick_an["sr"])
        metrics["kit_key"] = kit_key
        metrics["kick_a_f0_hz"] = round(f0, 2) if f0 is not None else None
        if f0 is None:
            violations.append(f"audio(kick-pitch): could not detect Kick A fundamental for kit_key={kit_key!r}")
        else:
            cents_err = pitch_class_cents_error(f0, kit_key)
            metrics["kick_a_cents_error"] = round(cents_err, 1) if cents_err is not None else None
            if cents_err is None:
                violations.append(f"audio(kick-pitch): unknown kit_key {kit_key!r}")
            elif abs(cents_err) > REZA_KICK_MAX_CENTS_ERROR:
                violations.append(
                    f"audio(kick-pitch): Kick A f0={f0:.2f} Hz is {cents_err:+.1f} cents from {kit_key} "
                    f"(limit +/-{REZA_KICK_MAX_CENTS_ERROR:.0f} cents)"
                )

    return violations, metrics


def evaluate_reza_voice_audio(
    voice_meta: dict[str, Any],
    analysis: dict[str, Any],
    *,
    kit_key: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Evaluate a single Reza `.rezavoice` render: non-silent, headroom, and optional Kick A pitch."""
    violations: list[str] = []
    pk = float(analysis["peak"])
    rms_db = float(analysis["active_rms_db"])
    if rms_db <= REZA_VOICE_SILENCE_DB or pk < REZA_VOICE_MIN_PEAK:
        violations.append(f"audio(voice): silent output (peak {pk:.4f}, active RMS {rms_db:.1f} dBFS)")
    if pk >= PEAK_LIMIT:
        violations.append(f"audio(voice): clipping peak {pk:.4f} >= {PEAK_LIMIT:.2f}")

    metrics: dict[str, Any] = {
        "source_voice": int(voice_meta.get("index", 0)),
        "midi_note": int(voice_meta.get("midi_note", 36)),
        "peak": round(pk, 4),
        "active_rms_db": round(rms_db, 2),
    }

    if kit_key and int(voice_meta.get("index", 0)) == 0:
        f0 = measure_kick_fundamental_hz(analysis["mono"], analysis["sr"])
        metrics["kit_key"] = kit_key
        metrics["kick_a_f0_hz"] = round(f0, 2) if f0 is not None else None
        if f0 is None:
            violations.append(f"audio(kick-pitch): could not detect Kick A fundamental for kit_key={kit_key!r}")
        else:
            cents_err = pitch_class_cents_error(f0, kit_key)
            metrics["kick_a_cents_error"] = round(cents_err, 1) if cents_err is not None else None
            if cents_err is None:
                violations.append(f"audio(kick-pitch): unknown kit_key {kit_key!r}")
            elif abs(cents_err) > REZA_KICK_MAX_CENTS_ERROR:
                violations.append(
                    f"audio(kick-pitch): Kick A f0={f0:.2f} Hz is {cents_err:+.1f} cents from {kit_key} "
                    f"(limit +/-{REZA_KICK_MAX_CENTS_ERROR:.0f} cents)"
                )

    return violations, metrics


# ---------------------------------------------------------------------------
# Level fix and passed-result cache (SPEC 6.1)
# ---------------------------------------------------------------------------

LEVEL_FIX_PEAK_DBFS = -1.0
VITAL_VOLUME_RANGE_DB = (-80.0, 8.0)
SURGE_VOLUME_RANGE_DB = (-48.0, 6.0)
_LEVEL_VIOLATION_RE = re.compile(r"^audio\(base\): active RMS .* out of range|clipping peak|clips \(peak")

# Passed, audio-checked results of this process, keyed by file content, kind, role and kit_key.
_AUDIO_CACHE: dict[tuple[str, str, str | None, str | None], dict[str, Any]] = {}


def clear_audio_cache() -> None:
    """Forget every cached `validate_audio` result (tests, or a fresh session)."""
    _AUDIO_CACHE.clear()


def _cache_key(path: Path, kind: str, role: str | None, kit_key: str | None) -> tuple[str, str, str | None, str | None]:
    return (hashlib.sha256(path.read_bytes()).hexdigest(), kind, role, kit_key)


def read_output_volume_db(path: str | Path) -> float:
    """Output `volume` of a `.vital` or `.fxp` preset, in dB."""
    p = Path(path)
    if p.suffix.lower() == ".vital":
        from .vital_author import vital_volume_to_db

        data = json.loads(p.read_text(encoding="utf-8"))
        return vital_volume_to_db(float(data["settings"].get("volume", 6400.0)))
    xml_str, _ = load_surge_xml(p)
    node = ET.fromstring(xml_str).find("parameters/volume")
    return float(node.attrib["value"]) if node is not None else 0.0


def _write_output_volume_db(
    path: Path, kind: str, role: str, db: float, *, boost_scene: bool = False
) -> None:
    """Set only the output `volume` through the authoring tools, so the contract stays checked."""
    if kind == "vital":
        from .vital_author import edit_vital_preset

        edit_vital_preset(path, role=role, params={"volume_db": round(db, 3)})
    else:
        from .surge_author import edit_surge_preset

        surge_params: dict[str, Any] = {"volume_db": round(db, 3)}
        if boost_scene:
            surge_params["scene_volume"] = 1.0
        edit_surge_preset(path, role=role, params=surge_params)


def _plan_level_fix(result: dict[str, Any]) -> dict[str, Any] | None:
    """Gain change that brings RMS to the window centre without a peak over -1 dBFS."""
    violations = result.get("violations", [])
    metrics = result.get("metrics", {})
    if not violations or not result.get("audio_checked") or "rms_db" not in metrics:
        return None
    if not all(_LEVEL_VIOLATION_RE.search(v) for v in violations):
        return {"skip": "other violations besides level; nothing changed"}
    lo, hi = ROLE_RMS_RANGE_DB.get(result["role"], (RMS_MIN_DB, RMS_MAX_DB))
    rms = float(metrics["rms_db"])
    max_peak = max(float(v) for k, v in metrics.items() if k.endswith("peak") and isinstance(v, (int, float)))
    headroom = LEVEL_FIX_PEAK_DBFS - float(audio_match.db(max(max_peak, 1e-9)))
    delta = min((lo + hi) / 2.0 - rms, headroom)
    lo_db, hi_db = VITAL_VOLUME_RANGE_DB if result["kind"] == "vital" else SURGE_VOLUME_RANGE_DB
    from_db = read_output_volume_db(result["path"])
    to_db = max(lo_db, min(hi_db, from_db + delta))
    reason = ""
    if rms + (to_db - from_db) < lo - 1e-6:
        reason = (
            "peak ceiling: the loudest render reaches -1 dBFS before the RMS enters the window; "
            "reduce the dynamic range (envelope, velocity depth, unison, resonance) instead"
            if to_db == from_db + delta
            else f"volume range: {to_db:+.1f} dB is the limit of the parameter"
        )
    elif to_db != from_db + delta:
        reason = f"volume range: {to_db:+.1f} dB is the limit of the parameter"
    return {"from_db": from_db, "to_db": to_db, "reason": reason}


# ---------------------------------------------------------------------------
# Unified validate_audio_items (Vital, Surge XT, Reza Kit, Reza Voice)
# ---------------------------------------------------------------------------


def _run_synth_au_group(
    synth: str,
    queue: list[tuple[int, Path, str]],
    *,
    sample_rate: int,
    platform_name: str | None,
    quick: bool = False,
) -> dict[int, tuple[list[str], dict[str, Any]]]:
    """Render and evaluate all queued Vital or Surge XT items in one AU plugin process."""
    if not queue:
        return {}
    all_jobs: list[dict[str, Any]] = []
    slices: list[tuple[int, str, float, list[tuple[str, float]], int, int]] = []

    for res_idx, preset_path, role in queue:
        state_bytes = (
            prepare_vital_au_state(preset_path, deterministic_render=True)
            if synth == "vital"
            else prepare_surge_au_state(preset_path, deterministic_render=True)
        )
        role_jobs, dur_s = build_role_render_jobs(role)
        if quick:
            role_jobs = role_jobs[:1]
        start_i = len(all_jobs)
        job_tags: list[tuple[str, float]] = []
        for name, notes, d_s, t_s, vel, cc1, cc74 in role_jobs:
            events: list[tuple[float, int, int, int]] = [
                (0.0, 0xB0, 1, cc1),
                (0.0, 0xB0, 74, cc74),
            ]
            for midi_note in notes:
                events.append((LEAD_IN_S, 0x90, midi_note, vel))
                events.append((LEAD_IN_S + d_s, 0x80, midi_note, 0))
            all_jobs.append({"state_bytes": state_bytes, "events": events, "total_s": t_s})
            job_tags.append((name, d_s))
        slices.append((res_idx, role, dur_s, job_tags, start_i, len(all_jobs)))

    rendered = run_au_render_batch(synth, all_jobs, sample_rate=sample_rate, platform_name=platform_name)

    out: dict[int, tuple[list[str], dict[str, Any]]] = {}
    for res_idx, role, dur_s, job_tags, start_i, end_i in slices:
        analysed: dict[str, dict[str, Any]] = {}
        for (name, d_s), (mono, side, sr) in zip(job_tags, rendered[start_i:end_i]):
            analysed[name] = analyse_audio_arrays(
                mono,
                side,
                sr,
                d_s,
                lead_in_s=LEAD_IN_S,
                compute_low_stereo=(name == "base" and role == "bass"),
                spectral=(name != "chord"),
            )
        out[res_idx] = evaluate_role_audio(role, analysed, dur_s, quick=quick)
    return out


def _run_reza_au_group(
    kit_queue: list[tuple[int, Path, str | None]],
    voice_queue: list[tuple[int, Path, str | None]],
    *,
    sample_rate: int,
    platform_name: str | None,
) -> dict[int, tuple[list[str], dict[str, Any]]]:
    """Render and evaluate all queued Reza kits and single voices in one Reza AU process."""
    if not kit_queue and not voice_queue:
        return {}
    all_jobs: list[dict[str, Any]] = []
    kit_slices: list[tuple[int, list[dict[str, Any]], str | None, int, int]] = []
    voice_slices: list[tuple[int, dict[str, Any], str | None, int]] = []

    for res_idx, kit_path, kit_key in kit_queue:
        state_bytes, voices_meta = prepare_reza_kit_au_state(
            kit_path, kit_key=kit_key, deterministic_render=True
        )
        start_i = len(all_jobs)
        for vm in voices_meta:
            note = int(vm["midi_note"])
            all_jobs.append(
                {
                    "state_bytes": state_bytes,
                    "events": [
                        (LEAD_IN_S, 0x90, note, 110),
                        (LEAD_IN_S + 0.10, 0x80, note, 0),
                    ],
                    "total_s": 0.90,
                }
            )
        # Master combined headroom hit: Kick A (0), Snare A (1), Clap (2), Open Hat (4)
        master_notes = [
            (int(voices_meta[0]["midi_note"]), 115),
            (int(voices_meta[1]["midi_note"]), 115),
            (int(voices_meta[2]["midi_note"]), 110),
            (int(voices_meta[4]["midi_note"]), 110),
        ]
        m_events: list[tuple[float, int, int, int]] = []
        for note, vel in master_notes:
            m_events.append((LEAD_IN_S, 0x90, note, vel))
            m_events.append((LEAD_IN_S + 0.10, 0x80, note, 0))
        all_jobs.append({"state_bytes": state_bytes, "events": m_events, "total_s": 0.90})
        kit_slices.append((res_idx, voices_meta, kit_key, start_i, len(all_jobs)))

    for res_idx, voice_path, kit_key in voice_queue:
        state_bytes, vmeta = prepare_reza_voice_au_state(
            voice_path, kit_key=kit_key, deterministic_render=True
        )
        note = int(vmeta["midi_note"])
        job_i = len(all_jobs)
        all_jobs.append(
            {
                "state_bytes": state_bytes,
                "events": [
                    (LEAD_IN_S, 0x90, note, 110),
                    (LEAD_IN_S + 0.10, 0x80, note, 0),
                ],
                "total_s": 0.90,
            }
        )
        voice_slices.append((res_idx, vmeta, kit_key, job_i))

    rendered = run_au_render_batch("reza", all_jobs, sample_rate=sample_rate, platform_name=platform_name)

    out: dict[int, tuple[list[str], dict[str, Any]]] = {}
    for res_idx, voices_meta, kit_key, start_i, end_i in kit_slices:
        chunk = rendered[start_i:end_i]
        voice_analyses = [
            analyse_audio_arrays(m, s, sr, 0.10, lead_in_s=LEAD_IN_S, spectral=False)
            for m, s, sr in chunk[:-1]
        ]
        mm, ms, msr = chunk[-1]
        master_analysis = analyse_audio_arrays(mm, ms, msr, 0.10, lead_in_s=LEAD_IN_S, spectral=False)
        out[res_idx] = evaluate_reza_kit_audio(voices_meta, voice_analyses, master_analysis, kit_key=kit_key)

    for res_idx, vmeta, kit_key, job_i in voice_slices:
        m, s, sr = rendered[job_i]
        an = analyse_audio_arrays(m, s, sr, 0.10, lead_in_s=LEAD_IN_S, spectral=False)
        out[res_idx] = evaluate_reza_voice_audio(vmeta, an, kit_key=kit_key)

    return out


def validate_audio_items(
    items: list[dict[str, Any]],
    *,
    render: bool = True,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    platform_name: str | None = None,
    fix_level: bool = False,
    use_cache: bool = True,
    quick: bool = False,
) -> dict[str, Any]:
    """Validate a batch of `.vital`, `.fxp`, `.rezakit`, and/or `.rezavoice` items.

    Each item is `{"path": "<file>", "role": "<optional synth role>", "kit_key": "<optional Reza tonic>"}`.
    Returns `status` in `{"passed", "failed", "unavailable"}`.
    `fix_level` sets the output `volume` of Vital / Surge XT items that fail only on level and
    renders them again (`level_fix` in the item). With `use_cache`, an unchanged file that already
    passed in this process is not rendered again (`cached: true`).
    """
    if not isinstance(items, list) or not items:
        return {
            "ok": False,
            "status": "failed",
            "exit_code": 2,
            "error": "items must be a non-empty list of objects with 'path'.",
        }

    results: list[dict[str, Any]] = []
    vital_queue: list[tuple[int, Path, str]] = []
    surge_queue: list[tuple[int, Path, str]] = []
    reza_kit_queue: list[tuple[int, Path, str | None]] = []
    reza_voice_queue: list[tuple[int, Path, str | None]] = []
    cache_keys: dict[int, tuple[str, str, str | None, str | None]] = {}

    def _from_cache(res_idx: int, path: Path, kind: str, role: str | None, kit_key: str | None) -> bool:
        """Serve a passed result of this process for an unchanged file; remember the key otherwise."""
        if not use_cache:
            return False
        key = _cache_key(path, kind, role, kit_key)
        hit = _AUDIO_CACHE.get(key)
        if hit is None:
            cache_keys[res_idx] = key
            return False
        results[res_idx] = dict(copy.deepcopy(hit), cached=True)
        return True

    for i, item in enumerate(items):
        if not isinstance(item, dict):
            return {
                "ok": False,
                "status": "failed",
                "exit_code": 2,
                "error": f"items[{i}] must be an object with 'path'.",
            }
        raw_path = item.get("path") or item.get("preset_path")
        if not raw_path or not isinstance(raw_path, str):
            return {
                "ok": False,
                "status": "failed",
                "exit_code": 2,
                "error": f"items[{i}] missing required 'path'.",
            }
        p = Path(raw_path).expanduser().resolve()
        if not p.is_file():
            results.append(
                {
                    "path": str(p),
                    "kind": "unknown",
                    "status": "failed",
                    "passed": False,
                    "violations": [f"File not found: {p}"],
                    "metrics": {},
                }
            )
            continue

        kind = SUPPORTED_AUDIO_EXTENSIONS.get(p.suffix.lower())
        if kind is None:
            results.append(
                {
                    "path": str(p),
                    "kind": "unknown",
                    "status": "failed",
                    "passed": False,
                    "violations": [
                        f"Unsupported extension {p.suffix!r}; validate_audio renders "
                        f"{', '.join(sorted(SUPPORTED_AUDIO_EXTENSIONS))} only. Check this file with "
                        "validate_asset (CLI: pazo validate)."
                    ],
                    "metrics": {},
                }
            )
            continue

        raw_role = str(item.get("role") or "").strip().lower() or None
        raw_kit_key = str(item.get("kit_key") or "").strip() or None
        res_idx = len(results)

        if kind == "vital":
            target_role = normalize_vital_role(raw_role) if raw_role else None
            if raw_role and target_role is None:
                results.append(
                    {
                        "path": str(p),
                        "kind": "vital",
                        "role": raw_role,
                        "status": "failed",
                        "passed": False,
                        "violations": [
                            f"Invalid Vital role {raw_role!r}; choose from bass, chords, arpeggio, melody, pad"
                        ],
                        "metrics": {},
                    }
                )
                continue
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "path": str(p),
                        "kind": "vital",
                        "role": target_role,
                        "status": "failed",
                        "passed": False,
                        "violations": [f"json: failed to parse file ({exc})"],
                        "metrics": {},
                    }
                )
                continue
            role = target_role or infer_vital_role(data, p)
            if role is None:
                results.append(
                    {
                        "path": str(p),
                        "kind": "vital",
                        "role": None,
                        "status": "failed",
                        "passed": False,
                        "violations": [
                            f"Cannot infer role for '{p.name}'; pass role='bass|chords|arpeggio|melody|pad'"
                        ],
                        "metrics": {},
                    }
                )
                continue
            violations = validate_vital_preset(data, role=role, preset_path=p, allow_factory_casal_author=True)
            preset_name = data.get("preset_name", p.stem) if isinstance(data, dict) else p.stem
            results.append(
                {
                    "path": str(p),
                    "kind": "vital",
                    "preset_name": str(preset_name or p.stem),
                    "role": role,
                    "status": "passed" if not violations else "failed",
                    "passed": not violations,
                    "violations": violations,
                    "metrics": {},
                }
            )
            if render and not violations and not _from_cache(res_idx, p, kind, role, None):
                vital_queue.append((res_idx, p, role))

        elif kind == "surge":
            target_role = normalize_surge_role(raw_role) if raw_role else None
            if raw_role and target_role is None:
                results.append(
                    {
                        "path": str(p),
                        "kind": "surge",
                        "role": raw_role,
                        "status": "failed",
                        "passed": False,
                        "violations": [
                            f"Invalid Surge XT role {raw_role!r}; choose from bass, chords, arpeggio, melody, pad"
                        ],
                        "metrics": {},
                    }
                )
                continue
            try:
                xml_str, _ = load_surge_xml(p)
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "path": str(p),
                        "kind": "surge",
                        "role": target_role,
                        "status": "failed",
                        "passed": False,
                        "violations": [f"fxp: failed to load Surge XT patch ({exc})"],
                        "metrics": {},
                    }
                )
                continue
            try:
                root = ET.fromstring(xml_str)
                meta = root.find("meta")
                preset_name = (meta.attrib.get("name", "") if meta is not None else "") or p.stem
            except ET.ParseError:
                preset_name = p.stem
            role = target_role or infer_surge_role(xml_str, p)
            if role is None:
                results.append(
                    {
                        "path": str(p),
                        "kind": "surge",
                        "role": None,
                        "status": "failed",
                        "passed": False,
                        "violations": [
                            f"Cannot infer role for '{p.name}'; pass role='bass|chords|arpeggio|melody|pad'"
                        ],
                        "metrics": {},
                    }
                )
                continue
            violations = validate_surge_patch(xml_str, role=role, preset_path=p)
            results.append(
                {
                    "path": str(p),
                    "kind": "surge",
                    "preset_name": preset_name,
                    "role": role,
                    "status": "passed" if not violations else "failed",
                    "passed": not violations,
                    "violations": violations,
                    "metrics": {},
                }
            )
            if render and not violations and not _from_cache(res_idx, p, kind, role, None):
                surge_queue.append((res_idx, p, role))

        elif kind == "reza_kit":
            try:
                xml_text = p.read_text(encoding="utf-8")
            except OSError as exc:
                results.append(
                    {
                        "path": str(p),
                        "kind": "reza_kit",
                        "status": "failed",
                        "passed": False,
                        "violations": [f"Failed to read Reza kit: {exc}"],
                        "metrics": {},
                    }
                )
                continue
            violations = validate_reza_xml(xml_text)
            if raw_kit_key:
                norm_k = raw_kit_key[0].upper() + raw_kit_key[1:]
                if norm_k not in PITCH_CLASS_MAP:
                    violations.append(f"Unknown kit_key {raw_kit_key!r}")
            results.append(
                {
                    "path": str(p),
                    "kind": "reza_kit",
                    "kit_key": raw_kit_key,
                    "status": "passed" if not violations else "failed",
                    "passed": not violations,
                    "violations": violations,
                    "metrics": {},
                }
            )
            if render and not violations and not _from_cache(res_idx, p, kind, None, raw_kit_key):
                reza_kit_queue.append((res_idx, p, raw_kit_key))

        elif kind == "reza_voice":
            try:
                xml_text = p.read_text(encoding="utf-8")
            except OSError as exc:
                results.append(
                    {
                        "path": str(p),
                        "kind": "reza_voice",
                        "status": "failed",
                        "passed": False,
                        "violations": [f"Failed to read Reza voice: {exc}"],
                        "metrics": {},
                    }
                )
                continue
            violations = validate_reza_voice_xml(xml_text)
            results.append(
                {
                    "path": str(p),
                    "kind": "reza_voice",
                    "kit_key": raw_kit_key,
                    "status": "passed" if not violations else "failed",
                    "passed": not violations,
                    "violations": violations,
                    "metrics": {},
                }
            )
            if render and not violations and not _from_cache(res_idx, p, kind, None, raw_kit_key):
                reza_voice_queue.append((res_idx, p, raw_kit_key))

    unavailable_reasons: list[str] = []

    def _apply_group_results(
        indices: list[int],
        runner_fn: Any,
    ) -> None:
        if not indices:
            return
        try:
            batch_out = runner_fn()
        except AuUnavailableError as exc:
            reason = str(exc)
            if reason not in unavailable_reasons:
                unavailable_reasons.append(reason)
            for idx in indices:
                results[idx]["status"] = "unavailable"
                results[idx]["audio_checked"] = False
                results[idx]["reason"] = reason
            return
        except AuRenderError as exc:
            for idx in indices:
                results[idx]["violations"].append(f"render: {exc}")
                results[idx]["passed"] = False
                results[idx]["status"] = "failed"
                results[idx]["audio_checked"] = False
            return

        for idx, (audio_violations, metrics) in batch_out.items():
            results[idx]["violations"].extend(audio_violations)
            results[idx]["metrics"] = metrics
            results[idx]["audio_checked"] = True
            results[idx]["passed"] = not results[idx]["violations"]
            results[idx]["status"] = "passed" if results[idx]["passed"] else "failed"

    _apply_group_results(
        [i for i, _, _ in vital_queue],
        lambda: _run_synth_au_group("vital", vital_queue, sample_rate=sample_rate, platform_name=platform_name, quick=quick),
    )
    _apply_group_results(
        [i for i, _, _ in surge_queue],
        lambda: _run_synth_au_group("surge", surge_queue, sample_rate=sample_rate, platform_name=platform_name, quick=quick),
    )
    _apply_group_results(
        [i for i, _, _ in reza_kit_queue] + [i for i, _, _ in reza_voice_queue],
        lambda: _run_reza_au_group(
            reza_kit_queue, reza_voice_queue, sample_rate=sample_rate, platform_name=platform_name
        ),
    )

    if fix_level:
        refix: dict[str, list[tuple[int, Path, str]]] = {"vital": [], "surge": []}
        for idx, path, role in vital_queue + surge_queue:
            plan = _plan_level_fix(results[idx])
            if plan is None:
                continue
            if "skip" in plan:
                results[idx]["level_fix"] = {"param": "volume", "reached": False, "reason": plan["skip"]}
                continue
            boost_scene = (
                results[idx]["kind"] == "surge"
                and plan["to_db"] >= SURGE_VOLUME_RANGE_DB[1] - 1e-6
                and bool(plan["reason"])
            )
            _write_output_volume_db(path, results[idx]["kind"], role, plan["to_db"], boost_scene=boost_scene)
            to_db = read_output_volume_db(path)
            results[idx]["level_fix"] = {
                "param": "volume",
                "from_db": round(plan["from_db"], 2),
                "to_db": round(to_db, 2),
                "delta_db": round(to_db - plan["from_db"], 2),
                "reached": False,
                "reason": plan["reason"],
            }
            results[idx]["violations"] = []
            refix[results[idx]["kind"]].append((idx, path, role))
            if use_cache and not quick:
                cache_keys[idx] = _cache_key(path, results[idx]["kind"], role, None)
        for synth, queue in refix.items():
            _apply_group_results(
                [i for i, _, _ in queue],
                lambda synth=synth, queue=queue: _run_synth_au_group(
                    synth, queue, sample_rate=sample_rate, platform_name=platform_name, quick=quick
                ),
            )
            for idx, _, _ in queue:
                fix = results[idx]["level_fix"]
                fix["reached"] = not any(_LEVEL_VIOLATION_RE.search(v) for v in results[idx]["violations"])
                if fix["reached"]:
                    fix["reason"] = ""
                elif not fix["reason"]:
                    fix["reason"] = "measured level still outside the window after the change"

    if not fix_level:
        for idx, _, _ in vital_queue + surge_queue:
            res = results[idx]
            violations = res["violations"]
            if res.get("audio_checked") and violations and all(_LEVEL_VIOLATION_RE.search(v) for v in violations):
                res["fix"] = (
                    "Only the level fails: call validate_audio again with fix_level=True to set the "
                    "output volume, instead of re-authoring the preset."
                )

    if not quick:
        for idx, key in cache_keys.items():
            res = results[idx]
            if res["status"] == "passed" and res.get("audio_checked"):
                _AUDIO_CACHE[key] = copy.deepcopy(res)

    n_total = len(results)
    n_failed = sum(1 for r in results if r["status"] == "failed")
    n_unavailable = sum(1 for r in results if r["status"] == "unavailable")

    if n_failed > 0:
        overall_status = "failed"
        ok = False
        exit_code = 1
    elif n_unavailable > 0:
        overall_status = "unavailable"
        ok = True
        exit_code = 0
    else:
        overall_status = "passed"
        ok = True
        exit_code = 0

    payload: dict[str, Any] = {
        "ok": ok,
        "status": overall_status,
        "exit_code": exit_code,
        "total": n_total,
        "failed": n_failed,
        "unavailable": n_unavailable,
        "results": results,
    }
    if unavailable_reasons:
        payload["reason"] = "; ".join(unavailable_reasons)
    return payload


def compare_preset_to_reference_wav(
    synth: str,
    preset_path: str | Path,
    reference_wav: str | Path,
    *,
    note: int = 60,
    vel: int = 100,
    dur_s: float = audio_match.DEFAULT_OFF,
    total_s: float = 1.20,
    cc1: int = 0,
    cc74: int = 0,
    off_s: float | None = None,
    save_render_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render a Vital or Surge XT preset offline via macOS AU and compare it to a reference WAV."""
    ref_path = Path(reference_wav).expanduser().resolve()
    if not ref_path.is_file():
        return {"ok": False, "error": f"Reference WAV not found: {ref_path}"}
    p_path = Path(preset_path).expanduser().resolve()
    if not p_path.is_file():
        return {"ok": False, "error": f"Preset file not found: {p_path}"}

    key = synth.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"
    if key not in ("vital", "surge"):
        return {"ok": False, "error": f"Unsupported synth {synth!r}; expected 'vital' or 'surge'"}

    try:
        mono_ref, side_ref, sr_ref = audio_match.read_wav(ref_path)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"Failed to read reference WAV: {exc}"}

    effective_total = max(float(total_s), float(dur_s) + 0.40, len(mono_ref) / float(sr_ref))
    try:
        left, right, sr = render_preset_note(
            key,
            p_path,
            notes=(int(note),),
            vel=int(vel),
            dur_s=float(dur_s),
            total_s=effective_total,
            cc1=int(cc1),
            cc74=int(cc74),
            sample_rate=sr_ref,
        )
    except AuUnavailableError as exc:
        return {"ok": True, "status": "unavailable", "reason": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"AU render failed: {exc}"}

    saved_path: str | None = None
    if save_render_path is not None:
        saved = audio_match.write_wav(save_render_path, left, right, sr=sr)
        saved_path = str(saved)

    mono_ren = 0.5 * (left + right)
    side_ren = 0.5 * (left - right)
    cmp_off = float(dur_s if off_s is None else off_s)
    metrics = audio_match.compare_arrays(mono_ref, side_ref, sr_ref, mono_ren, side_ren, sr, off_s=cmp_off)
    return {
        "ok": True,
        "status": "compared",
        "synth": key,
        "preset_path": str(p_path),
        "reference_wav": str(ref_path),
        "render_wav": saved_path,
        "render_params": {"note": int(note), "vel": int(vel), "dur_s": float(dur_s), "cc1": int(cc1), "cc74": int(cc74)},
        **metrics,
    }
