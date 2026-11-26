from __future__ import annotations

from pathlib import Path

from app.services.topology import TopologyService

ROOT = Path(__file__).resolve().parents[2]


def test_lab_metadata_is_valid() -> None:
    info = TopologyService._load(ROOT / "netlab" / "topologies" / "lab_basic.json")

    assert info.id == "lab-basic"
    assert {node.id for node in info.nodes} == {"h1", "h2", "r1", "r2", "r3", "r4"}
    assert len(info.links) == 6
    assert info.links[3].id == "h1-r1"
    assert info.links[3].capacity_mbps == 10

    assert len(info.qos_classes) == 1
    voice = info.qos_classes[0]
    assert voice.id == "voice"
    assert voice.dscp == [46]
    assert voice.tc_classid == "5:10"

    assert len(info.srv6_policies) == 1
    policy = info.srv6_policies[0]
    assert policy.id == "voice-primary"
    assert [str(sid) for sid in policy.segment_list] == [
        "fd00:2::100",
        "fd00:4::100",
    ]


def test_snapshot_serializes_ipv6_segments() -> None:
    from app.models.telemetry import (
        ClassStats,
        LinkStats,
        PathStats,
        TelemetrySnapshot,
    )

    snapshot = TelemetrySnapshot(
        experiment_id="exp-lab-basic",
        ts=1_760_000_000_000,
        links=[LinkStats(link_id="h1-r1", tx_mbps=8.4, rx_mbps=8.3, utilization=0.84)],
        classes=[ClassStats(link_id="h1-r1", class_id="voice", tx_mbps=8.4)],
        paths=[
            PathStats(
                policy_id="voice-primary",
                observed_segments=["fd00:2::100", "fd00:4::100"],
                status="ok",
            )
        ],
    )
    payload = snapshot.model_dump(mode="json")
    assert payload["paths"][0]["observed_segments"] == [
        "fd00:2::100",
        "fd00:4::100",
    ]
    assert payload["links"][0]["utilization"] == 0.84


def test_unknown_policy_class_is_rejected(tmp_path) -> None:
    import json

    raw = json.loads(
        (ROOT / "netlab" / "topologies" / "lab_basic.json").read_text(
            encoding="utf-8"
        )
    )
    raw["srv6_policies"][0]["class_id"] = "missing"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(raw), encoding="utf-8")

    try:
        TopologyService._load(path)
    except ValueError as exc:
        assert "unknown class" in str(exc)
    else:
        raise AssertionError("expected unknown class validation to fail")
