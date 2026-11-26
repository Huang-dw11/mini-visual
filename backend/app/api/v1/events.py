from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.deps import get_experiment_service
from app.models.telemetry import Event
from app.services.experiments import ExperimentService

router = APIRouter(tags=["events"])


@router.get("/events", response_model=list[Event])
def list_events(
    experiment_id: str | None = Query(default=None),
    service: ExperimentService = Depends(get_experiment_service),
) -> list[Event]:
    return service.events(experiment_id)
