#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export OPENMUSE_DATA_DIR="${OPENMUSE_DATA_DIR:-$HOME/.zivora/local}"
export OPENMUSE_NODE=local OPENMUSE_FILES_ONLY=true
export OPENMUSE_DEVICE_WORKSPACE="$OPENMUSE_DATA_DIR/work"
export OPENMUSE_WEB_DIR="$PWD/web" PYTHONPATH="$PWD:$PWD/server"
export OPENMUSE_DEMO_OPEN=1 OPENMUSE_DEMO_EMAIL=local@example.test
mkdir -p "$OPENMUSE_DEVICE_WORKSPACE"
PY="${PYTHON_BIN:-$PWD/.venv/bin/python}"
cd server
exec "$PY" -m hypercorn main:app --bind "127.0.0.1:${PORT:-18876}"
