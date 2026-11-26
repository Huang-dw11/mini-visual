#!/usr/bin/env bash
# Import a manually downloaded GitHub ZIP into references/<name>/.
# Usage: ./scripts/import-reference.sh <name> <path-to.zip>
# Names: mininet | ipmininet | rose-srv6-tutorial | maeto
# Does not execute anything from the archive; only extracts it.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REF="$ROOT/references"

usage() {
  echo "Usage: $0 <name> <path-to.zip>"
  echo "Names: mininet | ipmininet | rose-srv6-tutorial | maeto"
}

name="${1:-}"
zip="${2:-}"

case "$name" in
  mininet|ipmininet|rose-srv6-tutorial|maeto) ;;
  *) usage; exit 2 ;;
esac

if [ -z "$zip" ] || [ ! -f "$zip" ]; then
  echo "ZIP not found: ${zip:-<empty>}" >&2
  usage
  exit 2
fi

target="$REF/$name"
if [ -d "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
  echo "[skip] $target already exists and is not empty"
  exit 0
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "[extract] $zip"
python3 -m zipfile -e "$zip" "$tmp"

top="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
mkdir -p "$target"
if [ -n "$top" ]; then
  cp -a "$top/." "$target/"
else
  # ZIP without a single top-level directory.
  cp -a "$tmp/." "$target/"
fi

echo "[ok] imported into $target"
echo "Reminder: references/ is read-only and gitignored; do not execute its code."
