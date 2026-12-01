from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.deps import get_experiment_service
from app.models.experiment import Experiment, ExperimentCreate
from app.services.experiments import ExperimentService

router = APIRouter(prefix="/experiments", tags=["experiments"])


@router.get("", response_model=list[Experiment])
def list_experiments(
    service: ExperimentService = Depends(get_experiment_service),
) -> list[Experiment]:
    return service.list()


@router.post("", response_model=Experiment, status_code=status.HTTP_201_CREATED)
def create_experiment(
    payload: ExperimentCreate | None = None,
    service: ExperimentService = Depends(get_experiment_service),
) -> Experiment:
    return service.create(payload or ExperimentCreate())


@router.get("/{experiment_id}", response_model=Experiment)
def get_experiment(
    experiment_id: str,
    service: ExperimentService = Depends(get_experiment_service),
) -> Experiment:
    return service.get(experiment_id)


@router.post("/{experiment_id}/start", response_model=Experiment)
async def start_experiment(
    experiment_id: str,
    service: ExperimentService = Depends(get_experiment_service),
) -> Experiment:
    return await service.start(experiment_id)


@router.post("/{experiment_id}/stop", response_model=Experiment)
async def stop_experiment(
    experiment_id: str,
    service: ExperimentService = Depends(get_experiment_service),
) -> Experiment:
    return await service.stop(experiment_id)
