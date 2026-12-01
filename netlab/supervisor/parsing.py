"""Pure parsers shared by the supervisor and its unit tests.

This module intentionally imports only the standard library: the backend test
suite imports it too, so it must not pull in Mininet/IPMininet.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Rates
# ---------------------------------------------------------------------------


@dataclass
class RateTracker:
    """Convert monotonically increasing byte counters to Mbps.

    The first sample only establishes a baseline.  A counter that moves
    backwards is treated as a reset: the rate is 0 for that interval and the
    baseline is replaced.
    """

    _prev: dict[str, tuple[int, int]] = field(default_factory=dict)

    def rates(self, now_ms: int, counters: dict[str, int]) -> dict[str, float]:
        out: dict[str, float] = {}
        for key, value in counters.items():
            prev = self._prev.get(key)
            self._prev[key] = (value, now_ms)
            if prev is None or now_ms <= prev[1] or value < prev[0]:
                out[key] = 0.0
                continue
            delta_bytes = value - prev[0]
            delta_s = (now_ms - prev[1]) / 1000.0
            out[key] = round(delta_bytes * 8 / delta_s / 1_000_000, 2)
        return out

    def reset(self) -> None:
        self._prev.clear()


# ---------------------------------------------------------------------------
# tc class statistics
# ---------------------------------------------------------------------------

_TC_BLOCK = re.compile(
    r"^class (?P<kind>\w+) (?P<cls>[0-9a-fA-F:]+).*?\n"
    r"\s*Sent (?P<bytes>\d+) bytes (?P<packets>\d+) pkt "
    r"\(dropped (?P<drops>\d+), overlimits (?P<overlimits>\d+)[^)]*\)"
    r".*?\n"
    r"\s*backlog (?P<backlog>\d+)b",
    re.MULTILINE | re.DOTALL,
)


def _as_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_tc_json(text: str) -> dict[str, dict[str, int]]:
    """Parse ``tc -j -s class show`` output into ``{classid: counters}``."""
    data = json.loads(text or "[]")
    result: dict[str, dict[str, int]] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        classid = item.get("classid") or item.get("handle")
        if not classid or ":" not in str(classid):
            continue
        stats = item.get("stats64")
        if not isinstance(stats, dict):
            stats = item.get("stats")
        if not isinstance(stats, dict):
            stats = item
        result[str(classid)] = {
            "bytes": _as_int(stats.get("bytes", item.get("bytes"))),
            "packets": _as_int(stats.get("packets", item.get("packets"))),
            "drops": _as_int(stats.get("drops", item.get("drops"))),
            "overlimits": _as_int(
                stats.get("overlimits", item.get("overlimits"))
            ),
            "backlog": _as_int(stats.get("backlog", item.get("backlog"))),
        }
    return result


def parse_tc_text(text: str) -> dict[str, dict[str, int]]:
    """Fallback parser for human-readable ``tc -s class show`` output."""
    result: dict[str, dict[str, int]] = {}
    for match in _TC_BLOCK.finditer(text or ""):
        result[match.group("cls")] = {
            "bytes": int(match.group("bytes")),
            "packets": int(match.group("packets")),
            "drops": int(match.group("drops")),
            "overlimits": int(match.group("overlimits")),
            "backlog": int(match.group("backlog")),
        }
    return result


def parse_tc(text: str) -> dict[str, dict[str, int]]:
    """Parse JSON when possible, otherwise fall back to the text format."""
    stripped = (text or "").lstrip()
    if stripped.startswith("["):
        try:
            return parse_tc_json(stripped)
        except json.JSONDecodeError:
            pass
    return parse_tc_text(text or "")


# ---------------------------------------------------------------------------
# ip -6 route get / ping
# ---------------------------------------------------------------------------

# Newer iproute2 prints ``segs 2 [ fd00:2::100 fd00:4::100 ]``; older prints
# ``segs fd00:2::100,fd00:4::100``.  Support both.
_SEGS_BRACKET = re.compile(r"encap seg6 mode \w+ segs \d+ \[\s*([^\]]+)\]")
_SEGS_LIST = re.compile(
    r"encap seg6 mode \w+ segs ([0-9a-fA-F:]+(?:,[0-9a-fA-F:]+)*)"
)
_LATENCY = re.compile(
    r"rtt min/avg/max/mdev = "
    r"(?P<min>[\d.]+)/(?P<avg>[\d.]+)/(?P<max>[\d.]+)/(?P<mdev>[\d.]+) ms"
)
_LOSS = re.compile(r"(?P<loss>[\d.]+)% packet loss")


def parse_route_segments(text: str) -> list[str]:
    """Return the SID list from ``ip -6 route get`` output (empty if none)."""
    text = text or ""
    bracket = _SEGS_BRACKET.search(text)
    if bracket:
        return [
            segment
            for segment in re.split(r"[,\s]+", bracket.group(1).strip())
            if ":" in segment
        ]
    match = _SEGS_LIST.search(text)
    if not match:
        return []
    return [
        segment.strip()
        for segment in match.group(1).split(",")
        if ":" in segment
    ]


@dataclass(frozen=True)
class PingResult:
    ok: bool
    latency_ms: float | None = None
    jitter_ms: float | None = None
    loss_pct: float | None = None


def parse_ping(output: str, returncode: int = 0) -> PingResult:
    loss_match = _LOSS.search(output or "")
    loss = float(loss_match.group("loss")) if loss_match else None
    latency = _LATENCY.search(output or "")
    if latency is None:
        return PingResult(ok=returncode == 0 and (loss or 0) < 100, loss_pct=loss)
    return PingResult(
        ok=returncode == 0,
        latency_ms=float(latency.group("avg")),
        jitter_ms=float(latency.group("mdev")),
        loss_pct=loss if loss is not None else 0.0,
    )


def parse_link_counters(text: str, keys: list[str]) -> dict[str, int]:
    """Pair ``cat`` output lines with the requested counter keys."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    counters: dict[str, int] = {}
    for key, value in zip(keys, lines, strict=False):
        counters[key] = _as_int(value)
    return counters
