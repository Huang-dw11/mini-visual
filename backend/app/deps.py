from __future__ import annotations

from app.agents.supervisor import SupervisorClient
from app.core.config import settings
from app.services.config import ConfigurationService
from app.services.experiments import ExperimentService
from app.services.topology import TopologyService
from app.ws.hub import TelemetryHub

topology_service = TopologyService(settings.topology_file, settings.state_file)
supervisor_client = SupervisorClient(
    settings.socket_path,
    timeout=settings.supervisor_timeout,
    start_timeout=settings.start_timeout,
)
experiment_service = ExperimentService(supervisor_client, topology_service)
configuration_service = ConfigurationService(
    topology_service, supervisor_client, experiment_service
)
telemetry_hub = TelemetryHub(
    supervisor_client,
    experiment_service,
    period=1.0 / max(settings.telemetry_hz, 0.2),
)


def get_topology_service() -> TopologyService:
    return topology_service


def get_supervisor() -> SupervisorClient:
    return supervisor_client


def get_experiment_service() -> ExperimentService:
    return experiment_service


def get_configuration_service() -> ConfigurationService:
    return configuration_service


def get_telemetry_hub() -> TelemetryHub:
    return telemetry_hub
