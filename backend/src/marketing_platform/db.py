"""Database connection and explicit, transactional Alembic upgrades."""

from typing import Any
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine


def engine_for(url: str) -> AsyncEngine:
    if not url.startswith("postgresql+asyncpg://"):
        raise ValueError("Use a postgresql+asyncpg database URL.")
    return create_async_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "server_settings": {"timezone": "Asia/Shanghai"},
            "timeout": 5,
            "command_timeout": 15,
        },
    )


def _upgrade(connection: Connection) -> None:
    cfg = Config()
    cfg.set_main_option("script_location", "marketing_platform:migrations")
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


async def verify_role(db: AsyncConnection) -> None:
    if await db.scalar(
        text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
    ):
        raise RuntimeError("Use an ordinary PostgreSQL role without BYPASSRLS.")


async def migrate(url: str) -> None:
    engine = engine_for(url)
    try:
        async with engine.begin() as db:
            await verify_role(db)
            await db.execute(text("SELECT pg_advisory_xact_lock(92715402)"))
            await db.run_sync(_upgrade)
    finally:
        await engine.dispose()


async def scope_to(db: AsyncConnection, workspace: UUID) -> None:
    await db.execute(
        text("SELECT set_config('amp.workspace_id', :id, true)"), {"id": str(workspace)}
    )


async def row(db: AsyncConnection, sql: str, **params: Any) -> dict[str, Any] | None:
    result = (await db.execute(text(sql), params)).mappings().one_or_none()
    return dict(result) if result is not None else None


async def rows(db: AsyncConnection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in (await db.execute(text(sql), params)).mappings()]
