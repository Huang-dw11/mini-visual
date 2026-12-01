from __future__ import annotations

from netlab.supervisor.parsing import (
    RateTracker,
    parse_link_counters,
    parse_ping,
    parse_route_segments,
    parse_tc,
    parse_tc_json,
    parse_tc_text,
)

TC_JSON = """
[
  {"class": "htb", "handle": "5:10", "parent": "5:1", "leaf": "0x10",
   "prio": 1, "rate": 625000, "ceil": 1250000,
   "stats": {"bytes": 8000, "packets": 80, "drops": 2, "overlimits": 3,
             "requeues": 0, "backlog": 1200, "qlen": 0}},
  {"class": "htb", "handle": "5:1", "root": true, "rate": 1250000,
   "stats": {"bytes": 9000, "packets": 90, "drops": 0, "overlimits": 0,
             "requeues": 0, "backlog": 0, "qlen": 0}}
]
"""

TC_TEXT = """
class htb 5:1 root rate 10Mbit ceil 10Mbit burst 1600b cburst 1600b
 Sent 9000 bytes 90 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
class htb 5:10 parent 5:1 leaf 10: prio 1 rate 5Mbit ceil 10Mbit burst 1600b
 Sent 8000 bytes 80 pkt (dropped 2, overlimits 3 requeues 0)
 backlog 1200b 3p requeues 0
"""

ROUTE = (
    "fd00::2 from :: dev r1-eth0 src fd00::1 metric 1024 pref medium\n"
    "    cache ipv6 dst fd00::2\n"
    "    encap seg6 mode encap segs fd00:2::100,fd00:4::100 dev r1-eth0"
)

ROUTE_BRACKET = (
    "fc00:0:7::2 from ::  encap seg6 mode encap segs 2 "
    "[ fd00:2::100 fd00:4::100 ] dev r1-eth0 src fc00:0:2::1 metric 1 "
    "pref medium"
)

PING_OK = """
3 packets transmitted, 3 received, 0% packet loss, time 400ms
rtt min/avg/max/mdev = 0.050/0.120/0.200/0.020 ms
"""


def test_rate_tracker_delta_and_reset() -> None:
    tracker = RateTracker()
    assert tracker.rates(1000, {"rx": 1000}) == {"rx": 0.0}
    # 1,000,000 bytes in 1 s = 8 Mbps
    assert tracker.rates(2000, {"rx": 1_001_000}) == {"rx": 8.0}
    # counter reset: no negative rate, rebaseline
    assert tracker.rates(3000, {"rx": 10}) == {"rx": 0.0}
    assert tracker.rates(4000, {"rx": 2510}) == {"rx": 0.02}


def test_parse_tc_json() -> None:
    parsed = parse_tc_json(TC_JSON)
    assert parsed["5:10"] == {
        "bytes": 8000,
        "packets": 80,
        "drops": 2,
        "overlimits": 3,
        "backlog": 1200,
    }


def test_parse_tc_text_fallback() -> None:
    parsed = parse_tc_text(TC_TEXT)
    assert parsed["5:10"]["bytes"] == 8000
    assert parsed["5:10"]["drops"] == 2


def test_parse_tc_autodetect() -> None:
    assert parse_tc(TC_JSON)["5:1"]["packets"] == 90
    assert parse_tc(TC_TEXT)["5:1"]["packets"] == 90


def test_parse_route_segments() -> None:
    assert parse_route_segments(ROUTE) == ["fd00:2::100", "fd00:4::100"]
    assert parse_route_segments(ROUTE_BRACKET) == [
        "fd00:2::100",
        "fd00:4::100",
    ]
    assert parse_route_segments("encap seg6 mode encap segs 2 dev r1-eth0") == []
    assert parse_route_segments("no encap here") == []


def test_parse_ping() -> None:
    result = parse_ping(PING_OK, 0)
    assert result.ok is True
    assert result.latency_ms == 0.12
    assert result.jitter_ms == 0.02
    assert result.loss_pct == 0.0

    failed = parse_ping("3 packets transmitted, 0 received, 100% packet loss", 1)
    assert failed.ok is False
    assert failed.loss_pct == 100.0


def test_parse_link_counters() -> None:
    keys = ["a|tx_bytes", "b|rx_bytes"]
    counters = parse_link_counters("1000\n2000\n", keys)
    assert counters == {"a|tx_bytes": 1000, "b|rx_bytes": 2000}
