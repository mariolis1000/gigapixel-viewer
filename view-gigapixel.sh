#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Launch the full-resolution gigapixel viewer.
set -euo pipefail

DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

have_venv() { [[ -n "${1:-}" && -x "$1/bin/python" ]]; }

VENV="${GIGAPIXEL_VENV:-}"
if ! have_venv "$VENV"; then
    if have_venv "$DIR/.venv"; then
        VENV="$DIR/.venv"
    elif have_venv "$HOME/.local/share/gigapixel-viewer/venv"; then
        VENV="$HOME/.local/share/gigapixel-viewer/venv"
    else
        cat >&2 <<EOF
Gigapixel Viewer: no Python environment found.

Create one with:
  python3 -m venv "\$HOME/.local/share/gigapixel-viewer/venv"
  "\$HOME/.local/share/gigapixel-viewer/venv/bin/pip" install -r "$DIR/requirements.txt"

Or point GIGAPIXEL_VENV at an existing venv.
EOF
        exit 1
    fi
fi

exec "$VENV/bin/python" "$DIR/view_gigapixel.py" "$@"
