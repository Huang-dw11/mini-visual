from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.deps import get_configuration_service
from app.models.srv6 import PolicyActivation, SRv6Policy
from app.services.config import ConfigurationService

router = APIRouter(prefix="/srv6", tags=["srv6"])


@router.get("/policies", response_model=list[SRv6Policy])
def list_policies(
    service: ConfigurationService = Depends(get_configuration_service),
) -> list[SRv6Policy]:
    return service.list_policies()


@router.post(
    "/policies", response_model=SRv6Policy, status_code=status.HTTP_201_CREATED
)
async def create_policy(
    payload: SRv6Policy,
    service: ConfigurationService = Depends(get_configuration_service),
) -> SRv6Policy:
    return await service.create_policy(payload)


@router.get("/policies/{policy_id}", response_model=SRv6Policy)
def get_policy(
    policy_id: str,
    service: ConfigurationService = Depends(get_configuration_service),
) -> SRv6Policy:
    return service.get_policy(policy_id)


@router.put("/policies/{policy_id}", response_model=SRv6Policy)
async def update_policy(
    policy_id: str,
    payload: SRv6Policy,
    service: ConfigurationService = Depends(get_configuration_service),
) -> SRv6Policy:
    return await service.update_policy(policy_id, payload)


@router.delete(
    "/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_policy(
    policy_id: str,
    service: ConfigurationService = Depends(get_configuration_service),
) -> Response:
    await service.delete_policy(policy_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/policies/{policy_id}/activate", response_model=SRv6Policy)
async def activate_policy(
    policy_id: str,
    payload: PolicyActivation,
    service: ConfigurationService = Depends(get_configuration_service),
) -> SRv6Policy:
    return await service.activate_policy(policy_id, payload)
