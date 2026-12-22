"""The harness supplies a new cluster. Never use DATABASE_URL or a real account."""

from __future__ import annotations

import asyncio
import os
import secrets
import unittest
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from marketing_platform import main

URL = os.environ.get("AMP_TEST_DATABASE_URL")
ROOT = "/api/v1"
MUTATE = {"X-Requested-With": "MarketingConsole"}


@unittest.skipUnless(URL, "Run scripts/verify_postgres.py for the isolated database tests")
class PostgresTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        from marketing_platform.application.workspaces import initialize
        from marketing_platform.db import migrate

        cls.password = secrets.token_urlsafe(24)
        asyncio.run(migrate(URL))
        asyncio.run(migrate(URL))
        cls.first = asyncio.run(initialize(URL, "owner", cls.password, "我的工作区"))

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

    async def test_migration_and_one_time_initialization(self):
        from marketing_platform.application.workspaces import initialize

        with self.assertRaises(ValueError):
            await initialize(URL, "new-owner", secrets.token_urlsafe(18), "second")
        async with self.app.state.engine.begin() as db:
            self.assertEqual(await db.scalar(text("SHOW timezone")), "Asia/Shanghai")
            self.assertEqual(
                await db.scalar(text("SELECT count(*) FROM accounts WHERE is_primary")), 1
            )
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM alembic_version")), 1)
            account = (
                (await db.execute(text("SELECT * FROM accounts WHERE is_primary"))).mappings().one()
            )
            self.assertTrue(account["password_hash"].startswith("$argon2id$"))
            self.assertNotIn(self.password, account["password_hash"])
            self.assertNotIn(
                self.client.cookies["amp_session"],
                str((await db.execute(text("SELECT * FROM sessions"))).all()),
            )

    async def test_session_logout_expiry_and_web_credentials(self):
        _, browser = self.new_client(secure=True)
        denied = await self.login(browser, password="wrong")
        self.assertEqual(denied.status_code, 401)
        success = await self.login(browser, user="OWNER")
        cookie = success.headers["set-cookie"].lower()
        for part in ("httponly", "samesite=strict", "secure"):
            self.assertIn(part, cookie)
        self.assertNotIn("password", success.text)
        self.assertNotIn(browser.cookies["amp_session"], success.text)
        self.assertEqual((await browser.get(ROOT + "/auth/me")).json()["username"], "owner")
        stolen = browser.cookies["amp_session"]
        self.assertEqual((await browser.post(ROOT + "/auth/logout")).status_code, 204)
        browser.cookies.set("amp_session", stolen)
        self.assertEqual((await browser.get(ROOT + "/auth/me")).status_code, 401)
        from marketing_platform.security import digest_token

        async with self.app.state.engine.begin() as db:
            await db.execute(
                text(
                    "UPDATE sessions SET expires_at=now()-interval '1 minute' WHERE digest=:digest"
                ),
                {"digest": digest_token(self.client.cookies["amp_session"])},
            )
        self.assertEqual((await self.client.get(ROOT + "/workspaces")).status_code, 401)

    async def test_request_validation_and_cross_site_protection(self):
        _, browser = self.new_client()
        response = await browser.post(
            ROOT + "/auth/login",
            headers={"Origin": "https://other.invalid"},
            json={"username": "owner", "password": self.password},
        )
        self.assertEqual(response.status_code, 403)
        browser.headers.pop("X-Requested-With")
        self.assertEqual((await self.login(browser)).status_code, 403)
        malformed = await browser.post(
            ROOT + "/auth/login", headers=MUTATE, json={"username": [], "password": self.password}
        )
        self.assertEqual(malformed.status_code, 422)
        self.assertNotIn(self.password, malformed.text)
        self.assertEqual((await browser.post(ROOT + "/auth/register")).status_code, 404)
        self.assertEqual((await browser.post(ROOT + "/auth/bootstrap")).status_code, 404)
        self.assertEqual((await browser.get(ROOT + "/features")).status_code, 401)

    async def test_login_rate_limit_is_persistent(self):
        account = "unknown-" + uuid4().hex[:6]
        _, browser = self.new_client()
        for _ in range(5):
            self.assertEqual((await self.login(browser, account)).status_code, 401)
        _, fresh = self.new_client()
        limited = await self.login(fresh, account)
        self.assertEqual(limited.status_code, 429)
        self.assertTrue(int(limited.headers["retry-after"]) > 0)

    async def test_personal_mode_enforced_even_for_an_old_session(self):
        uid, name, pwd = await self.seed_other()
        _, secondary = self.new_client()
        self.assertEqual((await self.login(secondary, name, pwd)).status_code, 401)
        _, team = self.new_client(team=True)
        self.assertEqual((await self.login(team, name, pwd)).status_code, 200)
        secondary.cookies.update(team.cookies)
        self.assertEqual((await secondary.get(ROOT + "/auth/me")).status_code, 401)
        self.assertTrue((await self.client.get(ROOT + "/auth/me")).json()["personal_only"])
        members = await self.client.get(ROOT + "/members")
        self.assertEqual(len(members.json()), 1)
        for method, path, payload in (
            ("POST", "", {"username": name, "role": "viewer"}),
            ("PATCH", "/" + uid, {"role": "admin"}),
            ("DELETE", "/" + uid, None),
        ):
            result = await self.client.request(method, ROOT + "/members" + path, json=payload)
            self.assertEqual(result.status_code, 403, result.text)
            self.assertEqual(result.json()["code"], "PERSONAL_ONLY")

    async def test_idempotency_and_workspace_scope(self):
        key = uuid4().hex
        req = await self.create_workspace("另一个工作区", key)
        again = await self.create_workspace("另一个工作区", key)
        self.assertEqual(req.json(), again.json())
        self.assertEqual((await self.create_workspace("改变输入", key)).status_code, 409)
        listed = (await self.client.get(ROOT + "/workspaces")).json()
        self.assertEqual(sum(w["id"] == req.json()["id"] for w in listed), 1)
        self.assertEqual(
            (
                await self.client.get(ROOT + "/members", headers={"X-Workspace-ID": str(uuid4())})
            ).status_code,
            403,
        )
        self.client.headers.pop("X-Workspace-ID")
        self.assertEqual((await self.client.get(ROOT + "/members")).status_code, 422)

    async def test_membership_changes_and_rls_do_not_cross_workspaces(self):
        uid, name, password = await self.seed_other()
        _, owner = self.new_client(team=True)
        await self.login(owner)
        owner.headers["X-Workspace-ID"] = self.ws
        result = await owner.post(ROOT + "/members", json={"username": name, "role": "viewer"})
        self.assertEqual(result.status_code, 201, result.text)
        _, member = self.new_client(team=True)
        await self.login(member, name, password)
        member.headers["X-Workspace-ID"] = self.ws
        self.assertEqual(
            [w["id"] for w in (await member.get(ROOT + "/workspaces")).json()], [self.ws]
        )
        self.assertEqual((await member.get(ROOT + "/members")).status_code, 200)
        self.assertEqual(
            (
                await member.get(ROOT + "/members", headers={"X-Workspace-ID": str(self.first)})
            ).status_code,
            403,
        )
        self.assertEqual(
            (await member.patch(ROOT + "/members/" + uid, json={"role": "admin"})).status_code, 403
        )
        owner_id = (await owner.get(ROOT + "/auth/me")).json()["id"]
        self.assertEqual((await owner.delete(ROOT + "/members/" + owner_id)).status_code, 409)
        self.assertEqual(
            (await owner.patch(ROOT + "/members/" + uid, json={"role": "operator"})).status_code,
            200,
        )
        self.assertEqual((await owner.delete(ROOT + "/members/" + uid)).status_code, 204)
        self.assertEqual((await member.get(ROOT + "/members")).status_code, 403)
        async with self.app.state.engine.begin() as db:
            for table in ("workspaces", "memberships", "feature_versions", "audit_events"):
                self.assertEqual(await db.scalar(text(f"SELECT count(*) FROM {table}")), 0)
            self.assertFalse(
                await db.scalar(
                    text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
                )
            )
            await db.execute(
                text("SELECT set_config('amp.workspace_id',:wid,true)"), {"wid": self.ws}
            )
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM workspaces")), 1)
            self.assertGreaterEqual(await db.scalar(text("SELECT count(*) FROM audit_events")), 3)
        async with self.app.state.engine.begin() as db:
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM workspaces")), 0)

    async def test_versioned_preview_survives_a_fresh_app_and_restores_as_new_revision(self):
        path = ROOT + "/features"
        initial = await self.client.get(path)
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertEqual(initial.headers["etag"], '"0"')
        self.assertEqual(len(initial.json()["flags"]), 201)
        body = {
            "scope": {"kind": "workspace"},
            "changes": {"publish.schedule": True},
            "reason": "测试配置变更",
        }
        preview = await self.client.post(path + "/preview", json=body)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["flags"]["publish.schedule"]["state"], "waiting")
        self.assertFalse(
            (await self.client.get(path)).json()["flags"]["publish.schedule"]["enabled"]
        )
        self.assertEqual((await self.client.patch(path, json=body)).status_code, 428)
        saved = await self.client.patch(path, headers={"If-Match": '"0"'}, json=body)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.headers["etag"], '"1"')
        self.assertEqual(
            saved.json()["flags"]["publish.schedule"]["missing_dependencies"], ["publish.post"]
        )
        body["changes"] = {"publish.post": True}
        stale = await self.client.patch(path, headers={"If-Match": '"0"'}, json=body)
        self.assertEqual(stale.status_code, 412)
        active = await self.client.patch(path, headers={"If-Match": '"1"'}, json=body)
        self.assertTrue(active.json()["flags"]["publish.schedule"]["enabled"])
        _, fresh = self.new_client()
        fresh.cookies.update(self.client.cookies)
        fresh.headers["X-Workspace-ID"] = self.ws
        self.assertEqual((await fresh.get(path)).json()["version"], 2)
        restore = await fresh.post(
            path + "/versions/1/restore", headers={"If-Match": '"2"'}, json={"reason": "还原上一版"}
        )
        self.assertEqual(restore.status_code, 200, restore.text)
        self.assertEqual(restore.json()["version"], 3)
        self.assertFalse(restore.json()["flags"]["publish.schedule"]["enabled"])
        versions = (await fresh.get(path + "/versions")).json()
        self.assertEqual([v["version"] for v in versions], [3, 2, 1])
        self.assertTrue(versions[0]["created_at"].endswith("+08:00"))
        log = (await fresh.get(ROOT + "/audit")).json()
        self.assertEqual(len(log), 4)
        self.assertEqual(log[0]["action"], "features.restored")
        self.assertNotIn("password", str(log))
        self.assertNotIn("snapshot", str(log))

    async def test_strict_configuration_and_scope_expiry(self):
        path = ROOT + "/features"
        headers = {"If-Match": '"0"'}
        body = {
            "scope": {"kind": "workspace"},
            "changes": {"source.file": True},
            "reason": "开启导入",
        }
        invalid = [
            {"scope": {"kind": "instance"}},
            {"scope": {"kind": "account"}},
            {"scope": {"kind": "workspace", "id": "another"}},
            {"changes": {"bad.flag": True}},
            {"changes": {"source.file": "yes"}},
            {"changes": {}},
            {"simulation_only": True},
            {"reason": " "},
            {"scope": {"kind": "run", "id": "sprint"}},
            {"scope": {"kind": "run", "id": "sprint"}, "expires_at": "2099-01-01T00:00:00"},
            {"scope": {"kind": "run", "id": "sprint"}, "expires_at": "1999-01-01T00:00:00+08:00"},
            {"granted": True},
            {"dependencies": {}},
        ]
        for patch in invalid:
            with self.subTest(patch=patch):
                res = await self.client.patch(path, json=body | patch, headers=headers)
                self.assertEqual(res.status_code, 422, res.text[:180])
        fresh = await self.client.get(path)
        self.assertEqual(fresh.json()["version"], 0)
        self.assertEqual(len((await self.client.get(ROOT + "/audit")).json()), 1)

    async def test_more_specific_settings_pause_and_inheritance_do_not_leak(self):
        path = ROOT + "/features"

        async def change(version, scope, changes):
            result = await self.client.patch(
                path,
                json={"scope": scope, "changes": changes, "reason": "测试继承"},
                headers={"If-Match": f'"{version}"'},
            )
            self.assertEqual(result.status_code, 200, result.text[:200])

        async def flags(account):
            response = await self.client.get(path, params={"account": account})
            self.assertEqual(response.status_code, 200, response.text[:200])
            return response.json()["flags"]

        await change(0, {"kind": "workspace"}, {"publish.post": True, "publish.schedule": True})
        await change(1, {"kind": "account", "id": "A"}, {"publish.post": False})
        self.assertFalse((await flags("A"))["publish.schedule"]["enabled"])
        self.assertTrue((await flags("B"))["publish.schedule"]["enabled"])
        await change(2, {"kind": "account", "id": "A"}, {"publish.post": None})
        self.assertEqual((await flags("A"))["publish.post"]["source_scope"], "workspace")
        paused = await self.client.post(
            path + "/pauses",
            json={
                "scope": {"kind": "account", "id": "A"},
                "key": "publish.post",
                "reason": "账号检修",
            },
            headers={"If-Match": '"3"'},
        )
        self.assertEqual(paused.status_code, 201, paused.text[:200])
        pid = paused.json()["pause_id"]
        self.assertEqual((await flags("A"))["publish.post"]["state"], "paused")
        self.assertFalse((await flags("A"))["publish.schedule"]["enabled"])
        self.assertTrue((await flags("B"))["publish.post"]["enabled"])
        restored = await self.client.post(
            path + "/versions/1/restore", headers={"If-Match": '"4"'}, json={"reason": "仅还原配置"}
        )
        self.assertEqual(restored.status_code, 200, restored.text[:200])
        self.assertEqual((await flags("A"))["publish.post"]["state"], "paused")
        release = await self.client.post(
            path + f"/pauses/{pid}/release",
            json={"reason": "检修完成"},
            headers={"If-Match": '"5"'},
        )
        self.assertEqual(release.status_code, 200, release.text[:200])
        self.assertTrue((await flags("A"))["publish.post"]["enabled"])
        other = await self.client.get(path, headers={"X-Workspace-ID": str(self.first)})
        self.assertEqual(other.json()["version"], 0)
        self.assertFalse(other.json()["flags"]["publish.post"]["enabled"])
        self.assertEqual(
            (
                await self.client.get(
                    path + "/versions", headers={"X-Workspace-ID": str(self.first)}
                )
            ).json(),
            [],
        )

    async def test_concurrent_writes_only_one_succeeds(self):
        path = ROOT + "/features"

        async def write(key):
            return await self.client.patch(
                path,
                json={"scope": {"kind": "workspace"}, "changes": {key: True}, "reason": "测试并发"},
                headers={"If-Match": '"0"'},
            )

        results = await asyncio.gather(write("lead.score"), write("source.file"))
        self.assertEqual(sorted(r.status_code for r in results), [200, 412])
        self.assertEqual(len((await self.client.get(path + "/versions")).json()), 1)
        self.assertEqual(len((await self.client.get(ROOT + "/audit")).json()), 2)

    async def test_permission_rechecked_on_every_configuration_write(self):
        uid, name, password = await self.seed_other()
        _, owner = self.new_client(team=True)
        _, member = self.new_client(team=True)
        await self.login(owner)
        await self.login(member, name, password)
        owner.headers["X-Workspace-ID"] = member.headers["X-Workspace-ID"] = self.ws
        result = await owner.post(ROOT + "/members", json={"username": name, "role": "operator"})
        self.assertEqual(result.status_code, 201)
        body = {
            "scope": {"kind": "workspace"},
            "changes": {"lead.enrich": True},
            "reason": "测试权限",
        }
        saved = await member.patch(ROOT + "/features", json=body, headers={"If-Match": '"0"'})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(
            (await owner.patch(ROOT + "/members/" + uid, json={"role": "viewer"})).status_code, 200
        )
        self.assertEqual((await member.get(ROOT + "/features")).status_code, 200)
        denied = await member.patch(ROOT + "/features", json=body, headers={"If-Match": '"1"'})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual((await member.get(ROOT + "/audit")).status_code, 403)
        self.assertEqual(
            (
                await member.post(
                    ROOT + "/features/pauses",
                    json={"scope": {"kind": "workspace"}, "key": "lead.enrich", "reason": "test"},
                    headers={"If-Match": '"1"'},
                )
            ).status_code,
            403,
        )

    async def test_db_backed_gateway_rechecks_stops_and_membership(self):
        from unittest.mock import AsyncMock
        from uuid import UUID

        from marketing_platform.domain.configuration import Target
        from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
        from marketing_platform.gateway import action_gateway as ag

        self.assertTrue(hasattr(ag, "WorkspaceGateway"))
        owner = UUID((await self.client.get(ROOT + "/auth/me")).json()["id"])
        adapter = AsyncMock(spec=ag.ActionAdapter)
        adapter.submit.return_value = ag.ActionReceipt("demo", "simulated")
        gateway = ag.WorkspaceGateway(
            self.app.state.engine,
            ag.ActionGateway(FeatureFlagEvaluator(), adapter),
            self.app.state.settings,
        )
        intent = ag.ActionIntent("demo", "lead.enrich", "sample-1", {}, "lead.enrich")

        async def send(user, account):
            return await gateway.submit(intent, user, UUID(self.ws), Target(account=account))

        self.assertEqual((await send(owner, "A")).status, "blocked")
        result = await self.client.patch(
            ROOT + "/features",
            headers={"If-Match": '"0"'},
            json={
                "scope": {"kind": "workspace"},
                "changes": {"lead.enrich": True},
                "reason": "本机联调",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual((await send(uuid4(), "A")).status, "blocked")
        self.assertEqual((await send(owner, "A")).status, "simulated")
        await self.client.post(
            ROOT + "/features/pauses",
            headers={"If-Match": '"1"'},
            json={
                "scope": {"kind": "account", "id": "A"},
                "key": "lead.enrich",
                "reason": "暂停账号",
            },
        )
        self.assertEqual((await send(owner, "A")).status, "blocked")
        self.assertEqual((await send(owner, "B")).status, "simulated")
        self.assertEqual(adapter.submit.await_count, 2)

    async def test_password_change_revokes_all_sessions(self):
        _, name, old = await self.seed_other()
        _, one = self.new_client(team=True)
        _, two = self.new_client(team=True)
        self.assertEqual((await self.login(one, name, old)).status_code, 200)
        self.assertEqual((await self.login(two, name, old)).status_code, 200)
        new = secrets.token_urlsafe(20)
        endpoint = ROOT + "/auth/password"
        req = await one.post(endpoint, json={"current_password": "incorrect", "new_password": new})
        self.assertEqual(req.status_code, 401)
        self.assertNotIn(new, req.text)
        self.assertEqual((await two.get(ROOT + "/auth/me")).status_code, 200)
        req = await one.post(endpoint, json={"current_password": old, "new_password": new})
        self.assertEqual(req.status_code, 204)
        for client in (one, two):
            self.assertEqual((await client.get(ROOT + "/auth/me")).status_code, 401)
        self.assertEqual((await self.login(one, name, old)).status_code, 401)
        self.assertEqual((await self.login(two, name, new)).status_code, 200)

    async def test_no_team_permission_advertised_in_personal_mode(self):
        mine = (await self.client.get(ROOT + "/workspaces")).json()
        self.assertTrue(mine)
        for item in mine:
            self.assertNotIn("members.manage", item["permissions"])
            self.assertNotIn("owners.manage", item["permissions"])
            self.assertIn("members.read", item["permissions"])
            self.assertIn("features.write", item["permissions"])

    async def test_atomicity_if_audit_cannot_be_saved(self):
        from unittest.mock import patch

        from sqlalchemy.exc import OperationalError

        key = "source.file"
        with patch(
            "marketing_platform.application.configuration.audit",
            side_effect=OperationalError("test", {}, Exception("not-for-response")),
        ):
            result = await self.client.patch(
                ROOT + "/features",
                headers={"If-Match": '"0"'},
                json={"scope": {"kind": "workspace"}, "reason": "写入测试", "changes": {key: True}},
            )
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("not-for-response", result.text)
        current = (await self.client.get(ROOT + "/features")).json()
        self.assertEqual(current["version"], 0)
        self.assertFalse(current["flags"][key]["enabled"])
        self.assertEqual((await self.client.get(ROOT + "/features/versions")).json(), [])
        self.assertEqual(len((await self.client.get(ROOT + "/audit")).json()), 1)

    async def test_scope_order_run_deadline_and_workspace_wide_pause(self):
        endpoint = ROOT + "/features"

        async def save(version, kind, key=None, expires=None):
            body = {
                "scope": {"kind": kind},
                "changes": {"lead.enrich": version % 2 == 0},
                "reason": "层级隔离",
                "expires_at": expires,
            }
            if key:
                body["scope"]["id"] = key
            result = await self.client.patch(
                endpoint, headers={"If-Match": f'"{version}"'}, json=body
            )
            self.assertEqual(result.status_code, 200, result.text[:120])

        await save(0, "workspace")
        parents = {}
        for version, level in enumerate(("brand", "channel", "account", "campaign", "run"), 1):
            parents[level] = "test-" + level
            await save(
                version, level, parents[level], "2099-01-01T18:00:00Z" if level == "run" else None
            )
            view = (await self.client.get(endpoint, params=parents)).json()["flags"]["lead.enrich"]
            self.assertEqual(view["source_scope"], level)
            self.assertEqual(view["enabled"], version % 2 == 0)
        self.assertEqual(view["expires_at"], "2099-01-02T02:00:00+08:00")
        result = await self.client.post(
            endpoint + "/pauses",
            headers={"If-Match": '"6"'},
            json={"scope": {"kind": "workspace"}, "key": "*", "reason": "全量暂停"},
        )
        self.assertEqual(result.status_code, 201)
        view = (await self.client.get(endpoint, params=parents)).json()["flags"]
        self.assertEqual({f["state"] for f in view.values()}, {"paused"})
        self.assertFalse(any(f["enabled"] for f in view.values()))
        history = await self.client.get(ROOT + "/audit", params={"limit": 3})
        items = history.json()
        next_page = await self.client.get(
            ROOT + "/audit", params={"limit": 3, "before": items[-1]["id"]}
        )
        self.assertEqual(len(items), 3)
        self.assertEqual(len(next_page.json()), 3)
        self.assertLess(next_page.json()[0]["id"], items[-1]["id"])
        self.assertEqual(
            (await self.client.get(ROOT + "/audit", params={"before": 2**70})).status_code, 422
        )

    async def test_workspace_journals_are_append_only_and_cannot_be_forged_across_tenants(self):
        from uuid import UUID

        from sqlalchemy.exc import DBAPIError

        from marketing_platform.db import scope_to

        who = UUID((await self.client.get(ROOT + "/auth/me")).json()["id"])
        async with self.app.state.engine.begin() as db:
            await scope_to(db, UUID(self.ws))
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM audit_events")), 1)
            self.assertIsNone(
                await db.scalar(text("UPDATE audit_events SET action='not allowed' RETURNING id"))
            )
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM audit_events")), 1)
            with self.assertRaises(DBAPIError):
                async with db.begin_nested():
                    await db.execute(
                        text(
                            "INSERT INTO audit_events(workspace_id,actor_id,action,detail) "
                            "VALUES (:ws,:actor,'not allowed','{}')"
                        ),
                        {"ws": self.first, "actor": who},
                    )
        async with self.app.state.engine.begin() as db:
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM audit_events")), 0)
