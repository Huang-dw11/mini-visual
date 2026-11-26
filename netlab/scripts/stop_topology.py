#!/usr/bin/env python3
"""Ask the lab supervisor to stop the experiment and exit.

This does not run `mn -c` or delete namespaces itself: the supervisor owns the
IPNet and performs the cleanup.  It prints the running experiment first so the
operator can confirm the target before teardown.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOCKET = PROJECT_ROOT / "data" / "supervisor.sock"


def request(sock_path: Path, cmd: str, params: dict | None = None) -> dict:
    payload = json.dumps(
        {"id": str(uuid.uuid4()), "cmd": cmd, "params": params or {}}
    ).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(10)
        sock.connect(str(sock_path))
        sock.sendall(payload)
        chunks = []
        while not chunks or not chunks[-1].endswith(b"\n"):
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    return json.loads(b"".join(chunks).decode())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--socket",
        default=os.environ.get("MINIVISUAL_SOCKET", str(DEFAULT_SOCKET)),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sock_path = Path(args.socket)
    if not sock_path.exists():
        print(f"No supervisor socket at {sock_path}; nothing to stop.")
        return 0

    try:
        status = request(sock_path, "status")
    except (OSError, ValueError) as exc:
        print(f"Cannot talk to supervisor at {sock_path}: {exc}", file=sys.stderr)
        return 1
    if status.get("ok"):
        result = status.get("result") or {}
        print(
            "Supervisor status: "
            f"running={result.get('running')} "
            f"experiment={result.get('experiment_id')} "
            f"uptime_s={result.get('uptime_s')}"
        )
    else:
        print(f"Status failed: {status.get('error')}", file=sys.stderr)

    print("Requesting shutdown (the supervisor will net.stop() and clean up).")
    try:
        response = request(sock_path, "shutdown")
    except (OSError, ValueError) as exc:
        print(f"Shutdown request failed: {exc}", file=sys.stderr)
        return 1
    if not response.get("ok"):
        print(f"Shutdown failed: {response.get('error')}", file=sys.stderr)
        return 1
    print("Shutdown accepted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
