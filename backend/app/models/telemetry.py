from __future__ import annotations

from ipaddress import IPv6Address
from typing import Literal

from pydantic import BaseModel, Field

EventType = Literal[
    "link_down",
    "link_up",
    "congestion",
    "sla_violation",
    "policy_changed",
    "experiment_started",
    "experiment_stopped",
    "collector_error",
]
Severity = Literal["info", "warning", "critical"]
PathStatus = Literal["ok", "degraded", "down", "unknown"]


class LinkStats(BaseModel):
    link_id: str
    rx_mbps: float = 0
    tx_mbps: float = 0
    utilization: float = Field(default=0, ge=0, le=1)
    errors: int = 0


class ClassStats(BaseModel):
    link_id: str
    class_id: str
    tx_mbps: float = 0
    packets: int = 0
    drops: int = 0
    overlimits: int = 0
    backlog_bytes: int = 0


class PathStats(BaseModel):
    policy_id: str
    latency_ms: float | None = None
    jitter_ms: float | None = None
    loss_pct: float | None = None
    observed_segments: list[IPv6Address] | None = None
    status: PathStatus = "unknown"


class Event(BaseModel):
    id: str
    ts: int
    type: EventType
    severity: Severity
    entity: str
    message: str


class TelemetrySnapshot(BaseModel):
    experiment_id: str
    ts: int
    links: list[LinkStats] = Field(default_factory=list)
    classes: list[ClassStats] = Field(default_factory=list)
    paths: list[PathStats] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
