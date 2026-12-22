"""Authenticated workspaces and reserved membership management."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from marketing_platform.api.dependencies import DB, Problem, Scope, User, Workspace
from marketing_platform.application.workspaces import audit, create_workspace
from marketing_platform.db import row, rows
from marketing_platform.security import PERMISSIONS, Role, local_time

router = APIRouter(prefix="/api/v1", tags=["workspaces"])


class WorkspaceName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)


class MemberRole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role


class MemberAdd(MemberRole):
    username: str = Field(min_length=3, max_length=96)


@router.get("/workspaces")
async def list_workspaces(db: DB, user: User):
    result = await rows(
        db,
        "SELECT w.id,w.name,m.role FROM workspaces w JOIN memberships m "
        "ON m.workspace_id=w.id WHERE m.account_id=:actor "
        "ORDER BY w.created_at,w.id",
        actor=user.id,
    )
    restricted = {"members.manage", "owners.manage"} if user.personal_only else set()
    return [
        item | {"permissions": sorted(PERMISSIONS[item["role"]] - restricted)} for item in result
    ]


@router.post("/workspaces", status_code=201)
async def add_workspace(
    body: WorkspaceName,
    db: DB,
    user: User,
    key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9._:-]{1,128}$")],
):
    try:
        uid = await create_workspace(db, user.id, body.name, key)
    except ValueError as exc:
        raise Problem(409, "IDEMPOTENCY_CONFLICT", str(exc)) from exc
    return {"id": uid, "name": body.name, "role": "owner"}


@router.patch("/workspaces/current")
async def rename_workspace(body: WorkspaceName, ws: Scope):
    ws.require("workspace.rename")
    await ws.db.execute(
        text("UPDATE workspaces SET name=:name WHERE id=:ws"), {"name": body.name, "ws": ws.id}
    )
    await audit(
        ws.db, ws.id, ws.user.id, "workspace.renamed", {"from": ws.data["name"], "to": body.name}
    )
    return {"id": ws.id, "name": body.name}


@router.get("/members")
async def members(ws: Scope):
    ws.require("members.read")
    return await rows(
        ws.db,
        "SELECT a.id,a.username,m.role FROM memberships m "
        "JOIN accounts a ON a.id=m.account_id WHERE m.workspace_id=:wid "
        "ORDER BY m.created_at,a.id",
        wid=ws.id,
    )


def allow_member_change(ws: Workspace, *roles: str) -> None:
    if ws.user.personal_only:
        raise Problem(403, "PERSONAL_ONLY", "个人模式下不可变更成员。")
    ws.require("members.manage")
    if any(role in {"owner", "admin"} for role in roles):
        ws.require("owners.manage")


@router.post("/members", status_code=201)
async def add_member(body: MemberAdd, ws: Scope):
    allow_member_change(ws, body.role)
    account = await row(
        ws.db,
        "SELECT id,username FROM accounts WHERE username=:name AND enabled",
        name=body.username.strip().lower(),
    )
    if not account:
        raise Problem(404, "ACCOUNT_MISSING", "未找到已启用的账号。")
    changed = await row(
        ws.db,
        "INSERT INTO memberships(workspace_id,account_id,role) "
        "VALUES (:wid,:id,:role) ON CONFLICT DO NOTHING RETURNING role",
        wid=ws.id,
        id=account["id"],
        role=body.role,
    )
    if not changed:
        raise Problem(409, "ALREADY_MEMBER", "该账号已经属于当前工作区。")
    await audit(
        ws.db, ws.id, ws.user.id, "member.added", {"member": str(account["id"]), "role": body.role}
    )
    return account | changed


async def edit_member(ws: Workspace, account_id: UUID, role: Role | None) -> None:
    allow_member_change(ws)
    member = await row(
        ws.db,
        "SELECT m.role,a.is_primary FROM memberships m "
        "JOIN accounts a ON a.id=m.account_id "
        "WHERE m.workspace_id=:wid AND m.account_id=:id",
        wid=ws.id,
        id=account_id,
    )
    if not member:
        raise Problem(404, "MEMBER_MISSING", "该工作区没有此成员。")
    allow_member_change(ws, member["role"], role or "")
    if member["role"] == "owner" and role != "owner":
        other = await row(
            ws.db,
            "SELECT 1 FROM memberships m JOIN accounts a ON a.id=m.account_id "
            "WHERE m.workspace_id=:wid AND m.role='owner' "
            "AND m.account_id<>:id AND a.enabled LIMIT 1",
            wid=ws.id,
            id=account_id,
        )
        if member["is_primary"] or not other:
            raise Problem(409, "OWNER_REQUIRED", "须保留初始所有者和至少一名有效所有者。")
    if role:
        await ws.db.execute(
            text("UPDATE memberships SET role=:role WHERE workspace_id=:wid AND account_id=:id"),
            {"wid": ws.id, "id": account_id, "role": role},
        )
    else:
        await ws.db.execute(
            text("DELETE FROM memberships WHERE workspace_id=:wid AND account_id=:id"),
            {"wid": ws.id, "id": account_id},
        )
    await audit(
        ws.db,
        ws.id,
        ws.user.id,
        "member.changed" if role else "member.removed",
        {"member": str(account_id), "from": member["role"], "to": role},
    )


@router.patch("/members/{account_id}")
async def change_role(account_id: UUID, body: MemberRole, ws: Scope):
    await edit_member(ws, account_id, body.role)
    return {"id": account_id, "role": body.role}


@router.delete("/members/{account_id}", status_code=204)
async def remove_member(account_id: UUID, ws: Scope) -> None:
    await edit_member(ws, account_id, None)


@router.get("/audit")
async def history(
    ws: Scope,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    ws.require("audit.read")
    result = await rows(
        ws.db,
        "SELECT e.id,e.action,e.detail,e.created_at,a.username "
        "FROM audit_events e JOIN accounts a ON a.id=e.actor_id "
        "WHERE e.workspace_id=:wid AND e.id<:before "
        "ORDER BY e.id DESC LIMIT :limit",
        wid=ws.id,
        before=before or (2**63 - 1),
        limit=limit,
    )
    return [r | {"created_at": local_time(r["created_at"])} for r in result]
