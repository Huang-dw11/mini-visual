"""QoS class / SRv6 policy CRUD with best-effort live apply.

The topology service persists the change first.  If the root supervisor is
reachable, the full class/policy set is pushed to it; a rejected apply rolls
the store back so the API, the persisted state and the data plane stay in sync.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from app.agents.supervisor import SupervisorClient, SupervisorError
from app.core.errors import UnavailableError
from app.models.qos import QoSClass
from app.models.srv6 import ApplyResult, PolicyActivation, SRv6Policy
from app.services.experiments import ExperimentService
from app.services.topology import TopologyService

log = logging.getLogger("mini-visual.config")


class ConfigurationService:
    def __init__(
        self,
        topology: TopologyService,
        supervisor: SupervisorClient,
        experiments: ExperimentService,
    ):
        self.topology = topology
        self.supervisor = supervisor
        self.experiments = experiments
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # reads
    # ------------------------------------------------------------------

    def list_classes(self) -> list[QoSClass]:
        return self.topology.list_classes()

    def get_class(self, class_id: str) -> QoSClass:
        return self.topology.get_class(class_id)

    def list_policies(self) -> list[SRv6Policy]:
        return self.topology.list_policies()

    def get_policy(self, policy_id: str) -> SRv6Policy:
        return self.topology.get_policy(policy_id)

    # ------------------------------------------------------------------
    # writes
    # ------------------------------------------------------------------

    async def create_class(self, payload: QoSClass) -> QoSClass:
        async with self._lock:
            return await self._mutate(
                entity=payload.id,
                message=f"QoS class {payload.id} created",
                action=lambda: self.topology.create_class(payload),
            )

    async def update_class(self, class_id: str, payload: QoSClass) -> QoSClass:
        async with self._lock:
            return await self._mutate(
                entity=class_id,
                message=f"QoS class {class_id} updated",
                action=lambda: self.topology.update_class(class_id, payload),
            )

    async def delete_class(self, class_id: str) -> None:
        async with self._lock:
            await self._mutate(
                entity=class_id,
                message=f"QoS class {class_id} deleted",
                action=lambda: self.topology.delete_class(class_id),
            )

    async def create_policy(self, payload: SRv6Policy) -> SRv6Policy:
        async with self._lock:
            return await self._mutate(
                entity=payload.id,
                message=f"SRv6 policy {payload.id} created",
                action=lambda: self.topology.create_policy(payload),
            )

    async def update_policy(
        self, policy_id: str, payload: SRv6Policy
    ) -> SRv6Policy:
        async with self._lock:
            return await self._mutate(
                entity=policy_id,
                message=f"SRv6 policy {policy_id} updated",
                action=lambda: self.topology.update_policy(policy_id, payload),
            )

    async def delete_policy(self, policy_id: str) -> None:
        async with self._lock:
            await self._mutate(
                entity=policy_id,
                message=f"SRv6 policy {policy_id} deleted",
                action=lambda: self.topology.delete_policy(policy_id),
            )

    async def activate_policy(
        self, policy_id: str, payload: PolicyActivation
    ) -> SRv6Policy:
        async with self._lock:
            return await self._mutate(
                entity=policy_id,
                message=(
                    f"SRv6 policy {policy_id} "
                    f"{'activated' if payload.active else 'deactivated'}"
                ),
                action=lambda: self.topology.set_policy_active(
                    policy_id, payload.active
                ),
            )

    async def apply(self) -> ApplyResult:
        """Push the persisted config to the supervisor (manual re-apply)."""
        async with self._lock:
            result = await self._apply_to_supervisor(
                entity="topology",
                message="configuration applied",
            )
            if result is None:
                return ApplyResult(
                    applied=False,
                    revision=self.topology.revision,
                    detail="supervisor offline; configuration is persisted only",
                )
            return result

    async def apply_to_supervisor(self, silent: bool = False) -> ApplyResult:
        """Best-effort sync used at startup; never raises for a missing lab."""
        async with self._lock:
            try:
                result = await self._apply_to_supervisor(
                    entity="topology",
                    message="configuration synced at backend startup",
                    record_event=not silent,
                )
            except UnavailableError as exc:
                if not silent:
                    raise
                log.info("startup sync skipped: %s", exc.message)
                return ApplyResult(
                    applied=False,
                    revision=self.topology.revision,
                    detail=exc.message,
                )
            if result is None:
                return ApplyResult(
                    applied=False,
                    revision=self.topology.revision,
                    detail="supervisor offline; configuration is persisted only",
                )
            return result

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    async def _mutate(
        self, entity: str, message: str, action: Callable[[], Any]
    ) -> Any:
        before = self.topology.export_state()
        value = action()
        apply_error: UnavailableError | None = None
        try:
            await self._apply_to_supervisor(entity=entity, message=message)
        except UnavailableError as exc:
            apply_error = exc
            self.topology.restore_state(before)
            self.experiments.add_event(
                "policy_changed",
                "critical",
                entity,
                f"{message} not applied; rolled back: {exc.code}: {exc.message}",
            )
        if apply_error is not None:
            raise apply_error
        return value

    async def _apply_to_supervisor(
        self,
        entity: str,
        message: str,
        record_event: bool = True,
    ) -> ApplyResult | None:
        status = await self.supervisor.try_status()
        if not status.available:
            if record_event:
                self.experiments.add_event(
                    "policy_changed",
                    "info",
                    entity,
                    f"{message} (supervisor offline; persisted only)",
                )
            return None

        config = self.topology.supervisor_config()
        try:
            result = await self.supervisor.apply_config(config)
        except SupervisorError as exc:
            message = exc.message
            if exc.code == "BAD_COMMAND":
                message += (
                    " — the running supervisor predates P2 apply; stop it and "
                    "restart with the current netlab/supervisor code"
                )
            raise UnavailableError(exc.code, message) from exc

        supervisor_revision = None
        if isinstance(result, dict):
            supervisor_revision = result.get("revision")
        if record_event:
            self.experiments.add_event(
                "policy_changed",
                "info",
                entity,
                f"{message} (revision {config['revision']})",
            )
        return ApplyResult(
            applied=True,
            revision=int(config["revision"]),
            supervisor_revision=supervisor_revision,
            detail="applied to supervisor" if status.running else "stored for next start",
        )
