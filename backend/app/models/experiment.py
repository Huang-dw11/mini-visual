from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ExperimentStatus = Literal[
    "created", "starting", "running", "stopping", "stopped", "error"
]


class ExperimentCreate(BaseModel):
    name: str | None = None
    topology_id: str = "lab-basic"


class Experiment(BaseModel):
    id: str
    name: str
    topology_id: str
    status: ExperimentStatus = "created"
    created_ts: int
    started_ts: int | None = None
    stopped_ts: int | None = None
    error: str | None = None


class SupervisorStatus(BaseModel):
    available: bool = False
    running: bool = False
    experiment_id: str | None = None
    uptime_s: float = 0
    error: str | None = None
    traffic: bool = False


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = "ok"
    service: str = "mini-visual-backend"
    version: str = "0.1.0"
    topology_id: str
    supervisor: SupervisorStatus = Field(default_factory=SupervisorStatus)
