#!/usr/bin/env bash
# Install Pazo skills and register pazo-mcp on macOS and Linux.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

if command -v uv >/dev/null 2>&1; then
  exec uv run --no-project --python 3.12 python -m pazo.setup_env --repo-root "$SCRIPT_DIR" "$@"
fi

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
  exec python3 -m pazo.setup_env --repo-root "$SCRIPT_DIR" "$@"
fi

echo 'Pazo setup requires uv or Python 3.12+.' >&2
exit 1
