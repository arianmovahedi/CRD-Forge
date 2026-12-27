#!/usr/bin/env bash
# Start the docs web page and the crdforge TUI web terminal in one container.
set -euo pipefail

DOCS_PORT="${CRDFORGE_WEB_PORT:-8999}"
TUI_PORT="${CRDFORGE_TUI_PORT:-7681}"
ADMIN_PORT="${CRDFORGE_ADMIN_PORT:-8090}"
export CRDFORGE_DB="${CRDFORGE_DB:-/work/crdforge.db}"
export CRDFORGE_USERS_HOME="${CRDFORGE_USERS_HOME:-/work/users}"
export CRDFORGE_WORKSPACES_HOME="${CRDFORGE_WORKSPACES_HOME:-/work/workspaces}"
export CRDFORGE_ADMIN_PORT="${ADMIN_PORT}"
export CRDFORGE_AUTH_REQUIRED="${CRDFORGE_AUTH_REQUIRED:-1}"

mkdir -p "${CRDFORGE_USERS_HOME}" "${CRDFORGE_WORKSPACES_HOME}" "$(dirname "${CRDFORGE_DB}")" 2>/dev/null || true

echo "crdforge TUI:    http://localhost:${TUI_PORT}/"
echo "crdforge web:    http://localhost:${DOCS_PORT}/  (login, config editor, users)"
echo "admin panel:     http://localhost:${ADMIN_PORT}/  (root token below)"
echo "add users:       /crdforge user add NAME --password PASS --role ROLE"
echo "user database:   ${CRDFORGE_DB}"
echo "user homes:      ${CRDFORGE_USERS_HOME}"

# Docs web page in the background. --host 0.0.0.0 makes it reachable from the
# host through the published port.
crdforge doc --web --no-open --host 0.0.0.0 --port "${DOCS_PORT}" &
DOCS_PID=$!

# Monitoring admin panel on its own port. It prints the root token at startup.
crdforge admin panel --host 0.0.0.0 --port "${ADMIN_PORT}" &
ADMIN_PID=$!

cleanup() {
    kill "${DOCS_PID}" 2>/dev/null || true
    if [ -n "${ADMIN_PID:-}" ]; then
        kill "${ADMIN_PID}" 2>/dev/null || true
    fi
    if [ -n "${TTYD_PID:-}" ]; then
        kill "${TTYD_PID}" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

# -W allows typing in the browser terminal (read-only by default in ttyd).
ttyd -W -p "${TUI_PORT}" -i 0.0.0.0 crdforge &
TTYD_PID=$!

wait "${TTYD_PID}" || true
