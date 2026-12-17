#!/usr/bin/env bash
# Runs a list of commands as if typed, for asciinema. Each line of the shot file is one command;
# lines starting with '#' are skipped. Command start times go to $MARKS (seconds since start).
set -u
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/bin:$PATH" PYTHONWARNINGS=ignore
start=$(date +%s.%N)
clear
while IFS= read -r cmd; do
  [[ -z "$cmd" || "$cmd" == \#* ]] && continue
  printf '\033[1;32msolarskies\033[0m:\033[1;34m~/SolarSkies\033[0m$ '
  sleep 0.6
  echo "$(echo "$(date +%s.%N) - $start" | bc)" >> "$MARKS"
  for ((i = 0; i < ${#cmd}; i++)); do printf '%s' "${cmd:i:1}"; sleep 0.035; done
  sleep 0.5; echo
  bash -c "$cmd"
  sleep 2
done < "$1"
printf '\033[1;32msolarskies\033[0m:\033[1;34m~/SolarSkies\033[0m$ '
sleep 1.5
