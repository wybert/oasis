#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -x /home/agent1/miniconda3/envs/oasis/bin/python ]; then
  PY=/home/agent1/miniconda3/envs/oasis/bin/python
elif [ -x "$HOME/miniconda3/envs/oasis/bin/python" ]; then
  PY="$HOME/miniconda3/envs/oasis/bin/python"
else
  PY="${PYTHON:-python3}"
fi

exec "$PY" "$SCRIPT_DIR/server/app.py" "$@"
