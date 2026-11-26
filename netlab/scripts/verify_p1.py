#!/usr/bin/env python3
r"""P1 vertical-slice self-check: OSPFv3 + one SRv6 policy + one HTB class.

Topology (IPv6 only):

    h1 -- r1 -- r2 -- r4 -- h2
           \    /
            r3

- OSPFv3 provides reachability between the routers.
- r1 steers h2-bound traffic through a two-SID SRv6 policy:
  [r2-SID (End.X), r4-SID (End.DX6)].
- h1's access link (h1-eth0) gets an HTB tree with voice/streaming/bulk
  leaf classes.  UDP/5004 is classified as voice (class 5:10).
- iperf3 verifies that the SRv6 path carries traffic, and `tc -s class`
  verifies that the voice class saw the packets.

This script is intentionally a *check*, not the platform supervisor: it uses
fixed commands, no user input, and tears the network down afterwards.

Prerequisites (VM, root):

    sudo apt install -y frr frr-pythontools apparmor-utils
    sudo usermod -a -G frr,frrvty root
    # Ubuntu 26.04 FRR AppArmor profiles deny IPMininet's /tmp configs/pids.
    # For the lab VM, put the two OSPF daemons in complain mode:
    sudo aa-complain /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d

Run:

    sudo env PATH=/usr/lib/frr:$PATH \
      backend/.venv/bin/python netlab/scripts/verify_p1.py

Restore AppArmor enforcement when done:

    sudo aa-enforce /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import time

from ipmininet.ipnet import IPNet
from ipmininet.iptopo import IPTopo
from ipmininet.srv6 import (
    LocalSIDTable,
    SRv6Encap,
    SRv6EndDX6Function,
    SRv6EndXFunction,
)
from mininet.log import setLogLevel


class P1Topo(IPTopo):
    """Four routers, two hosts, one SRv6 SID per transit router."""

    def build(self, *args, **kwargs):
        h1 = self.addHost("h1")
        h2 = self.addHost("h2")
        r1 = self.addRouter("r1")
        r2 = self.addRouter("r2", lo_addresses=["fd00:2::1/64"])
        r3 = self.addRouter("r3")
        r4 = self.addRouter("r4", lo_addresses=["fd00:4::1/64"])

        # Link order matters: IPMininet's SRv6 helpers use a node's first
        # real interface as the outgoing device for an SRv6 route.
        #   r4-eth0 -> h2   (End.DX6 dev)
        #   r2-eth0 -> r4   (End.X dev)
        #   r1-eth0 -> r2   (SRv6Encap dev)
        #   h1-eth0 -> r1   (HTB access link)
        self.addLink(r4, h2)
        self.addLink(r2, r4)
        self.addLink(r1, r2)
        self.addLink(h1, r1, bw=10)
        self.addLink(r1, r3)
        self.addLink(r3, r4)
        super().build(*args, **kwargs)

    def post_build(self, net):
        r2, r4 = net["r2"], net["r4"]

        # r4: pop the last SID and deliver the inner packet to h2.
        SRv6EndDX6Function(
            net=net,
            node=r4,
            to="fd00:4::100/128",
            nexthop=net["h2"].intf("h2-eth0"),
            table=LocalSIDTable(r4, matching=["fd00:4::/64"]),
        )

        # r2: forward to r4 using the next segment.
        SRv6EndXFunction(
            net=net,
            node=r2,
            to="fd00:2::100/128",
            nexthop=r4.intf("r4-eth1"),
            table=LocalSIDTable(r2, matching=["fd00:2::/64"]),
        )

        # r1: steer h2-bound traffic through the two SIDs.
        SRv6Encap(
            net=net,
            node=net["r1"],
            to=net["h2"],
            through=["fd00:2::100", "fd00:4::100"],
            mode=SRv6Encap.ENCAP,
        )
        super().post_build(net)


def run(node, args: list[str]) -> str:
    """Run a fixed argument list on a node and return stdout."""
    out, err, code = node.pexec(args)
    if code != 0:
        print(f"[{node.name}] failed ({code}): {' '.join(args)}\n{err}")
    return out


def tc_cmd(node, args: list[str]) -> tuple[str, str, int]:
    out, err, code = node.pexec(args)
    if code != 0:
        print(f"[{node.name}] tc failed ({code}): {' '.join(args)}\n{err}")
    return out, err, code


def add_qos(net: IPNet) -> None:
    """Add three HTB leaf classes under Mininet's root class 5:1."""
    h1 = net["h1"]
    commands = [
        ["tc", "class", "add", "dev", "h1-eth0", "parent", "5:1",
         "classid", "5:10", "htb", "rate", "2mbit", "ceil", "10mbit", "prio", "1"],
        ["tc", "class", "add", "dev", "h1-eth0", "parent", "5:1",
         "classid", "5:20", "htb", "rate", "3mbit", "ceil", "10mbit", "prio", "2"],
        ["tc", "class", "add", "dev", "h1-eth0", "parent", "5:1",
         "classid", "5:30", "htb", "rate", "5mbit", "ceil", "10mbit", "prio", "3"],
        ["tc", "qdisc", "add", "dev", "h1-eth0", "parent", "5:10",
         "handle", "10:", "fq_codel"],
        ["tc", "qdisc", "add", "dev", "h1-eth0", "parent", "5:20",
         "handle", "20:", "fq_codel"],
        ["tc", "qdisc", "add", "dev", "h1-eth0", "parent", "5:30",
         "handle", "30:", "fq_codel"],
        # IPv6 UDP/5004 -> voice.  At h1's egress the packet is still plain
        # IPv6; SRv6 encapsulation happens later on r1.
        ["tc", "filter", "add", "dev", "h1-eth0", "protocol", "ipv6",
         "parent", "5:", "prio", "1", "flower", "ip_proto", "udp",
         "dst_port", "5004", "flowid", "5:10"],
    ]
    for args in commands:
        tc_cmd(h1, args)


def wait_ping(node, dst: str, timeout: float = 40.0) -> bool:
    """Wait for OSPFv3 convergence by retrying a one-packet ping."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, _, code = node.pexec(["ping", "-6", "-c", "1", "-W", "1", dst])
        if code == 0:
            return True
        time.sleep(1)
    return False


def voice_bytes(stats: str) -> int:
    match = re.search(r"class htb 5:10 .*?\n Sent (\d+) bytes", stats, re.S)
    return int(match.group(1)) if match else 0


def main() -> int:
    if os.geteuid() != 0:
        print("This check must run as root (Mininet/FRR/tc).", file=sys.stderr)
        return 2
    if shutil.which("ospf6d") is None:
        print(
            "ospf6d is not in PATH.  Run with:\n"
            "  sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python "
            "netlab/scripts/verify_p1.py",
            file=sys.stderr,
        )
        return 2
    if shutil.which("iperf3") is None:
        print("iperf3 is not installed.", file=sys.stderr)
        return 2

    print("Target: local Ubuntu VM, root, Mininet namespaces (no host routes).")
    print("Experiment: verify-p1")
    print("Nodes: r1 r2 r3 r4 h1 h2")
    print("SRv6 SIDs: fd00:2::100 (r2, End.X), fd00:4::100 (r4, End.DX6)")
    print("QoS: h1-eth0 HTB 5:10/5:20/5:30; UDP/5004 -> 5:10\n")

    setLogLevel("warning")
    net = IPNet(topo=P1Topo(), use_v4=False, use_v6=True)
    try:
        net.start()
        h1, h2, r1, r2, r4 = (net[name] for name in ("h1", "h2", "r1", "r2", "r4"))
        h2_ip = h2.intf("h2-eth0").ip6
        print(f"h2 IPv6: {h2_ip}")

        add_qos(net)

        print("\n=== waiting for OSPFv3 + SRv6 path ===")
        srv6_ok = wait_ping(h1, h2_ip)
        print(f"h1 -> h2 ping: {'OK' if srv6_ok else 'FAILED'}")
        if not srv6_ok:
            print(
                "Hint: check `sudo aa-status | grep ospf6d`, FRR PATH, and "
                "`r1 vtysh -c 'show ipv6 ospf6 neighbor'`."
            )

        print("\n[r1] route to h2:")
        print(run(r1, ["ip", "-6", "route", "get", h2_ip]).rstrip())
        print("\n[r1] SRv6 route:")
        routes = run(r1, ["ip", "-6", "route", "show"])
        print(
            "\n".join(
                line for line in routes.splitlines() if "encap seg6" in line
            ).rstrip()
        )
        print("\n[r2] local SID table:")
        print(run(r2, ["ip", "-6", "rule", "list"]).rstrip())
        print(run(r2, ["ip", "-6", "route", "show", "table", "1"]).rstrip())
        print("\n[r4] local SID table:")
        print(run(r4, ["ip", "-6", "rule", "list"]).rstrip())
        print(run(r4, ["ip", "-6", "route", "show", "table", "1"]).rstrip())

        print("\n=== QoS: UDP/5004 -> class 5:10 ===")
        server = h2.popen(["iperf3", "-s", "-6", "-p", "5004", "--one-off"])
        time.sleep(1.0)
        # -l 1000 keeps the SRH-encapsulated packet below the 1500-byte MTU.
        iperf_out = run(
            h1,
            [
                "iperf3", "-c", h2_ip, "-6", "-u", "-b", "20M",
                "-t", "3", "-p", "5004", "-l", "1000",
            ],
        )
        print(iperf_out)
        time.sleep(0.5)
        try:
            server.wait(timeout=10)
        except Exception:
            server.terminate()

        stats = run(h1, ["tc", "-s", "class", "show", "dev", "h1-eth0"])
        print("\n[h1] tc class stats:")
        print(stats.rstrip())

        sent = voice_bytes(stats)
        receiver = next(
            (line for line in iperf_out.splitlines() if "receiver" in line), ""
        )
        data_ok = "receiver" in iperf_out and " 0.00 Bytes" not in receiver
        qos_ok = sent > 0
        print(f"\nvoice class 5:10 bytes: {sent}")
        print(f"receiver line: {receiver.strip()}")
        print(
            f"\nRESULT: srv6={'PASS' if srv6_ok else 'FAIL'} "
            f"qos={'PASS' if qos_ok else 'FAIL'} "
            f"data={'PASS' if data_ok else 'FAIL'}"
        )
        return 0 if (srv6_ok and qos_ok and data_ok) else 1
    finally:
        print("\n=== stopping experiment (namespaces, FRR, links) ===")
        try:
            net.stop()
        except Exception as exc:  # noqa: BLE001 - never hide the test result
            print(f"cleanup warning: {exc}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
