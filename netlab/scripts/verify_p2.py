#!/usr/bin/env python3
r"""P2 self-check: DSCP classes, live apply, and the r3 backup path.

Checks, in one short-lived lab:

1. Three iperf3 UDP flows marked EF / AF41 / BE are classified by
   ``tc flower ip_tos`` into HTB 5:10 / 5:20 / 5:30 (all three class
   counters advance).
2. The active primary policy is observed as
   ``[fd00:2::100, fd00:4::100]`` at r1.
3. ``apply_config`` activates the backup policy atomically; r1 then shows
   ``[fd00:3::100, fd00:4::100]`` and the route leaves via r1-eth1 (toward r3).
4. Restoring the primary policy brings the original SID stack back.

Run (VM, root, no other lab/supervisor running):

    backend/.venv/bin/python netlab/scripts/stop_topology.py
    sudo aa-complain /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d
    sudo env PATH=/usr/lib/frr:$PATH \
      backend/.venv/bin/python netlab/scripts/verify_p2.py

Restore AppArmor afterwards:

    sudo aa-enforce /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d
"""

from __future__ import annotations

import copy
import os
import shutil
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from netlab.supervisor.lab import LabError, LabSession  # noqa: E402
from netlab.supervisor.parsing import parse_route_segments  # noqa: E402
from netlab.topologies.lab_basic import load_metadata  # noqa: E402

PRIMARY = ["fd00:2::100", "fd00:4::100"]
BACKUP = ["fd00:3::100", "fd00:4::100"]
CLASS_IDS = ("voice", "streaming", "bulk")


def route_get(session: LabSession) -> str:
    assert session.h2_ip is not None
    out, _, _ = session.run("r1", ["ip", "-6", "route", "get", session.h2_ip])
    return out


def route_segments(session: LabSession) -> list[str]:
    return parse_route_segments(route_get(session))


def r1_interface(session: LabSession, link_id: str) -> str:
    """Return r1's interface on a link (r1 is the src side in lab_basic)."""
    src_if, _ = session.interfaces[link_id]
    return src_if


def activate_only(policies: list[dict], policy_id: str) -> list[dict]:
    result = copy.deepcopy(policies)
    for policy in result:
        policy["active"] = policy["id"] == policy_id
    return result


def wait_for_classes(
    session: LabSession, timeout: float = 20.0
) -> dict[str, dict]:
    deadline = time.time() + timeout
    latest: dict[str, dict] = {}
    while time.time() < deadline:
        snapshot = session.collector.snapshot()
        latest = {item["class_id"]: item for item in snapshot["classes"]}
        if all(latest.get(class_id, {}).get("tx_mbps", 0) > 0 for class_id in CLASS_IDS):
            return latest
        time.sleep(1)
    return latest


def main() -> int:
    if os.geteuid() != 0:
        print("This check must run as root (Mininet/FRR/tc).", file=sys.stderr)
        return 2
    if shutil.which("ospf6d") is None:
        print(
            "ospf6d is not in PATH.  Run with:\n"
            "  sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python "
            "netlab/scripts/verify_p2.py",
            file=sys.stderr,
        )
        return 2
    if shutil.which("iperf3") is None:
        print("iperf3 is not installed.", file=sys.stderr)
        return 2

    metadata = load_metadata()
    print("Target: local Ubuntu VM, root, Mininet namespaces (no host routes).")
    print("Experiment: verify-p2")
    print("QoS: voice 5:10 (DSCP 46), streaming 5:20 (34), bulk 5:30 (0)")
    print("Policies: voice-primary [fd00:2::100, fd00:4::100], "
          "voice-backup [fd00:3::100, fd00:4::100]\n")

    session = LabSession(
        metadata=metadata, experiment_id="verify-p2", traffic=True
    )
    checks = {
        "classes": False,
        "primary": False,
        "backup": False,
        "restore": False,
    }
    try:
        session.start()

        print("=== 1) DSCP -> HTB class ===")
        stats = wait_for_classes(session)
        for class_id in CLASS_IDS:
            item = stats.get(class_id, {})
            print(
                f"  {class_id:9s} tx={item.get('tx_mbps', 0):7.2f} Mbps "
                f"drops={item.get('drops', 0)} "
                f"backlog={item.get('backlog_bytes', 0)} B"
            )
        checks["classes"] = all(
            stats.get(class_id, {}).get("tx_mbps", 0) > 0
            for class_id in CLASS_IDS
        )

        print("=== 2) primary observed route ===")
        primary_route = route_get(session)
        primary_segments = parse_route_segments(primary_route)
        primary_dev = r1_interface(session, "r1-r2")
        print(f"  r1: encap segs {primary_segments} via {primary_dev}")
        checks["primary"] = (
            primary_segments == PRIMARY and f"dev {primary_dev}" in primary_route
        )

        print("=== 3) apply backup policy (live) ===")
        policies = activate_only(metadata["srv6_policies"], "voice-backup")
        session.apply_config(
            copy.deepcopy(metadata["qos_classes"]), policies, revision=1
        )
        time.sleep(2)
        backup_route = route_get(session)
        backup_segments = parse_route_segments(backup_route)
        backup_dev = r1_interface(session, "r1-r3")
        print(f"  r1: encap segs {backup_segments} via {backup_dev}")
        checks["backup"] = (
            backup_segments == BACKUP and f"dev {backup_dev}" in backup_route
        )

        snapshot = session.collector.snapshot()
        path = next(
            item for item in snapshot["paths"] if item["policy_id"] == "voice-backup"
        )
        print(
            f"  collector: status={path['status']} "
            f"latency={path['latency_ms']} ms"
        )
        checks["backup"] = checks["backup"] and path["status"] == "ok"

        print("=== 4) restore primary ===")
        policies = activate_only(metadata["srv6_policies"], "voice-primary")
        session.apply_config(
            copy.deepcopy(metadata["qos_classes"]), policies, revision=2
        )
        time.sleep(2)
        restored_route = route_get(session)
        restored = parse_route_segments(restored_route)
        print(f"  r1: encap segs {restored} via {primary_dev}")
        checks["restore"] = (
            restored == PRIMARY and f"dev {primary_dev}" in restored_route
        )
    except LabError as exc:
        print(f"\nFAILED: {exc.code}: {exc.message}", file=sys.stderr)
    finally:
        print("\n=== stopping experiment (namespaces, FRR, links) ===")
        try:
            session.stop()
        except Exception as exc:  # noqa: BLE001 - never hide the result
            print(f"cleanup warning: {exc}", file=sys.stderr)

    print(
        "\nRESULT: "
        + " ".join(f"{name}={'PASS' if ok else 'FAIL'}" for name, ok in checks.items())
    )
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
