from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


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
        assert payload["srv6_policies"][0]["segment_list"] == [
            "fd00:2::100",
            "fd00:4::100",
        ]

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
