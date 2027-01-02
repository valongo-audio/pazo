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
import plistlib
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
from .builders.surge_state import find_unsafe_global_modulations, load_surge_fxp_payload
from .paths import get_au_component_checks, normalize_platform
from .state_packers import pack_surge_sub3
from .surge_version import (LEGACY_SURGE_REVISION, SURGE_134_NATIVE_REVISION, SURGE_14_REVISION,
                            read_surge_version, supports_surge_14)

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
    let state_kind: String   // "vital" | "surge" | "reza" | "arturia" | "aupreset"
    let state_path: String
    let out_wav: String?
    let total_s: Double?
    let events: [[Double]]?  // [t_sec, b0, b1, b2]
    let expected_parameters: [String: Double]?
    let out_aupreset: String?
    let preset_name: String?
    let skip_render: Bool?
}

struct MidiEvent {
    let sample: Int
    let priority: Int
    let order: Int
    let b0: UInt8
    let b1: UInt8
    let b2: UInt8
}

func run() {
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

func resetMidiAndDsp(_ kind: String) {
    var msgs: [[UInt8]] = [
        [0xB0, 120, 0],
        [0xB0, 123, 0],
        [0xB0, 121, 0],
        [0xB0, 1, 0],
        [0xE0, 0, 64],
    ]
    // Arturia maps CC 74 straight to a control such as the cutoff: a zero here would edit the sound.
    if kind != "arturia" { msgs.append([0xB0, 74, 0]) }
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
    // Arturia edits its parameters on a CC, so each job needs the whole load, not the short one.
    if kind != "arturia", path == lastStatePath, let cached = cachedState {
        resetMidiAndDsp(kind)
        if kind != "reza" {
            au.fullState = cached
            RunLoop.main.run(until: Date().addingTimeInterval(0.015))
            renderWarmup(Int(sr * 0.04))
        }
        return
    }
    if lastStatePath != nil {
        resetMidiAndDsp(kind)
    }
    guard let raw = FileManager.default.contents(atPath: path) else {
        fail("cannot read state file \(path)")
    }
    if kind == "aupreset" {
        var fmt = PropertyListSerialization.PropertyListFormat.xml
        guard let parsed = try? PropertyListSerialization.propertyList(from: raw, options: [], format: &fmt) as? [String: Any] else {
            fail("invalid .aupreset plist \(path)")
        }
        au.fullState = parsed
        au.reset()
        for _ in 0..<10 {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            renderWarmup(Int(sr * 0.04))
        }
        lastStatePath = path
        cachedState = parsed
        return
    }
    let stateKey = kind == "arturia" ? "Controller State" : "jucePluginState"
    guard var state = au.fullState, state[stateKey] is Data else {
        fail("plugin AU fullState has no \(stateKey) key")
    }
    state[stateKey] = raw
    au.fullState = state
    au.reset()

    let settlePasses = kind == "arturia" ? 10 : ((kind == "surge") ? 6 : (kind == "vital" ? 5 : 3))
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
    if let expected = job.expected_parameters {
        let parameters = au.parameterTree?.allParameters ?? []
        for (address, value) in expected {
            guard let id = AUParameterAddress(address),
                  let parameter = parameters.first(where: { $0.address == id }),
                  abs(Double(parameter.value) - value) < 0.0001 else {
                fail("AU parameter \(address) did not restore expected value \(value)")
            }
        }
    }

    if let outAupreset = job.out_aupreset {
        guard var exported = au.fullState else {
            fail("plugin AU returned nil fullState for .aupreset export")
        }
        exported["name"] = job.preset_name ?? "Untitled"
        do {
            let plistData = try PropertyListSerialization.data(fromPropertyList: exported, format: .xml, options: 0)
            try plistData.write(to: URL(fileURLWithPath: outAupreset))
        } catch {
            fail("cannot write .aupreset \(outAupreset): \(error)")
        }
    }

    if job.skip_render == true {
        continue
    }

    guard let outWav = job.out_wav, let totalSec = job.total_s, let rawEvents = job.events else {
        fail("render job missing out_wav, total_s, or events")
    }

    var events: [MidiEvent] = []
    events.reserveCapacity(rawEvents.count)
    for (idx, ev) in rawEvents.enumerated() {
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

    let totalSamples = max(1, Int(llround(totalSec * sr)))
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
        try writeWav(outWav, out, Int(sr))
    } catch {
        fail("cannot write WAV \(outWav): \(error)")
    }
}

au.deallocateRenderResources()
}
run()
RunLoop.main.run(until: Date().addingTimeInterval(0.2))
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


def arturia_au_installed(name: str, *, home: Path | None = None, platform_name: str | None = None) -> bool:
    """Whether the Audio Unit of the Arturia instrument `name` is installed (macOS)."""
    if normalize_platform(platform_name) != "darwin":
        return False
    folders = (Path("/Library/Audio/Plug-Ins/Components"), (home or Path.home()) / "Library/Audio/Plug-Ins/Components")
    return any((folder / f"{name}.component").is_dir() for folder in folders)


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


def surge_au_version(*, platform_name: str | None = None) -> str | None:
    component = find_au_component("surge", platform_name=platform_name)
    return read_surge_version(component, platform_name=platform_name) if component else None


def check_surge_au_revision(revision: int, *, platform_name: str | None = None) -> None:
    if revision <= LEGACY_SURGE_REVISION or normalize_platform(platform_name) != "darwin":
        return
    installed = surge_au_version(platform_name=platform_name)
    if installed == "1.3.4" and revision <= SURGE_134_NATIVE_REVISION:
        return
    if revision > SURGE_14_REVISION or not supports_surge_14(installed):
        raise AuUnavailableError(f"Patch revision {revision} requires a verified compatible Surge XT AU; installed version is {installed or 'unknown or missing'}.")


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


def prepare_surge_au_state(preset_path: str | Path, *, deterministic_render: bool = True,
                           platform_name: str | None = None) -> bytes:
    """Build Surge XT's `jucePluginState` `sub3` chunk with embedded wavetables and optional deterministic retrigger."""
    xml_str, wavetables, trailing = load_surge_fxp_payload(preset_path)
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        return pack_surge_sub3(xml_str, wavetables=wavetables or None, trailing=trailing)

    check_surge_au_revision(int(root.get("revision", str(LEGACY_SURGE_REVISION))), platform_name=platform_name)

    unsafe = find_unsafe_global_modulations(root)
    if unsafe:
        first = unsafe[0]
        raise AuRenderError(
            f"Refusing to render Surge XT preset with voice-only modulation source={first['source']} "
            f"on global parameter {first['destination']!r} (crashes Surge XT AU with SIGSEGV)."
        )

    if deterministic_render:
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
    return pack_surge_sub3(xml_str, wavetables=wavetables or None, trailing=trailing)


def prepare_reza_kit_au_state(
    kit_path: str | Path,
    *,
    kit_key: str | None = None,
    tune_scope: str = "tonal",
    deterministic_render: bool = True,
) -> tuple[bytes, list[dict[str, Any]]]:
    """Build Reza `<REZA version="1">` AU state bytes + per-voice metadata `[{index, midi_note, mute}]`."""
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
    """Wrap a `<REZA_VOICE version="1">` preset inside a neutral 16-voice `<REZA version="1">` host kit."""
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
    arturia_component: tuple[str, str] | None = None,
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
    if key == "arturia" and arturia_component is not None:
        if normalize_platform(platform_name) != "darwin":
            raise AuUnavailableError(f"Offline AU audio validation is macOS-only (current platform: {normalize_platform(platform_name)}).")
        name, subtype = arturia_component
        if not arturia_au_installed(name, platform_name=platform_name):
            raise AuUnavailableError(f"{name} AU component not installed.")
        spec = {"manu": "Artu", "sub": subtype}
    else:
        if key not in AU_PLUGIN_SPECS:
            raise ValueError(f"Unsupported AU plugin kind: {plugin_kind!r}")
        avail, reason = check_au_availability(key, platform_name=platform_name)
        if not avail:
            raise AuUnavailableError(reason)
        spec = AU_PLUGIN_SPECS[key]

    host_bin = ensure_au_host_binary(platform_name=platform_name)
    if not jobs:
        return []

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
                    "expected_parameters": job.get("expected_parameters"),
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


def inspect_au_component(
    component_name: str,
    *,
    platform_name: str | None = None,
) -> dict[str, str] | None:
    """Read AudioComponents metadata from an installed macOS `.component` bundle."""
    if normalize_platform(platform_name) != "darwin":
        return None
    stem = component_name[:-10] if component_name.endswith(".component") else component_name
    candidates = [
        Path("/Library/Audio/Plug-Ins/Components") / f"{stem}.component",
        Path.home() / "Library/Audio/Plug-Ins/Components" / f"{stem}.component",
    ]
    bundle = next((c for c in candidates if c.is_dir()), None)
    if bundle is None:
        return None
    plist_path = bundle / "Contents/Info.plist"
    if not plist_path.is_file():
        return None
    try:
        info = plistlib.loads(plist_path.read_bytes())
    except Exception:
        return None
    components = info.get("AudioComponents")
    if not isinstance(components, list):
        return None
    chosen = next(
        (c for c in components if isinstance(c, dict) and c.get("type") == "aumu"),
        None,
    )
    if chosen is None:
        return None
    manu = str(chosen.get("manufacturer", ""))
    sub = str(chosen.get("subtype", ""))
    if len(manu) != 4 or len(sub) != 4:
        return None
    raw_name = str(chosen.get("name", stem))
    if ": " in raw_name:
        vendor_name, plugin_name = raw_name.split(": ", 1)
    else:
        vendor_name, plugin_name = manu, raw_name
    preset_folder = str(Path.home() / "Library/Audio/Presets" / vendor_name / plugin_name)
    return {
        "bundle_path": str(bundle),
        "manufacturer": manu,
        "subtype": sub,
        "type": str(chosen.get("type", "aumu")),
        "name": raw_name,
        "vendor_name": vendor_name,
        "plugin_name": plugin_name,
        "preset_folder_hint": preset_folder,
    }


def _resolve_au_target(
    plugin_kind: str,
    *,
    arturia_component: tuple[str, str] | None = None,
    instrument: str | None = None,
    platform_name: str | None = None,
) -> tuple[str, dict[str, str], str | None]:
    """Return `(normalized_kind, {'manu', 'sub'}, preset_folder_hint)` for a supported AU."""
    key = plugin_kind.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"
    if key == "arturia":
        if arturia_component is not None:
            comp_name, subtype = arturia_component
            meta = inspect_au_component(comp_name, platform_name=platform_name)
            if meta is None:
                raise AuUnavailableError(f"{comp_name} AU component not installed.")
            return key, {"manu": meta["manufacturer"], "sub": subtype or meta["subtype"]}, meta["preset_folder_hint"]
        if not instrument or not instrument.strip():
            raise ValueError("instrument name is required for Arturia .aupreset export")
        meta = inspect_au_component(instrument.strip(), platform_name=platform_name)
        if meta is None:
            raise AuUnavailableError(f"{instrument} AU component not installed.")
        return key, {"manu": meta["manufacturer"], "sub": meta["subtype"]}, meta["preset_folder_hint"]
    if key not in AU_PLUGIN_SPECS:
        raise ValueError(f"Unsupported AU plugin kind: {plugin_kind!r}")
    avail, reason = check_au_availability(key, platform_name=platform_name)
    if not avail:
        raise AuUnavailableError(reason)
    spec = AU_PLUGIN_SPECS[key]
    comp_map = {"vital": "Vital", "surge": "Surge XT", "reza": "Reza"}
    meta = inspect_au_component(comp_map[key], platform_name=platform_name)
    hint = meta["preset_folder_hint"] if meta else None
    return key, {"manu": spec["manu"], "sub": spec["sub"]}, hint


def export_aupreset(
    plugin_kind: str,
    state_bytes: bytes,
    output_path: str | Path,
    *,
    preset_name: str,
    arturia_component: tuple[str, str] | None = None,
    instrument: str | None = None,
    expected_parameters: dict[str, float] | None = None,
    overwrite: bool = False,
    verify_reload: bool = True,
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Export plugin state bytes as a verified macOS Audio Unit `.aupreset` XML plist.

    Loads `state_bytes` into the installed Audio Unit, serializes `au.fullState` to XML
    plist with `name = preset_name`, and (by default) reloads the resulting `.aupreset`
    in a fresh AU subprocess before writing `output_path` atomically.
    """
    if normalize_platform(platform_name) != "darwin":
        raise AuUnavailableError(".aupreset export is only supported on macOS.")
    target = Path(output_path).expanduser().resolve()
    if target.suffix.lower() != ".aupreset":
        raise ValueError("Output path must end with .aupreset")
    if target.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {target}")
    clean_name = (preset_name or "").strip() or target.stem

    key, spec, preset_folder_hint = _resolve_au_target(
        plugin_kind,
        arturia_component=arturia_component,
        instrument=instrument,
        platform_name=platform_name,
    )
    host_bin = ensure_au_host_binary(platform_name=platform_name)

    with tempfile.TemporaryDirectory(prefix=f"pazo_aupreset_{key}_") as td:
        td_path = Path(td)
        state_file = td_path / "state.bin"
        state_file.write_bytes(state_bytes)
        tmp_out = td_path / "out.aupreset"

        export_manifest = td_path / "export.json"
        export_manifest.write_text(
            json.dumps(
                {
                    "sample_rate": float(DEFAULT_SAMPLE_RATE),
                    "jobs": [
                        {
                            "state_kind": key,
                            "state_path": str(state_file),
                            "out_aupreset": str(tmp_out),
                            "preset_name": clean_name,
                            "expected_parameters": expected_parameters,
                            "skip_render": True,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(host_bin), spec["manu"], spec["sub"], str(export_manifest)],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if proc.returncode != 0 or not tmp_out.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()[:500]
            raise AuRenderError(f"AU .aupreset export failed for {key} (exit {proc.returncode}): {detail}")

        plist_bytes = tmp_out.read_bytes()
        try:
            parsed = plistlib.loads(plist_bytes)
        except Exception as exc:
            raise AuRenderError(f"Exported .aupreset is not valid XML plist: {exc}") from exc
        if not isinstance(parsed, dict) or not {"type", "subtype", "manufacturer", "version", "name"}.issubset(parsed):
            raise AuRenderError("Exported .aupreset is missing required Audio Unit plist keys")

        if verify_reload:
            verify_manifest = td_path / "verify.json"
            verify_manifest.write_text(
                json.dumps(
                    {
                        "sample_rate": float(DEFAULT_SAMPLE_RATE),
                        "jobs": [
                            {
                                "state_kind": "aupreset",
                                "state_path": str(tmp_out),
                                "expected_parameters": expected_parameters,
                                "skip_render": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            vproc = subprocess.run(
                [str(host_bin), spec["manu"], spec["sub"], str(verify_manifest)],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            if vproc.returncode != 0:
                detail = (vproc.stderr or vproc.stdout or "").strip()[:500]
                raise AuRenderError(f"Exported .aupreset failed fresh AU reload (exit {vproc.returncode}): {detail}")

    target.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(plist_bytes)
        try:
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    else:
        with target.open("xb") as handle:
            handle.write(plist_bytes)

    return {
        "ok": True,
        "format": "aupreset",
        "plugin_kind": key,
        "instrument": instrument or (arturia_component[0] if arturia_component else key),
        "path": str(target),
        "name": clean_name,
        "manufacturer": spec["manu"],
        "subtype": spec["sub"],
        "reload_verified": bool(verify_reload),
        "preset_folder_hint": preset_folder_hint,
    }


def export_preset_to_aupreset(
    plugin_kind: str,
    source_path: str | Path,
    output_path: str | Path,
    *,
    preset_name: str | None = None,
    instrument: str | None = None,
    overwrite: bool = False,
    verify_reload: bool = True,
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Convert any Pazo-supported synth preset (`.vital`, `.fxp`, `.rezakit`, `.rezavoice`, or Arturia `.vstpreset`) into a verified macOS `.aupreset`."""
    src = Path(source_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source preset not found: {src}")
    key = plugin_kind.strip().lower()
    if key in ("surge_xt", "surge-xt"):
        key = "surge"

    if key == "vital":
        state_bytes = prepare_vital_au_state(src, deterministic_render=False)
    elif key == "surge":
        state_bytes = prepare_surge_au_state(src, deterministic_render=False, platform_name=platform_name)
    elif key == "reza":
        text = src.read_text(encoding="utf-8", errors="ignore")
        if text.lstrip().startswith("<REZA_VOICE"):
            state_bytes, _ = prepare_reza_voice_au_state(src, deterministic_render=False)
        elif text.lstrip().startswith("<REZA"):
            state_bytes, _ = prepare_reza_kit_au_state(src, deterministic_render=False)
        else:
            raise ValueError(f"Expected a <REZA> or <REZA_VOICE> file, got {src.name}")
    elif key == "arturia":
        if not instrument or not instrument.strip():
            raise ValueError("instrument is required when exporting an Arturia preset to .aupreset")
        raw = src.read_bytes()
        if src.suffix.lower() == ".vstpreset":
            from .state_packers import unpack_vst3_preset_raw

            _cid, comp_chunk = unpack_vst3_preset_raw(raw)
            state_bytes = comp_chunk
        elif src.suffix.lower() == ".aupreset":
            parsed = plistlib.loads(raw)
            ctrl = parsed.get("Controller State") if isinstance(parsed, dict) else None
            if not isinstance(ctrl, (bytes, bytearray)):
                raise ValueError(f"Source .aupreset has no Arturia Controller State: {src}")
            state_bytes = bytes(ctrl)
        else:
            state_bytes = raw
    else:
        raise ValueError(f"Unsupported plugin_kind {plugin_kind!r}; choose from vital, surge, reza, arturia")

    return export_aupreset(
        key,
        state_bytes,
        output_path,
        preset_name=preset_name or src.stem,
        instrument=instrument,
        overwrite=overwrite,
        verify_reload=verify_reload,
        platform_name=platform_name,
    )
