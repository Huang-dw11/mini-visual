"""Topology and QoS/SRv6 metadata models (see docs/ARCHITECTURE.md §3)."""

from __future__ import annotations

from ipaddress import IPv6Address
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Node(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    kind: Literal["router", "host", "dc"]
    mgmt_ip: IPv6Address | None = None
    sids: list[IPv6Address] = Field(default_factory=list)
    role: str | None = None
    x: float | None = None
    y: float | None = None


class Link(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    src: str
    dst: str
    capacity_mbps: float = Field(gt=0)
    delay_ms: float = Field(default=0, ge=0)
    jitter_ms: float = Field(default=0, ge=0)
    loss_pct: float = Field(default=0, ge=0, le=100)
    cost: int = Field(default=1, ge=1, le=65535)


class Topology(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    nodes: list[Node]
    links: list[Link]

    @model_validator(mode="after")
    def _check_endpoints(self) -> Topology:
        node_ids = {node.id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("node ids must be unique")
        for link in self.links:
            if link.src not in node_ids or link.dst not in node_ids:
                raise ValueError(f"link {link.id} references an unknown node")
        return self
