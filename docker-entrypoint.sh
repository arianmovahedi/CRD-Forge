#!/usr/bin/env bash
# Start the docs web page and the crdforge TUI web terminal in one container.
set -euo pipefail

DOCS_PORT="${CRDFORGE_WEB_PORT:-8999}"
TUI_PORT="${CRDFORGE_TUI_PORT:-7681}"

echo "crdforge TUI:  http://localhost:${TUI_PORT}/"
echo "crdforge docs: http://localhost:${DOCS_PORT}/"

# Docs web page in the background. --host 0.0.0.0 makes it reachable from the
# host through the published port.
crdforge doc --web --no-open --host 0.0.0.0 --port "${DOCS_PORT}" &
DOCS_PID=$!

cleanup() {
    kill "${DOCS_PID}" 2>/dev/null || true
    if [ -n "${TTYD_PID:-}" ]; then
        kill "${TTYD_PID}" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

# -W allows typing in the browser terminal (read-only by default in ttyd).
ttyd -W -p "${TUI_PORT}" -i 0.0.0.0 crdforge &
TTYD_PID=$!

wait "${TTYD_PID}" || true
