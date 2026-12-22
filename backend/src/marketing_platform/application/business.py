"""Shared rules for transactional operations within an authenticated workspace."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from marketing_platform.api.dependencies import Identity, Problem, Workspace
from marketing_platform.application.workspaces import audit
from marketing_platform.db import row, scope_to, verify_role
from marketing_platform.domain.acquisition import Signal, channel_key
from marketing_platform.domain.configuration import Target, effective
from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.security import BEIJING, local_time
from marketing_platform.settings import Settings

PRESET = (
    "kb.products",
    "kb.fact",
    "kb.icp",
    "source.form",
    "source.file",
    "source.change",
    "lead.filters",
    "lead.role",
    "lead.match",
    "lead.score",
    "lead.autopool",
    "ai.local",
    "ai.router",
    "ai.extract",
    "crm.account",
    "crm.deal",
    "crm.task",
    "report.funnel",
)


def public(value: Any) -> Any:
    if isinstance(value, datetime):
        return local_time(value)
    if isinstance(value, (date, UUID, Decimal)):
        return str(value)
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [public(item) for item in value]
    return value


def serialized(value: Any) -> str:
    return json.dumps(public(value), separators=(",", ":"), sort_keys=True, allow_nan=False)


def fingerprint(value: Any) -> str:
    return hashlib.sha256(serialized(value).encode()).hexdigest()


def missing(noun: str) -> Problem:
    return Problem(404, "NOT_FOUND", f"当前工作区没有这条{noun}。")


def changed(noun: str) -> Problem:
    return Problem(409, "OUTDATED", f"{noun}已更新，请刷新核对后再提交。")


@dataclass
class Business:
    ws: Workspace
    settings: Settings
    now: datetime

    @property
    def db(self) -> AsyncConnection:
        return self.ws.db

    @property
    def wid(self) -> UUID:
        return self.ws.id

    @property
    def actor(self) -> UUID:
        return self.ws.user.id

    def flags(self, signal: Signal | None = None) -> dict[str, bool]:
        target = (
            Target(channel=channel_key(signal.channel), account=signal.account)
            if signal
            else Target()
        )
        applied = effective(
            self.ws.data["overrides"],
            self.ws.data["pauses"],
            target,
            self.settings.instance_flags,
            self.now,
        )
        evaluator = FeatureFlagEvaluator()
        return {
            key: evaluator.evaluate(key, applied).enabled
            for key in (*PRESET, "source.hook", "ai.remote")
        }

    def require(self, *keys: str, signal: Signal | None = None) -> None:
        flags = self.flags(signal)
        if blocked := [k for k in keys if not flags[k]]:
            raise Problem(403, "FEATURE_OFF", "开关未生效或已暂停，请检查 " + "、".join(blocked))

    async def write(self, sql: str, **params: Any) -> None:
        await self.db.execute(text(sql), {"wid": self.wid, **params})

    async def event(self, name: str, entity: UUID, version: int, **payload: Any) -> None:
        await self.write(
            "INSERT INTO outbox(workspace_id,event_type,aggregate_id,version,payload) "
            "VALUES (:wid,:event,:id,:v,CAST(:data AS jsonb))",
            event=name,
            id=entity,
            v=version,
            data=serialized(payload),
        )

    async def log(self, action: str, reason: str, **details: Any) -> None:
        await audit(self.db, self.wid, self.actor, action, public({"reason": reason, **details}))

    async def once(
        self,
        route: str,
        key: str,
        payload: BaseModel,
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """Workspace writes hold its row lock until the receipt and audit commit together."""
        self.ws.require("acquisition.write")
        identity = {"actor": self.actor, "route": route, "key": key}
        digest = fingerprint(payload.model_dump(mode="json"))
        recorded = await row(
            self.db,
            "SELECT fingerprint,receipt FROM business_requests WHERE workspace_id=:wid "
            "AND actor_id=:actor AND route=:route AND request_key=:key",
            wid=self.wid,
            **identity,
        )
        if recorded:
            if recorded["fingerprint"] != digest:
                raise Problem(409, "KEY_CONFLICT", "该请求编号已用于不同内容。")
            return recorded["receipt"]
        result = public(await operation())
        await self.write(
            "INSERT INTO business_requests(workspace_id,actor_id,route,request_key,fingerprint,receipt) "
            "VALUES(:wid,:actor,:route,:key,:digest,CAST(:result AS jsonb))",
            **identity,
            digest=digest,
            result=serialized(result),
        )
        return result


async def bound_context(
    db: AsyncConnection, settings: Settings, wid: UUID, actor: UUID | None = None
) -> Business:
    """Internal jobs and signed sources use a prebound identity, never request-supplied headers."""
    await verify_role(db)
    await scope_to(db, wid)
    workspace = await row(db, "SELECT * FROM workspaces WHERE id=:id FOR UPDATE", id=wid)
    query = (
        "SELECT a.id,a.username,m.role FROM memberships m JOIN accounts a ON a.id=m.account_id "
        "WHERE m.workspace_id=:wid AND a.enabled AND (a.is_primary OR :team) AND "
    )
    if actor is None:
        membership = await row(db, query + "a.is_primary AND m.role='owner'", wid=wid, team=False)
    else:
        membership = await row(
            db, query + "a.id=:actor", wid=wid, team=settings.team_enabled, actor=actor
        )
    if not workspace or not membership:
        raise Problem(403, "BINDING_DENIED", "工作区或执行账号已失效。")
    user = Identity(membership["id"], membership["username"], "", not settings.team_enabled)
    return Business(
        Workspace(db, user, wid, membership["role"], workspace), settings, datetime.now(BEIJING)
    )
