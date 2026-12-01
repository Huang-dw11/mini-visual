from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.agents.supervisor import SupervisorError
from app.core.errors import ApiError
from app.deps import get_experiment_service, get_supervisor, get_telemetry_hub

log = logging.getLogger("mini-visual.ws")
router = APIRouter()


@router.websocket("/ws/telemetry")
async def telemetry_socket(websocket: WebSocket) -> None:
    experiments = get_experiment_service()
    hub = get_telemetry_hub()
    supervisor = get_supervisor()

    experiment_id = websocket.query_params.get("experiment_id")
    if not experiment_id:
        items = experiments.list()
        experiment_id = items[0].id if items else None
    if not experiment_id:
        await websocket.close(code=4404)
        return
    try:
        experiments.get(experiment_id)
    except ApiError:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    queue = hub.subscribe(experiment_id)
    try:
        status = await supervisor.try_status()
        await websocket.send_json(
            {"type": "status", "supervisor": status.model_dump(mode="json")}
        )

        snapshot = None
        with contextlib.suppress(SupervisorError):
            snapshot = await supervisor.snapshot()
        if snapshot is not None and snapshot.experiment_id == experiment_id:
            experiments.ingest(snapshot)
            await websocket.send_json(
                {"type": "telemetry", **snapshot.model_dump(mode="json")}
            )

        sender = asyncio.create_task(_send(queue, websocket))
        receiver = asyncio.create_task(_receive(websocket))
        done, pending = await asyncio.wait(
            {sender, receiver}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            with contextlib.suppress(Exception):
                task.result()
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 - never leak tracebacks to the socket
        log.exception("telemetry websocket failed")
    finally:
        hub.unsubscribe(experiment_id, queue)
        with contextlib.suppress(Exception):
            await websocket.close()


async def _send(queue: asyncio.Queue, websocket: WebSocket) -> None:
    while True:
        payload = await queue.get()
        await websocket.send_json(payload)


async def _receive(websocket: WebSocket) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
