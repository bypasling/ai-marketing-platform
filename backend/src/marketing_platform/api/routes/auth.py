"""Cookie sessions, no HTTP signup or account bootstrap."""

import asyncio
import secrets
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from marketing_platform.api.dependencies import COOKIE, DB, Problem, User
from marketing_platform.db import row
from marketing_platform.security import digest_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["account"])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=96)
    password: Annotated[SecretStr, Field(min_length=1, max_length=256)]


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(24))


def valid(encoded: str | None, password: str) -> bool:
    return verify_password(encoded or dummy_hash(), password) and encoded is not None


async def attempt_limits(username: str, request: Request, db: DB) -> dict[str, int]:
    peer = request.client.host if request.client else "local"
    buckets = {digest_token("user/" + username): 5, digest_token("peer/" + peer): 40}
    await db.execute(text("DELETE FROM login_limits WHERE expires_at<=now()"))
    for bucket in sorted(buckets):
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,1))"), {"key": bucket}
        )
        count = await row(
            db,
            "SELECT failures,ceil(extract(epoch FROM expires_at-now())) AS delay "
            "FROM login_limits WHERE bucket=:bucket AND expires_at>now()",
            bucket=bucket,
        )
        if count and count["failures"] >= buckets[bucket]:
            raise Problem(
                429,
                "LOGIN_LIMIT",
                "尝试次数过多，请稍后再试。",
                **{"Retry-After": str(max(1, int(count["delay"])))},
            )
    return buckets


async def denied(request: Request, db: DB, buckets: dict[str, int]) -> JSONResponse:
    for bucket in buckets:
        await db.execute(
            text(
                "INSERT INTO login_limits(bucket,failures,expires_at) "
                "VALUES (:bucket,1,now()+interval '5 minutes') ON CONFLICT(bucket) "
                "DO UPDATE SET failures=login_limits.failures+1"
            ),
            {"bucket": bucket},
        )
    # Return a response so failed attempts commit instead of rolling back.
    return JSONResponse(
        {
            "code": "INVALID_CREDENTIALS",
            "message": "账号或密码有误。",
            "trace_id": request.state.trace_id,
        },
        status_code=401,
    )


@router.post("/login", response_model=None)
async def login(body: Credentials, request: Request, response: Response, db: DB):
    username = body.username.strip().lower()
    settings = request.app.state.settings
    buckets = await attempt_limits(username, request, db)
    account = await row(
        db,
        "SELECT id,username,password_hash FROM accounts "
        "WHERE username=:username AND enabled AND (is_primary OR :team) "
        "FOR SHARE",
        username=username,
        team=settings.team_enabled,
    )
    encoded = account["password_hash"] if account else None
    verified = await asyncio.to_thread(valid, encoded, body.password.get_secret_value())
    if not verified or not account:
        return await denied(request, db, buckets)
    await db.execute(
        text("DELETE FROM login_limits WHERE bucket=:key"),
        {"key": digest_token("user/" + username)},
    )
    await db.execute(text("DELETE FROM sessions WHERE expires_at<=now() OR revoked_at IS NOT NULL"))
    previous = request.cookies.get(COOKIE)
    if previous:
        await db.execute(
            text("DELETE FROM sessions WHERE digest=:key"), {"key": digest_token(previous)}
        )
    token = secrets.token_urlsafe(32)
    seconds = settings.session_hours * 3600
    await db.execute(
        text(
            "INSERT INTO sessions(digest,account_id,expires_at) "
            "VALUES (:digest,:id,now()+make_interval(secs => :seconds))"
        ),
        {"digest": digest_token(token), "id": account["id"], "seconds": seconds},
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=seconds,
        httponly=True,
        samesite="strict",
        secure=settings.app_env != "development",
        path="/",
    )
    return {"id": account["id"], "username": username, "personal_only": not settings.team_enabled}


@router.get("/me")
async def me(user: User):
    return {"id": user.id, "username": user.username, "personal_only": user.personal_only}


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: DB, user: User) -> None:
    await db.execute(
        text("UPDATE sessions SET revoked_at=now() WHERE digest=:key"), {"key": user.digest}
    )
    response.delete_cookie(
        COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.app_env != "development",
    )


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: Annotated[SecretStr, Field(min_length=1, max_length=256)]
    new_password: Annotated[SecretStr, Field(min_length=12, max_length=256)]


@router.post("/password", status_code=204, response_model=None)
async def change_password(body: PasswordChange, request: Request, db: DB, user: User):
    buckets = await attempt_limits(user.username, request, db)
    account = await row(
        db, "SELECT password_hash FROM accounts WHERE id=:id AND enabled FOR UPDATE", id=user.id
    )
    old, new = body.current_password.get_secret_value(), body.new_password.get_secret_value()
    if not account or not await asyncio.to_thread(verify_password, account["password_hash"], old):
        return await denied(request, db, buckets)
    if old == new or not new.strip():
        raise Problem(422, "PASSWORD_INVALID", "新密码不得为空或与原密码相同。")
    encoded = await asyncio.to_thread(hash_password, new)
    await db.execute(
        text("UPDATE accounts SET password_hash=:hash WHERE id=:id"),
        {"hash": encoded, "id": user.id},
    )
    await db.execute(
        text("UPDATE sessions SET revoked_at=now() WHERE account_id=:id AND revoked_at IS NULL"),
        {"id": user.id},
    )
    await db.execute(
        text("DELETE FROM login_limits WHERE bucket=:key"),
        {"key": digest_token("user/" + user.username)},
    )
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.app_env != "development",
    )
    return response
