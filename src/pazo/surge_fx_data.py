"""Original impulse responses for Surge XT 1.4's native Convolution FX blocks.

Surge serializes a Binn object of per-slot Binn objects with binary values, in a
Zstandard frame. Raw Zstandard blocks keep creation portable on Python 3.12+
without a compressor dependency. Native compressed blocks are preserved opaque.
"""

from __future__ import annotations

import math
import struct
from typing import Any

import numpy as np


def _binn_size(value: int) -> bytes:
    return bytes([value]) if value < 128 else struct.pack(">I", value | 0x80000000)


def _binn_object(entries: dict[str, bytes]) -> bytes:
    body = b"".join(
        bytes([len(key)]) + key.encode("ascii") + value
        for key, value in entries.items()
    )
    count = _binn_size(len(entries))
    size = 2 + len(count) + len(body)
    if size >= 128:
        size += 3
    return b"\xe2" + _binn_size(size) + count + body


def _binn_blob(value: bytes) -> bytes:
    return b"\xc0" + _binn_size(len(value)) + value


def _zstd_raw_frame(data: bytes) -> bytes:
    # Single-segment frame, four-byte declared content size, raw blocks of 128 KiB.
    frame = bytearray(b"\x28\xb5\x2f\xfd\xa0" + struct.pack("<I", len(data)))
    for offset in range(0, len(data), 128 * 1024):
        block = data[offset : offset + 128 * 1024]
        last = offset + len(block) == len(data)
        frame.extend(((len(block) << 3) | last).to_bytes(3, "little"))
        frame.extend(block)
    return bytes(frame)


def _impulse_response(spec: dict[str, Any]) -> dict[str, bytes]:
    allowed = {
        "name",
        "sample_rate",
        "decay_s",
        "duration_s",
        "seed",
        "stereo",
        "left",
        "right",
    }
    if set(spec) - allowed:
        raise ValueError(
            f"Unknown convolution IR fields: {sorted(set(spec) - allowed)}"
        )
    rate = int(spec.get("sample_rate", 48000))
    if not 8000 <= rate <= 96000:
        raise ValueError("Convolution IR sample_rate must be 8000..96000")
    name = str(spec.get("name", "Original Space")).strip()
    if not name or len(name.encode("utf-8")) > 255:
        raise ValueError(
            "Convolution IR needs a non-empty name of at most 255 UTF-8 bytes"
        )

    if "left" in spec:
        channels = [np.asarray(spec["left"], dtype=np.float32)]
        if "right" in spec:
            channels.append(np.asarray(spec["right"], dtype=np.float32))
    else:
        if "right" in spec:
            raise ValueError("Convolution IR right channel requires left")
        decay = float(spec.get("decay_s", 0.6))
        duration = float(spec.get("duration_s", decay))
        if (
            not math.isfinite(decay)
            or not math.isfinite(duration)
            or not 0.01 <= decay <= 8
            or not 0.01 <= duration <= 8
        ):
            raise ValueError("Convolution IR decay_s and duration_s must be 0.01..8")
        rng = np.random.default_rng(int(spec.get("seed", 0)))
        count = round(duration * rate)
        envelope = np.exp(-6.907755 * np.arange(count) / (rate * decay))
        channels = [
            rng.uniform(-1, 1, count) * envelope
            for _ in range(2 if spec.get("stereo", True) else 1)
        ]
        # A first reflection prevents a random fade-in. The decorrelated tail is original.
        for channel in channels:
            channel[0] = 1.0
    for channel in channels:
        if (
            channel.ndim != 1
            or not 1 <= channel.size <= rate * 8
            or channel.size != channels[0].size
            or not np.isfinite(channel).all()
            or not np.any(channel)
            or np.any(np.abs(channel) > 1)
        ):
            raise ValueError(
                "Convolution IR channels must be equal-length, finite, non-silent samples in [-1, 1], up to 8 seconds"
            )

    result = {
        "irname": name.encode("utf-8"),
        "samplerate": struct.pack("<f", rate),
        "left": channels[0].astype("<f4").tobytes(),
    }
    if len(channels) == 2:
        result["right"] = channels[1].astype("<f4").tobytes()
    return result


def _read_raw_frame(frame: bytes) -> bytes:
    """Read our raw frames, preserving Binn objects verbatim when adding an IR."""
    if not frame.startswith(b"\x28\xb5\x2f\xfd\xa0"):
        raise ValueError(
            "The preset contains native compressed FX data; edit its existing IR parameters or author a new preset for a new IR"
        )
    size = int.from_bytes(frame[5:9], "little")
    offset = 9
    result = bytearray()
    while offset + 3 <= len(frame):
        header = int.from_bytes(frame[offset : offset + 3], "little")
        count = header >> 3
        offset += 3
        if header & 6 or offset + count > len(frame):
            raise ValueError(
                "The preset contains native compressed FX data; an existing IR cannot be replaced safely"
            )
        result.extend(frame[offset : offset + count])
        offset += count
        if header & 1 and len(result) == size and offset == len(frame):
            return bytes(result)
    raise ValueError("Invalid native Surge FX data")


def _read_size(data: bytes, offset: int) -> tuple[int, int]:
    if offset >= len(data):
        raise ValueError("Truncated Surge FX data")
    if data[offset] & 128:
        if offset + 4 > len(data):
            raise ValueError("Truncated Surge FX data")
        return int.from_bytes(data[offset : offset + 4], "big") & 0x7FFFFFFF, offset + 4
    return data[offset], offset + 1


def _read_slots(frame: bytes) -> dict[str, bytes]:
    data = _read_raw_frame(frame)
    if not data or data[0] != 0xE2:
        raise ValueError("Invalid native Surge FX data")
    total, offset = _read_size(data, 1)
    count, offset = _read_size(data, offset)
    if total != len(data):
        raise ValueError("Invalid native Surge FX data size")
    slots = {}
    for _ in range(count):
        key_size, offset = _read_size(data, offset)
        key = data[offset : offset + key_size].decode("ascii")
        offset += key_size
        if offset >= total or data[offset] != 0xE2:
            raise ValueError("Invalid native Surge FX slot")
        slot_size, _ = _read_size(data, offset + 1)
        if slot_size < 3 or offset + slot_size > total:
            raise ValueError("Invalid native Surge FX slot size")
        slots[key] = data[offset : offset + slot_size]
        offset += slot_size
    if offset != total:
        raise ValueError("Invalid native Surge FX data size")
    return slots


def build_convolution_blocks(
    impulses: dict[int, dict[str, Any]], *, existing: bytes = b""
) -> bytes:
    """Encode original IRs by 1-based FX slot. No installed IR library is accessed."""
    if not impulses:
        return existing
    slots = _read_slots(existing) if existing else {}
    for slot, spec in impulses.items():
        if not 1 <= slot <= 16 or not isinstance(spec, dict):
            raise ValueError("Convolution IR requires a 1..16 FX slot and an object")
        slots[f"fx{slot - 1}"] = _binn_object(
            {key: _binn_blob(value) for key, value in _impulse_response(spec).items()}
        )
    return _zstd_raw_frame(_binn_object(slots))
