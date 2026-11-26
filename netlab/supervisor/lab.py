"""Mininet lab lifecycle for the P1 vertical slice.

Only the supervisor (root) imports this module.  It owns the IPNet instance,
the HTB configuration, the demo iperf3 flow, and the event sink.
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import threading
import time
from collections import deque
from typing import Any

from ipmininet.ipnet import IPNet
from mininet.log import setLogLevel

from netlab.supervisor.parsing import PingResult
from netlab.topologies.lab_basic import LabBasicTopo, load_metadata

log = logging.getLogger("mini-visual.lab")

FRR_HINT = (
    "FRR daemons must be on PATH and ospfd/ospf6d must be readable under "
    "Ubuntu AppArmor.  Run with: sudo env PATH=/usr/lib/frr:$PATH "
    "backend/.venv/bin/python netlab/scripts/run_topology.py"
)


class LabError(RuntimeError):
    """A lab lifecycle failure that should be reported to the backend."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class LabSession:
    """Owns one IPNet and the 1 Hz collector state."""

    def __init__(
        self,
        metadata: dict[str, Any] | None = None,
        experiment_id: str = "exp-lab-basic",
        traffic: bool = True,
    ):
        self.metadata = metadata or load_metadata()
        self.experiment_id = experiment_id
        self.traffic_enabled = traffic

        self.net: IPNet | None = None
        self.topo: LabBasicTopo | None = None
        self.interfaces: dict[str, tuple[str, str]] = {}
        self.h2_ip: str | None = None
        self.started_at: float | None = None
        self.error: str | None = None

        self._traffic_procs: list[subprocess.Popen] = []
        self._events: deque[dict[str, Any]] = deque(maxlen=200)
        self._event_seq = 0
        self._event_lock = threading.Lock()

        self._congested: set[str] = set()
        self._path_status: dict[str, str] = {}
        self._last_ping: PingResult | None = None
        self._last_ping_ms: int = 0
        self._snapshot_count = 0

        # Imported lazily to keep `parsing.py` free of supervisor state.
        from netlab.supervisor.collector import Collector

        self.collector = Collector(self)

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def start(self) -> dict[str, Any]:
        if self.net is not None:
            return self.status()
        if not self._has_frr():
            raise LabError("FRR_UNAVAILABLE", FRR_HINT)

        setLogLevel("warning")
        self.error = None
        self.topo = LabBasicTopo(self.metadata)
        self.net = IPNet(topo=self.topo, use_v4=False, use_v6=True)
        try:
            self.net.start()
            self._resolve_interfaces()
            self._add_qos()
            self._wait_convergence()
            self._start_traffic()
        except Exception as exc:  # noqa: BLE001 - always clean up a half-started net
            self.error = str(exc)
            self._stop_traffic()
            try:
                self.net.stop()
            except Exception as stop_exc:  # noqa: BLE001
                log.warning("cleanup after failed start: %s", stop_exc)
            self.net = None
            raise

        self.started_at = time.time()
        self.emit_event(
            "experiment_started",
            "info",
            self.experiment_id,
            "Mininet lab started: 4 routers, 2 hosts, SRv6 policy voice-primary",
        )
        return self.status()

    def stop(self) -> dict[str, Any]:
        if self.net is None:
            return self.status()
        self._stop_traffic()
        try:
            self.net.stop()
        finally:
            self.net = None
            self.started_at = None
            self.interfaces.clear()
            self.collector.reset()
        self._congested.clear()
        self._path_status.clear()
        self.emit_event(
            "experiment_stopped",
            "info",
            self.experiment_id,
            "Mininet lab stopped; namespaces and FRR processes cleaned up",
        )
        return self.status()

    def status(self) -> dict[str, Any]:
        running = self.net is not None
        return {
            "running": running,
            "experiment_id": self.experiment_id if running else None,
            "uptime_s": round(time.time() - self.started_at, 1)
            if running and self.started_at
            else 0,
            "error": self.error,
            "traffic": bool(self._traffic_procs),
        }

    def topology(self) -> dict[str, Any]:
        payload = {
            "id": self.metadata["id"],
            "name": self.metadata["name"],
            "nodes": [dict(node) for node in self.metadata["nodes"]],
            "links": [dict(link) for link in self.metadata["links"]],
            "qos_classes": self.metadata["qos_classes"],
            "srv6_policies": self.metadata["srv6_policies"],
        }
        if self.h2_ip:
            for node in payload["nodes"]:
                if node["id"] == "h2":
                    node["mgmt_ip"] = self.h2_ip
        return payload

    # ------------------------------------------------------------------
    # events
    # ------------------------------------------------------------------

    def emit_event(self, type_: str, severity: str, entity: str, message: str) -> None:
        with self._event_lock:
            self._event_seq += 1
            self._events.append(
                {
                    "id": f"ev-{self._event_seq}",
                    "ts": int(time.time() * 1000),
                    "type": type_,
                    "severity": severity,
                    "entity": entity,
                    "message": message,
                }
            )

    def drain_events(self) -> list[dict[str, Any]]:
        with self._event_lock:
            events = list(self._events)
            self._events.clear()
        return events

    # ------------------------------------------------------------------
    # QoS / traffic
    # ------------------------------------------------------------------

    def _add_qos(self) -> None:
        assert self.net is not None
        attachment = self.metadata["qos_attachment"]
        node = self.net[attachment["node"]]
        ifname = attachment["ifname"]
        parent = attachment["parent"]

        for qos_class in self.metadata["qos_classes"]:
            classid = qos_class.get("tc_classid")
            if not classid:
                continue
            queue = qos_class["queue"]
            if queue.get("kind", "htb") != "htb":
                raise LabError("QOS_UNSUPPORTED", f"unsupported queue {queue}")
            handle = f"{classid.split(':', 1)[1]}:"
            commands = [
                [
                    "tc", "class", "add", "dev", ifname, "parent", parent,
                    "classid", classid, "htb",
                    "rate", _mbit(queue["rate_mbps"]),
                    "ceil", _mbit(queue["ceil_mbps"]),
                    "prio", str(queue.get("priority", 0)),
                ],
                [
                    "tc", "qdisc", "add", "dev", ifname, "parent", classid,
                    "handle", handle, "fq_codel",
                ],
            ]
            for args in commands:
                self._run_checked(node, args, "QOS_SETUP_FAILED")

        traffic = self.metadata.get("traffic", {})
        voice = next(
            (c for c in self.metadata["qos_classes"] if c["id"] == traffic.get("class_id")),
            None,
        )
        if voice and voice.get("tc_classid"):
            root_handle = f"{parent.split(':', 1)[0]}:"
            self._run_checked(
                node,
                [
                    "tc", "filter", "add", "dev", ifname, "protocol", "ipv6",
                    "parent", root_handle, "prio", "1", "flower", "ip_proto",
                    "udp", "dst_port", str(traffic["udp_port"]),
                    "flowid", voice["tc_classid"],
                ],
                "QOS_FILTER_FAILED",
            )

    def _start_traffic(self) -> None:
        if not self.traffic_enabled or self.net is None:
            return
        traffic = self.metadata.get("traffic")
        if not traffic:
            return
        assert self.h2_ip is not None
        h1 = self.net[traffic["src"]]
        h2 = self.net[traffic["dst"]]
        port = str(traffic["udp_port"])
        quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}

        server = h2.popen(["iperf3", "-s", "-6", "-p", port], **quiet)
        time.sleep(0.5)
        client = h1.popen(
            [
                "iperf3", "-c", self.h2_ip, "-6", "-u",
                "-b", _mbit(traffic["mbps"]), "-t", "0", "-p", port,
                "-l", str(traffic["packet_len"]),
            ],
            **quiet,
        )
        self._traffic_procs = [server, client]

    def _stop_traffic(self) -> None:
        procs, self._traffic_procs = self._traffic_procs, []
        for proc in reversed(procs):
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                continue
        for proc in reversed(procs):
            try:
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                with contextlib.suppress(Exception):
                    proc.kill()

    def _wait_convergence(self, timeout: float = 60.0) -> None:
        assert self.net is not None and self.h2_ip is not None
        h1 = self.net["h1"]
        deadline = time.time() + timeout
        last_err = ""
        while time.time() < deadline:
            _, err, code = h1.pexec(
                ["ping", "-6", "-c", "1", "-W", "1", self.h2_ip]
            )
            if code == 0:
                return
            last_err = err
            time.sleep(1)
        raise LabError(
            "OSPFV3_NOT_CONVERGED",
            f"h1 could not reach h2 ({self.h2_ip}) within {timeout:.0f}s. "
            f"Last ping stderr: {last_err.strip()[:400]}. {FRR_HINT}",
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _resolve_interfaces(self) -> None:
        assert self.net is not None and self.topo is not None
        self.interfaces.clear()
        self.interfaces.update(self.topo.interface_names)

        traffic = self.metadata.get("traffic", {})
        dst = traffic.get("dst", "h2")
        if dst in self.net:
            # The destination host is the dst side of its access link.
            for spec in self.metadata["links"]:
                if spec["dst"] == dst:
                    _, ifname = self.interfaces[spec["id"]]
                    self.h2_ip = _strip_prefix(self.net[dst].intf(ifname).ip6)
                    break

    def run(self, node_id: str, args: list[str]) -> tuple[str, str, int]:
        assert self.net is not None
        return self.net[node_id].pexec(args)

    def _run_checked(self, node, args: list[str], code: str) -> str:
        out, err, rc = node.pexec(args)
        if rc != 0:
            raise LabError(
                code,
                f"{node.name}: {' '.join(args)} -> {rc}: {err.strip()[:400]}",
            )
        return out

    @staticmethod
    def _has_frr() -> bool:
        import shutil

        return shutil.which("ospf6d") is not None


def _mbit(value: float) -> str:
    return f"{float(value):g}mbit"


def _strip_prefix(address: str) -> str:
    return str(address).split("/", 1)[0]
