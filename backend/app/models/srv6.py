from __future__ import annotations

from ipaddress import IPv6Address
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.qos import ID_PATTERN, QoSAttachment, QoSClass
from app.models.topology import Link, Node


class TrafficFlow(BaseModel):
    """One demo flow started by the supervisor (iperf3 UDP)."""

    model_config = ConfigDict(extra="ignore")

    src: str
    dst: str
    udp_port: int = Field(ge=1, le=65535)
    mbps: float = Field(gt=0, le=100_000)
    packet_len: int = Field(default=1000, ge=64, le=9000)
    class_id: str


class SRv6Policy(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=64)
    src: str
    dst: str
    class_id: str
    segment_list: list[IPv6Address] = Field(min_length=1, max_length=16)
    mode: Literal["encap", "inline"] = "encap"
    active: bool = True
    encap_node: str | None = None

    @model_validator(mode="after")
    def _check_segments(self) -> SRv6Policy:
        for previous, current in zip(
            self.segment_list, self.segment_list[1:], strict=False
        ):
            if previous == current:
                raise ValueError("segment_list must not repeat adjacent SIDs")
        return self


class PolicyActivation(BaseModel):
    active: bool


class TopologyInfo(BaseModel):
    """Payload for GET /api/v1/topology."""

    id: str
    name: str
    nodes: list[Node]
    links: list[Link]
    qos_classes: list[QoSClass]
    srv6_policies: list[SRv6Policy]
    qos_attachment: QoSAttachment | None = None
    traffic_flows: list[TrafficFlow] = Field(default_factory=list)
    revision: int = 0


class ApplyResult(BaseModel):
    applied: bool
    revision: int
    supervisor_revision: int | None = None
    detail: str | None = None
