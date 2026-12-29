#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(CDPATH="" cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(CDPATH="" cd -- "${SCRIPT_DIR}/.." && pwd)"

export PYTHONDONTWRITEBYTECODE=1

exec python3 -B "${REPO_ROOT}/scripts/install_harnesses.py" "$@"
