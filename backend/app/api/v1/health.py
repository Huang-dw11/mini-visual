from __future__ import annotations

from fastapi import APIRouter, Depends

from app.agents.supervisor import SupervisorClient
from app.deps import get_experiment_service, get_supervisor, get_topology_service
from app.models.experiment import HealthResponse
from app.services.experiments import ExperimentService
from app.services.topology import TopologyService

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(
    supervisor: SupervisorClient = Depends(get_supervisor),
    topology: TopologyService = Depends(get_topology_service),
    experiments: ExperimentService = Depends(get_experiment_service),
) -> HealthResponse:
    status = await supervisor.try_status()
    if status.available:
        await experiments.sync_with_supervisor()
    return HealthResponse(
        status="ok" if status.available else "degraded",
        topology_id=topology.info.id,
        supervisor=status,
    )
