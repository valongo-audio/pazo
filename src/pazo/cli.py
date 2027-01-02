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
    surge_preset_warnings,
    vital_preset_warnings,
    casal_scale_warnings,
    validate_casal_song,
    validate_reza_voice_xml,
    validate_reza_xml,
    validate_surge_patch,
    validate_trado_song,
    validate_trado_style,
    validate_vital_preset,
)
from .diagnostics import build_diagnostics_bundle
from .runlog import log_event, setup_logging
from .doctor import run_doctor
from .native_check import native_song_findings, native_style_findings
from .paths import get_plugin_checks
from .style_library import is_casal_style, style_findings
from .setup_env import ALL_CLIENTS, install_surge_skin, resolve_repo_root, run_setup
from .surge_content import install_surge_additional_content, list_additional_content_packs

from .builders.trado_state import TradoValidationError
from .trado_author import (
    check_trado_output,
    inspect_trado_asset,
    read_trado_note_map,
    read_trado_text,
    stage_trado_note_map,
    write_trado_note_map,
    write_trado_song,
)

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
    """Export any Vital, Surge XT, Reza, or Arturia preset as a verified macOS .aupreset."""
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


def cmd_vst_preset(args: argparse.Namespace) -> int:
    """Export a Vital, Surge XT or Reza preset as a .vstpreset."""
    from .vst_export import export_preset_to_vstpreset

    try:
        res = export_preset_to_vstpreset(args.kind, args.preset, args.out, overwrite=args.overwrite)
    except (OSError, ValueError) as exc:
        print(f"pazo vst-preset: error — {exc}")
        return 1
    print(f"pazo vst-preset: wrote {res['path']}")
    return 0


def cmd_export_midi(args: argparse.Namespace) -> int:
    """Export a Trado or Casal song as a MIDI file through `pazo-midi render`."""
    from .midi_export import export_song_midi

    try:
        res = export_song_midi(
            args.source, args.out, plugin=args.plugin, track=args.track, kit_path=args.kit, bpm=args.bpm,
            time_sig=args.time_sig, bars=args.bars, events_json_path=args.events_json, overwrite=args.overwrite,
        )
    except (OSError, ValueError) as exc:
        res = {"ok": False, "error": str(exc)}
    if not res["ok"]:
        print(f"pazo export-midi: error — {res['error']}")
        return 1
    print(f"pazo export-midi: wrote {res['path']} ({res['bars']} bars, {res['events']} events)")
    if "events_json" in res:
        print(f"pazo export-midi: wrote {res['events_json']}")
    return 0


def cmd_doctor() -> int:
    """Check installed plugins, prerequisites, AI schema compatibility, audio validation, and live bridge."""
    report = run_doctor()
    print(f"pazo {report['version']} — environment check")
    print(f"  Available synths: {', '.join(report['available_synths']) or '(none)'}")
    surge = report.get("surge", {})
    if surge.get("plugins"):
        print(f"  Surge XT: {surge['version'] or 'mixed or unknown version'}; "
              f"authoring profile {surge['authoring_profile']} (revision {surge['patch_revision']})")
    arturia = report.get("arturia", {})
    instruments = len(arturia.get("instruments", []))
    split = (
        f" ({arturia['authoring_ready']} ready for authoring, {arturia['catalog_only']} catalog-only)"
        if instruments else ""
    )
    print(f"  Arturia: {instruments} instruments{split}, {arturia.get('preset_count', 0)} presets")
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

    folders = lb["prepared_preset_folders"]
    labels = (("Vital", "vital_pazo"), ("Surge", "surge_pazo"), ("Reza", "reza_pazo"))
    states = [f"{label}={'ok' if folders[key]['exists'] else 'on-demand'}" for label, key in labels]
    print(f"            Pazo/ preset folders: {', '.join(states)}")

    return 0 if report["missing_plugins"] == 0 else 1


def cmd_diagnostics(*, out_path: str | None = None) -> int:
    """Collect a sanitized local ZIP support bundle (never transmitted anywhere)."""
    try:
        result = build_diagnostics_bundle(out_path=out_path)
    except (OSError, ValueError) as exc:
        print(f"pazo diagnostics: error — {exc}")
        return 1

    print(f"pazo diagnostics: wrote {result.out_path}")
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

    suffix = p.suffix.lower()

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
            vital_preset_warnings(data, preset_path=p),
        )

    if suffix == ".fxp":
        try:
            xml_text, wavetables, _ = load_surge_fxp_parts(p)
        except Exception as exc:  # noqa: BLE001
            return "surge", [f"Invalid Surge XT .fxp: {exc}"], []
        errors = validate_surge_patch(xml_text, preset_path=p, wavetables=wavetables)
        try:
            return "surge", errors, surge_preset_warnings(ET.fromstring(xml_text), preset_path=p)
        except ET.ParseError:
            return "surge", errors, []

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
        if is_casal_style(data):
            return "casal-style", *style_findings("casal", data)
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
        if is_casal_style(data) and suffix == ".json":
            return "casal-style", *style_findings("casal", data)
        if data.get("type") == "style":
            return _trado_style_findings(p, data)
        if data.get("type") == "song" or suffix in (".song", ".tradosong"):
            trado_errors = validate_trado_song(data)
            if trado_errors:
                return "trado-song", trado_errors, []
            native_errors, native_warnings = native_song_findings(p, "trado-song")
            return "trado-song", native_errors, native_warnings
        return "json", [f"Could not detect Pazo/Trado/Casal asset type in {p.name}"], []

    return "unknown", [f"Unsupported file extension: {p.suffix or '(none)'}"], []


def detect_and_validate_asset(path: str | Path, *, strict_author: bool = False) -> tuple[str, list[str]]:
    """Auto-detect asset type and validate it. Returns (kind, errors)."""
    kind, errors, _ = detect_and_validate_asset_with_warnings(path, strict_author=strict_author)
    return kind, errors


def cmd_validate(
    path_str: str, *, strict_author: bool = False, as_json: bool = False,
) -> int:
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


def cmd_setup(
    *,
    dry_run: bool = False,
    uninstall: bool = False,
    skip_mcp: bool = False,
    clients: str = "auto",
    surge_extra_content: bool = False,
    surge_packs: str = "recommended",
) -> int:
    """Link multi-client Pazo skills, register pazo-mcp, and verify Vital/Surge XT setup."""
    return run_setup(
        dry_run=dry_run,
        uninstall=uninstall,
        skip_mcp=skip_mcp,
        clients=clients,
        surge_extra_content=surge_extra_content,
        surge_packs=surge_packs,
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
            result = list_arturia_parameters(args.instrument, search=args.search)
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
    parameters.add_argument("--search", default="", help="Only controls whose name contains this text")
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


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pazo",
        description="Local MCP and command-line tools for Trado",
    )
    parser.add_argument("--version", action="version", version=f"pazo {__version__}")
    sub = parser.add_subparsers(dest="command")
    _add_trado_commands(sub)
    _add_arturia_commands(sub)

    sub.add_parser("doctor", help="Inspect installed plugins, prerequisites, AI schemas, audio validation, and live bridge")

    p_diag = sub.add_parser(
        "diagnostics",
        help="Collect a sanitized local ZIP support bundle (doctor report, versions, and local logs; never sent anywhere)",
    )
    p_diag.add_argument("--out", default=None, help="Output ZIP path (default: ./pazo-diagnostics-<timestamp>.zip)")

    p_val = sub.add_parser("validate", help="Validate a song, style, kit, voice, or Vital/Surge XT preset")
    p_val.add_argument("path", help="Path to asset to validate")
    p_val.add_argument("--strict-author", action="store_true", help="Require author=='Valongo Audio' even for Vital factory presets")
    p_val.add_argument("--json", action="store_true", help="Emit JSON validation report")

    p_setup = sub.add_parser("setup", help="Link Pazo skills and register pazo-mcp across clients")
    p_setup.add_argument("--dry-run", "-n", action="store_true", help="Print planned actions without writing to disk")
    p_setup.add_argument("--uninstall", action="store_true", help="Remove Pazo skill symlinks, pazo-mcp entries, and Pazo.surge-skin")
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
        help="macOS AU: export a Vital, Surge XT, Reza, or Arturia preset to a verified .aupreset",
    )
    p_aupreset.add_argument("kind", choices=("vital", "surge", "reza", "arturia"), help="Plugin kind")
    p_aupreset.add_argument("preset", help="Source preset (.vital, .fxp, .rezakit, .rezavoice, or Arturia .vstpreset)")
    p_aupreset.add_argument("out", help="Output .aupreset path")
    p_aupreset.add_argument("--instrument", default=None, help="Arturia AU instrument name (e.g. 'Jun-6 V', required for kind=arturia)")
    p_aupreset.add_argument("--name", default=None, help="Display name embedded in the .aupreset plist (default: output stem)")
    p_aupreset.add_argument("--overwrite", action="store_true", help="Overwrite an existing .aupreset file")

    p_vstpreset = sub.add_parser("vst-preset", help="Export a Vital, Surge XT or Reza preset to a .vstpreset")
    p_vstpreset.add_argument("kind", choices=("vital", "surge", "reza"), help="Plugin kind")
    p_vstpreset.add_argument("preset", help="Source preset (.vital, .fxp, .rezakit or .rezavoice)")
    p_vstpreset.add_argument("out", help="Output .vstpreset path")
    p_vstpreset.add_argument("--overwrite", action="store_true", help="Overwrite an existing .vstpreset file")

    p_midi = sub.add_parser("export-midi", help="Export a Trado or Casal song to a .mid file")
    p_midi.add_argument("source", help="Source song (.tradosong, .song or .casalsong)")
    p_midi.add_argument("--out", required=True, help="Output .mid path")
    p_midi.add_argument("--track", help="Casal track, by name or number")
    p_midi.add_argument("--kit", help="Trado note map to apply")
    p_midi.add_argument("--bpm", type=float, help="Tempo (20 to 999; default: the song's, or 120)")
    p_midi.add_argument("--time-sig", help="Time signature, for example 4/4 or 7/8")
    p_midi.add_argument("--bars", type=int, help="Number of bars to render")
    p_midi.add_argument("--events-json", help="Also write the raw events as .json")
    p_midi.add_argument("--plugin", choices=("trado", "casal"), help="When the file extension does not tell")
    p_midi.add_argument("--overwrite", action="store_true", help="Overwrite existing outputs")

    args = parser.parse_args(argv)
    log_event("cli", command=args.command or "none")
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "diagnostics":
        return cmd_diagnostics(out_path=args.out)
    if args.command == "validate":
        return cmd_validate(args.path, strict_author=args.strict_author, as_json=args.json)
    if args.command == "trado":
        return _cmd_trado(args)
    if args.command == "arturia":
        return _cmd_arturia(args)
    if args.command == "setup":
        return cmd_setup(
            dry_run=args.dry_run,
            uninstall=args.uninstall,
            skip_mcp=args.skip_mcp,
            clients=args.clients,
            surge_extra_content=args.surge_extra_content,
            surge_packs=args.surge_packs,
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
    if args.command == "vst-preset":
        return cmd_vst_preset(args)
    if args.command == "export-midi":
        return cmd_export_midi(args)

    parser.print_help()
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point: run the CLI and record only the outcome in the local ``pazo.log``."""
    setup_logging("cli")
    try:
        code = _main(argv)
    except SystemExit as exc:
        log_event("exit", exit=exc.code if isinstance(exc.code, int) else 1)
        raise
    except Exception as exc:
        log_event("exit", exit=1, error=type(exc).__name__)
        raise
    log_event("exit", exit=code)
    return code


if __name__ == "__main__":
    sys.exit(main())
