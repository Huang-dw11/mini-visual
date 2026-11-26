from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import get_topology_service
from app.models.srv6 import TopologyInfo
from app.services.topology import TopologyService

router = APIRouter()


@router.get("/topology", response_model=TopologyInfo)
def topology(
    service: TopologyService = Depends(get_topology_service),
) -> TopologyInfo:
    return service.info
