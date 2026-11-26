from __future__ import annotations

import asyncio
import contextlib
import logging

from app.agents.supervisor import SupervisorClient, SupervisorError
from app.services.experiments import ExperimentService

log = logging.getLogger("mini-visual.telemetry")


class TelemetryHub:
    """One 1 Hz poller feeds every WebSocket subscriber of an experiment."""

    def __init__(
        self,
        supervisor: SupervisorClient,
        experiments: ExperimentService,
        period: float = 1.0,
    ):
        self.supervisor = supervisor
        self.experiments = experiments
        self.period = max(period, 0.2)
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="telemetry-hub")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task

    def subscribe(self, experiment_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=4)
        self._subscribers.setdefault(experiment_id, set()).add(queue)
        return queue

    def unsubscribe(self, experiment_id: str, queue: asyncio.Queue) -> None:
        queues = self._subscribers.get(experiment_id)
        if queues is None:
            return
        queues.discard(queue)
        if not queues:
            self._subscribers.pop(experiment_id, None)

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self.period)
            for experiment_id, queues in list(self._subscribers.items()):
                if not queues:
                    continue
                try:
                    snapshot = await self.supervisor.snapshot()
                except SupervisorError as exc:
                    log.debug("telemetry poll failed: %s", exc)
                    continue
                if snapshot is None or snapshot.experiment_id != experiment_id:
                    continue
                self.experiments.ingest(snapshot)
                payload = {"type": "telemetry", **snapshot.model_dump(mode="json")}
                for queue in list(queues):
                    self._offer(queue, payload)

    @staticmethod
    def _offer(queue: asyncio.Queue, payload: dict) -> None:
        if queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(payload)
