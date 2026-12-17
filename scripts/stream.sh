#!/usr/bin/env bash
# Runs the live stream (poller + writer) in the background as systemd user units: they survive closing
# the terminal, restart after a crash and hold off automatic sleep. They do not survive a reboot or logout:
# for that, use deploy/install-units.sh stream (this script then starts those installed units).
#   scripts/stream.sh start | stop | status | logs
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
UNITS=(solarskies-poller solarskies-writer)

start_unit() {  # name, module
  systemctl --user is-active --quiet "$1" && { echo "$1 already running"; return; }
  if [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$1.service" ]; then   # installed by deploy/install-units.sh
    systemctl --user start "$1" && echo "$1 started (installed unit)"; return
  fi
  systemctl --user reset-failed "$1" 2>/dev/null || true
  systemd-run --user --quiet --unit="$1" --working-directory="$ROOT" \
    -p Restart=always -p RestartSec=30 -p StartLimitIntervalSec=0 --setenv=PYTHONUNBUFFERED=1 \
    systemd-inhibit --what=sleep:idle --who=SolarSkies --why="collecting live PV data" \
    "$ROOT/.venv/bin/python" -m "$2"
  echo "$1 started"
}

case "${1:-}" in
  start)
    (cd "$ROOT" && docker compose --profile stream up -d --wait seaweedfs redpanda)
    start_unit solarskies-poller solarskies.stream.poller
    start_unit solarskies-writer solarskies.stream.writer ;;
  stop)   systemctl --user stop "${UNITS[@]}" && echo stopped ;;
  status) for u in "${UNITS[@]}"; do echo "$u: $(systemctl --user is-active "$u" || true)"; done ;;
  logs)   journalctl --user -u solarskies-poller -u solarskies-writer --since "${2:-today}" --no-pager ;;
  *)      echo "usage: $0 start|stop|status|logs" >&2; exit 2 ;;
esac
