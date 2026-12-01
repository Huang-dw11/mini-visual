#!/usr/bin/env python3
"""Start the P1 lab supervisor (root) and keep it running.

The supervisor owns the IPNet, configures HTB/SRv6, waits for OSPFv3, starts
the demo iperf3 flow, and serves 1 Hz snapshots over a UNIX socket so the
non-root FastAPI backend can consume them.

Run (VM, root):

    sudo env PATH=/usr/lib/frr:$PATH \
      backend/.venv/bin/python netlab/scripts/run_topology.py

Stop:

    backend/.venv/bin/python netlab/scripts/stop_topology.py

Prerequisites (see docs/DEVELOPMENT.md §3.1): FRR daemons on PATH, root in
frr/frrvty, and ospfd/ospf6d in AppArmor complain mode on Ubuntu 26.04.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import shutil
import signal
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_SOCKET = PROJECT_ROOT / "data" / "supervisor.sock"
DEFAULT_TOPOLOGY = PROJECT_ROOT / "netlab" / "topologies" / "lab_basic.json"


def resolve_topology(value: str) -> Path:
    path = Path(value)
    if path.is_file():
        return path
    candidate = PROJECT_ROOT / "netlab" / "topologies" / f"{value}.json"
    if candidate.is_file():
        return candidate
    raise SystemExit(f"topology metadata not found: {value}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topology", default=str(DEFAULT_TOPOLOGY))
    parser.add_argument("--experiment", default="exp-lab-basic")
    parser.add_argument(
        "--socket",
        default=os.environ.get("MINIVISUAL_SOCKET", str(DEFAULT_SOCKET)),
    )
    parser.add_argument("--hz", type=float, default=1.0)
    parser.add_argument("--no-traffic", action="store_true", help="do not start iperf3")
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="serve the socket but wait for POST /experiments/{id}/start",
    )
    parser.add_argument("--log-level", default="info")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if os.geteuid() != 0:
        print("This supervisor must run as root (Mininet/FRR/tc).", file=sys.stderr)
        return 2
    if shutil.which("ospf6d") is None:
        print(
            "ospf6d is not in PATH. Run with:\n"
            "  sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python "
            "netlab/scripts/run_topology.py",
            file=sys.stderr,
        )
        return 2

    from netlab.supervisor.lab import LabSession
    from netlab.supervisor.server import SupervisorServer
    from netlab.topologies.lab_basic import load_metadata

    metadata_path = resolve_topology(args.topology)
    metadata = load_metadata(metadata_path)

    print("Target: local Ubuntu VM, root, Mininet namespaces.")
    print("This supervisor does not modify host routes or host interfaces.")
    print(f"Experiment: {args.experiment}")
    print(f"Topology: {metadata['id']} — {metadata['name']}")
    print("Nodes: " + " ".join(n["id"] for n in metadata["nodes"]))
    print("Links: " + " ".join(link["id"] for link in metadata["links"]))
    for policy in metadata["srv6_policies"]:
        print(f"Policy {policy['id']}: {' → '.join(policy['segment_list'])}")
    print(f"Socket: {args.socket}")
    print(f"Autostart: {not args.no_autostart}\n")

    session = LabSession(
        metadata=metadata,
        experiment_id=args.experiment,
        traffic=not args.no_traffic,
    )
    server = SupervisorServer(
        session=session,
        socket_path=Path(args.socket),
        telemetry_hz=args.hz,
        autostart=not args.no_autostart,
    )

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, server.stop_event.set)
        await server.serve()

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(runner())
    print("Supervisor stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
