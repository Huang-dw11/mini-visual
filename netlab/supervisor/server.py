"""UNIX-socket supervisor server.

Wire protocol: JSON Lines.  See docs/ARCHITECTURE.md §4.3.  The server only
accepts the commands listed there; it never accepts shell strings or device
names from the client.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import stat
from pathlib import Path
from typing import Any

from netlab.supervisor.lab import LabError, LabSession

log = logging.getLogger("mini-visual.supervisor")

COMMANDS = {
    "status",
    "topology",
    "snapshot",
    "start",
    "stop",
    "apply",
    "shutdown",
}


class SupervisorServer:
    def __init__(
        self,
        session: LabSession,
        socket_path: Path,
        telemetry_hz: float = 1.0,
        autostart: bool = True,
    ):
        self.session = session
        self.socket_path = Path(socket_path)
        self.period = 1.0 / max(telemetry_hz, 0.2)
        self.autostart = autostart

        self.stop_event = asyncio.Event()
        self._latest: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self._collector_task: asyncio.Task | None = None

    # ------------------------------------------------------------------

    async def serve(self) -> None:
        self._prepare_socket_path()
        server = await asyncio.start_unix_server(
            self._handle_client, path=str(self.socket_path), limit=1 << 20
        )
        self._restrict_socket()
        log.info("listening on %s", self.socket_path)

        if self.autostart:
            try:
                await self._start_experiment(self.session.experiment_id)
            except Exception as exc:  # noqa: BLE001 - keep serving for retries
                log.error("autostart failed: %s", exc)

        try:
            async with server:
                await self.stop_event.wait()
        finally:
            server.close()
            await server.wait_closed()
            await self._shutdown()
            with contextlib.suppress(FileNotFoundError):
                self.socket_path.unlink()

    async def request_shutdown(self) -> None:
        # Let the current response drain before the socket closes.
        asyncio.get_running_loop().call_later(0.2, self.stop_event.set)

    # ------------------------------------------------------------------

    def _prepare_socket_path(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            mode = self.socket_path.stat().st_mode
            if not stat.S_ISSOCK(mode):
                raise RuntimeError(
                    f"{self.socket_path} exists and is not a socket; refusing to remove it"
                )
            self.socket_path.unlink()

    def _restrict_socket(self) -> None:
        os.chmod(self.socket_path, 0o660)
        uid = os.environ.get("SUDO_UID")
        gid = os.environ.get("SUDO_GID")
        if uid and gid:
            with contextlib.suppress(OSError):
                os.chown(self.socket_path, int(uid), int(gid))

    # ------------------------------------------------------------------

    async def _handle_client(self, reader: asyncio.StreamReader, writer) -> None:
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    request = json.loads(line)
                except json.JSONDecodeError:
                    response = {
                        "id": None,
                        "ok": False,
                        "error": {"code": "BAD_JSON", "message": "invalid JSON"},
                    }
                else:
                    response = await self._dispatch(request)
                writer.write(
                    json.dumps(response, ensure_ascii=False).encode() + b"\n"
                )
                await writer.drain()
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()
                await writer.wait_closed()

    async def _dispatch(self, request: Any) -> dict[str, Any]:
        request_id = request.get("id") if isinstance(request, dict) else None
        if not isinstance(request, dict):
            return _error(request_id, "BAD_REQUEST", "request must be an object")
        cmd = request.get("cmd")
        params = request.get("params") or {}
        if cmd not in COMMANDS:
            return _error(request_id, "BAD_COMMAND", f"unknown command: {cmd}")

        try:
            result = await self._execute(cmd, params)
            return {"id": request_id, "ok": True, "result": result}
        except LabError as exc:
            return _error(request_id, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - report, never crash the server
            log.exception("command %s failed", cmd)
            return _error(request_id, "INTERNAL", str(exc))

    async def _execute(self, cmd: str, params: dict[str, Any]) -> Any:
        if cmd == "status":
            return self.session.status()
        if cmd == "topology":
            return self.session.topology()
        if cmd == "snapshot":
            return self._latest
        if cmd == "start":
            return await self._start_experiment(
                str(params.get("experiment_id") or self.session.experiment_id)
            )
        if cmd == "stop":
            return await self._stop_experiment()
        if cmd == "apply":
            return await self._apply_config(params)
        if cmd == "shutdown":
            await self.request_shutdown()
            return {"stopping": True}
        raise LabError("BAD_COMMAND", f"unknown command: {cmd}")

    async def _start_experiment(self, experiment_id: str) -> dict[str, Any]:
        async with self._lock:
            if self.session.net is not None:
                if self.session.experiment_id != experiment_id:
                    raise LabError(
                        "EXPERIMENT_RUNNING",
                        f"{self.session.experiment_id} is already running",
                    )
                return self.session.status()
            self.session.experiment_id = experiment_id
            status = await asyncio.to_thread(self.session.start)
            self._latest = None
            self._collector_task = asyncio.create_task(self._collect_loop())
            return status

    async def _stop_experiment(self) -> dict[str, Any]:
        async with self._lock:
            await self._cancel_collector()
            status = await asyncio.to_thread(self.session.stop)
            self._latest = None
            return status

    async def _apply_config(self, params: dict[str, Any]) -> dict[str, Any]:
        if "qos_classes" not in params or "srv6_policies" not in params:
            raise LabError(
                "BAD_REQUEST",
                "apply requires qos_classes and srv6_policies",
            )
        async with self._lock:
            return await asyncio.to_thread(
                self.session.apply_config,
                params.get("qos_classes", []),
                params.get("srv6_policies", []),
                int(params.get("revision") or 0),
            )

    async def _collect_loop(self) -> None:
        while True:
            try:
                self._latest = await asyncio.to_thread(
                    self.session.collector.snapshot
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.exception("collector failed")
                self.session.emit_event(
                    "collector_error", "warning", "collector", str(exc)
                )
            await asyncio.sleep(self.period)

    async def _cancel_collector(self) -> None:
        task, self._collector_task = self._collector_task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task

    async def _shutdown(self) -> None:
        async with self._lock:
            await self._cancel_collector()
            try:
                await asyncio.to_thread(self.session.stop)
            except Exception as exc:  # noqa: BLE001
                log.error("shutdown cleanup failed: %s", exc)


def _error(request_id: Any, code: str, message: str) -> dict[str, Any]:
    return {
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }
