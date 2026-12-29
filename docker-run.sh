#!/usr/bin/env bash
# Simple single-container test run with SQLite and the admin panel on port 8090.
# Usage: ./docker-run.sh [--build] [extra docker run args]
set -euo pipefail

IMAGE="${CRDFORGE_IMAGE:-crdforge}"
NAME="${CRDFORGE_CONTAINER:-crdforge}"
VOLUME="${CRDFORGE_VOLUME:-crdforge-test-data}"
TUI_PORT="${CRDFORGE_TUI_PORT:-7681}"
WEB_PORT="${CRDFORGE_WEB_PORT:-8999}"
ADMIN_PORT="${CRDFORGE_ADMIN_PORT:-8090}"

if [ "${1:-}" = "--build" ]; then
    docker build -t "${IMAGE}" .
    shift
fi

if docker ps -a --format '{{.Names}}' | grep -qx "${NAME}"; then
    docker rm -f "${NAME}" >/dev/null
fi

# Keep SQLite (not PostgreSQL) for this one-container test setup.
# Ports: web 7681:7681, web 8999:8999, admin panel 8090:8090.
# Show the admin token with: docker exec NAME /crdforge admin token
docker run -d --name "${NAME}" \
    -p "${TUI_PORT}:7681" \
    -p "${WEB_PORT}:8999" \
    -p "${ADMIN_PORT}:8090" \
    -v "${VOLUME}:/work" \
    -e CRDFORGE_DB=/work/crdforge.db \
    -e CRDFORGE_USERS_HOME=/work/users \
    -e CRDFORGE_WORKSPACES_HOME=/work/workspaces \
    -e CRDFORGE_AUTH_REQUIRED=1 \
    -e CRDFORGE_ADMIN_PORT=8090 \
    -e CRDFORGE_ADMIN_HOST=0.0.0.0 \
    -e CRDFORGE_DATABASE_URL= \
    "${IMAGE}" "$@"

echo "crdforge container: ${NAME}"
echo "Web:         http://localhost:${TUI_PORT}/  (login required)"
echo "Web:         http://localhost:${WEB_PORT}/  (same login required)"
echo "Admin panel: http://localhost:${ADMIN_PORT}/"
echo "Database:    SQLite at /work/crdforge.db"
echo "Admin token: docker exec ${NAME} /crdforge admin token"
echo "Rotate token: docker exec ${NAME} /crdforge admin token --rotate"
