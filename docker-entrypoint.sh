#!/usr/bin/env bash
# Start the authenticated crdforge web page and the admin panel in one container.
set -euo pipefail

DOCS_PORT="${CRDFORGE_WEB_PORT:-8999}"
UI_PORT="${CRDFORGE_TUI_PORT:-7681}"
ADMIN_PORT="${CRDFORGE_ADMIN_PORT:-8090}"
export CRDFORGE_DB="${CRDFORGE_DB:-/work/crdforge.db}"
export CRDFORGE_USERS_HOME="${CRDFORGE_USERS_HOME:-/work/users}"
export CRDFORGE_WORKSPACES_HOME="${CRDFORGE_WORKSPACES_HOME:-/work/workspaces}"
export CRDFORGE_ADMIN_PORT="${ADMIN_PORT}"
export CRDFORGE_AUTH_REQUIRED="${CRDFORGE_AUTH_REQUIRED:-1}"

mkdir -p "${CRDFORGE_USERS_HOME}" "${CRDFORGE_WORKSPACES_HOME}" "$(dirname "${CRDFORGE_DB}")" 2>/dev/null || true

echo "crdforge web:    http://localhost:${UI_PORT}/  (login required; editor, config, users)"
if [ "${DOCS_PORT}" != "${UI_PORT}" ]; then
    echo "crdforge web:    http://localhost:${DOCS_PORT}/  (same login required)"
fi
echo "admin panel:     http://localhost:${ADMIN_PORT}/  (root token below)"
echo "add users:       /crdforge user add NAME --password PASS --role ROLE"
echo "user database:   ${CRDFORGE_DB}"
echo "user homes:      ${CRDFORGE_USERS_HOME}"

# The main crdforge web UI (login, docs, editor, dashboard, per-user config,
# user admin). Port 7681 now serves this authenticated UI instead of an open
# browser terminal. --host 0.0.0.0 makes it reachable from the host.
crdforge doc --web --no-open --host 0.0.0.0 --port "${UI_PORT}" &
UI_PID=$!

DOCS_PID=""
if [ "${DOCS_PORT}" != "${UI_PORT}" ]; then
    crdforge doc --web --no-open --host 0.0.0.0 --port "${DOCS_PORT}" &
    DOCS_PID=$!
fi

# Monitoring admin panel on its own port. It prints the root token at startup.
crdforge admin panel --host 0.0.0.0 --port "${ADMIN_PORT}" &
ADMIN_PID=$!

cleanup() {
    kill "${UI_PID}" 2>/dev/null || true
    if [ -n "${DOCS_PID:-}" ]; then
        kill "${DOCS_PID}" 2>/dev/null || true
    fi
    if [ -n "${ADMIN_PID:-}" ]; then
        kill "${ADMIN_PID}" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

wait "${UI_PID}" || true
