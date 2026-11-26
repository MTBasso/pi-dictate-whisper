#!/usr/bin/env bash
# Create the venv the extension runs the transcriber in.
set -euo pipefail
VENV="$HOME/.local/share/pi-dictate-whisper/.venv"
python3 -m venv "$VENV"
"$VENV/bin/pip" install -r "$(dirname "$0")/requirements.txt"
echo "ok: $VENV (also needs sox: provides \`rec\`)"
