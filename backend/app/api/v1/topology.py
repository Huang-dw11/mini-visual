from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.agents.supervisor import SupervisorClient, SupervisorError
from app.core.errors import UnavailableError
from app.deps import get_configuration_service, get_supervisor, get_topology_service
from app.models.srv6 import ApplyResult, TopologyInfo
from app.services.config import ConfigurationService
from app.services.topology import TopologyService

router = APIRouter()


@router.get("/topology", response_model=TopologyInfo)
def topology(
    service: TopologyService = Depends(get_topology_service),
) -> TopologyInfo:
    return service.info


@router.post("/topology/apply", response_model=ApplyResult)
async def apply(
    service: ConfigurationService = Depends(get_configuration_service),
) -> ApplyResult:
    """Push the persisted classes/policies to the root supervisor."""
    return await service.apply()


@router.get("/topology/supervisor")
async def supervisor_topology(
    supervisor: SupervisorClient = Depends(get_supervisor),
) -> dict[str, Any]:
    """Read the supervisor's in-memory metadata (apply read-back/debugging)."""
    try:
        result = await supervisor.topology()
    except SupervisorError as exc:
        raise UnavailableError(exc.code, exc.message) from exc
    return result if isinstance(result, dict) else {"result": result}
