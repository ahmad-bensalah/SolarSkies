#!/bin/bash
# First start: create the metadata DB and the admin user (password from .env), then run Superset.
set -euo pipefail
superset db upgrade
superset fab create-admin --username admin --firstname Admin --lastname SolarSkies \
    --email admin@solarskies.local --password "${SUPERSET_ADMIN_PASSWORD}" || true
superset init
exec /usr/bin/run-server.sh
