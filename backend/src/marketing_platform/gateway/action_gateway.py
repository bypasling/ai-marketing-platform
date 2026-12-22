from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from marketing_platform.db import row, scope_to, verify_role
from marketing_platform.domain.configuration import Target, effective
from marketing_platform.domain.feature_flags import Dependencies, FeatureFlagEvaluator, Overrides
from marketing_platform.extensions.access import ExtensionAccess, Permission
from marketing_platform.security import BEIJING, permits
from marketing_platform.settings import Settings


@dataclass(frozen=True, slots=True)
class ActionIntent:
    idempotency_key: str
    action_type: str
    target: str
    payload: dict
    feature_key: str


@dataclass(frozen=True, slots=True)
class ActionReceipt:
    idempotency_key: str
    status: str
    external_id: str | None = None
    detail: str = ""


class ActionAdapter(Protocol):
    async def submit(self, intent: ActionIntent) -> ActionReceipt: ...


class ActionGateway:
    """所有带副作用的渠道动作必须经过这里。"""

    def __init__(
        self,
        feature_evaluator: FeatureFlagEvaluator,
        adapter: ActionAdapter,
        *,
        extension_id: str | None = None,
        access: ExtensionAccess | None = None,
    ) -> None:
        self.feature_evaluator = feature_evaluator
        self.adapter = adapter
        bound_id = getattr(adapter, "extension_id", None)
        if bound_id is not None and extension_id not in (None, bound_id):
            raise ValueError("Extension ID does not match the configured adapter")
        self.extension_id = bound_id if bound_id is not None else extension_id
        self.workspace_id = getattr(adapter, "workspace_id", None)
        self.access = access
        if self.extension_id is None and access is not None:
            raise ValueError("Bind an extension ID when providing extension access")

    async def submit(
        self,
        intent: ActionIntent,
        overrides: Overrides,
        dependencies: Dependencies | None = None,
        *,
        workspace_id: str | None = None,
    ) -> ActionReceipt:
        """The caller supplies trusted workspace settings, never a request body or manifest."""
        required = [intent.feature_key]
        if self.extension_id is not None:
            if self.workspace_id is not None and self.workspace_id != workspace_id:
                return ActionReceipt(intent.idempotency_key, "blocked", detail="workspace mismatch")
            permission = Permission(
                workspace_id or "", self.extension_id, intent.action_type, intent.feature_key
            )
            manifest = self.access.resolve(permission) if self.access is not None else None
            if manifest is None:
                return ActionReceipt(intent.idempotency_key, "blocked", detail="no active grant")
            required.extend(("bridge.plugin", *manifest.required_features))
        for key in dict.fromkeys(required):
            decision = self.feature_evaluator.evaluate(key, overrides, dependencies)
            if not decision.enabled:
                return ActionReceipt(
                    intent.idempotency_key, "blocked", detail=f"{key}: {decision.reason}"
                )
        return await self.adapter.submit(intent)


@dataclass(frozen=True, slots=True)
class WorkspaceGateway:
    """Entry point for trusted workers with an authenticated actor and a known target."""

    engine: AsyncEngine
    gateway: ActionGateway
    settings: Settings

    async def submit(
        self,
        intent: ActionIntent,
        actor: UUID,
        workspace: UUID,
        target: Target,
    ) -> ActionReceipt:
        # Keep the shared lock through a bounded submission. A configuration change
        # or revocation requires the same workspace's exclusive lock.
        submitted = False
        try:
            async with self.engine.begin() as db:
                await verify_role(db)
                await db.execute(
                    text("SELECT set_config('amp.account_id',:actor,true)"), {"actor": str(actor)}
                )
                denial = ActionReceipt(intent.idempotency_key, "blocked", detail="workspace access")
                if not await row(
                    db,
                    "SELECT 1 FROM memberships WHERE workspace_id=:ws AND account_id=:actor",
                    ws=workspace,
                    actor=actor,
                ):
                    return denial
                await scope_to(db, workspace)
                current = await row(
                    db,
                    "SELECT overrides,pauses FROM workspaces WHERE id=:ws FOR SHARE",
                    ws=workspace,
                )
                member = await row(
                    db,
                    "SELECT role FROM memberships m "
                    "JOIN accounts a ON a.id=m.account_id "
                    "WHERE workspace_id=:ws AND account_id=:actor AND a.enabled "
                    "AND (a.is_primary OR :team)",
                    ws=workspace,
                    actor=actor,
                    team=self.settings.team_enabled,
                )
                if not current or not member or not permits(member["role"], "actions.submit"):
                    return denial
                # The low-level gateway still verifies the separately issued extension grant.
                flags = effective(
                    current["overrides"],
                    current["pauses"],
                    target,
                    self.settings.instance_flags,
                    datetime.now(BEIJING),
                )
                async with asyncio.timeout(10):
                    submitted = True
                    return await self.gateway.submit(intent, flags, workspace_id=str(workspace))
        except (SQLAlchemyError, OSError, RuntimeError):
            if submitted:
                return ActionReceipt(
                    intent.idempotency_key, "unknown", detail="check original receipt"
                )
            return ActionReceipt(
                intent.idempotency_key, "blocked", detail="configuration unavailable"
            )
