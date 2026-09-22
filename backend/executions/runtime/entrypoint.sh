#!/bin/bash

set -e

export DISPLAY=:99

echo "[TESTRUN] Starting Xvfb..."

Xvfb :99 \
    -screen 0 1920x1080x24 \
    -ac \
    > /tmp/xvfb.log 2>&1 &

XVFB_PID=$!

echo "[TESTRUN] Xvfb PID: $XVFB_PID"
echo "[TESTRUN] DISPLAY=$DISPLAY"

sleep 1

if ! kill -0 "$XVFB_PID" 2>/dev/null; then
    echo "[TESTRUN] ERROR: Xvfb failed to start."
    cat /tmp/xvfb.log
    exit 1
fi

echo "[TESTRUN] Xvfb is ready."

cleanup() {
    echo "[TESTRUN] Stopping Xvfb..."
    kill "$XVFB_PID" 2>/dev/null || true
}

trap cleanup EXIT

echo "[TESTRUN] Starting TESTRUN runner..."

python /testrun/runner.py "$@"