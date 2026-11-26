from __future__ import annotations

import json
from pathlib import Path

from app.models.qos import QoSClass
from app.models.srv6 import SRv6Policy, TopologyInfo
from app.models.topology import Topology


class TopologyService:
    """Load the fixed P1 topology metadata shared with the supervisor."""

    def __init__(self, path: Path):
        self.path = path
        self.info = self._load(path)

    @staticmethod
    def _load(path: Path) -> TopologyInfo:
        raw = json.loads(path.read_text(encoding="utf-8"))
        topology = Topology(**raw)
        classes = [QoSClass(**item) for item in raw.get("qos_classes", [])]
        policies = [SRv6Policy(**item) for item in raw.get("srv6_policies", [])]

        class_ids = {qos.id for qos in classes}
        node_ids = {node.id for node in topology.nodes}
        sid_owner = {str(sid): node.id for node in topology.nodes for sid in node.sids}

        for policy in policies:
            if policy.class_id not in class_ids:
                raise ValueError(
                    f"policy {policy.id} references unknown class {policy.class_id}"
                )
            for endpoint in (policy.src, policy.dst):
                if endpoint not in node_ids:
                    raise ValueError(
                        f"policy {policy.id} references unknown node {endpoint}"
                    )
            for sid in policy.segment_list:
                if str(sid) not in sid_owner:
                    raise ValueError(
                        f"policy {policy.id} references unknown SID {sid}"
                    )
            if policy.encap_node and policy.encap_node not in node_ids:
                raise ValueError(
                    f"policy {policy.id} references unknown encap node"
                )

        return TopologyInfo(
            id=topology.id,
            name=topology.name,
            nodes=topology.nodes,
            links=topology.links,
            qos_classes=classes,
            srv6_policies=policies,
        )

    def refresh(self) -> TopologyInfo:
        self.info = self._load(self.path)
        return self.info
