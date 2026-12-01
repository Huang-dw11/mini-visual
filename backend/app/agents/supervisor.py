from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.models.experiment import SupervisorStatus
from app.models.telemetry import TelemetrySnapshot


class SupervisorError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class SupervisorClient:
    """JSON Lines client for the root supervisor's UNIX socket."""

    def __init__(
        self,
        socket_path: Path,
        timeout: float = 3.0,
        start_timeout: float = 120.0,
    ):
        self.socket_path = Path(socket_path)
        self.timeout = timeout
        self.start_timeout = start_timeout

    async def request(
        self,
        cmd: str,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        timeout = self.timeout if timeout is None else timeout
        payload = json.dumps(
            {"id": str(uuid.uuid4()), "cmd": cmd, "params": params or {}},
            ensure_ascii=False,
        ).encode() + b"\n"

        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(self.socket_path), timeout
            )
            writer.write(payload)
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), timeout)
        except FileNotFoundError as exc:
            raise SupervisorError(
                "SUPERVISOR_OFFLINE",
                f"supervisor socket not found: {self.socket_path}",
            ) from exc
        except TimeoutError as exc:
            raise SupervisorError(
                "SUPERVISOR_TIMEOUT",
                f"supervisor did not answer {cmd!r} within {timeout:.0f}s",
            ) from exc
        except (ConnectionRefusedError, ConnectionError, OSError) as exc:
            raise SupervisorError(
                "SUPERVISOR_OFFLINE",
                f"cannot connect to supervisor: {exc}",
            ) from exc
        finally:
            if writer is not None:
                with contextlib.suppress(Exception):
                    writer.close()
                    await writer.wait_closed()

        if not line:
            raise SupervisorError("SUPERVISOR_EOF", "supervisor closed the connection")
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SupervisorError(
                "SUPERVISOR_BAD_RESPONSE", "supervisor returned invalid JSON"
            ) from exc
        if not response.get("ok"):
            error = response.get("error") or {}
            raise SupervisorError(
                error.get("code", "SUPERVISOR_ERROR"),
                error.get("message", "supervisor request failed"),
            )
        return response.get("result")

    async def status(self) -> SupervisorStatus:
        result = await self.request("status")
        status = SupervisorStatus(**result)
        status.available = True
        return status

    async def try_status(self) -> SupervisorStatus:
        try:
            return await self.status()
        except SupervisorError as exc:
            return SupervisorStatus(
                available=False,
                error=f"{exc.code}: {exc.message}",
            )

    async def topology(self) -> dict[str, Any]:
        return await self.request("topology")

    async def snapshot(self) -> TelemetrySnapshot | None:
        result = await self.request("snapshot")
        if result is None:
            return None
        try:
            return TelemetrySnapshot(**result)
        except ValidationError as exc:
            raise SupervisorError(
                "SUPERVISOR_BAD_RESPONSE", f"invalid snapshot: {exc}"
            ) from exc

    async def apply_config(
        self, config: dict[str, Any], timeout: float = 30.0
    ) -> dict[str, Any]:
        """Push QoS classes + SRv6 policies to the supervisor."""
        params = {
            "revision": int(config.get("revision", 0)),
            "qos_classes": config.get("qos_classes", []),
            "srv6_policies": config.get("srv6_policies", []),
        }
        result = await self.request(
            "apply", params, timeout=max(self.timeout, timeout)
        )
        if not isinstance(result, dict):
            return {"revision": params["revision"]}
        return result

    async def start(self, experiment_id: str) -> SupervisorStatus:
        result = await self.request(
            "start",
            {"experiment_id": experiment_id},
            timeout=self.start_timeout,
        )
        status = SupervisorStatus(**result)
        status.available = True
        return status

    async def stop(self) -> SupervisorStatus:
        result = await self.request("stop", timeout=max(self.timeout, 30))
        status = SupervisorStatus(**result)
        status.available = True
        return status
