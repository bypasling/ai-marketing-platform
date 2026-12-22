"""Public API contract when no database is configured."""

import unittest

from httpx import ASGITransport, AsyncClient

from marketing_platform import main


class PersonalModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_database_fails_closed_but_leaves_offline_preview_available(self):
        app = main.create_app(main.Settings(database_url=None))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            self.assertEqual((await client.get("/health")).status_code, 200)
            res = await client.post("/api/v1/features/evaluate", json={"key": "source.file"})
            self.assertEqual(res.status_code, 200)
            res = await client.get("/api/v1/auth/me")
            self.assertEqual(res.status_code, 503)
            self.assertEqual(res.json()["code"], "DATABASE_REQUIRED")
            self.assertEqual(res.json()["trace_id"], res.headers["x-request-id"])
            self.assertNotIn("/api/v1/auth/register", app.openapi()["paths"])
            self.assertFalse(any("invite" in url for url in app.openapi()["paths"]))

    def test_password_and_roles(self):
        from marketing_platform.security import hash_password, permits, verify_password

        password = "synthetic-long-secret"
        encoded = hash_password(password)
        self.assertTrue(encoded.startswith("$argon2id$"))
        self.assertTrue(verify_password(encoded, password))
        self.assertFalse(verify_password(encoded, "incorrect"))
        self.assertFalse(verify_password("not-a-valid-hash", password))
        with self.assertRaises(ValueError):
            hash_password("short")
        self.assertTrue(permits("owner", "members.manage"))
        self.assertTrue(permits("operator", "features.write"))
        self.assertFalse(permits("operator", "members.manage"))
        self.assertFalse(permits("viewer", "features.write"))
        self.assertFalse(permits("unknown", "features.read"))
        self.assertFalse(permits("owner", "unknown.permission"))

    def test_run_expiry_and_dependency_follow_the_same_instant(self):
        from datetime import datetime

        from marketing_platform.domain.configuration import Change, Target, apply_change, describe

        key = "publish.post"
        previous = datetime.fromisoformat("2026-12-22T23:59:59+08:00")
        deadline = datetime.fromisoformat("2026-12-22T16:00:00+00:00")
        setting = Change.model_validate(
            {
                "scope": {"kind": "run", "id": "one"},
                "expires_at": deadline.isoformat(),
                "reason": "测试临时关闭",
                "changes": {key: False},
            }
        )
        base = {key: True, "publish.schedule": True}
        snapshot = apply_change({}, setting, previous)
        before = describe(snapshot, {}, Target(run="one"), base, previous)["flags"]
        self.assertFalse(before["publish.schedule"]["enabled"])
        self.assertEqual(before[key]["source_scope"], "run")
        self.assertEqual(before[key]["expires_at"], "2026-12-23T00:00:00+08:00")
        after = describe(snapshot, {}, Target(run="one"), base, deadline)["flags"]
        self.assertTrue(after["publish.schedule"]["enabled"])
        self.assertEqual(after[key]["source_scope"], "instance")
        self.assertIsNone(after[key]["value"])
        self.assertIsNone(after[key]["expires_at"])

    async def test_console_serves_built_assets_only(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("<title>Console</title>", encoding="utf-8")
            (dist / "assets" / "example.js").write_text("console.log(1)", encoding="utf-8")
            (Path(tmp) / ".env").write_text("local-only", encoding="utf-8")
            app = main.create_app(main.Settings(database_url=None, web_dist=dist))
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                home = await client.get("/")
                self.assertEqual(home.status_code, 200)
                self.assertIn("Console", home.text)
                self.assertIn("default-src 'self'", home.headers["content-security-policy"])
                self.assertEqual((await client.get("/assets/example.js")).status_code, 200)
                self.assertEqual((await client.get("/.env")).status_code, 404)
                self.assertEqual((await client.get("/api/v1/unknown")).status_code, 404)
