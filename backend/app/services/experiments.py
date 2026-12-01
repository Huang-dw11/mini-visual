from __future__ import annotations

import asyncio
import uuid
from collections import deque
from datetime import UTC, datetime

from app.agents.supervisor import SupervisorClient, SupervisorError
from app.core.errors import NotFoundError, UnavailableError
from app.models.experiment import Experiment, ExperimentCreate
from app.models.telemetry import Event, TelemetrySnapshot
from app.services.topology import TopologyService


def now_ms() -> int:
    return int(datetime.now(tz=UTC).timestamp() * 1000)


class ExperimentService:
    """In-memory experiment state for P1 (SQLite history is P3)."""

    def __init__(self, supervisor: SupervisorClient, topology: TopologyService):
        self.supervisor = supervisor
        self.topology = topology
        self._items: dict[str, Experiment] = {}
        self._events: deque[Event] = deque(maxlen=500)
        self._event_ids: set[str] = set()
        self._lock = asyncio.Lock()
        self._seed()

    def _seed(self) -> None:
        experiment = Experiment(
            id="exp-lab-basic",
            name=self.topology.info.name,
            topology_id=self.topology.info.id,
            created_ts=now_ms(),
        )
        self._items[experiment.id] = experiment

    # ------------------------------------------------------------------

    def list(self) -> list[Experiment]:
        return sorted(self._items.values(), key=lambda item: item.created_ts)

    def get(self, experiment_id: str) -> Experiment:
        experiment = self._items.get(experiment_id)
        if experiment is None:
            raise NotFoundError(
                "EXPERIMENT_NOT_FOUND", f"experiment {experiment_id} not found"
            )
        return experiment

    def create(self, request: ExperimentCreate) -> Experiment:
        experiment = Experiment(
            id=f"exp-{uuid.uuid4().hex[:8]}",
            name=request.name or f"Experiment {request.topology_id}",
            topology_id=request.topology_id,
            created_ts=now_ms(),
        )
        self._items[experiment.id] = experiment
        return experiment

    # ------------------------------------------------------------------

    async def start(self, experiment_id: str) -> Experiment:
        async with self._lock:
            experiment = self.get(experiment_id)
            if experiment.status == "running":
                return experiment
            experiment.status = "starting"
            experiment.error = None
            try:
                await self.supervisor.apply_config(
                    self.topology.supervisor_config()
                )
                await self.supervisor.start(experiment.id)
            except SupervisorError as exc:
                experiment.status = "error"
                experiment.error = f"{exc.code}: {exc.message}"
                self._add_event(
                    "collector_error",
                    "critical",
                    experiment.id,
                    f"start failed: {exc.code}: {exc.message}",
                )
                raise UnavailableError(exc.code, exc.message) from exc
            experiment.status = "running"
            experiment.started_ts = now_ms()
            self._add_event(
                "experiment_started",
                "info",
                experiment.id,
                f"experiment {experiment.id} started",
            )
            return experiment

    async def stop(self, experiment_id: str) -> Experiment:
        async with self._lock:
            experiment = self.get(experiment_id)
            if experiment.status in {"stopped", "created"}:
                return experiment
            experiment.status = "stopping"
            try:
                await self.supervisor.stop()
            except SupervisorError as exc:
                experiment.status = "error"
                experiment.error = f"{exc.code}: {exc.message}"
                raise UnavailableError(exc.code, exc.message) from exc
            experiment.status = "stopped"
            experiment.stopped_ts = now_ms()
            self._add_event(
                "experiment_stopped",
                "info",
                experiment.id,
                f"experiment {experiment.id} stopped and cleaned up",
            )
            return experiment

    # ------------------------------------------------------------------

    async def sync_with_supervisor(self) -> None:
        status = await self.supervisor.try_status()
        if not status.available:
            return
        running = next(
            (
                item
                for item in self._items.values()
                if item.id == status.experiment_id
            ),
            None,
        )
        for item in self._items.values():
            if item is running:
                if item.status != "running":
                    item.status = "running"
                    item.started_ts = item.started_ts or now_ms()
            elif item.status == "running" and not status.running:
                item.status = "stopped"
                item.stopped_ts = item.stopped_ts or now_ms()

    # ------------------------------------------------------------------

    def ingest(self, snapshot: TelemetrySnapshot) -> None:
        for event in snapshot.events:
            # Lifecycle events are owned by this service so they do not
            # duplicate the supervisor's experiment_started/stopped.
            if event.type in {"experiment_started", "experiment_stopped"}:
                continue
            self._append_event(event)

    def events(self, experiment_id: str | None = None) -> list[Event]:
        if experiment_id:
            self.get(experiment_id)
        return list(self._events)

    def add_event(
        self, type_: str, severity: str, entity: str, message: str
    ) -> None:
        self._append_event(
            Event(
                id=f"bev-{uuid.uuid4().hex[:10]}",
                ts=now_ms(),
                type=type_,  # type: ignore[arg-type]
                severity=severity,  # type: ignore[arg-type]
                entity=entity,
                message=message,
            )
        )

    def _add_event(
        self, type_: str, severity: str, entity: str, message: str
    ) -> None:
        self.add_event(type_, severity, entity, message)

    def _append_event(self, event: Event) -> None:
        if event.id in self._event_ids:
            return
        if len(self._events) == self._events.maxlen:
            old = self._events.popleft()
            self._event_ids.discard(old.id)
        self._events.append(event)
        self._event_ids.add(event.id)
