#!/usr/bin/env bash
# usage: record.sh <shot-name>   (reads shots/<name>.txt, writes data/video/<name>.cast and .marks)
set -eu
D=$(cd "$(dirname "$0")" && pwd); OUT=$D/../../data/video; mkdir -p "$OUT"
rm -f "$OUT/$1.marks"
MARKS="$OUT/$1.marks" asciinema rec -q --overwrite --cols ${COLS:-112} --rows ${ROWS:-24} -c "$D/type.sh $D/shots/$1.txt" "$OUT/$1.cast" </dev/null
echo "recorded $1: $(tail -1 "$OUT/$1.cast" | cut -c1-12)s"
