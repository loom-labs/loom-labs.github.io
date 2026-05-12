#!/usr/bin/env bash
# Spin up the local control plane + one node agent for development.
set -euo pipefail

if [[ -z "${VIRTUAL_ENV:-}" ]]; then
  echo "Activate the venv first: source .venv/bin/activate" >&2
  exit 1
fi

cleanup() {
  echo "Shutting down..."
  # macOS/BSD xargs lacks GNU's -r; fall back to a portable empty-input guard.
  local pids
  pids=$(jobs -p)
  if [[ -n "$pids" ]]; then
    kill $pids 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting chompute-api on :8000..."
chompute-api &

echo "Starting chompute-node (mm-local-01)..."
chompute-node &

wait
