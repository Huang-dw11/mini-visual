from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QueueParams(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: Literal["htb", "hfsc", "tbf"] = "htb"
    rate_mbps: float | None = Field(default=None, ge=0)
    ceil_mbps: float | None = Field(default=None, ge=0)
    burst: str | None = None
    priority: int = 0
    quantum: int | None = None


class QoSClass(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    dscp: list[int] = Field(default_factory=list)
    priority: int = 0
    bandwidth_share: float = Field(default=0, ge=0, le=1)
    queue: QueueParams = Field(default_factory=QueueParams)
    color: str
    tc_classid: str | None = None

    @field_validator("dscp")
    @classmethod
    def _check_dscp(cls, values: list[int]) -> list[int]:
        if any(value < 0 or value > 63 for value in values):
            raise ValueError("DSCP values must be in 0..63")
        return values
