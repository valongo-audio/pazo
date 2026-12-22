"""Writing one file into a plug-in's library: whole or not at all, never over another without permission."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path


def publish_file(target: Path, content: bytes, *, overwrite: bool) -> str:
    """Write `content` whole or not at all: "saved", "replaced" or "already_saved"."""
    try:
        mode = target.lstat().st_mode
    except FileNotFoundError:
        exists = False
    else:
        if not stat.S_ISREG(mode):
            raise ValueError(f"{target} is not a regular file; it is never replaced.")
        if target.read_bytes() == content:
            return "already_saved"
        exists = True
    refusal = (
        f"A different file already exists at {target}. Save under another file name, or set overwrite=true "
        "after the user confirms replacing it."
    )
    if exists and not overwrite:
        raise ValueError(refusal)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".pazo-", suffix=".tmp", dir=target.parent)
    staged = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        staged.chmod(0o644)
        if exists:
            staged.replace(target)
            return "replaced"
        try:
            os.link(staged, target)  # exclusive: a file created meanwhile is not replaced
        except FileExistsError as exc:
            raise ValueError(refusal) from exc
        return "saved"
    finally:
        staged.unlink(missing_ok=True)
