from __future__ import annotations

import json
from pathlib import Path

import pytest
from netlab.supervisor.config import (
    ConfigError,
    class_commands,
    dscp_to_tos,
    encap_route,
    filter_commands,
    normalize_classes,
    normalize_policies,
)

ROOT = Path(__file__).resolve().parents[2]


def metadata() -> dict:
    return json.loads(
        (ROOT / "netlab" / "topologies" / "lab_basic.json").read_text(
            encoding="utf-8"
        )
    )


def test_normalizes_lab_classes_and_policies() -> None:
    raw = metadata()
    classes = normalize_classes(raw["qos_classes"])
    policies = normalize_policies(
        raw["srv6_policies"],
        node_ids={node["id"] for node in raw["nodes"]},
        router_ids={
            node["id"] for node in raw["nodes"] if node["kind"] == "router"
        },
        class_ids={item["id"] for item in classes},
    )

    assert [item["id"] for item in classes] == ["voice", "streaming", "bulk"]
    assert classes[0]["queue"] == {
        "kind": "htb",
        "rate_mbps": 4.0,
        "ceil_mbps": 10.0,
        "priority": 1,
    }
    assert policies[0]["segment_list"] == ["fd00:2::100", "fd00:4::100"]
    assert policies[1]["active"] is False


def test_dscp_encoding_and_tc_commands() -> None:
    assert dscp_to_tos(46) == "0xb8/0xfc"
    assert dscp_to_tos(0) == "0x00/0xfc"

    classes = normalize_classes(metadata()["qos_classes"])
    add = class_commands("h1-eth0", "5:1", classes)
    assert add[0][:9] == [
        "tc", "class", "add", "dev", "h1-eth0", "parent", "5:1",
        "classid", "5:10",
    ]
    filters = filter_commands("h1-eth0", "5:", classes)
    assert len(filters) == 3
    assert filters[0][-4:] == ["ip_tos", "0xb8/0xfc", "flowid", "5:10"]


def test_encap_route_arguments() -> None:
    args = encap_route(
        "replace",
        "fd00:1::/64",
        "encap",
        ["fd00:2::100", "fd00:4::100"],
        "r1-eth0",
    )
    assert args == [
        "ip", "-6", "route", "replace", "fd00:1::/64",
        "encap", "seg6", "mode", "encap",
        "segs", "fd00:2::100,fd00:4::100",
        "metric", "1", "dev", "r1-eth0",
    ]


def test_rejects_invalid_class_and_policy() -> None:
    raw = metadata()
    bad = json.loads(json.dumps(raw["qos_classes"]))
    bad[0]["queue"]["ceil_mbps"] = 1
    with pytest.raises(ConfigError):
        normalize_classes(bad)

    nodes = {node["id"] for node in raw["nodes"]}
    routers = {
        node["id"] for node in raw["nodes"] if node["kind"] == "router"
    }
    classes = {item["id"] for item in raw["qos_classes"]}
    policy = json.loads(json.dumps(raw["srv6_policies"][0]))
    policy["segment_list"] = ["not-an-ip"]
    with pytest.raises(ConfigError):
        normalize_policies([policy], nodes, routers, classes)

    policy = json.loads(json.dumps(raw["srv6_policies"][0]))
    policy["encap_node"] = "h1"
    with pytest.raises(ConfigError):
        normalize_policies([policy], nodes, routers, classes)
