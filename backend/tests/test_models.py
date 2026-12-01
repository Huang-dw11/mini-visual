from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.errors import ConflictError, InvalidError
from app.models.qos import QoSClass
from app.models.srv6 import SRv6Policy
from app.services.topology import TopologyService

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "netlab" / "topologies" / "lab_basic.json"


def make_service(tmp_path: Path) -> TopologyService:
    return TopologyService(BASE, tmp_path / "state.json")


def new_class(class_id: str = "gaming", **overrides) -> QoSClass:
    payload = {
        "id": class_id,
        "name": class_id.title(),
        "dscp": [24],
        "priority": 4,
        "bandwidth_share": 0.0,
        "queue": {"kind": "htb", "rate_mbps": 1, "ceil_mbps": 10, "priority": 4},
        "color": "#a78bfa",
    }
    payload.update(overrides)
    return QoSClass(**payload)


def new_policy(policy_id: str = "gaming-path", **overrides) -> SRv6Policy:
    payload = {
        "id": policy_id,
        "name": policy_id,
        "src": "h1",
        "dst": "h2",
        "class_id": "voice",
        "segment_list": ["fd00:2::100", "fd00:4::100"],
        "mode": "encap",
        "active": True,
        "encap_node": "r1",
    }
    payload.update(overrides)
    return SRv6Policy(**payload)


def test_lab_metadata_is_valid() -> None:
    info = TopologyService._load(BASE)

    assert info.id == "lab-basic"
    assert {node.id for node in info.nodes} == {"h1", "h2", "r1", "r2", "r3", "r4"}
    assert len(info.links) == 6
    assert info.links[3].id == "h1-r1"
    assert info.links[3].capacity_mbps == 10
    assert info.links[4].cost == 20

    assert [item.id for item in info.qos_classes] == [
        "voice",
        "streaming",
        "bulk",
    ]
    voice = info.qos_classes[0]
    assert voice.dscp == [46]
    assert voice.tc_classid == "5:10"
    assert voice.queue.rate_mbps == 4

    assert [item.id for item in info.srv6_policies] == [
        "voice-primary",
        "voice-backup",
    ]
    primary = info.srv6_policies[0]
    assert [str(sid) for sid in primary.segment_list] == [
        "fd00:2::100",
        "fd00:4::100",
    ]
    assert info.srv6_policies[1].active is False
    assert [flow.class_id for flow in info.traffic_flows] == [
        "voice",
        "streaming",
        "bulk",
    ]
    assert info.qos_attachment is not None
    assert info.qos_attachment.ifname == "h1-eth0"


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


def test_unknown_policy_class_is_rejected() -> None:
    raw = json.loads(BASE.read_text(encoding="utf-8"))
    raw["srv6_policies"][0]["class_id"] = "missing"

    with pytest.raises(InvalidError) as excinfo:
        TopologyService._parse(raw)
    assert excinfo.value.code == "SRV6_POLICY_UNKNOWN_CLASS"


def test_model_rejects_bad_dscp_and_rate_above_ceil() -> None:
    with pytest.raises(ValidationError):
        QoSClass(
            id="bad",
            name="Bad",
            dscp=[64],
            priority=1,
            bandwidth_share=0,
            queue={"kind": "htb", "rate_mbps": 1, "ceil_mbps": 2},
            color="#ffffff",
        )
    with pytest.raises(ValidationError):
        QoSClass(
            id="bad",
            name="Bad",
            dscp=[10],
            priority=1,
            bandwidth_share=0,
            queue={"kind": "htb", "rate_mbps": 5, "ceil_mbps": 2},
            color="#ffffff",
        )


def test_class_crud_persists_and_assigns_classid(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    created = service.create_class(new_class())
    assert created.tc_classid == "5:40"

    reloaded = TopologyService(BASE, tmp_path / "state.json")
    assert [item.id for item in reloaded.list_classes()] == [
        "voice",
        "streaming",
        "bulk",
        "gaming",
    ]

    updated = service.update_class(
        "gaming",
        new_class(queue={
            "kind": "htb", "rate_mbps": 2, "ceil_mbps": 10, "priority": 4
        }),
    )
    assert updated.queue.rate_mbps == 2

    service.delete_class("gaming")
    assert len(service.list_classes()) == 3


def test_class_validation_rejects_bad_values(tmp_path: Path) -> None:
    service = make_service(tmp_path)

    with pytest.raises(InvalidError) as excinfo:
        service.create_class(
            new_class(queue={
                "kind": "htb", "rate_mbps": 20, "ceil_mbps": 20, "priority": 4
            })
        )
    assert excinfo.value.code == "QOS_RATE_EXCEEDS_LINK"

    with pytest.raises(InvalidError) as excinfo:
        service.create_class(new_class("greedy", bandwidth_share=0.3))
    assert excinfo.value.code == "QOS_SHARE_TOTAL"

    with pytest.raises(ConflictError):
        service.create_class(new_class("voice"))

    with pytest.raises(ConflictError) as excinfo:
        service.delete_class("voice")
    assert excinfo.value.code == "QOS_CLASS_IN_USE"


def test_policy_crud_and_activation_switches_path(tmp_path: Path) -> None:
    service = make_service(tmp_path)

    primary = service.get_policy("voice-primary")
    assert primary.active is True

    backup = service.set_policy_active("voice-backup", True)
    assert backup.active is True
    assert service.get_policy("voice-primary").active is False

    with pytest.raises(InvalidError) as excinfo:
        service.create_policy(
            new_policy("bad-sid", segment_list=["fd00:9::1"])
        )
    assert excinfo.value.code == "SRV6_POLICY_UNKNOWN_SID"

    created = service.create_policy(
        new_policy("bulk-path", class_id="bulk", active=False)
    )
    assert created.class_id == "bulk"
    service.delete_policy("bulk-path")
    assert {item.id for item in service.list_policies()} == {
        "voice-primary",
        "voice-backup",
    }


def test_state_file_is_written(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.create_class(new_class())
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state["revision"] == 1
    assert [item["id"] for item in state["qos_classes"]][-1] == "gaming"
