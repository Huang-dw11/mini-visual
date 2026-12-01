from fastapi import APIRouter

from app.api.v1 import (
    events,
    experiments,
    health,
    qos,
    srv6,
    telemetry,
    topology,
)

router = APIRouter()
router.include_router(health.router, tags=["health"])
router.include_router(topology.router, tags=["topology"])
router.include_router(qos.router)
router.include_router(srv6.router)
router.include_router(experiments.router)
router.include_router(telemetry.router)
router.include_router(events.router)
