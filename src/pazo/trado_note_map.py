"""Author and check standalone Trado user note maps from supplied assignments."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from .builders.trado_state import ROLE_DEFAULTS, TRADO_MAX_ROWS, TradoValidationError, parse_tradokit_xml


def _object(value: Any, label: str, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TradoValidationError([f"{label} must be an object"])
    unknown = value.keys() - keys
    if unknown:
        raise TradoValidationError([f"{label} has unknown fields: {', '.join(sorted(map(str, unknown)))}"])
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TradoValidationError([f"Provide {label} as nonblank text"])
    return value.strip()


def _midi_int(value: Any, label: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise TradoValidationError([f"{label} must be an integer from {low} to {high}"])
    return value


def _target(value: Any, label: str) -> dict[str, str]:
    fields = ("instrument", "kit", "midi_mode", "routing")
    target = _object(value, label, {*fields, "version"})
    return {
        key: _text(target.get(key), f"{label}.{key}")
        for key in (*fields, "version")
        if key != "version" or key in target
    }


def validate_trado_note_map(xml: str, instance_channel: int | None = None) -> dict[str, Any]:
    """Parse native XML and check uniqueness of the effective MIDI routes."""
    if instance_channel is not None:
        _midi_int(instance_channel, "instance_channel", 1, 16)
    rows, kit_channel = parse_tradokit_xml(xml)
    channel = kit_channel or instance_channel
    routes: dict[tuple[int | None, int], int] = {}
    first_by_note: dict[int, tuple[int | None, int]] = {}
    for index, row in enumerate(rows, 1):
        effective = row.channel or channel
        route = (effective, row.note)
        if route in routes:
            raise TradoValidationError([
                f"Rows {routes[route]} and {index} share MIDI note {row.note} on "
                f"{'the inherited channel' if effective is None else f'channel {effective}'}"
            ])
        other_channel, other_index = first_by_note.get(row.note, (effective, index))
        if (effective is None) != (other_channel is None):
            raise TradoValidationError([
                f"Rows {other_index} and {index} may share MIDI note {row.note}; "
                "provide instance_channel to check the inherited route"
            ])
        routes[route] = index
        first_by_note.setdefault(row.note, (effective, index))

    covered = {role for row in rows for role in row.roles}
    return {
        "kit_channel": kit_channel or None,
        "effective_instance_channel": channel,
        "rows": [
            {"out": row.note, "name": row.name, "roles": list(row.roles), "icon": row.icon,
             "ch": row.channel or None, "effective_channel": row.channel or channel}
            for row in rows
        ],
        "unmapped_roles": [role for role in ROLE_DEFAULTS if role not in covered],
    }


def build_trado_note_map(
    mapping: dict[str, Any], instance_channel: int | None = None
) -> tuple[str, dict[str, Any]]:
    """Write only supplied numeric assignments, with evidence linked to the returned coverage."""
    mapping = _object(mapping, "mapping", {"name", "target", "evidence", "rows", "channel",
                                          "omissions", "accept_partial"})
    target = _target(mapping.get("target"), "target")
    evidence = _object(mapping.get("evidence"), "evidence",
                       {"target", "kind", "source", "reference", "revision", "uncertainty", "user_confirmed"})
    if _target(evidence.get("target"), "evidence.target") != target:
        raise TradoValidationError(["Provide evidence for the exact target instrument, kit, MIDI mode and routing"])
    kind = evidence.get("kind")
    if kind not in ("official", "user", "unofficial"):
        raise TradoValidationError(["evidence.kind must be official, user or unofficial"])
    provenance = {
        "kind": kind,
        "source": _text(evidence.get("source"), "evidence.source (the active kit's manual or supplied note list)"),
        "reference": _text(evidence.get("reference"), "evidence.reference (a section or supplied excerpt)"),
    }
    if kind == "unofficial" and ("uncertainty" not in evidence or evidence.get("user_confirmed") is not True):
        raise TradoValidationError(["Unofficial evidence requires user_confirmed=true and an uncertainty description"])
    if "user_confirmed" in evidence:
        if type(evidence["user_confirmed"]) is not bool:
            raise TradoValidationError(["evidence.user_confirmed must be a boolean"])
        provenance["user_confirmed"] = evidence["user_confirmed"]
    for field in ("revision", "uncertainty"):
        if field in evidence:
            provenance[field] = _text(evidence[field], f"evidence.{field}")

    omissions = mapping.get("omissions", [])
    if not isinstance(omissions, list):
        raise TradoValidationError(["omissions must list the missing or uncertain assignments as text"])
    omissions = [_text(value, "omission") for value in omissions]
    accept_partial = mapping.get("accept_partial", False)
    if type(accept_partial) is not bool or accept_partial != bool(omissions):
        raise TradoValidationError(["A partial map requires explicit omissions and accept_partial=true"])

    rows = mapping.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= TRADO_MAX_ROWS:
        raise TradoValidationError([f"Provide 1–{TRADO_MAX_ROWS} confirmed rows for the target kit"])
    root = ET.Element("TRADOKIT", version="1", name=_text(mapping.get("name"), "map name"))
    if "channel" in mapping:
        root.set("channel", str(_midi_int(mapping["channel"], "channel", 1, 16)))

    row_evidence = []
    for index, value in enumerate(rows, 1):
        label = f"Row {index}"
        row = _object(value, label, {"out", "ch", "name", "role", "icon", "reference", "choice"})
        reference = _text(row.get("reference"), f"{label}.reference (where the note and route are confirmed)")
        attrs = {"out": str(_midi_int(row.get("out"), f"{label}.out (MIDI note)", 0, 127))}
        if "ch" in row:
            attrs["ch"] = str(_midi_int(row["ch"], f"{label}.ch", 1, 16))
        for field in ("name", "role", "icon"):
            if field in row:
                _text(row[field], f"{label}.{field}")
                attrs[field] = row[field]
        record = {"reference": reference}
        if "choice" in row:
            record["choice"] = _text(row.get("choice"), f"{label}.choice for the role assignment")
        row_evidence.append(record)
        ET.SubElement(root, "ROW", attrs)

    ET.indent(root)
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
    coverage = validate_trado_note_map(xml, instance_channel)
    for index, (row, record) in enumerate(zip(coverage["rows"], row_evidence, strict=True), 1):
        if len(row["roles"]) > 1 and "choice" not in record:
            raise TradoValidationError([f"Provide Row {index}.choice documenting the folded roles"])
        row.update(record)
    coverage.update(target=target, evidence=provenance, omissions=omissions)
    return xml, coverage
