#!/usr/bin/env bash
# Install the SolarSkies systemd user units: scheduled batch jobs and the always-on stream.
#   deploy/install-units.sh install     copy the units (with this checkout's path) and enable the timers
#   deploy/install-units.sh stream      also enable and start the poller and the writer
#   deploy/install-units.sh uninstall   stop, disable and remove every SolarSkies unit
#   deploy/install-units.sh status      list the timers and the services
# For the units to run without an open session and after a reboot: sudo loginctl enable-linger "$USER"
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
TIMERS=(solarskies-pipeline.timer solarskies-maintenance.timer solarskies-health.timer)
STREAM=(solarskies-poller.service solarskies-writer.service)

render() {
  mkdir -p "$DEST"
  for f in "$ROOT"/deploy/systemd/*; do
    sed "s#@ROOT@#$ROOT#g" "$f" > "$DEST/$(basename "$f")"
  done
  systemctl --user daemon-reload
}

case "${1:-}" in
  install)   render; systemctl --user enable --now "${TIMERS[@]}"; echo "timers enabled" ;;
  stream)    render; systemctl --user stop solarskies-poller solarskies-writer 2>/dev/null || true
             systemctl --user enable --now "${STREAM[@]}"; echo "stream started" ;;
  uninstall) systemctl --user disable --now "${TIMERS[@]}" "${STREAM[@]}" 2>/dev/null || true
             rm -f "$DEST"/solarskies-*.service "$DEST"/solarskies-*.timer
             systemctl --user daemon-reload; echo "removed" ;;
  status)    systemctl --user list-timers 'solarskies-*' --no-pager
             systemctl --user list-units 'solarskies-*' --all --no-pager ;;
  *)         echo "usage: $0 install|stream|uninstall|status" >&2; exit 2 ;;
esac
