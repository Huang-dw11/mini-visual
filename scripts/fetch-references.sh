#!/usr/bin/env bash
# Fetch read-only reference repositories into references/.
# These clones are NOT part of the build and are gitignored.
# Do not execute code from references/; read it as documentation.
#
# GitHub git clone can be reset by some networks. This script tries
# `git clone --depth 1` first, then falls back to a codeload tarball.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REF="$ROOT/references"

mkdir -p "$REF"

fetch_ref() {
  local name="$1"
  local git_url="$2"
  local tar_url="$3"
  local target="$REF/$name"

  if [ -d "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
    echo "[skip] $name already exists at $target"
    return 0
  fi

  echo "[fetch] $name"
  rm -rf "$target" "$target.tmp"

  if timeout 60 git clone --depth 1 --single-branch "$git_url" "$target.tmp" 2>/dev/null; then
    mv "$target.tmp" "$target"
    echo "[ok] $name (git)"
    return 0
  fi

  rm -rf "$target.tmp"
  echo "[fallback] $name (tarball)"
  local tmp="$REF/.${name}.tar.gz"
  curl -fL --retry 3 --connect-timeout 20 --max-time 300 -o "$tmp" "$tar_url"
  mkdir -p "$target"
  tar -xzf "$tmp" -C "$target" --strip-components=1
  rm -f "$tmp"
  echo "[ok] $name (tarball)"
}

# 1. Mininet (mimi-net fork pinned by IPMininet v1.3.1)
#    Local install source for the Python 3.12 venv; do not replace the
#    system-wide Mininet at /home/hdw/mininet.
fetch_ref mininet \
  "https://github.com/mimi-net/mininet.git" \
  "https://codeload.github.com/mimi-net/mininet/tar.gz/refs/heads/master"

# 2. IPMininet (maintained downstream release v1.3.1)
#    Actual runtime install should be pinned in the backend environment;
#    this clone is for API/code reading and patch reference.
fetch_ref ipmininet \
  "https://github.com/mimi-net/ipmininet.git" \
  "https://codeload.github.com/mimi-net/ipmininet/tar.gz/refs/tags/v1.3.1"

# 3. ROSE SRv6 tutorial: Mininet + FRR IS-IS + SRv6 + controller
#    Useful for nodeconf/FRR templates and Node Manager integration patterns.
fetch_ref rose-srv6-tutorial \
  "https://github.com/netgroup/rose-srv6-tutorial.git" \
  "https://codeload.github.com/netgroup/rose-srv6-tutorial/tar.gz/refs/heads/master"

# 4. Maeto: SRv6 SD-WAN UI / QoS / PCE design reference
#    Go + Elixir + Containerlab, NOT Mininet. Design reference only.
fetch_ref maeto \
  "https://github.com/saphalpdyl/Maeto.git" \
  "https://codeload.github.com/saphalpdyl/Maeto/tar.gz/refs/heads/main"

# Optional: sFlow-RT Mininet dashboard (MIT app code, OVS sFlow based).
# fetch_ref sflow-mininet-dashboard \
#   "https://github.com/sflow-rt/mininet-dashboard.git" \
#   "https://codeload.github.com/sflow-rt/mininet-dashboard/tar.gz/refs/heads/master"

echo
echo "References are in: $REF"
echo "Reminder: references/ is gitignored and read-only with respect to this project."
