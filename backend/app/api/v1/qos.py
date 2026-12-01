from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.deps import get_configuration_service
from app.models.qos import QoSClass
from app.services.config import ConfigurationService

router = APIRouter(prefix="/qos", tags=["qos"])


@router.get("/classes", response_model=list[QoSClass])
def list_classes(
    service: ConfigurationService = Depends(get_configuration_service),
) -> list[QoSClass]:
    return service.list_classes()


@router.post(
    "/classes", response_model=QoSClass, status_code=status.HTTP_201_CREATED
)
async def create_class(
    payload: QoSClass,
    service: ConfigurationService = Depends(get_configuration_service),
) -> QoSClass:
    return await service.create_class(payload)


@router.get("/classes/{class_id}", response_model=QoSClass)
def get_class(
    class_id: str,
    service: ConfigurationService = Depends(get_configuration_service),
) -> QoSClass:
    return service.get_class(class_id)


@router.put("/classes/{class_id}", response_model=QoSClass)
async def update_class(
    class_id: str,
    payload: QoSClass,
    service: ConfigurationService = Depends(get_configuration_service),
) -> QoSClass:
    return await service.update_class(class_id, payload)


@router.delete("/classes/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_class(
    class_id: str,
    service: ConfigurationService = Depends(get_configuration_service),
) -> Response:
    await service.delete_class(class_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
