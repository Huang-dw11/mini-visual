#!/usr/bin/env python3
"""P1 lab topology: 4 routers, 2 hosts, one SRv6 policy, one HTB class.

The metadata (nodes, links, classes, policy, SIDs) lives in ``lab_basic.json``.
This module only translates it into IPMininet objects.  Keep the link order in
the JSON in sync with the build order: IPMininet's SRv6 helpers use a node's
first interface as the outgoing device for an SRv6 route.

Verified against Ubuntu 26.04 / FRR 10.5.1 on 2026-11-24 by
``netlab/scripts/verify_p1.py``.
"""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path
from typing import Any

from ipmininet.iptopo import IPTopo
from ipmininet.srv6 import (
    LocalSIDTable,
    SRv6Encap,
    SRv6EndDX6Function,
    SRv6EndXFunction,
)

METADATA_PATH = Path(__file__).with_name("lab_basic.json")


def load_metadata(path: Path | str = METADATA_PATH) -> dict[str, Any]:
    """Return the shared topology metadata used by supervisor and backend."""
    with Path(path).open(encoding="utf-8") as fh:
        return json.load(fh)


def loopback_address(locator: str) -> str:
    """Derive the router loopback (first host address of the locator prefix)."""
    return f"{ipaddress.ip_network(locator)[1]}/64"


class LabBasicTopo(IPTopo):
    """IPMininet topology for the P1 vertical slice."""

    def __init__(self, metadata: dict[str, Any] | None = None, *args, **kwargs):
        # IPTopo.__init__ calls build() immediately, so set these first.
        self.metadata = metadata or load_metadata()
        self.interface_names: dict[str, tuple[str, str]] = {}
        self.link_nodes: dict[str, tuple[str, str]] = {}
        super().__init__(*args, **kwargs)

    def build(self, *args, **kwargs):
        locators = self.metadata.get("srv6", {}).get("locators", {})
        nodes: dict[str, Any] = {}

        for spec in self.metadata["nodes"]:
            node_id = spec["id"]
            if spec["kind"] == "router":
                lo = locators.get(node_id)
                if lo:
                    nodes[node_id] = self.addRouter(
                        node_id, lo_addresses=[loopback_address(lo)]
                    )
                else:
                    nodes[node_id] = self.addRouter(node_id)
            else:
                nodes[node_id] = self.addHost(node_id)

        # Do not reorder: the first interface of r1/r2/r4 is significant to
        # IPMininet's SRv6Encap/End.X/End.DX6 helpers.  Mininet assigns
        # `<node>-eth<N>` in link creation order, so record the names here.
        counts: dict[str, int] = {}
        for link in self.metadata["links"]:
            src, dst = link["src"], link["dst"]
            src_if = f"{src}-eth{counts.get(src, 0)}"
            dst_if = f"{dst}-eth{counts.get(dst, 0)}"
            counts[src] = counts.get(src, 0) + 1
            counts[dst] = counts.get(dst, 0) + 1
            self.interface_names[link["id"]] = (src_if, dst_if)
            self.link_nodes[link["id"]] = (src, dst)

            link_kwargs: dict[str, Any] = {}
            if link["id"] == "h1-r1":
                link_kwargs["bw"] = link["capacity_mbps"]
            self.addLink(nodes[src], nodes[dst], **link_kwargs)

        super().build(*args, **kwargs)

    def _interface_name(self, link_id: str, node_id: str) -> str:
        src, dst = self.link_nodes[link_id]
        src_if, dst_if = self.interface_names[link_id]
        if node_id == src:
            return src_if
        if node_id == dst:
            return dst_if
        raise KeyError(f"{node_id} is not an endpoint of {link_id}")

    def _link_between(self, a: str, b: str) -> str:
        for link_id, endpoints in self.link_nodes.items():
            if set(endpoints) == {a, b}:
                return link_id
        raise KeyError(f"no link between {a} and {b}")

    def post_build(self, net):
        policies = {p["id"]: p for p in self.metadata["srv6_policies"]}

        for behavior in self.metadata["srv6"]["behaviors"]:
            node_id = behavior["node"]
            target_id = behavior["target"]
            sid = behavior["sid"]
            link_id = self._link_between(node_id, target_id)
            target_ifname = self._interface_name(link_id, target_id)
            target_intf = net[target_id].intf(target_ifname)
            table = LocalSIDTable(net[node_id], matching=[behavior["locator"]])

            if behavior["behavior"] == "End.X":
                SRv6EndXFunction(
                    net=net,
                    node=net[node_id],
                    to=f"{sid}/128",
                    nexthop=target_intf,
                    table=table,
                )
            elif behavior["behavior"] == "End.DX6":
                SRv6EndDX6Function(
                    net=net,
                    node=net[node_id],
                    to=f"{sid}/128",
                    nexthop=target_intf,
                    table=table,
                )
            else:
                raise ValueError(f"unsupported SRv6 behavior: {behavior}")

        for policy in policies.values():
            if not policy.get("active", True):
                continue
            SRv6Encap(
                net=net,
                node=net[policy["encap_node"]],
                to=net[policy["dst"]],
                through=list(policy["segment_list"]),
                mode=SRv6Encap.ENCAP,
            )

        super().post_build(net)


def build_topo(metadata: dict[str, Any] | None = None) -> LabBasicTopo:
    return LabBasicTopo(metadata=metadata)
