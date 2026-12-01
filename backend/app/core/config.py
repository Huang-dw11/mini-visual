from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(
    os.environ.get("MINIVISUAL_ROOT", Path(__file__).resolve().parents[3])
)


@dataclass(frozen=True)
class Settings:
    project_root: Path
    socket_path: Path
    topology_file: Path
    state_file: Path
    frontend_dist: Path
    telemetry_hz: float
    supervisor_timeout: float
    start_timeout: float


def load_settings() -> Settings:
    root = PROJECT_ROOT
    return Settings(
        project_root=root,
        socket_path=Path(
            os.environ.get("MINIVISUAL_SOCKET", root / "data" / "supervisor.sock")
        ),
        topology_file=Path(
            os.environ.get(
                "MINIVISUAL_TOPOLOGY",
                root / "netlab" / "topologies" / "lab_basic.json",
            )
        ),
        state_file=Path(
            os.environ.get(
                "MINIVISUAL_STATE", root / "data" / "lab_state.json"
            )
        ),
        frontend_dist=Path(
            os.environ.get("MINIVISUAL_FRONTEND_DIST", root / "frontend" / "dist")
        ),
        telemetry_hz=float(os.environ.get("MINIVISUAL_TELEMETRY_HZ", "1")),
        supervisor_timeout=float(os.environ.get("MINIVISUAL_SOCKET_TIMEOUT", "3")),
        start_timeout=float(os.environ.get("MINIVISUAL_START_TIMEOUT", "120")),
    )


settings = load_settings()
