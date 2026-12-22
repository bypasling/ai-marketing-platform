"""Resolve user and workspace from the current request, never from a write payload."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from marketing_platform.db import row, scope_to, verify_role
from marketing_platform.security import digest_token, permits

COOKIE = "amp_session"


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str, **headers: str):
        self.status, self.code, self.message, self.headers = status, code, message, headers
        super().__init__(code)


def protect_write(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin")
    if (
        request.headers.get("x-requested-with") != "MarketingConsole"
        or (origin is not None and origin != str(request.base_url).rstrip("/"))
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        raise Problem(403, "ORIGIN_REJECTED", "请从当前控制台重新提交。")


async def connection(request: Request) -> AsyncIterator[AsyncConnection]:
    protect_write(request)
    engine = request.app.state.engine
    if engine is None:
        raise Problem(503, "DATABASE_REQUIRED", "请先配置本机 PostgreSQL 并初始化账号。")
    async with engine.begin() as db:
        try:
            await verify_role(db)
        except RuntimeError as exc:
            raise Problem(503, "DATABASE_ROLE", "数据库运行账号权限过高。") from exc
        yield db


type DB = Annotated[AsyncConnection, Depends(connection, scope="function")]


@dataclass(frozen=True)
class Identity:
    id: UUID
    username: str
    digest: str
    personal_only: bool


async def identity(request: Request, db: DB) -> Identity:
    token = request.cookies.get(COOKIE, "")
    personal = not request.app.state.settings.team_enabled
    denied = Problem(401, "AUTH_REQUIRED", "登录已失效，请重新登录。")
    if not token or len(token) > 128:
        raise denied
    digest = digest_token(token)
    account = await row(
        db,
        "SELECT a.id,a.username,a.is_primary FROM sessions s "
        "JOIN accounts a ON s.account_id=a.id WHERE s.digest=:digest AND s.revoked_at IS NULL "
        "AND s.expires_at>now() AND a.enabled",
        digest=digest,
    )
    if not account or (personal and not account["is_primary"]):
        raise denied
    await db.execute(
        text("SELECT set_config('amp.account_id',:id,true)"), {"id": str(account["id"])}
    )
    return Identity(account["id"], account["username"], digest, personal)


type User = Annotated[Identity, Depends(identity, scope="function")]


@dataclass(frozen=True)
class Workspace:
    db: AsyncConnection
    user: Identity
    id: UUID
    role: str
    data: dict[str, Any]

    def require(self, permission: str) -> None:
        if not permits(self.role, permission):
            raise Problem(403, "FORBIDDEN", "当前角色没有此操作权限。")


async def workspace(
    request: Request,
    db: DB,
    user: User,
    workspace_id: Annotated[UUID, Header(alias="X-Workspace-ID")],
) -> Workspace:
    denied = Problem(403, "WORKSPACE_FORBIDDEN", "无法访问该工作区。")
    if not await row(
        db,
        "SELECT 1 FROM memberships WHERE workspace_id=:ws AND account_id=:user",
        ws=workspace_id,
        user=user.id,
    ):
        raise denied
    await scope_to(db, workspace_id)
    lock = "FOR SHARE" if request.method == "GET" else "FOR UPDATE"
    state = await row(db, f"SELECT * FROM workspaces WHERE id=:id {lock}", id=workspace_id)
    # Re-read after the workspace lock so a concurrent revocation cannot be missed.
    membership = await row(
        db,
        "SELECT role FROM memberships WHERE workspace_id=:ws AND account_id=:user",
        ws=workspace_id,
        user=user.id,
    )
    if not state or not membership:
        raise denied
    return Workspace(db, user, workspace_id, membership["role"], state)


type Scope = Annotated[Workspace, Depends(workspace, scope="function")]
