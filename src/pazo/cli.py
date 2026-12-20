"""Command-line interface for Pazo (doctor, validate, build, setup)."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from . import __version__
from .builders import (
    load_surge_fxp_parts,
    casal_scale_warnings,
    validate_casal_song,
    validate_reza_voice_xml,
    validate_reza_xml,
    validate_surge_patch,
    validate_trado_song,
    validate_trado_style,
    validate_vital_preset,
)
from .bundle import BundleError, build_session_bundle
from .dawproject import DawprojectValidationError, build_dawproject, validate_dawproject
from .diagnostics import build_diagnostics_bundle
from .doctor import run_doctor, run_trado_doctor
from .link import init_live_session
from .manifest import DAW_CHOICES, ManifestValidationError, inspect_manifest_warnings, load_manifest
from .morningdaw import (
    MORNINGDAW_LAYOUTS,
    MorningDawBuildError,
    MorningDawValidationError,
    build_morningdaw_project,
    validate_morningdaw_project,
)
from .native_check import native_song_findings, native_style_findings
from .paths import get_plugin_checks
from .reaper import ReaperValidationError, build_reaper_project, validate_reaper_project
from .setup_env import ALL_CLIENTS, DEFAULT_SETUP_PROFILE, VALID_PROFILES, install_surge_skin, resolve_repo_root, run_setup
from .surge_content import install_surge_additional_content, list_additional_content_packs

from .builders.trado_state import TradoValidationError
from .trado_author import (
    check_trado_output,
    inspect_trado_asset,
    read_trado_note_map,
    read_trado_text,
    stage_trado_note_map,
    validate_trado_asset,
    write_trado_note_map,
    write_trado_song,
)

BUILD_DAW_CHOICES = (*DAW_CHOICES, "reaper", "morningdaw")

PLUGIN_CHECKS: list[tuple[str, list[Path]]] = get_plugin_checks()


def _repo_root() -> Path:
    return resolve_repo_root()


REZA_NOTE_MAP = (36, 38, 39, 42, 46, 45, 37, 49, 35, 40, 48, 63, 56, 51, 70, 47)


def cmd_au_render(args: argparse.Namespace) -> int:
    """Render notes from a preset to WAV with the cached macOS AU host (macOS only)."""
    try:
        from .au_render import (
            AuRenderError,
            AuUnavailableError,
            check_au_availability,
            ensure_au_host_binary,
            prepare_reza_kit_au_state,
            prepare_reza_voice_au_state,
            prepare_surge_au_state,
            prepare_vital_au_state,
            run_au_render_batch,
        )
    except ImportError:  # pragma: no cover - optional platform-specific import
        print("pazo au-render: unavailable in this installation.")
        return 2

    if args.list_plugins:
        print("Cached AU host:", ensure_au_host_binary())
        for kind in ("vital", "surge", "reza"):
            ok, reason = check_au_availability(kind)
            print(f"  {kind:6s} {'OK' if ok else 'NO '}  {reason}")
        return 0
    if not (args.kind and args.preset and args.out):
        print("pazo au-render: kind, preset and out are required (or use --list-plugins).")
        return 1

    try:
        preset = Path(args.preset).expanduser().resolve()
        text = preset.read_text(encoding="utf-8", errors="ignore")
        notes = args.note or [60]
        events: list[tuple[float, int, int, int]] = [(0.0, 0xB0, 1, args.cc1), (0.0, 0xB0, 74, args.cc74)]
        for note in notes:
            events.append((0.050, 0x90, int(note), args.vel))
            events.append((0.050 + args.dur, 0x80, int(note), 0))
        total_s = args.total or max(1.2, args.dur + 0.6)

        if text.lstrip().startswith("<REZA_VOICE"):
            state_bytes, _meta = prepare_reza_voice_au_state(preset)
        elif text.lstrip().startswith("<REZA"):
            state_bytes, _meta = prepare_reza_kit_au_state(preset)
        elif args.kind == "vital":
            state_bytes = prepare_vital_au_state(preset)
        elif args.kind == "surge":
            state_bytes = prepare_surge_au_state(preset)
        else:
            print(f"pazo au-render: cannot infer state from {preset.name}; pass kind vital or surge explicitly.")
            return 1

        (left, _side, sr), = run_au_render_batch(
            args.kind, [{"state_bytes": state_bytes, "events": events, "total_s": total_s}]
        )
    except AuUnavailableError as exc:
        print(f"pazo au-render: unavailable — {exc}")
        return 2
    except (AuRenderError, OSError, ValueError) as exc:
        print(f"pazo au-render: error — {exc}")
        return 1

    from .audio_match import write_wav

    out = write_wav(Path(args.out).expanduser(), left, left * 0.0, sr)
    import numpy as np

    peak = float(np.abs(left).max())
    rms = float(np.sqrt(np.mean(np.square(left))))
    print(f"pazo au-render: wrote {out} ({sr} Hz stereo, peak {peak:.3f}, rms {rms:.3f})")
    return 0


def cmd_au_preset(args: argparse.Namespace) -> int:
    """Export any Vital, Surge XT, Reza, or Arturia preset as a verified macOS .aupreset (experimental)."""
    try:
        from .au_render import AuRenderError, AuUnavailableError, export_preset_to_aupreset

        res = export_preset_to_aupreset(
            args.kind,
            args.preset,
            args.out,
            preset_name=args.name,
            instrument=args.instrument,
            overwrite=args.overwrite,
        )
    except AuUnavailableError as exc:
        print(f"pazo au-preset: unavailable — {exc}")
        return 2
    except (AuRenderError, OSError, ValueError) as exc:
        print(f"pazo au-preset: error — {exc}")
        return 1

    hint = f" (AU user folder: {res['preset_folder_hint']})" if res.get("preset_folder_hint") else ""
    print(f"pazo au-preset: wrote {res['path']} [{res['manufacturer']}/{res['subtype']}]{hint}")
    return 0


def cmd_doctor(*, trado: bool = False) -> int:
    """Check installed plugins, prerequisites, AI schema compatibility, audio validation, and live bridge."""
    if trado:
        report = run_trado_doctor()
        print(json.dumps(report, indent=2))
        return 0 if report["missing_plugins"] == 0 else 1

    report = run_doctor()
    print(f"pazo {report['version']} — environment check")
    print(f"  Available synths: {', '.join(report['available_synths']) or '(none)'}")
    arturia = report.get("arturia", {})
    print(f"  Arturia: {len(arturia.get('instruments', []))} instruments, {arturia.get('preset_count', 0)} presets")
    if arturia.get("warning"):
        print(f"    {arturia['warning']}")
    print("\nPrerequisites:")
    for item in report["prerequisites"]:
        tag = "OK     " if item["status"] == "ok" else ("OPT    " if item.get("optional") else "MISSING")
        extra = f" ({item['item_count']} files)" if "item_count" in item and item["status"] == "ok" else ""
        print(f"  [{tag}] {item['name']:28s} {item['path']}{extra}")
        if item["status"] != "ok":
            print(f"            enables: {item['enables']}")
            print(f"            fix:     {item['how_to_fix']}")

    compat = report["format_compatibility"]
    print("\nFormat versions:")
    for key, info in compat["checks"].items():
        print(f"  [{info['status'].upper():9s}] {key:15s} pazo={info['pazo_writes']}")
    for warn in compat["warnings"]:
        print(f"  [WARN] {warn}")

    print("\nAudio validation:")
    for kind, info in report["audio_validation"]["by_type"].items():
        tag = "OK     " if info["available"] else "UNAVAIL"
        print(f"  [{tag}] {kind:8s} ({info['extensions']}) — {info['reason']}")

    lb = report["live_bridge"]
    print(f"\nLive bridge: [{lb['status'].upper()}] {lb['pazo_link_path']}")

    dp = report.get("delivery_paths") or {}
    if dp:
        print("\nDelivery paths:")
        p1 = dp["path1_bitwig"]
        p1_mode = "full-suite" if p1["full_suite_ready"] else ("modular" if p1["modular_ready"] else "missing")
        print(f"  [{'OK     ' if p1['ready'] else 'MISSING'}] {p1['name']} ({p1_mode})")
        p2 = dp["path2_live_template"]
        print(f"  [{'OK     ' if p2['ready'] else 'MISSING'}] {p2['name']}")
        folders = p2["prepared_preset_folders"]
        labels = (("Vital", "vital_pazo"), ("Surge", "surge_pazo"), ("Reza", "reza_pazo"))
        states = [
            f"{label}={'ok' if folders[key]['exists'] else 'on-demand'}" for label, key in labels if key in folders
        ]
        print(f"            prepared Pazo/ folders: {', '.join(states)}")
        if not p2["ready"]:
            print(f"            fix: {p2['how_to_fix']}")

    return 0 if report["missing_plugins"] == 0 else 1


def cmd_diagnostics(*, out_path: str | None = None, profile: str = "full") -> int:
    """Collect a sanitized local ZIP support bundle (never transmitted anywhere)."""
    try:
        result = build_diagnostics_bundle(out_path=out_path, profile=profile)
    except (OSError, ValueError) as exc:
        print(f"pazo diagnostics: error — {exc}")
        return 1

    print(f"pazo diagnostics ({result.profile}): wrote {result.out_path}")
    print("Contents:")
    for name, size in result.entries:
        print(f"  - {name} ({size} bytes)")
    if result.absent_logs:
        print(f"Optional logs not present: {', '.join(result.absent_logs)}")
    print("Zero telemetry: this bundle stays local. Review its contents before sharing.")
    return 0


def _trado_style_findings(path: Path, data: object) -> tuple[str, list[str], list[str]]:
    """A standalone Trado style: the Python validator, then the plugin's own parser (`pazo-midi`)."""
    errors = validate_trado_style(data)
    if errors:
        return "trado-style", errors, []
    native_errors, native_warnings = native_style_findings(path, "trado-style")
    return "trado-style", native_errors, native_warnings


def detect_and_validate_asset_with_warnings(
    path: str | Path,
    *,
    strict_author: bool = False,
) -> tuple[str, list[str], list[str]]:
    """Auto-detect asset type and validate it. Returns (kind, errors, warnings)."""
    p = Path(path).expanduser()
    if not p.is_file():
        return "unknown", [f"File not found: {p}"], []

    name_lower = p.name.lower()
    suffix = p.suffix.lower()

    if suffix == ".dawproject":
        return "dawproject", validate_dawproject(p), []

    if suffix == ".rpp":
        return "reaper", validate_reaper_project(p), []

    if suffix == ".mdproject":
        return "morningdaw", validate_morningdaw_project(p), []

    if name_lower.endswith(".pazo.json"):
        try:
            spec = load_manifest(p, validate_paths=True)
            return "pazo-manifest", [], inspect_manifest_warnings(spec)
        except ManifestValidationError as exc:
            return "pazo-manifest", exc.errors, []

    if suffix == ".vital":
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return "vital", [f"Invalid JSON: {exc}"], []
        return (
            "vital",
            validate_vital_preset(
                data,
                preset_path=p,
                allow_factory_casal_author=not strict_author,
            ),
            [],
        )

    if suffix == ".fxp":
        try:
            xml_text, wavetables, _ = load_surge_fxp_parts(p)
        except Exception as exc:  # noqa: BLE001
            return "surge", [f"Invalid Surge XT .fxp: {exc}"], []
        return "surge", validate_surge_patch(xml_text, preset_path=p, wavetables=wavetables), []

    if suffix == ".rezavoice":
        text = p.read_text(encoding="utf-8")
        return "reza-voice", validate_reza_voice_xml(text), []

    if suffix in (".rezakit", ".xml"):
        text = p.read_text(encoding="utf-8")
        if suffix == ".xml":
            try:
                kind, errors = inspect_trado_asset(text, suffix)
            except ET.ParseError:
                pass  # Keep the existing Reza error paths for malformed XML.
            else:
                if kind == "trado-note-map":
                    return kind, errors, []
        if "<REZA_VOICE" in text:
            return "reza-voice", validate_reza_voice_xml(text), []
        if "<REZA" in text:
            return "reza", validate_reza_xml(text), []
        return "xml", [f"Unrecognized XML root in {p.name} (expected <REZA> or <REZA_VOICE>)"], []

    if suffix == ".style":
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return "trado-style", [f"Invalid JSON: {exc}"], []
        return _trado_style_findings(p, data)

    if suffix in (".song", ".tradosong", ".casalsong", ".json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return "json", [f"Invalid JSON: {exc}"], []
        if not isinstance(data, dict):
            return "json", ["Root must be a JSON object"], []
        if data.get("format") == "casal-song" or suffix == ".casalsong":
            casal_errors = validate_casal_song(data)
            if casal_errors:
                return "casal-song", casal_errors, []
            native_errors, native_warnings = native_song_findings(p, "casal-song")
            return "casal-song", native_errors, native_warnings + casal_scale_warnings(data)
        if data.get("type") == "style":
            return _trado_style_findings(p, data)
        if data.get("type") == "song" or suffix in (".song", ".tradosong"):
            trado_errors = validate_trado_song(data)
            if trado_errors:
                return "trado-song", trado_errors, []
            native_errors, native_warnings = native_song_findings(p, "trado-song")
            return "trado-song", native_errors, native_warnings
        if "tracks" in data and "tempo" in data:
            try:
                spec = load_manifest(p, validate_paths=True)
                return "pazo-manifest", [], inspect_manifest_warnings(spec)
            except ManifestValidationError as exc:
                return "pazo-manifest", exc.errors, []
        return "json", [f"Could not detect Pazo/Trado/Casal asset type in {p.name}"], []

    return "unknown", [f"Unsupported file extension: {p.suffix or '(none)'}"], []


def detect_and_validate_asset(path: str | Path, *, strict_author: bool = False) -> tuple[str, list[str]]:
    """Auto-detect asset type and validate it. Returns (kind, errors)."""
    kind, errors, _ = detect_and_validate_asset_with_warnings(path, strict_author=strict_author)
    return kind, errors


def cmd_validate(
    path_str: str, *, strict_author: bool = False, as_json: bool = False, trado: bool = False,
) -> int:
    if trado:
        kind, errors, warnings = validate_trado_asset(Path(path_str).expanduser())
    else:
        kind, errors, warnings = detect_and_validate_asset_with_warnings(path_str, strict_author=strict_author)
    if as_json:
        print(
            json.dumps(
                {
                    "path": str(path_str),
                    "kind": kind,
                    "valid": not errors,
                    "errors": errors,
                    "warnings": warnings,
                },
                indent=2,
            )
        )
    else:
        if not errors:
            print(f"[OK] {kind}: {path_str}")
            for w in warnings:
                print(f"  [WARN] {w}")
        else:
            print(f"[FAIL] {kind}: {path_str} ({len(errors)} error(s))")
            for err in errors:
                print(f"  - {err}")
    return 0 if not errors else 1


def cmd_build(
    manifest_path: str,
    output_path: str,
    *,
    daw: str | None = None,
    sync_assets: bool = False,
    vstpresets: bool = False,
    layout: str | None = None,
) -> int:
    daw_norm = daw.strip().lower() if daw is not None else ""
    out_lower = str(output_path).lower()
    is_reaper = daw_norm == "reaper" or out_lower.endswith(".rpp")
    is_morningdaw = daw_norm == "morningdaw" or out_lower.endswith(".mdproject")
    if layout is not None and (is_reaper or not is_morningdaw):
        print("error: --layout applies only to MorningDAW builds (--daw morningdaw).", file=sys.stderr)
        return 2
    try:
        if is_reaper:
            result = build_reaper_project(
                manifest_path,
                output_path,
                sync_presets=sync_assets,
                sync_vstpresets=vstpresets,
            )
        elif is_morningdaw:
            result = build_morningdaw_project(
                manifest_path,
                output_path,
                sync_presets=sync_assets,
                sync_vstpresets=vstpresets,
                layout=layout or "linear",
            )
        else:
            result = build_dawproject(
                manifest_path,
                output_path,
                daw=daw,
                sync_user_folders=sync_assets,
                sync_vstpresets=vstpresets,
            )
    except MorningDawBuildError as exc:
        print(f"error [{exc.code}]: {exc}", file=sys.stderr)
        return exc.exit_code
    except (
        ManifestValidationError,
        DawprojectValidationError,
        ReaperValidationError,
        MorningDawValidationError,
        NotImplementedError,
        ValueError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"[OK] Built {result.output_path}")
    print(f"     DAW: {result.daw} | Tracks: {result.track_count} | Plugin states: {len(result.plugin_states)}")
    if result.synced_files:
        print(f"     Synced {len(result.synced_files)} source asset(s) to user folders")
    for w in result.warnings:
        print(f"     [WARN] {w}")
    for note in result.variety:
        where = f" ({', '.join(note.tracks)})" if note.tracks else ""
        print(f"     [VARIETY] {note.code}{where}: {note.message}")
    return 0


def cmd_link_init(
    manifest_path: str,
    *,
    prepare_presets: bool = True,
    silence_unused: bool = True,
    sync_vstpresets: bool = False,
    as_json: bool = False,
) -> int:
    """Bootstrap an open DAW template session from a manifest via `pazo-link`."""
    res = init_live_session(
        manifest_path=manifest_path,
        silence_unused=silence_unused,
        sync_vstpresets=sync_vstpresets,
        prepare_presets=prepare_presets,
    )
    if as_json:
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if not res.get("ok"):
        status = res.get("status", "error")
        msg = res.get("error") or res.get("message") or "Live session init failed."
        print(f"error [{status}]: {msg}", file=sys.stderr)
        if res.get("missing_roles"):
            for item in res["missing_roles"]:
                print(f"  - missing: {item}", file=sys.stderr)
        if res.get("unmatched_tracks"):
            for item in res["unmatched_tracks"]:
                print(f"  - unmatched: {item['name']} (role={item['role']})", file=sys.stderr)
        if res.get("conflicts"):
            for item in res["conflicts"]:
                print(
                    f"  - conflict: {item['id']} ({item.get('track') or item['kind']}) "
                    f"status={item.get('status')} expected_rev={item.get('expected_edit_rev')} "
                    f"current_rev={item.get('current_edit_rev')}",
                    file=sys.stderr,
                )
        return 1

    gen_str = f", gen={res['gen']}" if res.get("gen") is not None else ""
    print(f"[OK] Initialized live session: {res['title']} ({res['status']}{gen_str})")
    for item in res.get("paired", []):
        live_label = f" [{item['live_track']}]" if item.get("live_track") else ""
        print(f"     paired:   {item['track_name']} -> {item['id']} ({item['kind']}{live_label}) [{item['edit_status']}]")
    for item in res.get("silenced", []):
        live_label = f" [{item['live_track']}]" if item.get("live_track") else ""
        print(f"     silenced: {item['id']} ({item['kind']}{live_label}) [{item['edit_status']}]")
    if res.get("presets"):
        print(f"     presets:  {len(res['presets'])} prepared preset(s) written to Pazo/ folders")
    for w in res.get("warnings", []):
        print(f"     [WARN] {w}")
    if res.get("checklist"):
        print("\nChecklist:")
        for idx, step in enumerate(res["checklist"], start=1):
            print(f"  {idx}. {step}")
    return 0


def cmd_bundle(manifest_path: str, *, mode: str, out_dir: str | None = None) -> int:
    """Write the offline session bundle; exit codes as in SPEC §11.5."""
    try:
        stage = build_session_bundle(manifest_path, mode=mode, out_dir=out_dir)
    except BundleError as exc:
        print(f"error [{exc.code}]: {exc}", file=sys.stderr)
        return exc.exit_code
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"[OK] Bundle ({mode}): {stage.out_dir}")
    for track in stage.tracks:
        target = track.path.relative_to(stage.out_dir) if track.path else "(skipped)"
        print(f"     {track.index:02d} {track.name}: {target} [{track.renderer}]")
    print(f"     song: {stage.song_path.relative_to(stage.out_dir)}")
    if stage.report["parts"]:
        print(f"     parts: {len(stage.report['parts'])} files in midi/parts/")
    for warning in stage.warnings:
        print(f"     [WARN] {warning}")
    return 0


def cmd_setup(
    *,
    dry_run: bool = False,
    uninstall: bool = False,
    skip_mcp: bool = False,
    clients: str = "auto",
    profile: str = "full",
    surge_extra_content: bool = False,
    surge_packs: str = "recommended",
    reaper_mcp: bool = False,
    ableton_mcp: bool = False,
    bitwig_mcp: bool = False,
) -> int:
    """Link multi-client Pazo skills, register pazo-mcp, and verify Vital/Surge XT setup."""
    return run_setup(
        dry_run=dry_run,
        uninstall=uninstall,
        skip_mcp=skip_mcp,
        clients=clients,
        profile=profile,
        surge_extra_content=surge_extra_content,
        surge_packs=surge_packs,
        **({"reaper_mcp": True} if reaper_mcp else {}),
        **({"ableton_mcp": True} if ableton_mcp else {}),
        **({"bitwig_mcp": True} if bitwig_mcp else {}),
    )


def cmd_install_surge_content(
    *,
    packs: str = "recommended",
    list_packs: bool = False,
    dry_run: bool = False,
    force: bool = False,
    uninstall: bool = False,
) -> int:
    """Opt-in installer for Surge XT Additional Content packs (macOS, Linux, Windows)."""
    if list_packs:
        print("Surge XT Additional Content packs (opt-in HTTPS downloads):")
        for item in list_additional_content_packs():
            rec = "recommended" if item["recommended"] else "optional   "
            print(
                f"  {item['id']:20s} [{item['kind']:10s} | {item['archive_format']:3s} | {rec}] "
                f"{item['name']} — {item['description']}"
            )
        return 0

    try:
        res = install_surge_additional_content(
            packs=packs,
            dry_run=dry_run,
            force=force,
            uninstall=uninstall,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not uninstall and not dry_run and any(r.get("status") == "installed" for r in res["results"]):
        print(f"\n{res['rescan_hint']}")
    return 0 if res["ok"] else 1


def _add_trado_commands(sub: argparse._SubParsersAction) -> None:
    trado = sub.add_parser("trado", help="Author, validate and stage Trado files")
    assets = trado.add_subparsers(dest="trado_asset", required=True)
    kit = assets.add_parser("map", help="Work with Trado note maps")
    maps = kit.add_subparsers(dest="trado_action", required=True)
    create = maps.add_parser("create", help="Create a map from structured assignment evidence")
    create.add_argument("source", help="Path to mapping JSON")
    create.add_argument("--out", required=True, help="New .xml path")
    validate = maps.add_parser("validate", help="Validate a Trado note map")
    validate.add_argument("source", help="Path to map XML")
    load = maps.add_parser("load", help="Stage a validated map for selection in Trado", allow_abbrev=False)
    load.add_argument("source", help="Path to map XML")
    load.add_argument("--overwrite", action="store_true", help="Confirm replacement of a different map")
    song = assets.add_parser("song", help="Work with Trado songs")
    songs = song.add_subparsers(dest="trado_action", required=True)
    generate = songs.add_parser("generate", help="Check and write song JSON using a selected map")
    generate.add_argument("source", help="Path to assistant-authored song JSON")
    generate.add_argument("--map", required=True, help="Selected Trado note map XML")
    generate.add_argument("--out", required=True, help="New .tradosong path")
    for command in (create, validate, load, generate):
        command.add_argument("--instance-channel", type=int, help="Intended MIDI channel for inherited routes")


def _cmd_trado(args: argparse.Namespace) -> int:
    source = Path(args.source).expanduser()
    try:
        if args.trado_action == "load":
            result = stage_trado_note_map(source, overwrite=args.overwrite, instance_channel=args.instance_channel)
            print(json.dumps({"ok": True, **result}, indent=2, ensure_ascii=False))
            return 0
        if args.trado_action == "validate":
            path = source
            coverage = read_trado_note_map(path, args.instance_channel)
        else:
            data = json.loads(read_trado_text(source))
            path = Path(args.out).expanduser()
            if args.trado_action == "create":
                check_trado_output(path)
                coverage = write_trado_note_map(path, data, args.instance_channel)
            else:
                coverage = write_trado_song(path, data, Path(args.map).expanduser(), args.instance_channel)
    except TradoValidationError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=2))
        return 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
        return 1
    print(json.dumps({"ok": True, "path": str(path), "coverage": coverage}, indent=2))
    return 0


def _cmd_arturia(args: argparse.Namespace) -> int:
    from .arturia_author import (
        create_arturia_preset,
        describe_arturia_preset,
        export_arturia_preset,
        list_arturia_parameters,
    )
    from .mcp_server import tool_list_catalog

    try:
        if args.arturia_command == "catalog":
            result = tool_list_catalog("arturia_instruments" if args.instruments else "arturia_presets", args.query, args.limit)
        elif args.arturia_command == "params":
            result = list_arturia_parameters(args.instrument)
        elif args.arturia_command == "describe":
            result = describe_arturia_preset(args.instrument, args.preset)
        elif args.arturia_command == "export":
            result = export_arturia_preset(
                args.instrument,
                args.output,
                preset_id=args.preset_id,
                preset_name=args.name,
                preset_path=args.preset_path,
                overwrite=args.overwrite,
            )
        else:
            result = create_arturia_preset(args.instrument, args.output, args.name, json.loads(args.params),
                                           source_path=args.source, overwrite=args.overwrite)
    except (ValueError, OSError) as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


def _add_arturia_commands(sub: argparse._SubParsersAction) -> None:
    arturia = sub.add_parser("arturia", help="Discover and author installed Arturia instruments")
    commands = arturia.add_subparsers(dest="arturia_command", required=True)
    catalog = commands.add_parser("catalog", help="List local Arturia presets or instruments")
    catalog.add_argument("--instruments", action="store_true")
    catalog.add_argument("--query", default="")
    catalog.add_argument("--limit", type=int, default=15)
    parameters = commands.add_parser("params", help="List supported normalized controls")
    parameters.add_argument("instrument")
    describe = commands.add_parser("describe", help="Inspect an Arturia .vstpreset")
    describe.add_argument("instrument")
    describe.add_argument("preset")
    export = commands.add_parser("export", help="Export an indexed local Arturia catalog preset to .vstpreset")
    export.add_argument("instrument")
    export.add_argument("output")
    export.add_argument("--id", dest="preset_id", type=int, default=None, help="Catalog preset id")
    export.add_argument("--name", default=None, help="Exact catalog preset name")
    export.add_argument("--preset-path", default=None, help="Catalog preset file path inside the Arturia library")
    export.add_argument("--overwrite", action="store_true")
    create = commands.add_parser("create", help="Author and validate an Arturia .vstpreset")
    create.add_argument("instrument")
    create.add_argument("output")
    create.add_argument("--name", required=True)
    create.add_argument("--params", required=True, help="JSON object of normalized parameters")
    create.add_argument("--source", help="Existing Pazo Arturia .vstpreset to edit")
    create.add_argument("--overwrite", action="store_true")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pazo",
        description="Local MCP and command-line tools for Trado",
    )
    parser.add_argument("--version", action="version", version=f"pazo {__version__}")
    parser.add_argument(
        "--profile",
        choices=VALID_PROFILES,
        default=DEFAULT_SETUP_PROFILE,
        help="full (default): Trado, Casal, Vital and Surge XT; trado: Trado only",
    )
    sub = parser.add_subparsers(dest="command")
    _add_trado_commands(sub)
    _add_arturia_commands(sub)

    sub.add_parser("doctor", help="Inspect installed plugins, prerequisites, AI schemas, audio validation, and live bridge")

    p_diag = sub.add_parser(
        "diagnostics",
        help="Collect a sanitized local ZIP support bundle (doctor report, versions, and local logs; never sent anywhere)",
    )
    p_diag.add_argument("--out", default=None, help="Output ZIP path (default: ./pazo-diagnostics-<profile>-<timestamp>.zip)")
    p_diag.add_argument(
        "--profile",
        dest="diag_profile",
        choices=VALID_PROFILES,
        default=None,
        help="Diagnostics profile (defaults to top-level --profile)",
    )

    p_val = sub.add_parser("validate", help="Validate a manifest, song, style, kit, voice, Vital/Surge XT preset, .dawproject, .rpp, or .mdproject")
    p_val.add_argument("path", help="Path to asset to validate")
    p_val.add_argument("--strict-author", action="store_true", help="Require author=='Valongo Audio' even for Vital factory presets")
    p_val.add_argument("--json", action="store_true", help="Emit JSON validation report")

    p_build = sub.add_parser("build", help="Compile a session.pazo.json manifest into a .dawproject, REAPER .rpp, or MorningDAW .mdproject")
    p_build.add_argument("manifest", help="Path to session.pazo.json manifest")
    p_build.add_argument("-o", "--output", required=True, help="Output .dawproject, .rpp, or .mdproject path")
    p_build.add_argument(
        "--daw",
        choices=BUILD_DAW_CHOICES,
        default=None,
        help=(
            "Target DAW profile (default: manifest.daw or bitwig; auto-selects reaper for .rpp and morningdaw for .mdproject): "
            "bitwig (CLAP synths, Trado/Casal chained before the instrument), reaper (native .rpp with same-track "
            "VST3 FX chains), morningdaw (native .mdproject v4 with same-track VST3 RDV3 chains), "
            "studiopro/fender (all-VST3, Trado/Casal before the instrument) or cubase (all-VST3, instrument then Trado/Casal insert)"
        ),
    )
    p_build.add_argument(
        "--layout",
        choices=MORNINGDAW_LAYOUTS,
        default=None,
        help=(
            "MorningDAW only: linear (default, Trado/Casal play live) or scenes "
            "(one scene per section with their MIDI; needs pazo-midi)"
        ),
    )
    p_build.add_argument("--sync-assets", action="store_true", help="Also copy source songs/kits/presets to user plugin folders")
    p_build.add_argument(
        "--vstpresets",
        action="store_true",
        help="Also write standard VST3 .vstpreset files for the DAW preset browser (implies --sync-assets)",
    )

    p_bundle = sub.add_parser("bundle", help="Export the MIDI of a session (midi/ and bundle.json) without a DAW")
    p_bundle.add_argument("manifest", help="Path to session.pazo.json manifest")
    p_bundle.add_argument("--midi", action="store_true", required=True, help="Write only midi/ and bundle.json")
    p_bundle.add_argument("--out", default=None, help="Output folder (default: the manifest's folder)")

    p_link = sub.add_parser("link", help="Live Link bus commands (bootstrap open DAW templates)")
    link_sub = p_link.add_subparsers(dest="link_command")
    p_link_init = link_sub.add_parser(
        "init",
        help="Bootstrap an open DAW template from session.pazo.json in one atomic pazo-link push",
    )
    p_link_init.add_argument("manifest", help="Path to session.pazo.json manifest")
    p_link_init.add_argument(
        "--no-presets",
        action="store_true",
        help="Skip writing prepared Pazo/ presets",
    )
    p_link_init.add_argument(
        "--no-silence-unused",
        action="store_true",
        help="Do not push silent payloads to unpaired live template slots",
    )
    p_link_init.add_argument(
        "--vstpresets",
        action="store_true",
        help="Also write standard VST3 .vstpreset files for the DAW preset browser",
    )
    p_link_init.add_argument("--json", action="store_true", help="Emit machine-readable JSON report")

    p_setup = sub.add_parser("setup", help="Link Pazo skills and register pazo-mcp across clients")
    p_setup.add_argument(
        "--profile",
        dest="setup_profile",
        choices=VALID_PROFILES,
        default=DEFAULT_SETUP_PROFILE,
        help="Installation profile (default: full)",
    )
    p_setup.add_argument("--dry-run", "-n", action="store_true", help="Print planned actions without writing to disk")
    p_setup.add_argument("--uninstall", action="store_true", help="Remove Pazo skill symlinks, pazo-mcp entries, and Pazo.surge-skin")
    p_setup.add_argument("--reaper-mcp", action="store_true", help="Opt in to TwelveTake REAPER MCP and its REAPER bridge")
    p_setup.add_argument("--ableton-mcp", action="store_true", help="Opt in to AbletonMCP (ahujasid) and its Ableton Live Remote Script")
    p_setup.add_argument("--bitwig-mcp", action="store_true", help="Opt in to WigAI (fabb) and its Bitwig Studio extension")
    p_setup.add_argument("--skip-mcp", action="store_true", help="Skip editing client MCP configuration files")
    p_setup.add_argument(
        "--clients",
        default="auto",
        help=f"Comma-separated clients (default: auto; options: auto, all, {', '.join(ALL_CLIENTS)})",
    )
    p_setup.add_argument(
        "--surge-extra-content",
        action="store_true",
        help="Opt-in: download and install Surge XT Additional Content packs into your Surge XT user folder",
    )
    p_setup.add_argument(
        "--surge-packs",
        default="recommended",
        help="Pack selection for --surge-extra-content: 'recommended', 'all', or comma-separated pack IDs",
    )

    p_skin = sub.add_parser("install-skin", help="Install or update Pazo.surge-skin in the user's Surge XT Skins folder")
    p_skin.add_argument("--dry-run", "-n", action="store_true", help="Print planned actions without writing to disk")
    p_skin.add_argument("--uninstall", action="store_true", help="Remove Pazo-managed Pazo.surge-skin from Surge XT Skins")

    p_content = sub.add_parser(
        "install-surge-content",
        help="Opt-in HTTPS installer for Surge XT Additional Content packs (macOS, Linux, Windows)",
    )
    p_content.add_argument(
        "--packs",
        default="recommended",
        help="Pack selection: 'recommended' (default), 'all', or comma-separated pack IDs",
    )
    p_content.add_argument("--list", dest="list_packs", action="store_true", help="List available Additional Content packs and exit")
    p_content.add_argument("--dry-run", "-n", action="store_true", help="Preview downloads/installs without modifying disk")
    p_content.add_argument("--force", action="store_true", help="Re-download and overwrite already-installed packs")
    p_content.add_argument("--uninstall", action="store_true", help="Remove Pazo-managed Additional Content packs")

    p_au = sub.add_parser(
        "au-render",
        help="Render notes from a Vital/Surge XT/Reza preset to WAV via the cached macOS AU host (macOS only)",
    )
    p_au.add_argument("kind", nargs="?", choices=("vital", "surge", "reza"), help="Plugin kind to render")
    p_au.add_argument("preset", nargs="?", help="Path to the .vital, .fxp, .rezakit or .rezavoice file")
    p_au.add_argument("out", nargs="?", help="Output WAV path")
    p_au.add_argument("--note", type=int, action="append", default=None, help="MIDI note to play (repeatable; default 60)")
    p_au.add_argument("--vel", type=int, default=100, help="Note velocity 1..127 (default 100)")
    p_au.add_argument("--dur", type=float, default=0.60, help="Note duration in seconds (default 0.60)")
    p_au.add_argument("--total", type=float, default=None, help="Total render length in seconds (default: note tail allowance)")
    p_au.add_argument("--cc1", type=int, default=0, help="CC 1 value at note start 0..127 (default 0)")
    p_au.add_argument("--cc74", type=int, default=0, help="CC 74 value at note start 0..127 (default 0)")
    p_au.add_argument("--list-plugins", action="store_true", help="List the cached AU host path and each plugin's availability, then exit")

    p_aupreset = sub.add_parser(
        "au-preset",
        help="Experimental (macOS AU): export a Vital, Surge XT, Reza, or Arturia preset to a verified .aupreset",
    )
    p_aupreset.add_argument("kind", choices=("vital", "surge", "reza", "arturia"), help="Plugin kind")
    p_aupreset.add_argument("preset", help="Source preset (.vital, .fxp, .rezakit, .rezavoice, or Arturia .vstpreset)")
    p_aupreset.add_argument("out", help="Output .aupreset path")
    p_aupreset.add_argument("--instrument", default=None, help="Arturia AU instrument name (e.g. 'Jun-6 V', required for kind=arturia)")
    p_aupreset.add_argument("--name", default=None, help="Display name embedded in the .aupreset plist (default: output stem)")
    p_aupreset.add_argument("--overwrite", action="store_true", help="Overwrite an existing .aupreset file")

    args = parser.parse_args(argv)
    trado = args.profile == "trado"
    if trado and args.command not in (None, "doctor", "validate", "trado", "diagnostics"):
        parser.error(f"{args.command!r} is unavailable in the Trado profile. Choose doctor, validate, diagnostics or trado.")
    if args.command == "doctor":
        return cmd_doctor(trado=True) if trado else cmd_doctor()
    if args.command == "diagnostics":
        diag_profile = args.diag_profile or args.profile
        return cmd_diagnostics(out_path=args.out, profile=diag_profile)
    if args.command == "validate":
        if trado:
            return cmd_validate(args.path, as_json=args.json, trado=True)
        return cmd_validate(args.path, strict_author=args.strict_author, as_json=args.json)
    if args.command == "trado":
        return _cmd_trado(args)
    if args.command == "arturia":
        return _cmd_arturia(args)
    if args.command == "build":
        return cmd_build(
            args.manifest,
            args.output,
            daw=args.daw,
            sync_assets=args.sync_assets,
            vstpresets=args.vstpresets,
            layout=args.layout,
        )
    if args.command == "bundle":
        return cmd_bundle(args.manifest, mode="midi", out_dir=args.out)
    if args.command == "link":
        if args.link_command == "init":
            return cmd_link_init(
                args.manifest,
                prepare_presets=not args.no_presets,
                silence_unused=not args.no_silence_unused,
                sync_vstpresets=args.vstpresets,
                as_json=args.json,
            )
        p_link.print_help()
        return 0
    if args.command == "setup":
        return cmd_setup(
            dry_run=args.dry_run,
            uninstall=args.uninstall,
            skip_mcp=args.skip_mcp,
            clients=args.clients,
            profile=args.setup_profile,
            surge_extra_content=args.surge_extra_content,
            surge_packs=args.surge_packs,
            reaper_mcp=args.reaper_mcp,
            ableton_mcp=args.ableton_mcp,
            bitwig_mcp=args.bitwig_mcp,
        )
    if args.command == "install-skin":
        install_surge_skin(dry_run=args.dry_run, uninstall=args.uninstall)
        return 0
    if args.command == "install-surge-content":
        return cmd_install_surge_content(
            packs=args.packs,
            list_packs=args.list_packs,
            dry_run=args.dry_run,
            force=args.force,
            uninstall=args.uninstall,
        )
    if args.command == "au-render":
        return cmd_au_render(args)
    if args.command == "au-preset":
        return cmd_au_preset(args)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
