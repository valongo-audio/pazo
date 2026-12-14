"""Optional macOS AudioUnit offline batch renderer for Vital, Surge XT, and Reza.

Compiles a minimal Swift AudioUnit host on first use into a cache directory
(using Xcode Command Line Tools' `swiftc`) and reuses a single AU instance per
plugin type across batched validation jobs.

On non-macOS platforms, when `swiftc` is absent, or when the target AU
`.component` is not installed, raises `AuUnavailableError` with a clear reason
so `validate_audio` returns `status="unavailable"` without failing.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

from . import audio_match
from .builders.reza_state import (
    MASTER_PARAM_SPECS,
    REZA_NUM_VOICES,
    REZA_STATE_VERSION,
    VOICE_PARAM_SPECS,
    RezaBuildOptions,
    build_reza_state_xml,
)
from .builders.surge_state import load_surge_xml
from .paths import get_au_component_checks, normalize_platform
from .state_packers import pack_surge_sub3

DEFAULT_SAMPLE_RATE = 48000

AU_PLUGIN_SPECS: dict[str, dict[str, str]] = {
    "vital": {"label": "Vital AU", "manu": "Tyte", "sub": "Vita"},
    "surge": {"label": "Surge XT AU", "manu": "VmbA", "sub": "SgXT"},
    "reza": {"label": "Reza AU", "manu": "Vlng", "sub": "Reza"},
}

# Minimal self-contained macOS AudioUnit offline batch host (AVFoundation + AudioToolbox).
# Supports Vital (.vital JSON), Surge XT (sub3 chunk), and Reza (<REZA> XML) via jucePluginState.
_SWIFT_AU_HOST_SOURCE = r"""
import AVFoundation
import AudioToolbox
import Foundation

func fourCC(_ s: String) -> OSType {
    s.utf8.reduce(0) { ($0 << 8) | OSType($1) }
}

func fail(_ msg: String) -> Never {
    fputs("error: \(msg)\n", stderr)
    exit(1)
}

struct BatchManifest: Decodable {
    let sample_rate: Double?
    let jobs: [RenderJob]
}

struct RenderJob: Decodable {
    let state_kind: String   // "vital" | "surge" | "reza"
    let state_path: String
    let out_wav: String
    let total_s: Double
    let events: [[Double]]   // [t_sec, b0, b1, b2]
}

struct MidiEvent {
    let sample: Int
    let priority: Int
    let order: Int
    let b0: UInt8
    let b1: UInt8
    let b2: UInt8
}

let args = CommandLine.arguments
guard args.count == 4 else {
    fail("usage: pazo_au_host <manu> <sub> <batch_manifest.json>")
}
guard args[1].utf8.count == 4, args[2].utf8.count == 4 else {
    fail("manu and sub must be 4-character codes")
}

let manifestData: Data
do {
    manifestData = try Data(contentsOf: URL(fileURLWithPath: args[3]))
} catch {
    fail("cannot read batch manifest: \(error)")
}

let manifest: BatchManifest
do {
    manifest = try JSONDecoder().decode(BatchManifest.self, from: manifestData)
} catch {
    fail("invalid batch manifest JSON: \(error)")
}
guard !manifest.jobs.isEmpty else { exit(0) }

let sr = manifest.sample_rate ?? 48000.0
let block = 512

var loaded: AVAudioUnit?
var loadErr: Error?
var instantiated = false
let desc = AudioComponentDescription(
    componentType: kAudioUnitType_MusicDevice,
    componentSubType: fourCC(args[2]),
    componentManufacturer: fourCC(args[1]),
    componentFlags: 0,
    componentFlagsMask: 0
)
AVAudioUnit.instantiate(with: desc, options: []) { u, e in
    loaded = u
    loadErr = e
    instantiated = true
}
while !instantiated {
    RunLoop.main.run(until: Date().addingTimeInterval(0.02))
}
if let e = loadErr { fail("AU instantiate failed: \(e)") }
guard let avUnit = loaded else { fail("AU instantiate returned nil") }

let au = avUnit.auAudioUnit
let fmt = AVAudioFormat(standardFormatWithSampleRate: sr, channels: 2)!
do {
    try au.outputBusses[0].setFormat(fmt)
    au.maximumFramesToRender = AVAudioFrameCount(block)
    try au.allocateRenderResources()
} catch {
    fail("AU audio setup failed: \(error)")
}

guard let midiBlock = au.scheduleMIDIEventBlock else {
    fail("AU does not expose scheduleMIDIEventBlock")
}
let renderBlock = au.renderBlock
let buf = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(block))!
var sampleClock: Float64 = 0

func renderWarmup(_ frames: Int) {
    var left = frames
    while left > 0 {
        let k = min(block, left)
        buf.frameLength = AVAudioFrameCount(k)
        var flags = AudioUnitRenderActionFlags()
        var ts = AudioTimeStamp()
        ts.mSampleTime = sampleClock
        ts.mFlags = .sampleTimeValid
        let err = renderBlock(&flags, &ts, AVAudioFrameCount(k), 0, buf.mutableAudioBufferList, nil)
        if err != noErr { fail("AU warmup render error \(err)") }
        sampleClock += Float64(k)
        left -= k
    }
}

func resetMidiAndDsp() {
    let msgs: [[UInt8]] = [
        [0xB0, 120, 0],
        [0xB0, 123, 0],
        [0xB0, 121, 0],
        [0xB0, 1, 0],
        [0xB0, 74, 0],
        [0xE0, 0, 64],
    ]
    for msg in msgs {
        var bytes = msg
        midiBlock(AUEventSampleTimeImmediate, 0, bytes.count, &bytes)
    }
    renderWarmup(Int(sr * 0.02))
    au.reset()
    sampleClock = 0
}

// Initial plugin settle before first state load.
for _ in 0..<4 {
    RunLoop.main.run(until: Date().addingTimeInterval(0.015))
    renderWarmup(Int(sr * 0.03))
}

var lastStatePath: String? = nil
var cachedState: [String: Any]? = nil

func loadState(kind: String, path: String) {
    if path == lastStatePath, let cached = cachedState {
        resetMidiAndDsp()
        if kind != "reza" {
            au.fullState = cached
            RunLoop.main.run(until: Date().addingTimeInterval(0.015))
            renderWarmup(Int(sr * 0.04))
        }
        return
    }
    if lastStatePath != nil {
        resetMidiAndDsp()
    }
    guard let raw = FileManager.default.contents(atPath: path) else {
        fail("cannot read state file \(path)")
    }
    guard var state = au.fullState, state["jucePluginState"] is Data else {
        fail("plugin AU fullState has no jucePluginState key")
    }
    state["jucePluginState"] = raw
    au.fullState = state
    au.reset()

    let settlePasses = (kind == "surge") ? 6 : (kind == "vital" ? 5 : 3)
    for _ in 0..<settlePasses {
        RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        renderWarmup(Int(sr * 0.04))
    }
    lastStatePath = path
    cachedState = state
}

func writeWav(_ path: String, _ ch: [[Float]], _ sampleRate: Int) throws {
    let n = ch[0].count
    let dataBytes = n * 2 * 4
    var d = Data(capacity: 44 + dataBytes)
    func u16(_ v: UInt16) { var x = v.littleEndian; withUnsafeBytes(of: &x) { d.append(contentsOf: $0) } }
    func u32(_ v: UInt32) { var x = v.littleEndian; withUnsafeBytes(of: &x) { d.append(contentsOf: $0) } }
    d.append(contentsOf: "RIFF".utf8); u32(UInt32(36 + dataBytes)); d.append(contentsOf: "WAVE".utf8)
    d.append(contentsOf: "fmt ".utf8); u32(16); u16(3); u16(2); u32(UInt32(sampleRate))
    u32(UInt32(sampleRate * 8)); u16(8); u16(32)
    d.append(contentsOf: "data".utf8); u32(UInt32(dataBytes))
    var inter = [Float](repeating: 0, count: n * 2)
    for i in 0..<n {
        inter[2 * i] = ch[0][i]
        inter[2 * i + 1] = ch[1][i]
    }
    inter.withUnsafeBytes { d.append(contentsOf: $0) }
    try d.write(to: URL(fileURLWithPath: path))
}

for job in manifest.jobs {
    loadState(kind: job.state_kind, path: job.state_path)

    var events: [MidiEvent] = []
    events.reserveCapacity(job.events.count)
    for (idx, ev) in job.events.enumerated() {
        guard ev.count >= 4 else { continue }
        let sample = max(0, Int(llround(ev[0] * sr)))
        let b0 = UInt8(max(0, min(255, Int(ev[1]))))
        let b1 = UInt8(max(0, min(127, Int(ev[2]))))
        let b2 = UInt8(max(0, min(127, Int(ev[3]))))
        let hi = b0 & 0xF0
        let prio: Int
        if hi == 0x80 || (hi == 0x90 && b2 == 0) { prio = 1 }
        else if hi == 0x90 { prio = 2 }
        else { prio = 0 }
        events.append(MidiEvent(sample: sample, priority: prio, order: idx, b0: b0, b1: b1, b2: b2))
    }
    events.sort {
        if $0.sample != $1.sample { return $0.sample < $1.sample }
        if $0.priority != $1.priority { return $0.priority < $1.priority }
        return $0.order < $1.order
    }

    let totalSamples = max(1, Int(llround(job.total_s * sr)))
    var out: [[Float]] = [[], []]
    out[0].reserveCapacity(totalSamples)
    out[1].reserveCapacity(totalSamples)

    var evIdx = 0
    var cur = 0
    while cur < totalSamples {
        let k = min(block, totalSamples - cur)
        while evIdx < events.count && events[evIdx].sample < cur + k {
            let e = events[evIdx]
            var bytes: [UInt8] = [e.b0, e.b1, e.b2]
            let off = AUEventSampleTime(max(0, e.sample - cur))
            midiBlock(AUEventSampleTimeImmediate + off, 0, 3, &bytes)
            evIdx += 1
        }
        buf.frameLength = AVAudioFrameCount(k)
        var flags = AudioUnitRenderActionFlags()
        var ts = AudioTimeStamp()
        ts.mSampleTime = sampleClock
        ts.mFlags = .sampleTimeValid
        let err = renderBlock(&flags, &ts, AVAudioFrameCount(k), 0, buf.mutableAudioBufferList, nil)
        if err != noErr { fail("AU render error \(err)") }
        for c in 0..<2 {
            let p = buf.floatChannelData![c]
            out[c].append(contentsOf: UnsafeBufferPointer(start: p, count: k))
        }
        sampleClock += Float64(k)
        cur += k
    }

    do {
        try writeWav(job.out_wav, out, Int(sr))
    } catch {
        fail("cannot write WAV \(job.out_wav): \(error)")
    }
}

au.deallocateRenderResources()
"""


class AuUnavailableError(RuntimeError):
    """Raised when offline AU audio validation is unavailable on this machine."""


class AuRenderError(RuntimeError):
    """Raised when an installed AU fails to render a preset."""


def _cache_dir() -> Path:
    env_cache = os.environ.get("PAZO_CACHE_DIR", "").strip()
    if env_cache:
        return Path(env_cache).expanduser().resolve() / "au-host"
    return (Path.home() / "Library/Caches/pazo/au-host").resolve()


def find_au_component(
    plugin_kind: str,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
) -> Path | None:
    """Locate the installed macOS `.component` bundle for `'vital'`, `'surge'`, or `'reza'`."""
    key = plugin_kind.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"
    spec = AU_PLUGIN_SPECS.get(key)
    if spec is None:
        raise ValueError(f"Unsupported AU plugin kind {plugin_kind!r}; expected 'vital', 'surge', or 'reza'")
    for label, candidates in get_au_component_checks(home, platform_name=platform_name):
        if label == spec["label"]:
            for cand in candidates:
                if cand.exists():
                    return cand
    return None


def check_au_availability(
    plugin_kind: str,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
) -> tuple[bool, str]:
    """Return `(available, reason)` for offline macOS AU rendering of `plugin_kind`."""
    plat = normalize_platform(platform_name)
    if plat != "darwin":
        return False, f"Offline AU audio validation is macOS-only (current platform: {plat})."
    if shutil.which("swiftc") is None:
        return False, "Xcode Command Line Tools (`swiftc`) not found. Install via `xcode-select --install`."
    comp = find_au_component(plugin_kind, home=home, platform_name=plat)
    if comp is None:
        label = AU_PLUGIN_SPECS[plugin_kind]["label"]
        return False, f"{label} component not installed."
    return True, f"Ready ({comp})."


def ensure_au_host_binary(*, platform_name: str | None = None) -> Path:
    """Compile the minimal Swift AU host into the user cache on first use and return its path."""
    plat = normalize_platform(platform_name)
    if plat != "darwin":
        raise AuUnavailableError(f"Offline AU audio validation is macOS-only (current platform: {plat}).")
    swiftc = shutil.which("swiftc")
    if swiftc is None:
        raise AuUnavailableError(
            "Xcode Command Line Tools (`swiftc`) not found. Install via `xcode-select --install`."
        )

    digest = hashlib.sha256(_SWIFT_AU_HOST_SOURCE.encode("utf-8")).hexdigest()[:12]
    cache_dir = _cache_dir()
    binary = cache_dir / f"pazo_au_host_{digest}"
    if binary.is_file() and os.access(binary, os.X_OK):
        return binary

    cache_dir.mkdir(parents=True, exist_ok=True)
    src_file = cache_dir / f"pazo_au_host_{digest}.swift"
    tmp_bin = cache_dir / f".pazo_au_host_{digest}.{os.getpid()}.tmp"
    try:
        src_file.write_text(_SWIFT_AU_HOST_SOURCE, encoding="utf-8")
        proc = subprocess.run(
            [swiftc, "-O", str(src_file), "-o", str(tmp_bin)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0 or not tmp_bin.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()[:400]
            raise AuUnavailableError(f"Failed to compile macOS AU host via swiftc: {detail}")
        os.chmod(tmp_bin, 0o755)
        os.replace(tmp_bin, binary)
    except subprocess.TimeoutExpired as exc:
        raise AuUnavailableError("Timed out compiling macOS AU host via swiftc.") from exc
    finally:
        tmp_bin.unlink(missing_ok=True)
    return binary


# ---------------------------------------------------------------------------
# In-memory state preparation (never mutating user preset files on disk)
# ---------------------------------------------------------------------------


def prepare_vital_au_state(preset_path: str | Path, *, deterministic_render: bool = True) -> bytes:
    """Build Vital's `jucePluginState` blob (UTF-8 JSON + NUL) with optional deterministic phase."""
    data = json.loads(Path(preset_path).expanduser().read_text(encoding="utf-8"))
    if deterministic_render and isinstance(data, dict) and isinstance(data.get("settings"), dict):
        settings = data["settings"]
        for osc in (1, 2, 3):
            key = f"osc_{osc}_random_phase"
            if key in settings:
                settings[key] = 0.0
    return json.dumps(data, separators=(",", ":")).encode("utf-8") + b"\x00"


def prepare_surge_au_state(preset_path: str | Path, *, deterministic_render: bool = True) -> bytes:
    """Build Surge XT's `jucePluginState` `sub3` chunk with optional deterministic osc/LFO retrigger."""
    xml_str, _ = load_surge_xml(preset_path)
    if deterministic_render:
        try:
            root = ET.fromstring(xml_str)
            params = root.find("parameters")
            if params is not None:
                for osc in (1, 2, 3):
                    el = params.find(f"a_osc{osc}_retrigger")
                    if el is not None:
                        el.set("value", "1")
                for lfo in range(6):
                    el = params.find(f"a_lfo{lfo}_trigmode")
                    if el is not None:
                        el.set("value", "1")
                xml_str = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + ET.tostring(
                    root, encoding="unicode"
                )
        except ET.ParseError:
            pass
    return pack_surge_sub3(xml_str)


def prepare_reza_kit_au_state(
    kit_path: str | Path,
    *,
    kit_key: str | None = None,
    tune_scope: str = "tonal",
    deterministic_render: bool = True,
) -> tuple[bytes, list[dict[str, Any]]]:
    """Build Reza `<REZA version="16">` AU state bytes + per-voice metadata `[{index, midi_note, mute}]`."""
    xml_text = build_reza_state_xml(
        kit_path,
        RezaBuildOptions(kit_key=kit_key, tune_scope=tune_scope) if kit_key else None,
    )
    root = ET.fromstring(xml_text)
    voices_meta: list[dict[str, Any]] = []
    if deterministic_render:
        master_el = root.find("MASTER")
        if master_el is not None:
            master_el.set("master_humanize", "0")
    for v_el in sorted(root.findall("VOICE"), key=lambda e: int(e.attrib["index"])):
        if deterministic_render:
            v_el.set("humanize", "0")
        voices_meta.append(
            {
                "index": int(v_el.attrib["index"]),
                "midi_note": int(v_el.attrib["midiNote"]),
                "mute": int(round(float(v_el.attrib.get("mute", "0")))),
                "model": int(round(float(v_el.attrib.get("model", "0")))),
                "tune": float(v_el.attrib.get("tune", "0")),
            }
        )
    rendered_xml = ET.tostring(root, encoding="unicode") + "\n"
    return rendered_xml.encode("utf-8"), voices_meta


def prepare_reza_voice_au_state(
    voice_path: str | Path,
    *,
    kit_key: str | None = None,
    deterministic_render: bool = True,
) -> tuple[bytes, dict[str, Any]]:
    """Wrap a `<REZA_VOICE version="5">` preset inside a neutral 16-voice `<REZA version="16">` host kit."""
    raw = Path(voice_path).expanduser().read_text(encoding="utf-8")
    vroot = ET.fromstring(raw)
    source_voice = int(vroot.attrib.get("sourceVoice", "0"))
    source_voice = max(0, min(REZA_NUM_VOICES - 1, source_voice))
    voice_name = vroot.attrib.get("name", Path(voice_path).stem)

    # Neutral defaults matching Reza's canonical 16-row note map
    default_notes = (36, 35, 38, 40, 37, 39, 42, 46, 70, 45, 47, 48, 63, 56, 49, 51)
    master_defaults = {
        "master_glue": "0",
        "master_drive": "0",
        "master_drive_mode": "0",
        "master_transients": "0",
        "master_boom": "0",
        "master_tilt": "0",
        "master_mix": "100",
        "master_clip": "1",
        "master_vol": "0",
        "master_humanize": "0",
        "master_room_size": "20",
        "master_room_damp": "50",
        "master_room_hpf": "200",
        "master_room_return": "0",
        "master_room_duck": "0",
        "master_snare_buzz": "0",
        "master_macro_decay": "0",
        "master_macro_tone": "0",
        "master_macro_punch": "0",
        "master_macro_tune": "0",
        "master_macro_tune_scope": "1",
    }
    voice_defaults = {
        "tune": "0",
        "decay": "50",
        "tone": "50",
        "punch": "50",
        "drive": "0",
        "filter": "0",
        "vol": "0",
        "pan": "0",
        "mute": "0",
        "solo": "0",
        "sample_mix": "0",
        "sample_pitch": "0",
        "sample_start": "0",
        "sample_decay": "80",
        "humanize": "0",
        "gear_pitch_depth": "100",
        "gear_pitch_time": "100",
        "gear_body_noise": "0",
        "gear_vel_curve": "0",
        "room_send": "0",
        "sample_filter": "0",
        "sample_reverse": "0",
        "sample_phase_invert": "0",
        "sample_chromatic": "0",
        "sample_chromatic_range": "12",
        "eq_hpf": "20",
        "eq_low": "0",
        "eq_mid": "0",
        "eq_mid_freq": "1000",
        "eq_high": "0",
        "comp_thresh": "0",
        "comp_ratio": "4",
        "comp_makeup": "0",
        "comp_mode": "0",
        "sculpt_color_mode": "0",
        "sculpt_color_amt": "0",
        "sculpt_filt_mode": "0",
        "sculpt_filt_cutoff": "1200",
        "sculpt_filt_env": "0",
        "sculpt_filt_reso": "20",
        "sculpt_snap_amt": "0",
        "sculpt_snap_freq": "400",
        "sculpt_excite_amt": "0",
        "sculpt_excite_focus": "1400",
        "syn_wave": "0",
        "syn_mod": "0",
        "syn_noise_filter": "1",
        "syn_noise_reso": "0",
        "syn_noise_gate": "0",
        "model": "0",
    }

    target_attrs = dict(voice_defaults)
    sample_path = ""
    for sec in ("SYNTH", "GEAR", "SCULPT", "SAMPLE"):
        el = vroot.find(sec)
        if el is None:
            continue
        for k, v in el.attrib.items():
            if k == "samplePath":
                sample_path = v
            elif k in target_attrs:
                target_attrs[k] = v
    if deterministic_render:
        target_attrs["humanize"] = "0"

    master_str = " ".join(f'{k}="{master_defaults[k]}"' for k, _, _ in MASTER_PARAM_SPECS)
    lines = [
        f'<REZA version="{REZA_STATE_VERSION}">',
        f'  <GLOBAL midiChannel="0" kitName="{voice_name}" ccvoice="{source_voice}"/>',
        f"  <MASTER {master_str}/>",
    ]
    for idx in range(REZA_NUM_VOICES):
        vals = target_attrs if idx == source_voice else voice_defaults
        sp = sample_path if idx == source_voice else ""
        v_str = " ".join(f'{k}="{vals[k]}"' for k, _, _ in VOICE_PARAM_SPECS)
        lines.append(
            f'  <VOICE index="{idx}" midiNote="{default_notes[idx]}" chokeGroup="0" '
            f'outputBus="0" samplePath="{sp}" {v_str}/>'
        )
    lines.append("</REZA>\n")
    kit_xml = "\n".join(lines)

    # Apply optional kit_key if validating a Kick A voice
    if kit_key and source_voice == 0:
        kit_xml = build_reza_state_xml(kit_xml, RezaBuildOptions(kit_key=kit_key, tune_scope="tonal"))

    meta = {
        "index": source_voice,
        "midi_note": default_notes[source_voice],
        "name": voice_name,
        "model": int(round(float(target_attrs["model"]))),
        "tune": float(target_attrs["tune"]),
    }
    return kit_xml.encode("utf-8"), meta


# ---------------------------------------------------------------------------
# Batched AU runner
# ---------------------------------------------------------------------------


def run_au_render_batch(
    plugin_kind: str,
    jobs: list[dict[str, Any]],
    *,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    platform_name: str | None = None,
) -> list[tuple[np.ndarray, np.ndarray, int]]:
    """Render a batch of jobs using one instantiated macOS AU plugin.

    Each job dict must contain:
      - `state_bytes`: bytes for `jucePluginState`
      - `events`: list of `(time_s, status, d1, d2)` MIDI tuples
      - `total_s`: float duration in seconds

    Returns a list of `(mono, side, sample_rate)` numpy float64 tuples in job order.
    """
    key = plugin_kind.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"
    if key not in AU_PLUGIN_SPECS:
        raise ValueError(f"Unsupported AU plugin kind: {plugin_kind!r}")

    avail, reason = check_au_availability(key, platform_name=platform_name)
    if not avail:
        raise AuUnavailableError(reason)

    host_bin = ensure_au_host_binary(platform_name=platform_name)
    if not jobs:
        return []

    spec = AU_PLUGIN_SPECS[key]
    with tempfile.TemporaryDirectory(prefix=f"pazo_au_{key}_") as td:
        td_path = Path(td)
        state_cache: dict[bytes, str] = {}
        manifest_jobs: list[dict[str, Any]] = []
        wav_paths: list[Path] = []

        for idx, job in enumerate(jobs):
            state_bytes: bytes = job["state_bytes"]
            state_file = state_cache.get(state_bytes)
            if state_file is None:
                sf = td_path / f"state_{len(state_cache)}.bin"
                sf.write_bytes(state_bytes)
                state_file = str(sf)
                state_cache[state_bytes] = state_file

            out_wav = td_path / f"out_{idx}.wav"
            wav_paths.append(out_wav)
            manifest_jobs.append(
                {
                    "state_kind": key,
                    "state_path": state_file,
                    "out_wav": str(out_wav),
                    "total_s": float(job["total_s"]),
                    "events": [
                        [float(t), int(b0) & 0xFF, int(b1) & 0x7F, int(b2) & 0x7F]
                        for t, b0, b1, b2 in job["events"]
                    ],
                }
            )

        manifest_path = td_path / "batch.json"
        manifest_path.write_text(
            json.dumps({"sample_rate": float(sample_rate), "jobs": manifest_jobs}),
            encoding="utf-8",
        )

        proc = subprocess.run(
            [str(host_bin), spec["manu"], spec["sub"], str(manifest_path)],
            capture_output=True,
            text=True,
            timeout=max(60, 15 * len(jobs)),
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:500]
            raise AuRenderError(f"AU host failed for {key} (exit {proc.returncode}): {detail}")

        results: list[tuple[np.ndarray, np.ndarray, int]] = []
        for wp in wav_paths:
            if not wp.is_file():
                raise AuRenderError(f"AU host did not produce expected WAV: {wp.name}")
            mono, side, sr = audio_match.read_wav(wp)
            results.append((mono, side, sr))
        return results


def render_preset_note(
    plugin_kind: str,
    preset_path: str | Path,
    *,
    notes: tuple[int, ...] = (60,),
    vel: int = 100,
    dur_s: float = 0.60,
    total_s: float = 1.20,
    cc1: int = 0,
    cc74: int = 0,
    lead_in_s: float = 0.050,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Render one note or chord from a Vital (`.vital`) or Surge XT (`.fxp`) preset via macOS AU.

    Returns `(left, right, sr)`.
    """
    key = plugin_kind.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"
    state_bytes = (
        prepare_vital_au_state(preset_path, deterministic_render=True)
        if key == "vital"
        else prepare_surge_au_state(preset_path, deterministic_render=True)
    )
    events: list[tuple[float, int, int, int]] = [
        (0.0, 0xB0, 1, int(cc1)),
        (0.0, 0xB0, 74, int(cc74)),
    ]
    for midi_note in notes:
        events.append((lead_in_s, 0x90, int(midi_note), int(vel)))
        events.append((lead_in_s + dur_s, 0x80, int(midi_note), 0))
    mono, side, sr = run_au_render_batch(
        key,
        [{"state_bytes": state_bytes, "events": events, "total_s": total_s}],
        sample_rate=sample_rate,
    )[0]
    left = mono + side
    right = mono - side
    return left, right, sr
