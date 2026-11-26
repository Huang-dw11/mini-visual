from __future__ import annotations

from ipaddress import IPv6Address
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.qos import QoSClass
from app.models.topology import Link, Node


class SRv6Policy(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    src: str
    dst: str
    class_id: str
    segment_list: list[IPv6Address]
    mode: Literal["encap", "inline"] = "encap"
    active: bool = True
    encap_node: str | None = None


class TopologyInfo(BaseModel):
    """Payload for GET /api/v1/topology."""

    id: str
    name: str
    nodes: list[Node]
    links: list[Link]
    qos_classes: list[QoSClass]
    srv6_policies: list[SRv6Policy]
