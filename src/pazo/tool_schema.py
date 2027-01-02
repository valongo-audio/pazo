"""What `pazo-mcp` publishes about each tool besides its description: parameter descriptions and behaviour hints.

A client shows the model the input schema and may use the hints to decide when to ask for permission. Every parameter
needs a description: one shared by name here, or the tool's own. A missing one stops the server from being created, so
the tests catch it.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Annotated, Any, Literal, get_type_hints

Effect = Literal["read", "create", "replace", "edit"]

# read: changes nothing. create: only adds files. replace: writes files, and replaces one when told to.
# edit: changes an existing preset or the open session. Everything is local, so no tool is open-world.
_HINTS: dict[str, dict[str, bool]] = {
    "read": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    "create": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    "replace": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
    "edit": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False},
}

_SHARED: dict[str, str] = {
    "output_path": "File to write: absolute, or relative to ~/Music/Pazo.",
    "overwrite": "True only if an existing file may be replaced.",
    "preset_name": "Original name the synth shows; no brand, artist or song names.",
    "preset_path": "Preset file: absolute, or relative to ~/Music/Pazo.",
    "source_path": "File to convert: absolute, or relative to ~/Music/Pazo.",
    "role": "bass, chords, arpeggio, melody or pad.",
    "comments": "One-line note saved in the preset.",
    "macro_names": "Names of the macros you route: a list, or {'macro1': name}.",
    "aupreset_path": "Also export an .aupreset here (macOS).",
    "vstpreset_path": "Also export a .vstpreset here.",
    "instrument": "Arturia synth name as doctor lists it, e.g. 'Mini V4'.",
}


def published(mcp: Any, effect: Effect, /, *, text: bool = False, **docs: str) -> Callable[[Any], Any]:
    """`mcp.tool()` with hints and a description for every parameter; `text` keeps a text result unstructured."""
    from mcp.types import ToolAnnotations
    from pydantic import Field

    accepted = inspect.signature(mcp.tool).parameters  # early mcp 1.x releases lack some arguments
    options: dict[str, Any] = {}
    if "annotations" in accepted:
        options["annotations"] = ToolAnnotations(**_HINTS[effect])
    if text and "structured_output" in accepted:
        options["structured_output"] = False  # the SDK would add a second, indented copy (SPEC 5.1)

    def register(function: Any) -> Any:
        hints = get_type_hints(function, include_extras=True)
        names = list(inspect.signature(function).parameters)
        unknown = sorted(set(docs) - set(names))
        if unknown:
            raise TypeError(f"{function.__name__} has no parameter {', '.join(unknown)}")
        for name in names:
            description = docs.get(name) or _SHARED.get(name)
            if not description:
                raise TypeError(f"{function.__name__}: describe the parameter {name}")
            hints[name] = Annotated[hints[name], Field(description=description)]
        function.__annotations__ = hints
        return mcp.tool(**options)(function)

    return register
