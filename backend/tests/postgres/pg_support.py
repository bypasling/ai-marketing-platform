"""The harness supplies a new cluster. Never use DATABASE_URL or a real account."""

from __future__ import annotations

import asyncio
import os
import secrets
import unittest
from functools import cache
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from marketing_platform import main

URL = os.environ.get("AMP_TEST_DATABASE_URL")
ROOT = "/api/v1"
MUTATE = {"X-Requested-With": "MarketingConsole"}


@cache
def prepare_cluster():
    from marketing_platform.application.workspaces import initialize
    from marketing_platform.db import migrate

    password = secrets.token_urlsafe(24)
    asyncio.run(migrate(URL))
    asyncio.run(migrate(URL))
    return password, asyncio.run(initialize(URL, "owner", password, "我的工作区"))


@unittest.skipUnless(URL, "Run scripts/verify_postgres.py for the isolated database tests")
class PostgresCase(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.password, cls.first = prepare_cluster()

    async def asyncSetUp(self):
        self.app, self.client = self.new_client()
        self.assertEqual((await self.login()).status_code, 200)
        self.name = "测试空间-" + uuid4().hex[:10]
        ws = await self.create_workspace(self.name)
        self.assertEqual(ws.status_code, 201, ws.text)
        self.ws = ws.json()["id"]
        self.client.headers["X-Workspace-ID"] = self.ws

    def new_client(self, *, team=False, secure=False):
        app = main.create_app(
            main.Settings(
                database_url=URL,
                team_enabled=team,
                app_env="production" if secure else "development",
            )
        )
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="https://test" if secure else "http://test",
            headers=MUTATE,
        )
        self.addAsyncCleanup(app.state.engine.dispose)
        self.addAsyncCleanup(client.aclose)
        return app, client

    async def login(self, client=None, user="owner", password=None):
        return await (client or self.client).post(
            ROOT + "/auth/login",
            json={
                "username": user,
                "password": password or self.password,
            },
        )

    async def create_workspace(self, name, key=None):
        return await self.client.post(
            ROOT + "/workspaces",
            json={"name": name},
            headers={"Idempotency-Key": key or uuid4().hex},
        )

    async def seed_other(self):
        from marketing_platform.security import hash_password

        uid, name, pwd = uuid4(), "other-" + uuid4().hex[:8], secrets.token_urlsafe(20)
        digest = await asyncio.to_thread(hash_password, pwd)
        async with self.app.state.engine.begin() as db:
            await db.execute(
                text("INSERT INTO accounts (id,username,password_hash) VALUES (:id,:name,:pw)"),
                {"id": uid, "name": name, "pw": digest},
            )
        return str(uid), name, pwd
