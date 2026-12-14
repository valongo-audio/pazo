"""Audio feature extraction and WAV-to-WAV timbral distance metrics.

Pure-Python + NumPy port of the reference `sound_match` perceptual/spectral
distance metrics (onset-aligned 10 ms frames, YIN pitch & drift, 28 ISO
third-octave bands 31.25 Hz..16 kHz, 8 relative harmonics, spectral centroid,
Mid/Side stereo width, noise ratio, and ADSR envelope summary).
"""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

import numpy as np

HOP_S = 0.010            # frame hop: 10 ms
WIN_S = 0.080            # analysis window: long enough for f0 down to ~30 Hz
F0_MIN, F0_MAX = 30.0, 2000.0
N_HARM = 8               # harmonics measured per frame
FLOOR_DB = -120.0        # level of digital silence
ONSET_DB = -60.0         # onset: first sample above peak + ONSET_DB
ACTIVE_DB = -50.0        # frames below the louder file's peak + ACTIVE_DB carry no timbre terms
YIN_THRESH = 0.15        # YIN: aperiodicity under which a frame is voiced
ANCHOR_S = 1.0           # the note's octave comes from one spectrum of up to this long from onset
ANCHOR_DB = 20.0         # a lower octave is the note's when its partial is within this of strongest
DEFAULT_OFF = 0.25       # default note off in seconds from onset

# 28 third-octave bands covering 31.25 Hz .. 16 kHz (ISO spacing, 2^(1/3) per band).
BAND_CENTERS = 31.25 * (2.0 ** (np.arange(28) / 3.0))
BAND_FLOOR_DB = -65.0

# One unit of each term = a clearly audible difference.
SCALE: dict[str, float] = {
    "pitch": 10.0,       # cents, median f0
    "drift": 10.0,       # cents, mean |f0 curve| difference (pitch envelope, vibrato)
    "envelope": 3.0,     # dB, mean |RMS curve| difference after removing gain offset
    "adsr": 1.0,         # log2 of attack/decay/release ratio, sustain / 6 dB
    "harmonics": 3.0,    # dB, mean |harmonic k - harmonic 1| difference
    "bands": 3.0,        # dB, mean |1/3-octave band level| difference across 31 Hz..16 kHz
    "centroid": 1.0 / 3, # octaves, mean |log2 centroid| difference
    "stereo": 0.1,       # side / (mid + side) ratio (0 = mono, 0.5 = equal M/S, 1 = pure out-of-phase)
    "noise": 0.1,        # noise ratio (0..1)
    "gain": 6.0,         # dB, overall level offset
}

WEIGHTS: dict[str, float] = {
    "pitch": 3.0,
    "drift": 1.0,
    "envelope": 2.0,
    "adsr": 1.0,
    "harmonics": 1.0,
    "bands": 3.0,
    "centroid": 1.5,
    "stereo": 1.5,
    "noise": 1.0,
    "gain": 0.25,
}


# ---------------------------------------------------------------------------
# WAV I/O
# ---------------------------------------------------------------------------


def read_wav(path: str | Path) -> tuple[np.ndarray, np.ndarray, int]:
    """Read PCM 16/24/32 or float 32/64 WAV (including WAVE_FORMAT_EXTENSIBLE).

    Returns `(mono, side, sample_rate)` as float64 1-D arrays where
    `mono = 0.5 * (L + R)` and `side = 0.5 * (L - R)` (zeros for mono input).
    """
    wav_path = Path(path).expanduser()
    data = wav_path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError(f"{wav_path}: not a RIFF/WAVE file")

    pos = 12
    fmt: tuple[int, int, int, int] | None = None
    raw: bytes | None = None
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        size = struct.unpack("<I", data[pos + 4 : pos + 8])[0]
        body = data[pos + 8 : pos + 8 + size]
        if cid == b"fmt ":
            if len(body) < 16:
                raise ValueError(f"{wav_path}: truncated fmt chunk")
            tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, ch, sr, bits)
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)

    if fmt is None or raw is None:
        raise ValueError(f"{wav_path}: missing fmt or data chunk")

    tag, ch, sr, bits = fmt
    if ch <= 0 or sr <= 0:
        raise ValueError(f"{wav_path}: invalid WAV channel count ({ch}) or sample rate ({sr})")

    if tag == 3 and bits in (32, 64):
        stride = bits // 8
        x = np.frombuffer(raw[: len(raw) // stride * stride], dtype="<f4" if bits == 32 else "<f8")
    elif tag == 1 and bits == 16:
        x = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2") / 32768.0
    elif tag == 1 and bits == 32:
        x = np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<i4") / 2147483648.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw[: len(raw) // 3 * 3], dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= (1 << 23), v - (1 << 24), v) / 8388608.0
    else:
        raise ValueError(f"{wav_path}: unsupported WAV format (tag {tag}, {bits} bits)")

    arr = np.nan_to_num(np.asarray(x, dtype=np.float64))
    frames = arr[: len(arr) // ch * ch].reshape(-1, ch)
    if ch >= 2:
        left = frames[:, 0]
        right = frames[:, 1]
        mono = 0.5 * (left + right)
        side = 0.5 * (left - right)
    else:
        mono = frames[:, 0].copy()
        side = np.zeros_like(mono)
    return mono, side, int(sr)


def write_wav(path: str | Path, left: np.ndarray, right: np.ndarray | None = None, sr: int = 44100) -> Path:
    """Write a 32-bit IEEE float stereo (or mono) RIFF/WAVE file."""
    out = Path(path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    l_arr = np.asarray(left, dtype=np.float32).reshape(-1)
    if right is None:
        ch = 1
        interleaved = l_arr
    else:
        r_arr = np.asarray(right, dtype=np.float32).reshape(-1)
        n = min(len(l_arr), len(r_arr))
        ch = 2
        interleaved = np.empty(n * 2, dtype="<f4")
        interleaved[0::2] = l_arr[:n]
        interleaved[1::2] = r_arr[:n]

    raw = interleaved.astype("<f4", copy=False).tobytes()
    bits = 32
    block_align = ch * (bits // 8)
    byte_rate = int(sr) * block_align
    fmt_chunk = struct.pack("<4sIHHIIHH", b"fmt ", 16, 3, ch, int(sr), byte_rate, block_align, bits)
    data_chunk = struct.pack("<4sI", b"data", len(raw)) + raw
    riff_size = 4 + len(fmt_chunk) + len(data_chunk)
    header = struct.pack("<4sI4s", b"RIFF", riff_size, b"WAVE")
    out.write_bytes(header + fmt_chunk + data_chunk)
    return out


# ---------------------------------------------------------------------------
# Feature analysis
# ---------------------------------------------------------------------------


def db(x: Any) -> Any:
    return np.maximum(20.0 * np.log10(np.maximum(x, 1e-30)), FLOOR_DB)


def yin(frame: np.ndarray, sr: int) -> tuple[float, float]:
    """Return (f0_hz or nan, aperiodicity) for one frame using YIN."""
    n = len(frame)
    tmax = min(int(sr / F0_MIN), n // 2)
    tmin = max(2, int(sr / F0_MAX))
    w = n - tmax
    if w <= tmin:
        return math.nan, 1.0

    size = 1 << int(math.ceil(math.log2(n + w)))
    fx = np.fft.rfft(frame, size)
    fw = np.fft.rfft(frame[:w], size)
    corr = np.fft.irfft(fx * np.conj(fw), size)[: tmax + 1]
    cs = np.concatenate(([0.0], np.cumsum(frame * frame)))
    taus = np.arange(tmax + 1)
    energy_lag = cs[taus + w] - cs[taus]
    d = cs[w] + energy_lag - 2.0 * corr
    d[0] = 0.0
    cum = np.cumsum(d[1:])
    cmnd = np.ones(tmax + 1)
    cmnd[1:] = d[1:] * taus[1:] / np.maximum(cum, 1e-30)

    seg = cmnd[tmin:]
    below = np.nonzero(seg < YIN_THRESH)[0]
    if len(below):
        i = int(below[0])
        while i + 1 < len(seg) and seg[i + 1] < seg[i]:
            i += 1
    else:
        i = int(np.argmin(seg))
    aper = float(seg[i])
    if aper >= YIN_THRESH:
        return math.nan, min(aper, 1.0)

    t = float(i + tmin)
    for k in (3, 2):
        c = int(round(t / k))
        if c - 2 < tmin:
            continue
        j = c - 2 + int(np.argmin(cmnd[c - 2 : c + 3]))
        if cmnd[j] < 2.0 * YIN_THRESH:
            t = float(j)
            break
    ti = int(round(t))
    if 1 <= ti < tmax:
        a, b, c_val = cmnd[ti - 1], cmnd[ti], cmnd[ti + 1]
        den = a - 2.0 * b + c_val
        t = ti + (0.5 * (a - c_val) / den if den != 0.0 else 0.0)
    return float(sr / t), aper


def octave_anchor(x: np.ndarray, sr: int, f0: np.ndarray) -> float:
    """Resolve the note's fundamental octave using a single onset spectrum."""
    voiced = (~np.isnan(f0)) & (f0 > 0)
    seg = x[: int(sr * ANCHOR_S)]
    if not voiced.any() or len(seg) < 16:
        return math.nan
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
    top = float(spec.max())

    def strong(freq: float) -> bool:
        band = (freqs >= freq * 0.94) & (freqs <= freq * 1.06)
        return freq >= 20.0 and bool(band.any()) and top > 0.0 and float(db(spec[band].max() / top)) >= -ANCHOR_DB

    f = 2.0 ** float(np.median(np.log2(f0[voiced])))
    for _ in range(3):
        if not strong(f) and strong(2.0 * f):
            f *= 2.0
    for _ in range(3):
        if strong(f / 2.0):
            f /= 2.0
        else:
            break
    return float(f)


def fold_octaves(f0: np.ndarray, anchor: float) -> np.ndarray:
    voiced = (~np.isnan(f0)) & (f0 > 0)
    if not voiced.any() or math.isnan(anchor) or anchor <= 0.0:
        return f0
    lg = np.log2(f0[voiced])
    out = f0.copy()
    out[voiced] = 2.0 ** (lg - np.round(lg - math.log2(anchor)))
    return out


def analyse(mono: np.ndarray, side: np.ndarray, sr: int) -> dict[str, np.ndarray]:
    """Extract onset-aligned 10 ms frame features for one note."""
    env = np.sqrt(mono * mono + side * side)
    peak = float(np.max(env)) if len(env) else 0.0
    if peak <= 0.0:
        x = np.zeros(int(sr * WIN_S), dtype=np.float64)
        s = np.zeros(int(sr * WIN_S), dtype=np.float64)
    else:
        start = int(np.argmax(env >= peak * (10.0 ** (ONSET_DB / 20.0))))
        x = mono[start:]
        s = side[start:]

    hop = int(round(HOP_S * sr))
    win = int(round(WIN_S * sr))
    nfr = max(1, int(math.ceil(len(x) / hop)))
    xp = np.concatenate((np.zeros(win // 2), x, np.zeros(win)))
    sp = np.concatenate((np.zeros(win // 2), s, np.zeros(win)))
    window = np.hanning(win)
    nfft = 1 << int(math.ceil(math.log2(win * 4)))
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    wsum = float(window.sum())
    band_factor = 2.0 ** (1.0 / 6.0)
    band_mat = np.array(
        [((freqs >= fc / band_factor) & (freqs < fc * band_factor)).astype(np.float64) for fc in BAND_CENTERS]
    )

    out: dict[str, np.ndarray] = {
        k: np.full(nfr, math.nan, dtype=np.float64)
        for k in ("rms_db", "f0_hz", "aper", "centroid_hz", "noise", "stereo")
    }
    out["harm_db"] = np.full((nfr, N_HARM), FLOOR_DB, dtype=np.float64)
    out["bands_db"] = np.full((nfr, len(BAND_CENTERS)), BAND_FLOOR_DB, dtype=np.float64)

    c0 = win // 2 - hop // 2
    c1 = c0 + hop
    for i in range(nfr):
        seg = xp[i * hop : i * hop + win]
        sseg = sp[i * hop : i * hop + win]
        centre = seg[c0:c1]
        scentre = sseg[c0:c1]
        m_rms = float(np.sqrt(np.mean(centre * centre))) if len(centre) else 0.0
        s_rms = float(np.sqrt(np.mean(scentre * scentre))) if len(scentre) else 0.0
        tot_rms = math.sqrt(m_rms * m_rms + s_rms * s_rms)
        out["rms_db"][i] = float(db(tot_rms))
        out["stereo"][i] = s_rms / (m_rms + s_rms) if (m_rms + s_rms) > 1e-12 else math.nan
        out["f0_hz"][i], out["aper"][i] = yin(seg, sr)

    out["f0_hz"] = fold_octaves(out["f0_hz"], octave_anchor(x, sr, out["f0_hz"]))

    df = sr / nfft
    n_bins = len(freqs)
    for i in range(nfr):
        seg = xp[i * hop : i * hop + win]
        sseg = sp[i * hop : i * hop + win]
        f0 = float(out["f0_hz"][i])
        spec_m = np.abs(np.fft.rfft(seg * window, nfft)) * 2.0 / wsum
        spec_s = np.abs(np.fft.rfft(sseg * window, nfft)) * 2.0 / wsum
        power = spec_m * spec_m + spec_s * spec_s
        total = float(power.sum())
        out["centroid_hz"][i] = float((freqs * power).sum() / total) if total > 0.0 else math.nan
        if total > 0.0:
            bp = band_mat @ power
            out["bands_db"][i] = np.maximum(10.0 * np.log10(np.maximum(bp / total, 1e-30)), BAND_FLOOR_DB)
        if math.isnan(f0) or total <= 0.0:
            out["noise"][i] = 1.0 if total > 0.0 else math.nan
            continue
        harm_power = 0.0
        half = max(f0 * 0.25, 2.0 * sr / win)
        max_k = int(min(float(freqs[-1]), 20000.0) / f0)
        for k in range(1, max_k + 1):
            center = k * f0
            lo = max(0, int(math.ceil((center - half) / df)))
            hi = min(n_bins, int(math.floor((center + half) / df)) + 1)
            if lo >= hi:
                continue
            harm_power += float(power[lo:hi].sum())
            if k <= N_HARM:
                out["harm_db"][i, k - 1] = float(db(math.sqrt(float(power[lo:hi].max()))))
        out["noise"][i] = float(np.clip(1.0 - harm_power / total, 0.0, 1.0))

    return out


def summary(fr: dict[str, np.ndarray], off_s: float) -> dict[str, float]:
    """Note-level ADSR, peak, f0, and voicing summary."""
    rms = fr["rms_db"]
    n = len(rms)
    ipk = int(np.argmax(rms))
    pk = float(rms[ipk])
    t = lambda idx: float(idx) * HOP_S

    a0 = int(np.argmax(rms >= pk - 40.0))
    a1 = int(np.argmax(rms >= pk - 1.0))
    attack = max(t(a1 - a0), HOP_S)

    ioff = min(int(round(off_s / HOP_S)), n - 1)
    sus = float(np.median(rms[max(ipk, ioff - 5) : ioff + 1])) if ioff > ipk else pk

    target = pk - 0.9 * (pk - sus)
    after = np.nonzero(rms[ipk : ioff + 1] <= target)[0] if ioff > ipk else np.array([], dtype=int)
    decay = max(t(int(after[0])) if len(after) else t(max(ioff - ipk, 0)), HOP_S)

    lvl = float(rms[ioff])
    rel = np.nonzero(rms[ioff:] <= lvl - 40.0)[0]
    release = max(t(int(rel[0])) if len(rel) else t(n - ioff), HOP_S)

    voiced = (~np.isnan(fr["f0_hz"])) & (fr["f0_hz"] > 0)
    f0 = float(np.median(fr["f0_hz"][voiced])) if voiced.any() else math.nan
    return {
        "peak_db": pk,
        "attack_s": attack,
        "decay_s": decay,
        "sustain_db": sus - pk,
        "release_s": release,
        "f0_hz": f0,
        "voiced": float(voiced.mean()),
    }


def cents(f: Any, ref: float) -> Any:
    return 1200.0 * np.log2(f / ref)


def pad(fr: dict[str, np.ndarray], n: int) -> dict[str, np.ndarray]:
    m = len(fr["rms_db"])
    if m >= n:
        return fr
    fill = {
        "rms_db": FLOOR_DB,
        "f0_hz": math.nan,
        "aper": 1.0,
        "centroid_hz": math.nan,
        "noise": math.nan,
        "stereo": math.nan,
    }
    out = {k: np.concatenate((v, np.full(n - m, fill[k]))) for k, v in fr.items() if k not in ("harm_db", "bands_db")}
    out["harm_db"] = np.vstack((fr["harm_db"], np.full((n - m, N_HARM), FLOOR_DB)))
    out["bands_db"] = np.vstack((fr["bands_db"], np.full((n - m, len(BAND_CENTERS)), BAND_FLOOR_DB)))
    return out


def wmean(values: np.ndarray, weights: np.ndarray) -> float:
    ok = (~np.isnan(values)) & (weights > 0)
    return float(np.sum(values[ok] * weights[ok]) / np.sum(weights[ok])) if ok.any() else 0.0


def compare_features(
    fa_in: dict[str, np.ndarray],
    fb_in: dict[str, np.ndarray],
    off_s: float = DEFAULT_OFF,
) -> tuple[float, dict[str, float], dict[str, float], dict[str, float], dict[str, float]]:
    """Compute weighted timbral distance between two analysed notes."""
    n = max(len(fa_in["rms_db"]), len(fb_in["rms_db"]))
    fa, fb = pad(fa_in, n), pad(fb_in, n)
    sa, sb = summary(fa, off_s), summary(fb, off_s)

    top = max(sa["peak_db"], sb["peak_db"])
    lvl = np.maximum(fa["rms_db"], fb["rms_db"])
    act = lvl > top + ACTIVE_DB
    w = np.where(act, 10.0 ** ((lvl - top) / 20.0), 0.0)

    terms: dict[str, float] = {}
    if math.isnan(sa["f0_hz"]) or math.isnan(sb["f0_hz"]):
        terms["pitch"] = 0.0 if math.isnan(sa["f0_hz"]) and math.isnan(sb["f0_hz"]) else 1200.0
        da_c = db_c = np.full(n, math.nan)
    else:
        terms["pitch"] = abs(float(cents(sa["f0_hz"], sb["f0_hz"])))
        da_c = cents(fa["f0_hz"], sa["f0_hz"])
        db_c = cents(fb["f0_hz"], sb["f0_hz"])
    terms["drift"] = wmean(np.abs(da_c - db_c), w)

    ea = np.maximum(fa["rms_db"] - sa["peak_db"], ACTIVE_DB)
    eb = np.maximum(fb["rms_db"] - sb["peak_db"], ACTIVE_DB)
    terms["envelope"] = float(np.mean(np.abs(ea - eb)[act])) if act.any() else 0.0
    terms["gain"] = abs(sa["peak_db"] - sb["peak_db"])
    terms["adsr"] = float(
        np.mean(
            [abs(math.log2(sa[k] / sb[k])) for k in ("attack_s", "decay_s", "release_s")]
            + [abs(sa["sustain_db"] - sb["sustain_db"]) / 6.0]
        )
    )

    both = (~np.isnan(fa["f0_hz"])) & (~np.isnan(fb["f0_hz"]))
    ha = fa["harm_db"][:, 1:] - fa["harm_db"][:, :1]
    hb = fb["harm_db"][:, 1:] - fb["harm_db"][:, :1]
    hd = np.mean(np.abs(np.clip(ha, -60.0, 60.0) - np.clip(hb, -60.0, 60.0)), axis=1)
    terms["harmonics"] = wmean(np.where(both, hd, math.nan), w)

    bd = np.mean(np.abs(fa["bands_db"] - fb["bands_db"]), axis=1)
    terms["bands"] = wmean(bd, w)

    ca = np.log2(np.maximum(fa["centroid_hz"], 1.0))
    cb = np.log2(np.maximum(fb["centroid_hz"], 1.0))
    terms["centroid"] = wmean(np.abs(ca - cb), w)
    terms["stereo"] = wmean(np.abs(fa["stereo"] - fb["stereo"]), w)
    terms["noise"] = wmean(np.abs(fa["noise"] - fb["noise"]), w)

    parts = {k: float(WEIGHTS[k] * terms[k] / SCALE[k]) for k in terms}
    total = float(sum(parts.values()))
    return total, parts, terms, sa, sb


def _clean_summary(s: dict[str, float]) -> dict[str, float | None]:
    return {
        k: (None if (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else round(float(v), 4))
        for k, v in s.items()
    }


def compare_arrays(
    mono_a: np.ndarray,
    side_a: np.ndarray,
    sr_a: int,
    mono_b: np.ndarray,
    side_b: np.ndarray,
    sr_b: int,
    *,
    off_s: float = DEFAULT_OFF,
) -> dict[str, Any]:
    """Compare two in-memory audio signals and return structured distance metrics."""
    fa = analyse(mono_a, side_a, sr_a)
    fb = analyse(mono_b, side_b, sr_b)
    total, parts, terms, sa, sb = compare_features(fa, fb, off_s)
    return {
        "distance": round(total, 4),
        "terms": {k: round(float(v), 4) for k, v in terms.items()},
        "scaled_terms": {k: round(float(v), 4) for k, v in parts.items()},
        "target": _clean_summary(sa),
        "render": _clean_summary(sb),
    }


def compare_wavs(
    target_wav: str | Path,
    render_wav: str | Path,
    *,
    off_s: float = DEFAULT_OFF,
) -> dict[str, Any]:
    """Compare a reference WAV against a rendered WAV and return structured metrics."""
    xa, sa_side, sra = read_wav(target_wav)
    xb, sb_side, srb = read_wav(render_wav)
    result = compare_arrays(xa, sa_side, sra, xb, sb_side, srb, off_s=off_s)
    result["target_wav"] = str(Path(target_wav).expanduser())
    result["render_wav"] = str(Path(render_wav).expanduser())
    return result
