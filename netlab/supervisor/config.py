"""Validation and command construction for live QoS/SRv6 updates.

The supervisor never trusts device names or shell strings from the backend.
This module re-validates the incoming class/policy payloads and builds fixed
``tc`` / ``ip`` argument lists for the lab's own attachment interface.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any

ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
CLASSID_RE = re.compile(r"^([0-9a-fA-F]{1,4}):([0-9a-fA-F]{1,4})$")


class ConfigError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _as_float(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError("INVALID_CONFIG", f"{field} must be a number") from exc
    if number <= 0:
        raise ConfigError("INVALID_CONFIG", f"{field} must be > 0")
    return number


def _as_int(value: Any, field: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError("INVALID_CONFIG", f"{field} must be an integer") from exc
    if number < low or number > high:
        raise ConfigError("INVALID_CONFIG", f"{field} must be in {low}..{high}")
    return number


def normalize_classes(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ConfigError("INVALID_CONFIG", "qos_classes must be a list")
    result: list[dict[str, Any]] = []
    ids: set[str] = set()
    classids: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError("INVALID_CONFIG", "each class must be an object")
        class_id = str(item.get("id", ""))
        if not ID_RE.match(class_id):
            raise ConfigError("INVALID_CONFIG", f"invalid class id {class_id!r}")
        if class_id in ids:
            raise ConfigError("INVALID_CONFIG", f"duplicate class id {class_id}")
        ids.add(class_id)

        queue = item.get("queue") or {}
        kind = str(queue.get("kind", "htb"))
        if kind != "htb":
            raise ConfigError(
                "QOS_UNSUPPORTED_QUEUE",
                f"class {class_id}: only htb is supported (got {kind})",
            )
        rate = _as_float(queue.get("rate_mbps"), f"{class_id}.rate_mbps")
        ceil = _as_float(
            queue.get("ceil_mbps", rate), f"{class_id}.ceil_mbps"
        )
        if ceil < rate:
            raise ConfigError(
                "INVALID_CONFIG",
                f"class {class_id}: rate {rate} > ceil {ceil}",
            )
        priority = _as_int(
            queue.get("priority", 0), f"{class_id}.queue.priority", 0, 7
        )

        dscp_raw = item.get("dscp") or []
        if not isinstance(dscp_raw, list):
            raise ConfigError("INVALID_CONFIG", f"{class_id}.dscp must be a list")
        dscp = [_as_int(value, f"{class_id}.dscp", 0, 63) for value in dscp_raw]

        classid = str(item.get("tc_classid") or "")
        if not CLASSID_RE.match(classid):
            raise ConfigError(
                "INVALID_CONFIG", f"class {class_id}: invalid tc_classid {classid!r}"
            )
        if classid in classids:
            raise ConfigError(
                "INVALID_CONFIG", f"duplicate tc_classid {classid}"
            )
        classids.add(classid)

        result.append(
            {
                "id": class_id,
                "name": str(item.get("name") or class_id),
                "dscp": dscp,
                "priority": _as_int(item.get("priority", 0), f"{class_id}.priority", 0, 16),
                "bandwidth_share": float(item.get("bandwidth_share", 0)),
                "queue": {
                    "kind": "htb",
                    "rate_mbps": rate,
                    "ceil_mbps": ceil,
                    "priority": priority,
                },
                "color": str(item.get("color") or "#3ecf8e"),
                "tc_classid": classid,
            }
        )
    return result


def normalize_policies(
    raw: Any,
    node_ids: set[str],
    router_ids: set[str],
    class_ids: set[str],
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ConfigError("INVALID_CONFIG", "srv6_policies must be a list")
    result: list[dict[str, Any]] = []
    ids: set[str] = set()
    active_routes: dict[tuple[str, str], str] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError("INVALID_CONFIG", "each policy must be an object")
        policy_id = str(item.get("id", ""))
        if not ID_RE.match(policy_id):
            raise ConfigError("INVALID_CONFIG", f"invalid policy id {policy_id!r}")
        if policy_id in ids:
            raise ConfigError("INVALID_CONFIG", f"duplicate policy id {policy_id}")
        ids.add(policy_id)

        src = str(item.get("src", ""))
        dst = str(item.get("dst", ""))
        for endpoint in (src, dst):
            if endpoint not in node_ids:
                raise ConfigError(
                    "INVALID_CONFIG",
                    f"policy {policy_id}: unknown node {endpoint!r}",
                )
        class_id = str(item.get("class_id", ""))
        if class_id not in class_ids:
            raise ConfigError(
                "INVALID_CONFIG",
                f"policy {policy_id}: unknown class {class_id!r}",
            )
        encap_node = str(item.get("encap_node") or "")
        if encap_node not in router_ids:
            raise ConfigError(
                "INVALID_CONFIG",
                f"policy {policy_id}: encap_node {encap_node!r} is not a router",
            )
        mode = str(item.get("mode", "encap"))
        if mode not in {"encap", "inline"}:
            raise ConfigError(
                "INVALID_CONFIG", f"policy {policy_id}: invalid mode {mode!r}"
            )
        segments_raw = item.get("segment_list") or []
        if not isinstance(segments_raw, list) or not segments_raw:
            raise ConfigError(
                "INVALID_CONFIG",
                f"policy {policy_id}: segment_list must not be empty",
            )
        segments: list[str] = []
        for segment in segments_raw:
            try:
                segments.append(str(ipaddress.IPv6Address(str(segment))))
            except ValueError as exc:
                raise ConfigError(
                    "INVALID_CONFIG",
                    f"policy {policy_id}: invalid SID {segment!r}",
                ) from exc
        active = bool(item.get("active", True))
        if active:
            key = (encap_node, dst)
            other = active_routes.get(key)
            if other is not None:
                raise ConfigError(
                    "SRV6_POLICY_ROUTE_CONFLICT",
                    f"policies {other} and {policy_id} both steer {dst} at "
                    f"{encap_node}",
                )
            active_routes[key] = policy_id

        result.append(
            {
                "id": policy_id,
                "name": str(item.get("name") or policy_id),
                "src": src,
                "dst": dst,
                "class_id": class_id,
                "segment_list": segments,
                "mode": mode,
                "active": active,
                "encap_node": encap_node,
            }
        )
    return result


def dscp_to_tos(dscp: int) -> str:
    """Encode DSCP as tc flower ``ip_tos`` value/mask (ECN bits ignored)."""
    return f"0x{(dscp << 2) & 0xFF:02x}/0xfc"


def mbit(value: float) -> str:
    return f"{float(value):g}mbit"


def class_commands(
    ifname: str, parent: str, classes: list[dict[str, Any]]
) -> list[list[str]]:
    commands: list[list[str]] = []
    for item in classes:
        classid = item["tc_classid"]
        suffix = classid.split(":", 1)[1]
        queue = item["queue"]
        commands.append(
            [
                "tc", "class", "add", "dev", ifname, "parent", parent,
                "classid", classid, "htb",
                "rate", mbit(queue["rate_mbps"]),
                "ceil", mbit(queue["ceil_mbps"]),
                "prio", str(queue["priority"]),
            ]
        )
        commands.append(
            [
                "tc", "qdisc", "add", "dev", ifname, "parent", classid,
                "handle", f"{suffix}:", "fq_codel",
            ]
        )
    return commands


def filter_commands(
    ifname: str, root_handle: str, classes: list[dict[str, Any]]
) -> list[list[str]]:
    commands: list[list[str]] = []
    prio = 1
    for item in classes:
        classid = item["tc_classid"]
        for dscp in item["dscp"]:
            commands.append(
                [
                    "tc", "filter", "add", "dev", ifname,
                    "protocol", "ipv6", "parent", root_handle,
                    "prio", str(prio), "flower",
                    "ip_tos", dscp_to_tos(dscp),
                    "flowid", classid,
                ]
            )
            prio += 1
    return commands


def encap_route(
    op: str,
    prefix: str,
    mode: str,
    segments: list[str],
    dev: str,
    metric: int = 1,
) -> list[str]:
    return [
        "ip", "-6", "route", op, prefix,
        "encap", "seg6", "mode", mode,
        "segs", ",".join(segments),
        "metric", str(metric), "dev", dev,
    ]
