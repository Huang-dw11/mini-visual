"""1 Hz telemetry collector for the P1 lab.

Runs inside the root supervisor.  It reads interface counters from each
namespace and ``tc`` class statistics from the shaped access link, then turns
the counter deltas into Mbps.  Failures degrade one section at a time and are
reported as ``collector_error`` events instead of stopping the loop.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from netlab.supervisor.parsing import (
    PingResult,
    RateTracker,
    parse_link_counters,
    parse_ping,
    parse_route_segments,
    parse_tc,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from netlab.supervisor.lab import LabSession

CONGESTION_ON = 0.80
CONGESTION_OFF = 0.50


class Collector:
    def __init__(self, session: LabSession):
        self.session = session
        self.link_rates = RateTracker()
        self.class_rates = RateTracker()
        self._reported_errors: set[str] = set()
        self._ping: PingResult | None = None
        self._ping_ts = 0
        self._snapshots = 0

    def reset(self) -> None:
        self.link_rates.reset()
        self.class_rates.reset()
        self._reported_errors.clear()
        self._ping = None
        self._ping_ts = 0
        self._snapshots = 0

    # ------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        ts = int(time.time() * 1000)
        self._snapshots += 1

        links = self._links(ts)
        classes = self._classes(ts)
        paths = self._path_stats(ts)
        self._congestion_events(links)
        events = self.session.drain_events()

        return {
            "experiment_id": self.session.experiment_id,
            "ts": ts,
            "links": links,
            "classes": classes,
            "paths": paths,
            "events": events,
        }

    # ------------------------------------------------------------------
    # links
    # ------------------------------------------------------------------

    def _links(self, ts: int) -> list[dict[str, Any]]:
        session = self.session
        if session.net is None:
            return []

        by_node: dict[str, list[tuple[str, str]]] = {}
        for spec in session.metadata["links"]:
            src_if, dst_if = session.interfaces[spec["id"]]
            by_node.setdefault(spec["src"], []).extend(
                [
                    (f"{spec['id']}|tx_bytes", f"/sys/class/net/{src_if}/statistics/tx_bytes"),
                    (f"{spec['id']}|tx_errors", f"/sys/class/net/{src_if}/statistics/tx_errors"),
                ]
            )
            by_node.setdefault(spec["dst"], []).extend(
                [
                    (f"{spec['id']}|rx_bytes", f"/sys/class/net/{dst_if}/statistics/rx_bytes"),
                    (f"{spec['id']}|rx_errors", f"/sys/class/net/{dst_if}/statistics/rx_errors"),
                ]
            )

        counters: dict[str, int] = {}
        for node_id, entries in by_node.items():
            keys = [key for key, _ in entries]
            paths = [path for _, path in entries]
            try:
                out, err, rc = session.run(node_id, ["cat", *paths])
            except Exception as exc:  # noqa: BLE001
                self._error(f"links:{node_id}", f"{node_id}: {exc}")
                continue
            if rc != 0:
                self._error(f"links:{node_id}", f"{node_id} cat: {err.strip()[:200]}")
            counters.update(parse_link_counters(out, keys))
        self._clear_errors(prefix="links:")

        bytes_counters = {
            key: value for key, value in counters.items() if key.endswith("_bytes")
        }
        rates = self.link_rates.rates(ts, bytes_counters)

        result: list[dict[str, Any]] = []
        for spec in session.metadata["links"]:
            link_id = spec["id"]
            tx = rates.get(f"{link_id}|tx_bytes", 0.0)
            rx = rates.get(f"{link_id}|rx_bytes", 0.0)
            capacity = float(spec.get("capacity_mbps") or 0)
            utilization = max(tx, rx) / capacity if capacity > 0 else 0.0
            result.append(
                {
                    "link_id": link_id,
                    "rx_mbps": rx,
                    "tx_mbps": tx,
                    "utilization": round(min(utilization, 1.0), 4),
                    "errors": int(
                        counters.get(f"{link_id}|tx_errors", 0)
                        + counters.get(f"{link_id}|rx_errors", 0)
                    ),
                }
            )
        return result

    # ------------------------------------------------------------------
    # QoS classes
    # ------------------------------------------------------------------

    def _classes(self, ts: int) -> list[dict[str, Any]]:
        session = self.session
        if session.net is None:
            return []
        attachment = session.metadata["qos_attachment"]
        node_id = attachment["node"]
        ifname = attachment["ifname"]

        try:
            out, err, rc = session.run(
                node_id, ["tc", "-j", "-s", "class", "show", "dev", ifname]
            )
        except Exception as exc:  # noqa: BLE001
            self._error("classes", f"tc on {ifname}: {exc}")
            return []
        if rc != 0:
            out, err, rc = session.run(
                node_id, ["tc", "-s", "class", "show", "dev", ifname]
            )
        if rc != 0:
            self._error("classes", f"tc on {ifname}: {err.strip()[:200]}")
            return []
        self._clear_errors(prefix="classes")

        parsed = parse_tc(out)
        byte_counters: dict[str, int] = {}
        for qos_class in session.metadata["qos_classes"]:
            classid = qos_class.get("tc_classid")
            if classid and classid in parsed:
                byte_counters[classid] = parsed[classid]["bytes"]
        rates = self.class_rates.rates(ts, byte_counters)

        result: list[dict[str, Any]] = []
        for qos_class in session.metadata["qos_classes"]:
            classid = qos_class.get("tc_classid")
            if not classid:
                continue
            stats = parsed.get(classid)
            if stats is None:
                continue
            result.append(
                {
                    "link_id": attachment["link_id"],
                    "class_id": qos_class["id"],
                    "tx_mbps": rates.get(classid, 0.0),
                    "packets": stats["packets"],
                    "drops": stats["drops"],
                    "overlimits": stats["overlimits"],
                    "backlog_bytes": stats["backlog"],
                }
            )
        return result

    # ------------------------------------------------------------------
    # SRv6 paths
    # ------------------------------------------------------------------

    def _path_stats(self, ts: int) -> list[dict[str, Any]]:
        session = self.session
        if session.net is None or not session.h2_ip:
            return []

        now = time.time()
        if self._ping is None or now - self._ping_ts >= 2.0:
            try:
                out, _, rc = session.run(
                    "h1",
                    [
                        "ping", "-6", "-c", "3", "-i", "0.2", "-W", "1",
                        session.h2_ip,
                    ],
                )
                self._ping = parse_ping(out, rc)
                self._ping_ts = now
            except Exception as exc:  # noqa: BLE001
                self._error("ping", str(exc))
                self._ping = None
                self._ping_ts = now

        result: list[dict[str, Any]] = []
        for policy in session.metadata["srv6_policies"]:
            encap_node = policy.get("encap_node") or "r1"
            try:
                out, err, rc = session.run(
                    encap_node, ["ip", "-6", "route", "get", session.h2_ip]
                )
            except Exception as exc:  # noqa: BLE001
                self._error(f"route:{policy['id']}", str(exc))
                out, rc = "", 1

            observed = parse_route_segments(out) if rc == 0 else []
            ping = self._ping if now - self._ping_ts < 10 else None

            if not observed:
                status = "down"
            elif ping is None:
                status = "unknown"
            elif ping.ok:
                status = "ok"
            else:
                status = "degraded"

            self._path_transition(policy, status)
            result.append(
                {
                    "policy_id": policy["id"],
                    "latency_ms": ping.latency_ms if ping else None,
                    "jitter_ms": ping.jitter_ms if ping else None,
                    "loss_pct": ping.loss_pct if ping else None,
                    "observed_segments": observed or None,
                    "status": status,
                }
            )
        return result

    def _path_transition(self, policy: dict[str, Any], status: str) -> None:
        previous = self.session._path_status.get(policy["id"])
        self.session._path_status[policy["id"]] = status
        if previous == status:
            return
        if status == "down":
            self.session.emit_event(
                "link_down", "critical", policy["id"],
                f"SRv6 policy {policy['id']} has no encap route at "
                f"{policy.get('encap_node', 'r1')}",
            )
        elif status == "degraded":
            self.session.emit_event(
                "sla_violation", "warning", policy["id"],
                f"SRv6 policy {policy['id']} cannot reach {self.session.h2_ip}",
            )
        elif status == "ok" and previous in {"down", "degraded"}:
            self.session.emit_event(
                "link_up", "info", policy["id"],
                f"SRv6 policy {policy['id']} recovered",
            )

    # ------------------------------------------------------------------

    def _congestion_events(self, links: list[dict[str, Any]]) -> None:
        for link in links:
            link_id = link["link_id"]
            util = link["utilization"]
            if util >= CONGESTION_ON and link_id not in self.session._congested:
                self.session._congested.add(link_id)
                self.session.emit_event(
                    "congestion", "warning", link_id,
                    f"link {link_id} utilization {util * 100:.0f}% ≥ "
                    f"{CONGESTION_ON * 100:.0f}%",
                )
            elif util <= CONGESTION_OFF:
                self.session._congested.discard(link_id)

    def _error(self, key: str, message: str) -> None:
        if key in self._reported_errors:
            return
        self._reported_errors.add(key)
        self.session.emit_event("collector_error", "warning", key, message)

    def _clear_errors(self, prefix: str) -> None:
        for key in list(self._reported_errors):
            if key.startswith(prefix):
                self._reported_errors.discard(key)
