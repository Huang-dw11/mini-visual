#!/usr/bin/env bash
# Non-destructive environment check for Mini-Visual.
# This script only reads versions/state; it does NOT change sysctl or network.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MININET_DIR="${MININET_DIR:-/home/hdw/mininet}"
CRITICAL=0

section() { printf '\n== %s ==\n' "$1"; }
ok()      { printf '  [ok]   %s\n' "$1"; }
warn()    { printf '  [warn] %s\n' "$1"; }
fail()    { printf '  [fail] %s\n' "$1"; CRITICAL=$((CRITICAL + 1)); }

have() { command -v "$1" >/dev/null 2>&1; }

section "Base tools"
for cmd in uv python3 ip tc git; do
  if have "$cmd"; then ok "$cmd: $(command -v "$cmd")"; else fail "$cmd not found"; fi
done
if have node; then ok "node: $(node --version)"; else warn "node not found (frontend)"; fi
if have npm; then ok "npm: $(npm --version)"; else warn "npm not found (frontend)"; fi

section "Python"
python3 --version 2>&1 | sed 's/^/  /'
if have uv; then
  uv --version 2>&1 | sed 's/^/  /'
  if uv python find 3.12 >/dev/null 2>&1; then
    ok "uv python 3.12: $(uv python find 3.12)"
  else
    warn "uv python 3.12 not installed yet (run: uv python install 3.12)"
  fi
fi

section "Mininet (system)"
if [ -d "$MININET_DIR" ]; then
  ok "source: $MININET_DIR"
  if git -C "$MININET_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$MININET_DIR" log -1 --format='  commit %h %ad %s' --date=short 2>/dev/null
  fi
  grep -n "VERSION =" "$MININET_DIR/mininet/net.py" 2>/dev/null | head -1 | sed 's/^/  /'
else
  warn "Mininet source not found at $MININET_DIR (set MININET_DIR if elsewhere)"
fi
if have mn; then ok "mn: $(mn --version 2>&1 | head -1)"; else fail "mn not found"; fi
if have mnexec; then
  ok "mnexec: $(command -v mnexec)"
elif [ -x /usr/local/bin/mnexec ]; then
  ok "mnexec: /usr/local/bin/mnexec"
else
  warn "mnexec not found (rebuild Mininet: make mnexec && sudo make install)"
fi

section "FRR"
if have zebra; then
  ok "zebra: $(zebra -v 2>&1 | head -1)"
elif [ -x /usr/lib/frr/zebra ]; then
  ok "zebra: $(/usr/lib/frr/zebra -v 2>&1 | head -1)"
  warn "FRR daemons are in /usr/lib/frr; use: sudo env PATH=/usr/lib/frr:\$PATH ..."
else
  warn "zebra not found (install FRR: sudo apt install frr frr-pythontools)"
fi
if have ospf6d; then
  ok "ospf6d: $(ospf6d -v 2>&1 | head -1)"
elif [ -x /usr/lib/frr/ospf6d ]; then
  ok "ospf6d: $(/usr/lib/frr/ospf6d -v 2>&1 | head -1)"
else
  warn "ospf6d not found (needed for P1 OSPFv3)"
fi
if have isisd; then
  ok "isisd: $(isisd -v 2>&1 | head -1)"
elif [ -x /usr/lib/frr/isisd ]; then
  ok "isisd: $(/usr/lib/frr/isisd -v 2>&1 | head -1)"
else
  warn "isisd not found (needed only if you use IS-IS)"
fi
if getent group frrvty 2>/dev/null | cut -d: -f4 | tr ',' '\n' | grep -qx root; then
  ok "root is in frrvty group"
else
  warn "root is not in frr/frrvty; run: sudo usermod -a -G frr,frrvty root"
fi

section "SRv6 / kernel"
printf '  kernel: %s\n' "$(uname -r)"
if have sysctl; then
  seg6="$(sysctl -n net.ipv6.conf.all.seg6_enabled 2>/dev/null || echo unknown)"
  printf '  net.ipv6.conf.all.seg6_enabled = %s\n' "$seg6"
  if [ "$seg6" = "0" ]; then
    printf '  note: host seg6_enabled=0 is OK; IPMininet enables it inside each node netns\n'
  elif [ "$seg6" = "unknown" ]; then
    warn "cannot read seg6 sysctl"
  else
    ok "seg6 enabled"
  fi
fi
if have tc; then tc -V 2>&1 | sed 's/^/  /'; fi
if have ip; then ip -V 2>&1 | sed 's/^/  /'; fi

section "Backend venv"
VENV_PY="$ROOT/backend/.venv/bin/python"
if [ -x "$VENV_PY" ]; then
  ok "venv: $VENV_PY"
  "$VENV_PY" - <<'PY' 2>&1 | sed 's/^/  /'
import sys
print("python:", sys.version.split()[0])
try:
    import mininet
    print("mininet:", mininet.__file__)
except Exception as e:
    print("mininet: NOT importable ->", e)
try:
    import ipmininet
    print("ipmininet:", ipmininet.__file__)
except Exception as e:
    print("ipmininet: NOT importable ->", e)
PY
else
  warn "backend/.venv not found (P1: uv venv --python 3.12)"
fi

section "Summary"
if [ "$CRITICAL" -eq 0 ]; then
  ok "no critical checks failed (warnings may still need action)"
else
  fail "$CRITICAL critical check(s) failed"
fi
exit "$CRITICAL"
