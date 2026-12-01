"""Mininet lab lifecycle for the P1/P2 vertical slice.

Only the supervisor (root) imports this module.  It owns the IPNet instance,
the HTB configuration, the demo iperf3 flows, and the event sink.  P2 adds
``apply_config``: QoS classes and SRv6 policies can be updated while the lab is
running, and the change is rolled back if ``tc``/``ip`` rejects it.
"""

from __future__ import annotations

import contextlib
import copy
import ipaddress
import json
import logging
import subprocess
import threading
import time
from collections import deque
from typing import Any

from ipmininet.ipnet import IPNet
from mininet.log import setLogLevel

from netlab.supervisor.config import (
    ConfigError,
    class_commands,
    encap_route,
    filter_commands,
    normalize_classes,
    normalize_policies,
)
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
        self.first_ifname: dict[str, str] = {}
        self.node_ips: dict[str, str] = {}
        self.node_prefixes: dict[str, str] = {}
        self.sid_owner: dict[str, str] = {}
        self.h2_ip: str | None = None
        self.started_at: float | None = None
        self.applied_revision: int | None = None
        self.error: str | None = None

        self._traffic_procs: list[subprocess.Popen] = []
        self._events: deque[dict[str, Any]] = deque(maxlen=200)
        self._event_seq = 0
        self._event_lock = threading.Lock()
        self._run_lock = threading.RLock()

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
            self._normalize_metadata()
            self._apply_qos(
                self.metadata["qos_classes"],
                previous=None,
            )
            # IPMininet installs encap routes out of each node's first
            # interface.  Reconcile them so the first SID's owner decides the
            # egress (the r3 backup path must leave r1 toward r3).
            self._reset_policy_routes()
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
        classes = len(self.metadata.get("qos_classes", []))
        policies = len(self.metadata.get("srv6_policies", []))
        self.emit_event(
            "experiment_started",
            "info",
            self.experiment_id,
            f"Mininet lab started: 4 routers, 2 hosts, "
            f"{classes} QoS classes, {policies} SRv6 policies",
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
            self.first_ifname.clear()
            self.node_ips.clear()
            self.node_prefixes.clear()
            self.sid_owner.clear()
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
        payload = copy.deepcopy(
            {
                "id": self.metadata["id"],
                "name": self.metadata["name"],
                "nodes": self.metadata["nodes"],
                "links": self.metadata["links"],
                "qos_classes": self.metadata["qos_classes"],
                "srv6_policies": self.metadata["srv6_policies"],
                "qos_attachment": self.metadata.get("qos_attachment"),
                "traffic": self.metadata.get("traffic"),
                "revision": self.applied_revision or 0,
            }
        )
        if self.h2_ip:
            for node in payload["nodes"]:
                if node["id"] == "h2":
                    node["mgmt_ip"] = self.h2_ip
        return payload

    # ------------------------------------------------------------------
    # live configuration (P2)
    # ------------------------------------------------------------------

    def apply_config(
        self,
        qos_classes: Any,
        srv6_policies: Any,
        revision: int = 0,
    ) -> dict[str, Any]:
        """Validate and apply classes/policies; roll back on dataplane error."""
        with self._run_lock:
            try:
                classes = normalize_classes(qos_classes)
                node_ids = {node["id"] for node in self.metadata["nodes"]}
                router_ids = {
                    node["id"]
                    for node in self.metadata["nodes"]
                    if node["kind"] == "router"
                }
                policies = normalize_policies(
                    srv6_policies,
                    node_ids,
                    router_ids,
                    {item["id"] for item in classes},
                )
            except ConfigError as exc:
                raise LabError(exc.code, exc.message) from exc

            old_classes = copy.deepcopy(self.metadata.get("qos_classes", []))
            old_policies = copy.deepcopy(self.metadata.get("srv6_policies", []))
            classes_changed = _canonical(old_classes) != _canonical(classes)
            policies_changed = _canonical(old_policies) != _canonical(policies)

            changed = False
            try:
                if self.net is not None and classes_changed:
                    self._apply_qos(classes, previous=old_classes)
                    changed = True
                if self.net is not None and policies_changed:
                    self._apply_policies(policies, previous=old_policies)
                    changed = True
            except Exception as exc:  # noqa: BLE001 - restore the old dataplane
                if self.net is not None:
                    with contextlib.suppress(Exception):
                        self._apply_qos(old_classes, previous=classes)
                    with contextlib.suppress(Exception):
                        self._apply_policies(old_policies, previous=policies)
                raise LabError("APPLY_FAILED", str(exc)) from exc

            self.metadata["qos_classes"] = classes
            self.metadata["srv6_policies"] = policies
            self.applied_revision = int(revision or 0)
            return {
                "revision": self.applied_revision,
                "applied": True,
                "running": self.net is not None,
                "changed": changed,
            }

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

    def _apply_qos(
        self,
        classes: list[dict[str, Any]],
        previous: list[dict[str, Any]] | None,
    ) -> None:
        assert self.net is not None
        attachment = self.metadata["qos_attachment"]
        node = self.net[attachment["node"]]
        ifname = attachment["ifname"]
        parent = attachment["parent"]
        root_handle = f"{parent.split(':', 1)[0]}:"

        # Remove the old leaf tree, but leave Mininet's root qdisc alone.
        self._run_ignore(
            node, ["tc", "filter", "del", "dev", ifname, "parent", root_handle]
        )
        for item in previous or []:
            classid = item.get("tc_classid")
            if not classid:
                continue
            self._run_ignore(
                node, ["tc", "qdisc", "del", "dev", ifname, "parent", classid]
            )
            self._run_ignore(
                node, ["tc", "class", "del", "dev", ifname, "classid", classid]
            )

        for args in class_commands(ifname, parent, classes):
            self._run_checked(node, args, "QOS_SETUP_FAILED")
        for args in filter_commands(ifname, root_handle, classes):
            self._run_checked(node, args, "QOS_FILTER_FAILED")

    def _apply_policies(
        self,
        policies: list[dict[str, Any]],
        previous: list[dict[str, Any]],
    ) -> None:
        assert self.net is not None
        desired = {
            _policy_route_key(item)
            for item in policies
            if item.get("active", True)
        }
        for item in previous:
            if item.get("active", True) and _policy_route_key(item) not in desired:
                self._delete_policy_route(item)
        for item in policies:
            if not item.get("active", True):
                continue
            self._install_policy_route(item)

    def _install_policy_route(self, policy: dict[str, Any]) -> None:
        assert self.net is not None
        encap_node = self._policy_encap(policy)
        prefix = self.node_prefixes.get(policy["dst"])
        dev = self._policy_dev(policy)
        if prefix is None or dev is None:
            raise LabError(
                "APPLY_POLICY_FAILED",
                f"policy {policy['id']}: no address/interface for "
                f"{policy['dst']} via {encap_node}",
            )
        args = encap_route(
            "replace",
            prefix,
            policy.get("mode", "encap"),
            [str(sid) for sid in policy["segment_list"]],
            dev,
        )
        self._run_checked(self.net[encap_node], args, "APPLY_POLICY_FAILED")

    def _delete_policy_route(self, policy: dict[str, Any]) -> None:
        assert self.net is not None
        encap_node = self._policy_encap(policy)
        prefix = self.node_prefixes.get(policy["dst"])
        dev = self._policy_dev(policy)
        if prefix is None or dev is None or encap_node not in self.net:
            return
        args = encap_route(
            "del",
            prefix,
            policy.get("mode", "encap"),
            [str(sid) for sid in policy["segment_list"]],
            dev,
        )
        self._run_ignore(self.net[encap_node], args)

    def _reset_policy_routes(self) -> None:
        """Replace IPMininet's first-interface encap routes with ours."""
        assert self.net is not None
        for policy in self.metadata.get("srv6_policies", []):
            if not policy.get("active", True):
                continue
            encap_node = self._policy_encap(policy)
            prefix = self.node_prefixes.get(policy["dst"])
            dev = self.first_ifname.get(encap_node)
            if (
                prefix is None
                or dev is None
                or encap_node not in self.net
            ):
                continue
            args = encap_route(
                "del",
                prefix,
                policy.get("mode", "encap"),
                [str(sid) for sid in policy["segment_list"]],
                dev,
            )
            self._run_ignore(self.net[encap_node], args)
        self._apply_policies(
            self.metadata.get("srv6_policies", []), previous=[]
        )

    def _policy_dev(self, policy: dict[str, Any]) -> str | None:
        encap_node = self._policy_encap(policy)
        segments = policy.get("segment_list") or []
        owner = self.sid_owner.get(str(segments[0])) if segments else None
        if owner and owner != encap_node:
            ifname = self._interface_between(encap_node, owner)
            if ifname is not None:
                return ifname
        return self.first_ifname.get(encap_node)

    def _interface_between(self, a: str, b: str) -> str | None:
        for link in self.metadata["links"]:
            if {link["src"], link["dst"]} != {a, b}:
                continue
            src_if, dst_if = self.interfaces[link["id"]]
            return src_if if link["src"] == a else dst_if
        return None

    def _policy_encap(self, policy: dict[str, Any]) -> str:
        encap = policy.get("encap_node")
        if encap:
            return str(encap)
        neighbour = self._router_neighbour(str(policy.get("src", "")))
        if neighbour is None:
            raise LabError(
                "APPLY_POLICY_FAILED",
                f"policy {policy.get('id')}: no router next to {policy.get('src')}",
            )
        return neighbour

    def _start_traffic(self) -> None:
        if not self.traffic_enabled or self.net is None:
            return
        flows = (self.metadata.get("traffic") or {}).get("flows", [])
        if not flows:
            return

        classes = {
            item["id"]: item for item in self.metadata.get("qos_classes", [])
        }
        quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}

        for flow in flows:
            dst_ip = self.node_ips.get(flow["dst"])
            if dst_ip is None:
                log.warning("flow %s: no IPv6 address for %s", flow, flow["dst"])
                continue
            port = str(flow["udp_port"])
            server = self.net[flow["dst"]].popen(
                ["iperf3", "-s", "-6", "-p", port], **quiet
            )
            self._traffic_procs.append(server)
        time.sleep(0.5)

        for flow in flows:
            dst_ip = self.node_ips.get(flow["dst"])
            if dst_ip is None:
                continue
            port = str(flow["udp_port"])
            args = [
                "iperf3", "-c", dst_ip, "-6", "-u",
                "-b", _mbit(flow["mbps"]), "-t", "0", "-p", port,
                "-l", str(flow.get("packet_len", 1000)),
            ]
            qos = classes.get(flow.get("class_id"))
            if qos and qos.get("dscp"):
                args.extend(["--dscp", str(qos["dscp"][0])])
            client = self.net[flow["src"]].popen(args, **quiet)
            self._traffic_procs.append(client)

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
        flows = (self.metadata.get("traffic") or {}).get("flows", [])
        source = flows[0]["src"] if flows else "h1"
        h1 = self.net[source]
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
            f"{source} could not reach h2 ({self.h2_ip}) within {timeout:.0f}s. "
            f"Last ping stderr: {last_err.strip()[:400]}. {FRR_HINT}",
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _resolve_interfaces(self) -> None:
        assert self.net is not None and self.topo is not None
        self.interfaces.clear()
        self.interfaces.update(self.topo.interface_names)
        self.first_ifname.clear()
        self.node_ips.clear()
        self.node_prefixes.clear()
        self.sid_owner.clear()
        for node in self.metadata["nodes"]:
            for sid in node.get("sids", []):
                self.sid_owner[str(sid)] = node["id"]

        for spec in self.metadata["links"]:
            src, dst = spec["src"], spec["dst"]
            src_if, dst_if = self.interfaces[spec["id"]]
            for node_id, ifname in ((src, src_if), (dst, dst_if)):
                self.first_ifname.setdefault(node_id, ifname)
                address = self.node_ips.get(node_id)
                if address is not None:
                    continue
                raw = self.net[node_id].intf(ifname).ip6
                if not raw:
                    continue
                interface = ipaddress.ip_interface(raw)
                self.node_ips[node_id] = str(interface.ip)
                self.node_prefixes[node_id] = str(interface.network)

        flows = (self.metadata.get("traffic") or {}).get("flows", [])
        if flows:
            self.h2_ip = self.node_ips.get(flows[0]["dst"])
        elif self.node_ips:
            self.h2_ip = next(iter(self.node_ips.values()))

    def _normalize_metadata(self) -> None:
        """Store canonical classes/policies so later diffs are numeric-stable."""
        node_ids = {node["id"] for node in self.metadata["nodes"]}
        router_ids = {
            node["id"]
            for node in self.metadata["nodes"]
            if node["kind"] == "router"
        }
        try:
            classes = normalize_classes(self.metadata.get("qos_classes", []))
            policies = normalize_policies(
                self.metadata.get("srv6_policies", []),
                node_ids,
                router_ids,
                {item["id"] for item in classes},
            )
        except ConfigError as exc:
            raise LabError(exc.code, exc.message) from exc
        self.metadata["qos_classes"] = classes
        self.metadata["srv6_policies"] = policies

    def _router_neighbour(self, node_id: str) -> str | None:
        kinds = {node["id"]: node["kind"] for node in self.metadata["nodes"]}
        for link in self.metadata["links"]:
            other = None
            if link["src"] == node_id:
                other = link["dst"]
            elif link["dst"] == node_id:
                other = link["src"]
            if other is not None and kinds.get(other) == "router":
                return other
        return None

    def run(self, node_id: str, args: list[str]) -> tuple[str, str, int]:
        assert self.net is not None
        with self._run_lock:
            return self.net[node_id].pexec(args)

    def _run_checked(self, node, args: list[str], code: str) -> str:
        with self._run_lock:
            out, err, rc = node.pexec(args)
        if rc != 0:
            raise LabError(
                code,
                f"{node.name}: {' '.join(args)} -> {rc}: {err.strip()[:400]}",
            )
        return out

    def _run_ignore(self, node, args: list[str]) -> int:
        with self._run_lock:
            _, _, rc = node.pexec(args)
        return rc

    @staticmethod
    def _has_frr() -> bool:
        import shutil

        return shutil.which("ospf6d") is not None


def _mbit(value: float) -> str:
    return f"{float(value):g}mbit"


def _policy_route_key(policy: dict[str, Any]) -> tuple[str, str, str, tuple[str, ...]]:
    return (
        str(policy.get("encap_node") or ""),
        str(policy.get("dst") or ""),
        str(policy.get("mode", "encap")),
        tuple(str(sid) for sid in policy.get("segment_list", [])),
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)
