"""Pure-Python binary state packers for plugin presets.

All binary layouts here are empirically verified against real DAW exports and plugin binaries:
- Vital (CLAP, Bitwig 6.1): 25-byte CLAP prefix + compact UTF-8 .vital JSON + NUL.
- Trado / Reza (VST3, JUCE 8): Steinberg VST3 preset header + raw UTF-8 XML + JUCE tail + List.
- Casal (VST3, JUCE 8): Steinberg VST3 preset header + VC2! copyXmlToBinary framing + JUCE tail + List.
- Vital (VST3, Cubase 16 export + Vital.vst3 1.6.4 getState): VstW header + CcnK/FBCh 'Vita' bank
  wrapping .vital JSON + NUL + empty JUCE private-data tail.
- Surge XT (VST3, Surge XT.vst3 1.3.4 getState): 'sub3' chunk + empty JUCE private-data tail.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Sequence
from typing import Any

VITAL_CLAP_ID = "audio.vital.synth"
SURGE_XT_CLAP_ID = "org.surge-synth-team.surge-xt"

TRADO_VST3_ID = "ABCDEF019182FAEB566C6E675472646F"
REZA_VST3_ID = "ABCDEF019182FAEB566C6E6752657A61"
CASAL_VST3_ID = "ABCDEF019182FAEB566C6E674373616C"
# Verified via IPluginFactory::getClassInfo on the installed Vital.vst3 1.6.4 / Surge XT.vst3 1.3.4
# ("Audio Module Class") and, for Vital, the deviceID of a real Cubase Elements 16.0.5 export.
VITAL_VST3_ID = "56535456697461766974616C00000000"
SURGE_XT_VST3_ID = "ABCDEF019182FAEB566D624153675854"

# JUCE VST2-compatible VST3 state for Vital (JUCE_VST3_CAN_REPLACE_VST2): fxBank 'Vita'.
VITAL_VST2_FX_ID = b"Vita"
VITAL_VST2_FX_VERSION = 0x00010604
_VST2_WRAPPER_HEADER_SIZE = 16
_VST2_BANK_HEADER_SIZE = 160

_SURGE_SUB3_HEADER_SIZE = 32
_FXP_HEADER_SIZE = 60

SURGE_WT_MAGIC = b"vawt"
SURGE_WT_HEADER_SIZE = 12
SURGE_WT_FLAG_IS_SAMPLE = 0x0001
SURGE_WT_FLAG_LOOPED_SAMPLE = 0x0002
SURGE_WT_FLAG_INT16 = 0x0004
SURGE_WT_FLAG_INT16_FULL = 0x0008
SURGE_WT_FLAG_HAS_META = 0x0010
SURGE_WT_MIN_SIZE = 2
SURGE_WT_MAX_SIZE = 4096
SURGE_WT_MAX_TABLES = 512
SURGE_WT_SLOTS = 6

JUCE_PRIVATE_TAIL = (
    b"\x00\x00\x00\x00\x00\x00\x00\x00JUCEPrivateData"
    b"\x00\x01\x01Bypass\x00\x01\x01\x03\x00\x1d"
    b"\x00\x00\x00\x00\x00\x00\x00JUCEPrivateData"
)
assert len(JUCE_PRIVATE_TAIL) == 60

# JUCE VST3 private-data trailer for plugins without a host bypass parameter (Vital, Surge XT):
# int64 0 + empty private data (int64 size 0) + identifier.
JUCE_EMPTY_PRIVATE_TAIL = b"\x00" * 16 + b"JUCEPrivateData"
assert len(JUCE_EMPTY_PRIVATE_TAIL) == 31

_VST3_HEADER_SIZE = 48


def pack_vital_clap_preset(vital_preset: dict[str, Any] | str | bytes) -> bytes:
    """Wrap a .vital JSON preset into a Bitwig-compatible .clap-preset blob."""
    if isinstance(vital_preset, bytes):
        data = json.loads(vital_preset.decode("utf-8"))
    elif isinstance(vital_preset, str):
        data = json.loads(vital_preset)
    else:
        data = vital_preset

    plugin_id = VITAL_CLAP_ID.encode("ascii")
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return b"clap" + struct.pack(">I", len(plugin_id)) + plugin_id + payload + b"\x00"


def unpack_vital_clap_preset(blob: bytes) -> dict[str, Any]:
    """Extract and parse the .vital JSON dictionary from a .clap-preset blob."""
    if not blob.startswith(b"clap"):
        raise ValueError("Not a valid .clap-preset (missing 'clap' magic)")
    (id_len,) = struct.unpack(">I", blob[4:8])
    plugin_id = blob[8 : 8 + id_len].decode("ascii")
    if plugin_id != VITAL_CLAP_ID:
        raise ValueError(f"Unexpected CLAP plugin ID: {plugin_id!r}")
    payload = blob[8 + id_len :]
    if payload.endswith(b"\x00"):
        payload = payload[:-1]
    return json.loads(payload.decode("utf-8"))


def pack_vst3_preset(
    class_id: str, comp_payload: bytes, *, tail: bytes = JUCE_PRIVATE_TAIL, controller_payload: bytes = b"",
) -> bytes:
    """Wrap a VST3 component state payload in a Steinberg .vstpreset container.

    `tail` is appended to the payload inside the 'Comp' chunk (default: the JUCE 8 bypass
    private-data trailer used by Trado / Reza / Casal). Pass b"" when the payload already is
    the complete IComponent::getState stream.
    """
    cid_bytes = class_id.encode("ascii")
    if len(cid_bytes) != 32:
        raise ValueError(f"VST3 class_id must be 32 ASCII hex chars, got {len(cid_bytes)}")

    comp_chunk = comp_payload + tail
    controller_offset = _VST3_HEADER_SIZE + len(comp_chunk)
    list_offset = controller_offset + len(controller_payload)

    header = b"VST3" + struct.pack("<i", 1) + cid_bytes + struct.pack("<q", list_offset)
    chunk_list = (
        b"List"
        + struct.pack("<i", 2)
        + b"Comp"
        + struct.pack("<qq", _VST3_HEADER_SIZE, len(comp_chunk))
        + b"Cont"
        + struct.pack("<qq", controller_offset, len(controller_payload))
    )
    return header + comp_chunk + controller_payload + chunk_list


def unpack_vst3_preset_raw(blob: bytes) -> tuple[str, bytes]:
    """Return (class_id, full_comp_chunk) from a .vstpreset blob without stripping any trailer."""
    return _unpack_vst3_comp(blob)


def unpack_vst3_preset(blob: bytes) -> tuple[str, bytes]:
    """Return (class_id, comp_payload_without_juce_tail) from a .vstpreset blob."""
    class_id, comp_chunk = _unpack_vst3_comp(blob)
    if comp_chunk.endswith(JUCE_PRIVATE_TAIL):
        comp_chunk = comp_chunk[: -len(JUCE_PRIVATE_TAIL)]
    return class_id, comp_chunk


def _unpack_vst3_comp(blob: bytes) -> tuple[str, bytes]:
    if len(blob) < _VST3_HEADER_SIZE or blob[:4] != b"VST3":
        raise ValueError("Not a valid .vstpreset (missing 'VST3' magic)")
    class_id = blob[8:40].decode("ascii")
    (list_offset,) = struct.unpack("<q", blob[40:48])
    if blob[list_offset : list_offset + 4] != b"List":
        raise ValueError("Invalid .vstpreset chunk list")
    (count,) = struct.unpack("<i", blob[list_offset + 4 : list_offset + 8])

    comp_chunk: bytes | None = None
    pos = list_offset + 8
    for _ in range(count):
        entry_id = blob[pos : pos + 4]
        off, size = struct.unpack("<qq", blob[pos + 4 : pos + 20])
        pos += 20
        if entry_id == b"Comp":
            comp_chunk = blob[off : off + size]
            break

    if comp_chunk is None:
        raise ValueError(".vstpreset missing 'Comp' chunk")
    return class_id, comp_chunk


def pack_juce_xml_binary(xml_text: str) -> bytes:
    """Encode XML text using JUCE's AudioProcessor::copyXmlToBinary (VC2!) format."""
    xml_bytes = xml_text.encode("utf-8")
    # The uint32 stores len(xml_utf8) WITHOUT the trailing NUL; verified against Casal states
    # written by Cubase 16.0.5 and Studio Pro 8 (payload == 8 + len(xml) + 1 bytes).
    return b"VC2!" + struct.pack("<I", len(xml_bytes)) + xml_bytes + b"\x00"


def unpack_juce_xml_binary(payload: bytes) -> str:
    """Decode JUCE's VC2! copyXmlToBinary framing back to an XML string."""
    if not payload.startswith(b"VC2!"):
        raise ValueError("Missing JUCE 'VC2!' magic header")
    (xml_len,) = struct.unpack("<I", payload[4:8])
    return payload[8 : 8 + xml_len].decode("utf-8")


def pack_trado_vstpreset(xml_text: str) -> bytes:
    """Pack a <TRADO> XML document into a Trado .vstpreset."""
    return pack_vst3_preset(TRADO_VST3_ID, xml_text.encode("utf-8"))


def pack_reza_vstpreset(xml_text: str) -> bytes:
    """Pack a <REZA> XML document into a Reza .vstpreset."""
    return pack_vst3_preset(REZA_VST3_ID, xml_text.encode("utf-8"))


def pack_casal_vstpreset(xml_text: str) -> bytes:
    """Pack a <CASAL> XML document (with JUCE VC2! framing) into a Casal .vstpreset."""
    return pack_vst3_preset(CASAL_VST3_ID, pack_juce_xml_binary(xml_text))


def _vital_json_bytes(vital_preset: dict[str, Any] | str | bytes) -> bytes:
    if isinstance(vital_preset, bytes):
        data = json.loads(vital_preset.decode("utf-8"))
    elif isinstance(vital_preset, str):
        data = json.loads(vital_preset)
    else:
        data = vital_preset
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def pack_vital_vst3_state(vital_preset: dict[str, Any] | str | bytes) -> bytes:
    """Build the Vital.vst3 IComponent state stream (JUCE VST2-compatible 'VstW' + fxBank).

    Byte layout verified against a Cubase Elements 16.0.5 export and the state returned by
    IComponent::getState of the installed Vital.vst3 1.6.4 (all integers big-endian):
      'VstW' u32(8) u32(1) u32(bypass=0)
      'CcnK' u32(byteSize = 152 + 4 + len(chunk)) 'FBCh' u32(2) 'Vita' u32(fxVersion)
      u32(numPrograms=0) 128 * 0x00 u32(len(chunk)) chunk
    where chunk = compact .vital JSON + NUL + JUCE_EMPTY_PRIVATE_TAIL.
    """
    chunk = _vital_json_bytes(vital_preset) + b"\x00" + JUCE_EMPTY_PRIVATE_TAIL
    wrapper = b"VstW" + struct.pack(">III", 8, 1, 0)
    bank = (
        b"CcnK"
        + struct.pack(">I", _VST2_BANK_HEADER_SIZE - 8 + len(chunk))
        + b"FBCh"
        + struct.pack(">I", 2)
        + VITAL_VST2_FX_ID
        + struct.pack(">II", VITAL_VST2_FX_VERSION, 0)
        + b"\x00" * 128
        + struct.pack(">I", len(chunk))
    )
    assert len(bank) == _VST2_BANK_HEADER_SIZE
    return wrapper + bank + chunk


def unpack_vital_vst3_state(state: bytes) -> dict[str, Any]:
    """Parse the .vital JSON dictionary out of a Vital.vst3 IComponent state stream."""
    if len(state) < _VST2_WRAPPER_HEADER_SIZE + _VST2_BANK_HEADER_SIZE or state[:4] != b"VstW":
        raise ValueError("Not a Vital VST3 state (missing 'VstW' header)")
    (hdr_size,) = struct.unpack(">I", state[4:8])
    bank = state[8 + hdr_size :]
    if bank[:4] != b"CcnK" or bank[8:12] != b"FBCh":
        raise ValueError("Vital VST3 state missing 'CcnK'/'FBCh' bank chunk")
    if bank[16:20] != VITAL_VST2_FX_ID:
        raise ValueError(f"Unexpected VST2 fxID {bank[16:20]!r} (expected {VITAL_VST2_FX_ID!r})")
    (chunk_size,) = struct.unpack(">I", bank[156:160])
    chunk = bank[_VST2_BANK_HEADER_SIZE : _VST2_BANK_HEADER_SIZE + chunk_size]
    if len(chunk) != chunk_size:
        raise ValueError(f"Truncated Vital VST3 chunk (expected {chunk_size} bytes, got {len(chunk)})")
    end = chunk.find(b"\x00")
    payload = chunk if end < 0 else chunk[:end]
    return json.loads(payload.decode("utf-8"))


def pack_vital_vstpreset(vital_preset: dict[str, Any] | str | bytes) -> bytes:
    """Wrap a .vital preset into a Vital VST3 .vstpreset (Cubase / Studio Pro / portable)."""
    return pack_vst3_preset(VITAL_VST3_ID, pack_vital_vst3_state(vital_preset), tail=b"")


def unpack_vital_vstpreset(blob: bytes) -> dict[str, Any]:
    """Extract and parse the .vital JSON dictionary from a Vital VST3 .vstpreset blob."""
    class_id, comp = unpack_vst3_preset_raw(blob)
    if class_id != VITAL_VST3_ID:
        raise ValueError(f"Unexpected VST3 ClassID {class_id!r} (expected Vital {VITAL_VST3_ID})")
    return unpack_vital_vst3_state(comp)


def _is_power_of_two(n: int) -> bool:
    return n >= 2 and (n & (n - 1)) == 0


def pack_surge_wt(
    frames: Sequence[Sequence[float]],
    *,
    sample_format: str = "float32",
) -> bytes:
    """Pack single-cycle waveform frames into a Surge XT .wt ('vawt') binary blob.

    Verified against Surge XT 1.3.4 (doc/WT fileformat.txt, Wavetable::BuildWT):
    - 12-byte header: b'vawt' + uint32_le(wave_size) + uint16_le(wave_count) + uint16_le(flags)
    - wave_size must be a power of 2 in 2..4096; wave_count in 1..512.
    - sample_format:
      * 'float32' (default): flags=0x0000, IEEE 754 float32 LE in [-1.0, +1.0]
      * 'int16':             flags=0x000C (wtf_int16 | wtf_int16_is_16), int16 LE ±32767
      * 'int15':             flags=0x0004 (wtf_int16), int16 LE ±16384 (Surge save_patch native)
    """
    if not frames:
        raise ValueError("Surge XT wavetable requires at least 1 frame")
    wave_count = len(frames)
    if wave_count > SURGE_WT_MAX_TABLES:
        raise ValueError(f"Surge XT wavetable supports at most {SURGE_WT_MAX_TABLES} frames, got {wave_count}")

    wave_size = len(frames[0])
    if not (SURGE_WT_MIN_SIZE <= wave_size <= SURGE_WT_MAX_SIZE and _is_power_of_two(wave_size)):
        raise ValueError(
            f"Surge XT wavetable wave_size must be a power of 2 in {SURGE_WT_MIN_SIZE}..{SURGE_WT_MAX_SIZE}, got {wave_size}"
        )

    flat: list[float] = []
    for idx, frame in enumerate(frames):
        if len(frame) != wave_size:
            raise ValueError(f"Wavetable frame {idx} has {len(frame)} samples, expected {wave_size}")
        for sample in frame:
            val = float(sample)
            if not math.isfinite(val):
                raise ValueError(f"Non-finite wavetable sample in frame {idx}: {sample!r}")
            flat.append(max(-1.0, min(1.0, val)))

    fmt = sample_format.strip().lower()
    if fmt == "float32":
        flags = 0
        payload = struct.pack(f"<{len(flat)}f", *flat)
    elif fmt in ("int16", "int16_full"):
        flags = SURGE_WT_FLAG_INT16 | SURGE_WT_FLAG_INT16_FULL
        ints = [max(-32767, min(32767, int(round(x * 32767.0)))) for x in flat]
        payload = struct.pack(f"<{len(ints)}h", *ints)
    elif fmt in ("int15", "int16_15bit"):
        flags = SURGE_WT_FLAG_INT16
        ints = [max(-16384, min(16383, int(round(x * 16384.0)))) for x in flat]
        payload = struct.pack(f"<{len(ints)}h", *ints)
    else:
        raise ValueError(f"Unsupported Surge XT wavetable sample_format {sample_format!r}; use 'float32', 'int16', or 'int15'")

    header = struct.pack("<4sIHH", SURGE_WT_MAGIC, wave_size, wave_count, flags)
    return header + payload


def inspect_surge_wt(blob: bytes, *, require_vawt_magic: bool = False) -> dict[str, Any]:
    """Validate and return header metadata for a Surge XT .wt / embedded wavetable blob."""
    if len(blob) < SURGE_WT_HEADER_SIZE:
        raise ValueError(f"Truncated Surge XT wavetable header ({len(blob)} bytes < {SURGE_WT_HEADER_SIZE})")
    magic, wave_size, wave_count, flags = struct.unpack_from("<4sIHH", blob, 0)
    if require_vawt_magic and magic != SURGE_WT_MAGIC:
        raise ValueError(f"Invalid .wt magic {magic!r} (expected {SURGE_WT_MAGIC!r})")
    if not (SURGE_WT_MIN_SIZE <= wave_size <= SURGE_WT_MAX_SIZE and _is_power_of_two(wave_size)):
        raise ValueError(
            f"Invalid Surge XT wavetable wave_size={wave_size} (must be power of 2 in {SURGE_WT_MIN_SIZE}..{SURGE_WT_MAX_SIZE})"
        )
    if not (1 <= wave_count <= SURGE_WT_MAX_TABLES):
        raise ValueError(f"Invalid Surge XT wavetable wave_count={wave_count} (must be 1..{SURGE_WT_MAX_TABLES})")

    is_int16 = bool(flags & SURGE_WT_FLAG_INT16)
    bytes_per_sample = 2 if is_int16 else 4
    expected_data_bytes = bytes_per_sample * wave_size * wave_count
    min_total = SURGE_WT_HEADER_SIZE + expected_data_bytes
    if len(blob) < min_total:
        raise ValueError(
            f"Truncated Surge XT wavetable payload (expected at least {min_total} bytes, got {len(blob)})"
        )
    if not (flags & SURGE_WT_FLAG_HAS_META) and len(blob) != min_total:
        raise ValueError(
            f"Unexpected trailing bytes in Surge XT wavetable (expected {min_total} bytes, got {len(blob)})"
        )

    if is_int16:
        sample_format = "int16" if (flags & SURGE_WT_FLAG_INT16_FULL) else "int15"
    else:
        sample_format = "float32"

    return {
        "magic": magic.decode("latin1"),
        "wave_size": wave_size,
        "wave_count": wave_count,
        "flags": flags,
        "sample_format": sample_format,
        "is_sample": bool(flags & SURGE_WT_FLAG_IS_SAMPLE),
        "bytes": len(blob),
    }


def unpack_surge_wt(blob: bytes, *, require_vawt_magic: bool = False) -> dict[str, Any]:
    """Decode a Surge XT .wt / embedded wavetable blob into header metadata and float frames."""
    info = inspect_surge_wt(blob, require_vawt_magic=require_vawt_magic)
    wave_size = info["wave_size"]
    wave_count = info["wave_count"]
    flags = info["flags"]
    total = wave_size * wave_count
    raw = blob[SURGE_WT_HEADER_SIZE:]
    if flags & SURGE_WT_FLAG_INT16:
        scale = (1.0 / 32768.0) if (flags & SURGE_WT_FLAG_INT16_FULL) else (1.0 / 16384.0)
        vals = struct.unpack_from(f"<{total}h", raw, 0)
        flat = [v * scale for v in vals]
    else:
        flat = list(struct.unpack_from(f"<{total}f", raw, 0))
    info["frames"] = [flat[i * wave_size : (i + 1) * wave_size] for i in range(wave_count)]
    return info


def _normalize_surge_wavetable_slots(
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None,
) -> list[bytes]:
    slots: list[bytes] = [b""] * SURGE_WT_SLOTS
    if wavetables is None:
        return slots
    if isinstance(wavetables, dict):
        for raw_slot, blob in wavetables.items():
            slot = int(raw_slot)
            if not (0 <= slot < SURGE_WT_SLOTS):
                raise ValueError(f"Surge XT wavetable slot index must be 0..{SURGE_WT_SLOTS - 1}, got {raw_slot!r}")
            if blob:
                inspect_surge_wt(blob)
                slots[slot] = bytes(blob)
    else:
        if len(wavetables) > SURGE_WT_SLOTS:
            raise ValueError(f"At most {SURGE_WT_SLOTS} Surge XT wavetable slots supported, got {len(wavetables)}")
        for slot, blob in enumerate(wavetables):
            if blob:
                inspect_surge_wt(blob)
                slots[slot] = bytes(blob)
    return slots


def pack_surge_sub3(
    xml_text: str | bytes,
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None = None,
    *,
    trailing: bytes = b"",
) -> bytes:
    """Pack a Surge XT <patch> XML document + optional embedded .wt chunks into a 'sub3' chunk.

    Verified empirically against Surge XT 1.3.4 (SurgePatch::load_patch / save_patch):
    32-byte header: b'sub3' + uint32_le(xml_size) + 6 * uint32_le(wtsize[sc][osc])
    (slots 0..2 = Scene A Osc 1..3, slots 3..5 = Scene B Osc 1..3), followed by UTF-8 XML
    bytes and then concatenated non-empty wavetable chunks in slot order 0..5.
    Surge XT 1.4 may append arbitrary native FX/snapshot data; preserve that payload after the tables.
    """
    xml_bytes = xml_text.encode("utf-8") if isinstance(xml_text, str) else bytes(xml_text)
    slots = _normalize_surge_wavetable_slots(wavetables)
    sizes = [len(b) for b in slots]
    header = struct.pack("<4sIIIIIII", b"sub3", len(xml_bytes), *sizes)
    return header + xml_bytes + b"".join(slots) + trailing


def unpack_surge_sub3_full(blob: bytes) -> tuple[str, dict[int, bytes]]:
    """Extract (xml_text, {slot_index: wt_bytes}) from a Surge XT 'sub3' state chunk."""
    xml_text, wavetables, _ = unpack_surge_sub3_parts(blob)
    return xml_text, wavetables


def unpack_surge_sub3_parts(blob: bytes) -> tuple[str, dict[int, bytes], bytes]:
    """Also preserve the binary data following the embedded wavetables (Surge 1.4 FX data)."""
    if len(blob) < _SURGE_SUB3_HEADER_SIZE or blob[:4] != b"sub3":
        raise ValueError("Not a valid Surge XT 'sub3' chunk (missing 'sub3' magic)")
    (xml_len,) = struct.unpack_from("<I", blob, 4)
    wt_sizes = struct.unpack_from("<6I", blob, 8)
    xml_end = _SURGE_SUB3_HEADER_SIZE + xml_len
    if xml_end > len(blob):
        raise ValueError(f"Truncated Surge XT 'sub3' chunk (expected {xml_end} bytes for XML, got {len(blob)})")
    xml_bytes = blob[_SURGE_SUB3_HEADER_SIZE:xml_end].rstrip(b"\x00")

    wavetables: dict[int, bytes] = {}
    offset = xml_end
    for slot, size in enumerate(wt_sizes):
        if size == 0:
            continue
        end = offset + size
        if end > len(blob):
            raise ValueError(
                f"Truncated Surge XT 'sub3' wavetable slot {slot} (expected {end} bytes, got {len(blob)})"
            )
        wavetables[slot] = blob[offset:end]
        offset = end
    try:
        return xml_bytes.decode("utf-8"), wavetables, blob[offset:]
    except UnicodeDecodeError:  # patches saved by the original Surge can hold Latin-1 names
        return xml_bytes.decode("latin-1"), wavetables, blob[offset:]


def unpack_surge_sub3(blob: bytes) -> str:
    """Extract the UTF-8 <patch> XML document from a Surge XT 'sub3' state chunk."""
    xml_text, _ = unpack_surge_sub3_full(blob)
    return xml_text


def pack_surge_fxp(
    xml_text: str | bytes,
    patch_name: str = "Init",
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None = None,
    *,
    trailing: bytes = b"",
) -> bytes:
    """Wrap a Surge XT <patch> XML document + optional .wt chunks into a standard .fxp file."""
    sub3 = pack_surge_sub3(xml_text, wavetables=wavetables, trailing=trailing)
    raw_name = patch_name.encode("ascii", errors="ignore")[:27]
    prg_name = raw_name.ljust(28, b"\x00")
    header = (
        struct.pack(">4sI4sI4sII", b"CcnK", 0, b"FPCh", 1, b"cjs3", 1, 1)
        + prg_name
        + struct.pack(">I", len(sub3))
    )
    assert len(header) == _FXP_HEADER_SIZE
    return header + sub3


def unpack_surge_fxp_full(blob: bytes) -> tuple[str, dict[int, bytes]]:
    """Extract (xml_text, {slot_index: wt_bytes}) from a Surge XT .fxp file."""
    xml_text, wavetables, _ = unpack_surge_fxp_parts(blob)
    return xml_text, wavetables


def unpack_surge_fxp_parts(blob: bytes) -> tuple[str, dict[int, bytes], bytes]:
    """Extract XML, wavetables and remaining native binary payload."""
    if len(blob) < _FXP_HEADER_SIZE or blob[:4] != b"CcnK" or blob[8:12] != b"FPCh":
        raise ValueError("Not a valid Surge XT .fxp file (missing 'CcnK'/'FPCh' header)")
    fx_id = blob[16:20]
    if fx_id != b"cjs3":
        raise ValueError(f"Unexpected Surge XT FXP fxID: {fx_id!r} (expected b'cjs3')")
    (chunk_size,) = struct.unpack(">I", blob[56:60])
    chunk = blob[60 : 60 + chunk_size]
    if len(chunk) < chunk_size:
        raise ValueError(f"Truncated Surge XT .fxp chunk (expected {chunk_size} bytes, got {len(chunk)})")
    return unpack_surge_sub3_parts(chunk)


def unpack_surge_fxp(blob: bytes) -> str:
    """Extract the UTF-8 <patch> XML document from a Surge XT .fxp file."""
    xml_text, _ = unpack_surge_fxp_full(blob)
    return xml_text


def pack_surge_clap_preset(
    surge_patch: str | bytes,
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None = None,
) -> bytes:
    """Wrap a Surge XT .fxp blob, sub3 blob, or <patch> XML string into a .clap-preset blob.

    Preserves embedded wavetables carried inside .fxp / sub3 inputs when wavetables is None.
    """
    sub3 = _surge_sub3_from(surge_patch, wavetables)
    plugin_id = SURGE_XT_CLAP_ID.encode("ascii")
    return b"clap" + struct.pack(">I", len(plugin_id)) + plugin_id + sub3


def _surge_sub3_from(
    surge_patch: str | bytes,
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None,
) -> bytes:
    if isinstance(surge_patch, bytes):
        if surge_patch.startswith(b"CcnK"):
            xml_text, embedded_wts, trailing = unpack_surge_fxp_parts(surge_patch)
            sub3 = pack_surge_sub3(xml_text, wavetables=embedded_wts if wavetables is None else wavetables,
                                   trailing=trailing)
        elif surge_patch.startswith(b"sub3"):
            xml_text, _, trailing = unpack_surge_sub3_parts(surge_patch)
            sub3 = surge_patch if wavetables is None else pack_surge_sub3(xml_text, wavetables=wavetables, trailing=trailing)
        else:
            sub3 = pack_surge_sub3(surge_patch, wavetables=wavetables)
    else:
        sub3 = pack_surge_sub3(surge_patch, wavetables=wavetables)
    return sub3


def unpack_surge_clap_preset_full(blob: bytes) -> tuple[str, dict[int, bytes]]:
    """Extract (xml_text, {slot_index: wt_bytes}) from a Surge XT .clap-preset blob."""
    if not blob.startswith(b"clap"):
        raise ValueError("Not a valid .clap-preset (missing 'clap' magic)")
    (id_len,) = struct.unpack(">I", blob[4:8])
    plugin_id = blob[8 : 8 + id_len].decode("ascii")
    if plugin_id != SURGE_XT_CLAP_ID:
        raise ValueError(f"Unexpected CLAP plugin ID: {plugin_id!r}")
    payload = blob[8 + id_len :]
    return unpack_surge_sub3_full(payload)


def unpack_surge_clap_preset(blob: bytes) -> str:
    """Extract the UTF-8 <patch> XML document from a Surge XT .clap-preset blob."""
    xml_text, _ = unpack_surge_clap_preset_full(blob)
    return xml_text


def pack_surge_vstpreset(
    surge_patch: str | bytes,
    wavetables: dict[int, bytes] | Sequence[bytes | None] | None = None,
) -> bytes:
    """Wrap a Surge XT .fxp / sub3 / <patch> XML into a Surge XT VST3 .vstpreset.

    The 'Comp' chunk equals the IComponent::getState stream of the installed Surge XT.vst3 1.3.4:
    the 'sub3' chunk followed by JUCE_EMPTY_PRIVATE_TAIL (no VstW wrapper, no bypass data).
    """
    sub3 = _surge_sub3_from(surge_patch, wavetables)
    return pack_vst3_preset(SURGE_XT_VST3_ID, sub3, tail=JUCE_EMPTY_PRIVATE_TAIL)


def unpack_surge_vstpreset_full(blob: bytes) -> tuple[str, dict[int, bytes]]:
    """Extract (xml_text, {slot_index: wt_bytes}) from a Surge XT VST3 .vstpreset blob."""
    class_id, comp = unpack_vst3_preset_raw(blob)
    if class_id != SURGE_XT_VST3_ID:
        raise ValueError(f"Unexpected VST3 ClassID {class_id!r} (expected Surge XT {SURGE_XT_VST3_ID})")
    return unpack_surge_sub3_full(comp)


def unpack_surge_vstpreset(blob: bytes) -> str:
    """Extract the UTF-8 <patch> XML document from a Surge XT VST3 .vstpreset blob."""
    xml_text, _ = unpack_surge_vstpreset_full(blob)
    return xml_text
