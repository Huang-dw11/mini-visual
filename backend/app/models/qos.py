from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_PATTERN = r"^[a-z][a-z0-9_-]{0,31}$"
CLASSID_PATTERN = r"^[0-9a-fA-F]{1,4}:[0-9a-fA-F]{1,4}$"


class QueueParams(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: Literal["htb", "hfsc", "tbf"] = "htb"
    rate_mbps: float | None = Field(default=None, ge=0, le=1_000_000)
    ceil_mbps: float | None = Field(default=None, ge=0, le=1_000_000)
    burst: str | None = None
    priority: int = Field(default=0, ge=0, le=7)
    quantum: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_rate_ceil(self) -> QueueParams:
        if (
            self.rate_mbps is not None
            and self.ceil_mbps is not None
            and self.rate_mbps > self.ceil_mbps
        ):
            raise ValueError("queue.rate_mbps must not exceed queue.ceil_mbps")
        return self


class QoSClass(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=64)
    dscp: list[int] = Field(default_factory=list)
    priority: int = Field(default=0, ge=0, le=16)
    bandwidth_share: float = Field(default=0, ge=0, le=1)
    queue: QueueParams = Field(default_factory=QueueParams)
    color: str = Field(default="#3ecf8e", pattern=r"^#[0-9a-fA-F]{6}$")
    tc_classid: str | None = Field(default=None, pattern=CLASSID_PATTERN)

    @field_validator("dscp")
    @classmethod
    def _check_dscp(cls, values: list[int]) -> list[int]:
        if any(value < 0 or value > 63 for value in values):
            raise ValueError("DSCP values must be in 0..63")
        if len(set(values)) != len(values):
            raise ValueError("DSCP values must be unique within a class")
        return values


class QoSAttachment(BaseModel):
    """Where the HTB tree is attached (egress interface owned by the lab)."""

    model_config = ConfigDict(extra="ignore")

    node: str
    link_id: str
    ifname: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,32}$")
    parent: str = Field(pattern=CLASSID_PATTERN)
