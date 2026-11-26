from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.agents.supervisor import SupervisorClient, SupervisorError
from app.core.errors import UnavailableError
from app.deps import get_experiment_service, get_supervisor
from app.models.telemetry import TelemetrySnapshot
from app.services.experiments import ExperimentService

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.get("/snapshot", response_model=TelemetrySnapshot)
async def snapshot(
    experiment_id: str = Query(..., min_length=1),
    supervisor: SupervisorClient = Depends(get_supervisor),
    experiments: ExperimentService = Depends(get_experiment_service),
) -> TelemetrySnapshot:
    experiments.get(experiment_id)
    try:
        result = await supervisor.snapshot()
    except SupervisorError as exc:
        raise UnavailableError(exc.code, exc.message) from exc
    if result is None or result.experiment_id != experiment_id:
        raise UnavailableError(
            "EXPERIMENT_NOT_RUNNING",
            f"experiment {experiment_id} has no telemetry yet",
        )
    experiments.ingest(result)
    return result
