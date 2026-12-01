"""Mutable topology/QoS/SRv6 configuration.

P1 treated ``netlab/topologies/lab_basic.json`` as read-only.  P2 adds CRUD, so
this service keeps the JSON as the *seed* and persists the mutable
``qos_classes`` / ``srv6_policies`` lists to ``data/lab_state.json``.  The base
file remains the only source for nodes, links, locators and demo traffic; CRUD
only touches classes and policies, which keeps topology edits out of scope.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.errors import ApiError, ConflictError, InvalidError, NotFoundError
from app.models.qos import QoSAttachment, QoSClass
from app.models.srv6 import SRv6Policy, TopologyInfo, TrafficFlow
from app.models.topology import Topology

log = logging.getLogger("mini-visual.topology")

SUPPORTED_QUEUE_KINDS = {"htb"}


class TopologyService:
    """Thread-safe, file-backed store for topology metadata."""

    def __init__(self, path: Path, state_path: Path | None = None):
        self.path = Path(path)
        self.state_path = Path(state_path) if state_path is not None else None
        self._lock = threading.RLock()
        self._base: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        self._revision = 0
        self._classes: list[QoSClass] = []
        self._policies: list[SRv6Policy] = []
        self._load_state()
        try:
            self._info = self._build_info()
        except (ApiError, ValidationError, ValueError) as exc:
            # A stale/corrupt lab_state.json must not brick the backend.
            log.warning(
                "persisted state is invalid (%s); falling back to %s",
                getattr(exc, "message", exc),
                self.path,
            )
            self._revision = 0
            self._classes = [
                QoSClass(**item) for item in self._base.get("qos_classes", [])
            ]
            self._policies = [
                SRv6Policy(**item) for item in self._base.get("srv6_policies", [])
            ]
            self._info = self._build_info()

    # ------------------------------------------------------------------
    # loading / validation
    # ------------------------------------------------------------------

    @classmethod
    def _load(cls, path: Path) -> TopologyInfo:
        """P1-compatible loader used by tests and read-only callers."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls._parse(raw, revision=0)

    @staticmethod
    def _parse(raw: dict[str, Any], revision: int = 0) -> TopologyInfo:
        topology = Topology(**raw)
        classes = [QoSClass(**item) for item in raw.get("qos_classes", [])]
        policies = [SRv6Policy(**item) for item in raw.get("srv6_policies", [])]
        attachment = (
            QoSAttachment(**raw["qos_attachment"])
            if raw.get("qos_attachment")
            else None
        )
        flows = [
            TrafficFlow(**item)
            for item in (raw.get("traffic") or {}).get("flows", [])
        ]

        classes = TopologyService._normalize_classes(
            classes, topology, attachment
        )
        policies = TopologyService._normalize_policies(
            policies, topology, classes
        )
        return TopologyInfo(
            id=topology.id,
            name=topology.name,
            nodes=topology.nodes,
            links=topology.links,
            qos_classes=classes,
            srv6_policies=policies,
            qos_attachment=attachment,
            traffic_flows=flows,
            revision=revision,
        )

    def _load_state(self) -> None:
        if self.state_path is None or not self.state_path.is_file():
            self._classes = [
                QoSClass(**item) for item in self._base.get("qos_classes", [])
            ]
            self._policies = [
                SRv6Policy(**item) for item in self._base.get("srv6_policies", [])
            ]
            return
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            classes_raw = state.get("qos_classes", self._base.get("qos_classes", []))
            policies_raw = state.get(
                "srv6_policies", self._base.get("srv6_policies", [])
            )
            self._classes = [QoSClass(**item) for item in classes_raw]
            self._policies = [SRv6Policy(**item) for item in policies_raw]
            self._revision = int(state.get("revision", 0))
        except (OSError, ValueError, TypeError, ValidationError) as exc:
            log.warning(
                "ignoring unreadable state file %s: %s", self.state_path, exc
            )
            self._classes = [
                QoSClass(**item) for item in self._base.get("qos_classes", [])
            ]
            self._policies = [
                SRv6Policy(**item) for item in self._base.get("srv6_policies", [])
            ]

    def _build_info(self) -> TopologyInfo:
        raw = copy.deepcopy(self._base)
        raw["qos_classes"] = [
            item.model_dump(mode="json") for item in self._classes
        ]
        raw["srv6_policies"] = [
            item.model_dump(mode="json") for item in self._policies
        ]
        return self._parse(raw, revision=self._revision)

    @staticmethod
    def _normalize_classes(
        classes: list[QoSClass],
        topology: Topology,
        attachment: QoSAttachment | None,
    ) -> list[QoSClass]:
        seen_ids: set[str] = set()
        seen_classids: set[str] = set()
        seen_dscp: dict[int, str] = {}
        total_share = 0.0
        capacity = TopologyService._attachment_capacity(topology, attachment)
        root_handle = (
            attachment.parent.split(":", 1)[0] if attachment is not None else "5"
        )

        result: list[QoSClass] = []
        for item in classes:
            if item.id in seen_ids:
                raise InvalidError(
                    "QOS_CLASS_DUPLICATE", f"duplicate class id {item.id}"
                )
            seen_ids.add(item.id)

            if item.queue.kind not in SUPPORTED_QUEUE_KINDS:
                raise InvalidError(
                    "QOS_UNSUPPORTED_QUEUE",
                    f"class {item.id}: only htb queues are supported in P2 "
                    f"(got {item.queue.kind})",
                )
            if item.queue.rate_mbps is None or item.queue.rate_mbps <= 0:
                raise InvalidError(
                    "QOS_RATE_REQUIRED",
                    f"class {item.id}: queue.rate_mbps must be > 0",
                )
            ceil = item.queue.ceil_mbps or item.queue.rate_mbps
            if ceil < item.queue.rate_mbps:
                raise InvalidError(
                    "QOS_RATE_ABOVE_CEIL",
                    f"class {item.id}: rate {item.queue.rate_mbps} > ceil {ceil}",
                )
            queue = item.queue.model_copy(update={"ceil_mbps": ceil})

            classid = item.tc_classid
            if classid is None:
                classid = TopologyService._next_classid(root_handle, seen_classids)
            else:
                handle, _, suffix = classid.partition(":")
                if handle != root_handle:
                    raise InvalidError(
                        "QOS_CLASSID_HANDLE",
                        f"class {item.id}: tc_classid must use root handle "
                        f"{root_handle}: (got {classid})",
                    )
                if suffix in {"0", "1"}:
                    raise InvalidError(
                        "QOS_CLASSID_RESERVED",
                        f"class {item.id}: tc_classid {classid} is reserved",
                    )
            if classid in seen_classids:
                raise ConflictError(
                    "QOS_CLASSID_IN_USE",
                    f"class {item.id}: tc_classid {classid} is already used",
                )
            seen_classids.add(classid)

            if capacity is not None:
                if queue.rate_mbps > capacity:
                    raise InvalidError(
                        "QOS_RATE_EXCEEDS_LINK",
                        f"class {item.id}: rate {queue.rate_mbps:g} Mbps exceeds "
                        f"the shaped link capacity {capacity:g} Mbps",
                    )
                if ceil > capacity:
                    raise InvalidError(
                        "QOS_CEIL_EXCEEDS_LINK",
                        f"class {item.id}: ceil {ceil:g} Mbps exceeds "
                        f"the shaped link capacity {capacity:g} Mbps",
                    )

            for dscp in item.dscp:
                owner = seen_dscp.get(dscp)
                if owner is not None and owner != item.id:
                    raise ConflictError(
                        "QOS_DSCP_IN_USE",
                        f"DSCP {dscp} is already classified as {owner}",
                    )
                seen_dscp[dscp] = item.id

            total_share += item.bandwidth_share
            result.append(
                item.model_copy(update={"queue": queue, "tc_classid": classid})
            )

        if total_share > 1.0 + 1e-9:
            raise InvalidError(
                "QOS_SHARE_TOTAL",
                f"bandwidth_share totals {total_share:.2f}; must be <= 1.0",
            )
        return result

    @staticmethod
    def _normalize_policies(
        policies: list[SRv6Policy],
        topology: Topology,
        classes: list[QoSClass],
    ) -> list[SRv6Policy]:
        node_by_id = {node.id: node for node in topology.nodes}
        class_ids = {item.id for item in classes}
        sid_owner = {
            str(sid): node.id for node in topology.nodes for sid in node.sids
        }

        seen_ids: set[str] = set()
        active_routes: dict[tuple[str, str], str] = {}
        result: list[SRv6Policy] = []

        for item in policies:
            if item.id in seen_ids:
                raise InvalidError(
                    "SRV6_POLICY_DUPLICATE", f"duplicate policy id {item.id}"
                )
            seen_ids.add(item.id)

            for endpoint in (item.src, item.dst):
                if endpoint not in node_by_id:
                    raise InvalidError(
                        "SRV6_POLICY_UNKNOWN_NODE",
                        f"policy {item.id} references unknown node {endpoint}",
                    )
            if item.class_id not in class_ids:
                raise InvalidError(
                    "SRV6_POLICY_UNKNOWN_CLASS",
                    f"policy {item.id} references unknown class {item.class_id}",
                )

            encap_node = item.encap_node or TopologyService._router_neighbour(
                topology, item.src
            )
            if encap_node is None or encap_node not in node_by_id:
                raise InvalidError(
                    "SRV6_POLICY_UNKNOWN_ENCAP",
                    f"policy {item.id} has no valid encap node",
                )
            if node_by_id[encap_node].kind != "router":
                raise InvalidError(
                    "SRV6_POLICY_ENCAP_NOT_ROUTER",
                    f"policy {item.id}: encap node {encap_node} is not a router",
                )

            for sid in item.segment_list:
                if str(sid) not in sid_owner:
                    raise InvalidError(
                        "SRV6_POLICY_UNKNOWN_SID",
                        f"policy {item.id} references unknown SID {sid}",
                    )

            if item.active:
                key = (encap_node, item.dst)
                other = active_routes.get(key)
                if other is not None:
                    raise ConflictError(
                        "SRV6_POLICY_ROUTE_CONFLICT",
                        f"policies {other} and {item.id} both steer "
                        f"{item.dst} traffic at {encap_node}",
                    )
                active_routes[key] = item.id

            result.append(item.model_copy(update={"encap_node": encap_node}))
        return result

    @staticmethod
    def _attachment_capacity(
        topology: Topology, attachment: QoSAttachment | None
    ) -> float | None:
        if attachment is None:
            return None
        for link in topology.links:
            if link.id == attachment.link_id:
                return float(link.capacity_mbps)
        return None

    @staticmethod
    def _router_neighbour(topology: Topology, node_id: str) -> str | None:
        node_by_id = {node.id: node for node in topology.nodes}
        for link in topology.links:
            other = None
            if link.src == node_id:
                other = link.dst
            elif link.dst == node_id:
                other = link.src
            if other is not None:
                node = node_by_id.get(other)
                if node is not None and node.kind == "router":
                    return other
        return None

    @staticmethod
    def _next_classid(root_handle: str, used: set[str]) -> str:
        for suffix in range(0x10, 0xFFFF, 0x10):
            candidate = f"{root_handle}:{suffix:x}"
            if candidate not in used and candidate != f"{root_handle}:1":
                return candidate
        raise ApiError(500, "QOS_CLASSID_EXHAUSTED", "no free tc classid left")

    # ------------------------------------------------------------------
    # read API
    # ------------------------------------------------------------------

    @property
    def info(self) -> TopologyInfo:
        with self._lock:
            return self._info.model_copy(deep=True)

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    def list_classes(self) -> list[QoSClass]:
        with self._lock:
            return [item.model_copy(deep=True) for item in self._classes]

    def get_class(self, class_id: str) -> QoSClass:
        with self._lock:
            for item in self._classes:
                if item.id == class_id:
                    return item.model_copy(deep=True)
        raise NotFoundError("QOS_CLASS_NOT_FOUND", f"class {class_id} not found")

    def list_policies(self) -> list[SRv6Policy]:
        with self._lock:
            return [item.model_copy(deep=True) for item in self._policies]

    def get_policy(self, policy_id: str) -> SRv6Policy:
        with self._lock:
            for item in self._policies:
                if item.id == policy_id:
                    return item.model_copy(deep=True)
        raise NotFoundError(
            "SRV6_POLICY_NOT_FOUND", f"policy {policy_id} not found"
        )

    def supervisor_config(self) -> dict[str, Any]:
        with self._lock:
            return {
                "revision": self._revision,
                "qos_classes": [
                    item.model_dump(mode="json") for item in self._classes
                ],
                "srv6_policies": [
                    item.model_dump(mode="json") for item in self._policies
                ],
            }

    def refresh(self) -> TopologyInfo:
        with self._lock:
            self._base = json.loads(self.path.read_text(encoding="utf-8"))
            self._load_state()
            self._info = self._build_info()
            return self._info.model_copy(deep=True)

    # ------------------------------------------------------------------
    # write API
    # ------------------------------------------------------------------

    def create_class(self, payload: QoSClass) -> QoSClass:
        with self._lock:
            if any(item.id == payload.id for item in self._classes):
                raise ConflictError(
                    "QOS_CLASS_EXISTS", f"class {payload.id} already exists"
                )
            classes = self._normalize_classes(
                [*self._classes, payload], self._topology(), self._attachment()
            )
            created = next(item for item in classes if item.id == payload.id)
            self._commit(classes=classes, policies=self._policies)
            return created.model_copy(deep=True)

    def update_class(self, class_id: str, payload: QoSClass) -> QoSClass:
        with self._lock:
            existing = self._find_class(class_id)
            if payload.id != existing.id:
                raise InvalidError(
                    "QOS_CLASS_ID_IMMUTABLE",
                    "the class id cannot be changed; create a new class instead",
                )
            if payload.tc_classid is None:
                payload = payload.model_copy(
                    update={"tc_classid": existing.tc_classid}
                )
            classes = [
                payload if item.id == class_id else item
                for item in self._classes
            ]
            classes = self._normalize_classes(
                classes, self._topology(), self._attachment()
            )
            updated = next(item for item in classes if item.id == class_id)
            self._commit(classes=classes, policies=self._policies)
            return updated.model_copy(deep=True)

    def delete_class(self, class_id: str) -> None:
        with self._lock:
            self._find_class(class_id)
            users = [
                item.id for item in self._policies if item.class_id == class_id
            ]
            if users:
                raise ConflictError(
                    "QOS_CLASS_IN_USE",
                    f"class {class_id} is used by policies: {', '.join(users)}",
                )
            classes = [item for item in self._classes if item.id != class_id]
            classes = self._normalize_classes(
                classes, self._topology(), self._attachment()
            )
            self._commit(classes=classes, policies=self._policies)

    def create_policy(self, payload: SRv6Policy) -> SRv6Policy:
        with self._lock:
            if any(item.id == payload.id for item in self._policies):
                raise ConflictError(
                    "SRV6_POLICY_EXISTS", f"policy {payload.id} already exists"
                )
            policies = self._normalize_policies(
                [*self._policies, payload],
                self._topology(),
                self._classes,
            )
            created = next(item for item in policies if item.id == payload.id)
            self._commit(classes=self._classes, policies=policies)
            return created.model_copy(deep=True)

    def update_policy(self, policy_id: str, payload: SRv6Policy) -> SRv6Policy:
        with self._lock:
            existing = self._find_policy(policy_id)
            if payload.id != existing.id:
                raise InvalidError(
                    "SRV6_POLICY_ID_IMMUTABLE",
                    "the policy id cannot be changed; create a new policy instead",
                )
            policies = [
                payload if item.id == policy_id else item
                for item in self._policies
            ]
            policies = self._normalize_policies(
                policies, self._topology(), self._classes
            )
            updated = next(item for item in policies if item.id == policy_id)
            self._commit(classes=self._classes, policies=policies)
            return updated.model_copy(deep=True)

    def delete_policy(self, policy_id: str) -> None:
        with self._lock:
            self._find_policy(policy_id)
            policies = [item for item in self._policies if item.id != policy_id]
            policies = self._normalize_policies(
                policies, self._topology(), self._classes
            )
            self._commit(classes=self._classes, policies=policies)

    def set_policy_active(self, policy_id: str, active: bool) -> SRv6Policy:
        with self._lock:
            existing = self._find_policy(policy_id)
            topology = self._topology()
            target_encap = existing.encap_node or self._router_neighbour(
                topology, existing.src
            )
            policies: list[SRv6Policy] = []
            for item in self._policies:
                if item.id == policy_id:
                    policies.append(item.model_copy(update={"active": active}))
                elif (
                    active
                    and item.active
                    and item.dst == existing.dst
                    and (
                        item.encap_node
                        or self._router_neighbour(topology, item.src)
                    )
                    == target_encap
                ):
                    # Activating a backup path atomically withdraws the
                    # competing policy for the same destination/encap node.
                    policies.append(item.model_copy(update={"active": False}))
                else:
                    policies.append(item)
            policies = self._normalize_policies(
                policies, topology, self._classes
            )
            updated = next(item for item in policies if item.id == policy_id)
            self._commit(classes=self._classes, policies=policies)
            return updated.model_copy(deep=True)

    def export_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "revision": self._revision,
                "qos_classes": [
                    item.model_dump(mode="json") for item in self._classes
                ],
                "srv6_policies": [
                    item.model_dump(mode="json") for item in self._policies
                ],
            }

    def restore_state(self, state: dict[str, Any]) -> None:
        with self._lock:
            revision = int(state.get("revision", self._revision))
            classes = [QoSClass(**item) for item in state.get("qos_classes", [])]
            policies = [
                SRv6Policy(**item) for item in state.get("srv6_policies", [])
            ]
            classes = self._normalize_classes(
                classes, self._topology(), self._attachment()
            )
            policies = self._normalize_policies(
                policies, self._topology(), classes
            )
            self._revision = revision
            self._classes = classes
            self._policies = policies
            self._info = self._build_info()
            self._persist()

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    def _topology(self) -> Topology:
        return Topology(**self._base)

    def _attachment(self) -> QoSAttachment | None:
        raw = self._base.get("qos_attachment")
        return QoSAttachment(**raw) if raw else None

    def _find_class(self, class_id: str) -> QoSClass:
        for item in self._classes:
            if item.id == class_id:
                return item
        raise NotFoundError("QOS_CLASS_NOT_FOUND", f"class {class_id} not found")

    def _find_policy(self, policy_id: str) -> SRv6Policy:
        for item in self._policies:
            if item.id == policy_id:
                return item
        raise NotFoundError(
            "SRV6_POLICY_NOT_FOUND", f"policy {policy_id} not found"
        )

    def _commit(
        self,
        classes: list[QoSClass],
        policies: list[SRv6Policy],
    ) -> None:
        classes = self._normalize_classes(
            classes, self._topology(), self._attachment()
        )
        policies = self._normalize_policies(
            policies, self._topology(), classes
        )
        previous = (self._classes, self._policies, self._revision, self._info)
        self._revision += 1
        self._classes = classes
        self._policies = policies
        self._info = self._build_info()
        try:
            self._persist()
        except OSError as exc:
            (
                self._classes,
                self._policies,
                self._revision,
                self._info,
            ) = previous
            raise ApiError(
                500,
                "STATE_WRITE_FAILED",
                f"cannot persist lab state to {self.state_path}: {exc}",
            ) from exc

    def _persist(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "revision": self._revision,
            "qos_classes": [
                item.model_dump(mode="json") for item in self._classes
            ],
            "srv6_policies": [
                item.model_dump(mode="json") for item in self._policies
            ],
        }
        temporary = self.state_path.with_name(self.state_path.name + ".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, self.state_path)
