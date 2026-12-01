from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import (
    get_configuration_service,
    get_experiment_service,
    get_supervisor,
    get_topology_service,
)
from app.main import app
from app.models.experiment import SupervisorStatus
from app.services.config import ConfigurationService
from app.services.experiments import ExperimentService
from app.services.topology import TopologyService

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "netlab" / "topologies" / "lab_basic.json"


class OfflineSupervisor:
    async def try_status(self) -> SupervisorStatus:
        return SupervisorStatus(available=False, error="SUPERVISOR_OFFLINE")

    async def apply_config(self, config, timeout: float = 30.0):
        raise AssertionError("offline supervisor must not be applied")


def make_services(tmp_path: Path):
    topology = TopologyService(BASE, tmp_path / "state.json")
    supervisor = OfflineSupervisor()
    experiments = ExperimentService(supervisor, topology)
    config = ConfigurationService(topology, supervisor, experiments)
    return topology, config


def override_dependencies(tmp_path: Path):
    topology, config = make_services(tmp_path)
    app.dependency_overrides[get_topology_service] = lambda: topology
    app.dependency_overrides[get_configuration_service] = lambda: config
    app.dependency_overrides[get_experiment_service] = lambda: (
        config.experiments
    )
    app.dependency_overrides[get_supervisor] = lambda: config.supervisor
    return topology, config


def test_health_degrades_without_supervisor() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.json()
        assert body["service"] == "mini-visual-backend"
        assert body["topology_id"] == "lab-basic"
        assert body["supervisor"]["available"] is False


def test_topology_and_experiments() -> None:
    with TestClient(app) as client:
        topology = client.get("/api/v1/topology")
        assert topology.status_code == 200
        payload = topology.json()
        assert len(payload["nodes"]) == 6
        assert [item["id"] for item in payload["qos_classes"]] == [
            "voice",
            "streaming",
            "bulk",
        ]
        assert payload["srv6_policies"][0]["segment_list"] == [
            "fd00:2::100",
            "fd00:4::100",
        ]
        assert payload["qos_attachment"]["ifname"] == "h1-eth0"

        experiments = client.get("/api/v1/experiments").json()
        assert experiments[0]["id"] == "exp-lab-basic"

        missing = client.get("/api/v1/experiments/nope")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "EXPERIMENT_NOT_FOUND"


def test_snapshot_without_supervisor_is_503() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/telemetry/snapshot", params={"experiment_id": "exp-lab-basic"}
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] in {
            "SUPERVISOR_OFFLINE",
            "EXPERIMENT_NOT_RUNNING",
        }


def test_websocket_sends_status_first() -> None:
    with TestClient(app) as client, client.websocket_connect(
        "/ws/telemetry?experiment_id=exp-lab-basic"
    ) as websocket:
        message = websocket.receive_json()
        assert message["type"] == "status"
        assert message["supervisor"]["available"] is False


def test_class_and_policy_crud(tmp_path: Path) -> None:
    override_dependencies(tmp_path)
    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/v1/qos/classes",
                json={
                    "id": "gaming",
                    "name": "Gaming",
                    "dscp": [24],
                    "priority": 4,
                    "bandwidth_share": 0.0,
                    "queue": {
                        "kind": "htb",
                        "rate_mbps": 1,
                        "ceil_mbps": 10,
                        "priority": 4,
                    },
                    "color": "#a78bfa",
                },
            )
            assert created.status_code == 201, created.text
            assert created.json()["tc_classid"] == "5:40"

            updated = client.put(
                "/api/v1/qos/classes/gaming",
                json={
                    **created.json(),
                    "name": "Gaming (AR)",
                    "queue": {
                        "kind": "htb",
                        "rate_mbps": 2,
                        "ceil_mbps": 10,
                        "priority": 4,
                    },
                },
            )
            assert updated.status_code == 200
            assert updated.json()["queue"]["rate_mbps"] == 2

            conflict = client.delete("/api/v1/qos/classes/voice")
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "QOS_CLASS_IN_USE"

            bad_policy = client.post(
                "/api/v1/srv6/policies",
                json={
                    "id": "bad-sid",
                    "name": "Bad SID",
                    "src": "h1",
                    "dst": "h2",
                    "class_id": "voice",
                    "segment_list": ["fd00:9::1"],
                    "mode": "encap",
                    "active": False,
                    "encap_node": "r1",
                },
            )
            assert bad_policy.status_code == 422
            assert bad_policy.json()["error"]["code"] == "SRV6_POLICY_UNKNOWN_SID"

            activated = client.post(
                "/api/v1/srv6/policies/voice-backup/activate",
                json={"active": True},
            )
            assert activated.status_code == 200
            assert activated.json()["active"] is True
            primary = client.get("/api/v1/srv6/policies/voice-primary").json()
            assert primary["active"] is False

            assert client.delete("/api/v1/qos/classes/gaming").status_code == 204

            topology = client.get("/api/v1/topology").json()
            assert topology["revision"] >= 1

            applied = client.post("/api/v1/topology/apply").json()
            assert applied["applied"] is False
            assert "offline" in applied["detail"]
    finally:
        app.dependency_overrides.clear()
