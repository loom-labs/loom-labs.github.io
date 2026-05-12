#!/usr/bin/env bash
# Spin up the local control plane + one node agent for development.
set -euo pipefail

if [[ -z "${VIRTUAL_ENV:-}" ]]; then
  echo "Activate the venv first: source .venv/bin/activate" >&2
  exit 1
fi

cleanup() {
  echo "Shutting down..."
  jobs -p | xargs -r kill 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting chompute-api on :8000..."
chompute-api &

echo "Starting chompute-node (mm-local-01)..."
chompute-node &

wait
