#!/usr/bin/env python3
"""Synthetic supervisor for frontend/backend development without root.

It speaks the same JSON Lines protocol as `run_topology.py` but never touches
Mininet.  Use it when the VM cannot (or should not) start namespaces:

    backend/.venv/bin/python netlab/scripts/mock_supervisor.py

Then start the backend and POST /api/v1/experiments/{id}/start as usual.
The generated telemetry is deterministic enough to develop the UI against.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import copy
import json
import math
import os
import signal
import time
from collections import deque
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOCKET = PROJECT_ROOT / "data" / "supervisor.sock"
DEFAULT_TOPOLOGY = PROJECT_ROOT / "netlab" / "topologies" / "lab_basic.json"

COMMANDS = {
    "status",
    "topology",
    "snapshot",
    "start",
    "stop",
    "apply",
    "shutdown",
}


class MockState:
    def __init__(self, metadata: dict[str, Any], experiment_id: str):
        self.metadata = metadata
        self.experiment_id = experiment_id
        self.running = False
        self.started_at = 0.0
        self.revision = 0
        self.classes: list[dict[str, Any]] = copy.deepcopy(
            metadata.get("qos_classes", [])
        )
        self.policies: list[dict[str, Any]] = copy.deepcopy(
            metadata.get("srv6_policies", [])
        )
        self.events: deque[dict[str, Any]] = deque(maxlen=50)
        self.event_seq = 0
        self.congestion_sent = False
        self.error_sent = False

    def emit(self, type_: str, severity: str, entity: str, message: str) -> None:
        self.event_seq += 1
        self.events.append(
            {
                "id": f"ev-mock-{self.event_seq}",
                "ts": int(time.time() * 1000),
                "type": type_,
                "severity": severity,
                "entity": entity,
                "message": message,
            }
        )

    def start(self, experiment_id: str | None = None) -> dict[str, Any]:
        if experiment_id:
            self.experiment_id = experiment_id
        if not self.running:
            self.running = True
            self.started_at = time.time()
            self.congestion_sent = False
            self.error_sent = False
            self.emit(
                "experiment_started", "info", self.experiment_id,
                "mock lab started (no Mininet)",
            )
        return self.status()

    def stop(self) -> dict[str, Any]:
        if self.running:
            self.running = False
            self.emit(
                "experiment_stopped", "info", self.experiment_id,
                "mock lab stopped",
            )
        return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "experiment_id": self.experiment_id if self.running else None,
            "uptime_s": round(time.time() - self.started_at, 1)
            if self.running
            else 0,
            "error": None,
            "traffic": self.running,
        }

    def apply(self, params: dict[str, Any]) -> dict[str, Any]:
        classes = params.get("qos_classes")
        policies = params.get("srv6_policies")
        if not isinstance(classes, list) or not isinstance(policies, list):
            raise ValueError("apply requires qos_classes and srv6_policies")
        self.classes = copy.deepcopy(classes)
        self.policies = copy.deepcopy(policies)
        self.revision = int(params.get("revision") or 0)
        self.emit(
            "policy_changed", "info", "mock",
            f"configuration applied (revision {self.revision})",
        )
        return {
            "revision": self.revision,
            "applied": True,
            "running": self.running,
            "changed": True,
        }

    def topology(self) -> dict[str, Any]:
        return {
            "id": self.metadata["id"],
            "name": self.metadata["name"],
            "nodes": self.metadata["nodes"],
            "links": self.metadata["links"],
            "qos_classes": self.classes,
            "srv6_policies": self.policies,
            "qos_attachment": self.metadata.get("qos_attachment"),
            "traffic": self.metadata.get("traffic"),
            "revision": self.revision,
        }

    def snapshot(self) -> dict[str, Any] | None:
        if not self.running:
            return None
        now = time.time()
        elapsed = now - self.started_at
        ts = int(now * 1000)

        flows = (self.metadata.get("traffic") or {}).get("flows", [])
        total_offered = sum(float(flow.get("mbps", 0)) for flow in flows)
        active = {"h1-r1", "r1-r2", "r2-r4", "r4-h2"}

        links = []
        for spec in self.metadata["links"]:
            link_id = spec["id"]
            if link_id == "h1-r1":
                load = min(
                    spec["capacity_mbps"],
                    total_offered + 0.6 * math.sin(elapsed / 3.0),
                )
            elif link_id in active:
                load = min(
                    spec["capacity_mbps"],
                    total_offered * 0.4 + 0.3 * math.sin(elapsed / 3.0),
                )
            else:
                load = 0.15 + 0.05 * math.cos(elapsed / 5.0)
            capacity = spec["capacity_mbps"]
            tx = round(max(0.0, load), 2)
            rx = round(max(0.0, load * 0.985), 2)
            links.append(
                {
                    "link_id": link_id,
                    "rx_mbps": rx,
                    "tx_mbps": tx,
                    "utilization": round(min(max(tx, rx) / capacity, 1.0), 4),
                    "errors": 0,
                }
            )

        classes = []
        for index, qos in enumerate(self.classes):
            rate = float(qos["queue"].get("rate_mbps") or 0)
            wobble = 0.35 * math.sin(elapsed / (2.0 + index) + index)
            tx = round(max(0.0, min(rate, rate + wobble)), 2)
            drops = int(max(0.0, elapsed - 6) * (index + 1) * 2)
            classes.append(
                {
                    "link_id": self.metadata["qos_attachment"]["link_id"],
                    "class_id": qos["id"],
                    "tx_mbps": tx,
                    "packets": int(elapsed * (500 + index * 120)),
                    "drops": drops,
                    "overlimits": drops // 2,
                    "backlog_bytes": int(max(0, 900 * math.sin(elapsed + index)) + index * 1200),
                }
            )

        policies = []
        for index, policy in enumerate(self.policies):
            active_policy = bool(policy.get("active", True))
            policies.append(
                {
                    "policy_id": policy["id"],
                    "latency_ms": round(0.12 + 0.02 * math.sin(elapsed + index), 3)
                    if active_policy
                    else None,
                    "jitter_ms": 0.01 if active_policy else None,
                    "loss_pct": 0.0 if active_policy else None,
                    "observed_segments": policy["segment_list"]
                    if active_policy
                    else None,
                    "status": "ok" if active_policy else "unknown",
                }
            )

        if elapsed > 5 and not self.congestion_sent:
            self.congestion_sent = True
            self.emit(
                "congestion", "warning", "h1-r1",
                "link h1-r1 utilization 80% ≥ 80% (mock)",
            )
        if elapsed > 20 and not self.error_sent:
            self.error_sent = True
            self.emit(
                "collector_error", "warning", "mock",
                "sample collector degradation (mock)",
            )

        events = list(self.events)
        self.events.clear()
        return {
            "experiment_id": self.experiment_id,
            "ts": ts,
            "links": links,
            "classes": classes,
            "paths": policies,
            "events": events,
        }


class MockServer:
    def __init__(self, state: MockState, socket_path: Path):
        self.state = state
        self.socket_path = socket_path
        self.stop_event = asyncio.Event()

    async def serve(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            self.socket_path.unlink()
        server = await asyncio.start_unix_server(
            self._handle, path=str(self.socket_path)
        )
        os.chmod(self.socket_path, 0o660)
        print(f"mock supervisor listening on {self.socket_path}")
        try:
            async with server:
                await self.stop_event.wait()
        finally:
            server.close()
            await server.wait_closed()
            with contextlib.suppress(FileNotFoundError):
                self.socket_path.unlink()

    async def _handle(self, reader: asyncio.StreamReader, writer) -> None:
        try:
            while line := await reader.readline():
                try:
                    request = json.loads(line)
                except json.JSONDecodeError:
                    response = _err(None, "BAD_JSON", "invalid JSON")
                else:
                    response = await self._dispatch(request)
                writer.write(json.dumps(response).encode() + b"\n")
                await writer.drain()
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()
                await writer.wait_closed()

    async def _dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        request_id = request.get("id")
        cmd = request.get("cmd")
        if cmd not in COMMANDS:
            return _err(request_id, "BAD_COMMAND", f"unknown command: {cmd}")
        state = self.state
        if cmd == "status":
            return {"id": request_id, "ok": True, "result": state.status()}
        if cmd == "topology":
            return {"id": request_id, "ok": True, "result": state.topology()}
        if cmd == "snapshot":
            return {"id": request_id, "ok": True, "result": state.snapshot()}
        if cmd == "start":
            params = request.get("params") or {}
            return {
                "id": request_id,
                "ok": True,
                "result": state.start(params.get("experiment_id")),
            }
        if cmd == "stop":
            return {"id": request_id, "ok": True, "result": state.stop()}
        if cmd == "apply":
            try:
                result = state.apply(request.get("params") or {})
            except (TypeError, ValueError) as exc:
                return _err(request_id, "INVALID_CONFIG", str(exc))
            return {"id": request_id, "ok": True, "result": result}
        asyncio.get_running_loop().call_later(0.2, self.stop_event.set)
        return {"id": request_id, "ok": True, "result": {"stopping": True}}


def _err(request_id: Any, code: str, message: str) -> dict[str, Any]:
    return {
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topology", default=str(DEFAULT_TOPOLOGY))
    parser.add_argument("--experiment", default="exp-lab-basic")
    parser.add_argument(
        "--socket",
        default=os.environ.get("MINIVISUAL_SOCKET", str(DEFAULT_SOCKET)),
    )
    parser.add_argument("--no-autostart", action="store_true")
    args = parser.parse_args(argv)

    metadata = json.loads(Path(args.topology).read_text(encoding="utf-8"))
    state = MockState(metadata, args.experiment)
    if not args.no_autostart:
        state.start()
    server = MockServer(state, Path(args.socket))

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, server.stop_event.set)
        await server.serve()

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(runner())
    print("mock supervisor stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
