#!/usr/bin/env bash
# PurrWatch P1.1 Portable Pi control wrapper.
# Reuses ~/purrwatch_pi_runtime/.venv by default (read-only); does not reinstall OS/deps.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
PYTHON_BIN="${PURRWATCH_PI_PYTHON:-$HOME/purrwatch_pi_runtime/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="${PURRWATCH_FALLBACK_PYTHON:-python3}"
fi
export PURRWATCH_ROOT="${PURRWATCH_ROOT:-$REPO_ROOT}"
# Always run from the new deployment directory; default event profile is formal behavior_a
# (legacy_test only when explicitly requested via --event-profile legacy_test).
cd "$REPO_ROOT"
exec "$PYTHON_BIN" -u "$REPO_ROOT/scripts/portable_cli.py" pi "$@"
