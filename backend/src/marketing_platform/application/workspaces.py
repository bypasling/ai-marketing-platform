"""Workspace creation and local first-account provisioning."""

import asyncio
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from marketing_platform.db import engine_for, row, scope_to, verify_role
from marketing_platform.security import USERNAME, hash_password


async def audit(
    db: AsyncConnection, workspace: UUID, actor: UUID, action: str, detail: dict[str, Any]
) -> None:
    await db.execute(
        text(
            "INSERT INTO audit_events(workspace_id, actor_id, action, detail) "
            "VALUES (:workspace, :actor, :action, CAST(:data AS jsonb))"
        ),
        {"workspace": workspace, "actor": actor, "action": action, "data": json.dumps(detail)},
    )


async def create_workspace(db: AsyncConnection, actor: UUID, name: str, key: str) -> UUID:
    # Serialize concurrent replays for the same creator before looking up the key.
    await db.execute(text("SELECT id FROM accounts WHERE id=:actor FOR UPDATE"), {"actor": actor})
    current = await row(
        db,
        "SELECT id,original_name FROM workspaces WHERE created_by=:actor AND create_key=:key",
        actor=actor,
        key=key,
    )
    if current:
        if current["original_name"] != name:
            raise ValueError("该请求编号已用于其他工作区。")
        return current["id"]
    uid = uuid4()
    await scope_to(db, uid)
    await db.execute(
        text(
            "INSERT INTO workspaces(id,name,created_by,create_key,original_name) "
            "VALUES (:id,:name,:actor,:key,:name)"
        ),
        {"id": uid, "name": name, "actor": actor, "key": key},
    )
    await db.execute(
        text("INSERT INTO memberships(workspace_id,account_id,role) VALUES (:id,:actor,'owner')"),
        {"id": uid, "actor": actor},
    )
    await audit(db, uid, actor, "workspace.created", {"name": name})
    return uid


async def initialize(url: str, username: str, password: str, name: str) -> UUID:
    """CLI only. Database constraints and a transaction prevent concurrent first owners."""
    username, name = username.strip().lower(), name.strip()
    if not USERNAME.fullmatch(username) or not 1 <= len(name) <= 80:
        raise ValueError("账号须为 3 至 96 个英文、数字或常用邮箱字符，工作区名须为 1 至 80 字。")
    encoded = await asyncio.to_thread(hash_password, password)
    engine = engine_for(url)
    try:
        async with engine.begin() as db:
            await verify_role(db)
            await db.execute(text("SELECT pg_advisory_xact_lock(92715403)"))
            if await db.scalar(text("SELECT EXISTS (SELECT 1 FROM accounts)")):
                raise ValueError("已完成初始化，不能重复创建首个账号。")
            uid = uuid4()
            await db.execute(
                text(
                    "INSERT INTO accounts(id,username,password_hash,is_primary) "
                    "VALUES (:id,:username,:hash,true)"
                ),
                {"id": uid, "username": username, "hash": encoded},
            )
            return await create_workspace(db, uid, name, uuid4().hex)
    finally:
        await engine.dispose()
