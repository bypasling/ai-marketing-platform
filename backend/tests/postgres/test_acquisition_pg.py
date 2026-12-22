"""Personal acquisition end-to-end, with real row policies and no external networks."""

import asyncio
from base64 import b64encode
from datetime import datetime, timedelta
from uuid import uuid4

from pg_support import ROOT, PostgresCase
from sqlalchemy import text

from marketing_platform.security import BEIJING


class AcquisitionTests(PostgresCase):
    def prepare_inputs(self):
        self.product = {
            "name": "门店预约",
            "terms": ["跨店排期", "预约系统"],
            "facts": [{"text": "支持摄影棚跨店排期", "source": "说明书 p.3"}],
            "industries": ["摄影棚"],
            "roles": ["负责人"],
            "minimum": 2,
            "maximum": 20,
            "size_required": True,
        }
        self.sample = {
            "text": "我们是三家摄影棚的负责人，需要跨店排期，想询价",
            "external_id": "thread-1",
            "channel": "小红书",
            "published_at": datetime.now(BEIJING).isoformat(),
        }

    async def post(self, path, payload, key=None, status=200, **kwargs):
        r = await self.client.post(
            ROOT + path, json=payload, headers={"Idempotency-Key": key or uuid4().hex}, **kwargs
        )
        self.assertEqual(r.status_code, status, r.text[:240])
        return r.json()

    async def get(self, path, status=200, **kwargs):
        r = await self.client.get(ROOT + path, **kwargs)
        self.assertEqual(r.status_code, status, r.text[:240])
        return r.json()

    async def set_flags(self, changes, scope=None):
        version = (await self.get("/features"))["version"]
        r = await self.client.patch(
            ROOT + "/features",
            headers={"If-Match": f'"{version}"'},
            json={
                "scope": scope or {"kind": "workspace"},
                "changes": changes,
                "reason": "测试业务开关",
            },
        )
        self.assertEqual(r.status_code, 200, r.text[:100])

    async def start(self):
        self.prepare_inputs()
        preset = (await self.get("/acquisition"))["preset"]
        self.assertNotIn("ai.remote", preset)
        self.assertNotIn("source.hook", preset)
        await self.set_flags(dict.fromkeys(preset, True))
        item = await self.post("/products", self.product, status=201)
        self.pid = item["id"]
        self.batch = {
            "product_id": self.pid,
            "product_version": 1,
            "kind": "form",
            "rows": [self.sample],
        }

    async def test_flags_enforce_writes_and_pauses(self):
        self.prepare_inputs()
        await self.post("/products", self.product, status=403)
        await self.start()
        await self.set_flags({"source.form": False}, {"kind": "account", "id": "store-a"})
        result = await self.post(
            "/imports", self.batch | {"rows": [self.sample | {"account": "store-a"}, self.sample]}
        )
        self.assertEqual([r["state"] for r in result["rows"]], ["error", "created"])
        await self.set_flags({"source.form": False})
        await self.post("/imports", self.batch, status=403)
        self.assertEqual(len((await self.get("/leads"))["items"]), 1)
        version = (await self.get("/features"))["version"]
        res = await self.client.post(
            ROOT + "/features/pauses",
            headers={"If-Match": f'"{version}"'},
            json={"key": "*", "scope": {"kind": "workspace"}, "reason": "暂停全部"},
        )
        self.assertEqual(res.status_code, 201)
        await self.post("/products", self.product, status=403)
        await self.post("/imports", self.batch, status=403)

    async def test_replay_revision_and_withdrawal(self):
        await self.start()
        one = await self.post("/imports", self.batch, "key-1")
        self.assertEqual(one, await self.post("/imports", self.batch, "key-1"))
        self.assertEqual(one["rows"][0]["score"], 100)
        self.assertEqual((await self.post("/imports", self.batch))["rows"][0]["state"], "duplicate")
        different = self.batch | {"rows": [self.sample | {"text": "另一条请求"}]}
        await self.post("/imports", different, "key-1", 409)
        self.assertEqual((await self.post("/imports", different))["rows"][0]["state"], "conflict")
        changed = await self.post(
            "/imports", self.batch | {"rows": [self.sample | {"revision": 2, "withdrawn": True}]}
        )
        self.assertEqual(changed["rows"][0]["status"], "expired")
        self.assertEqual((await self.post("/imports", self.batch))["rows"][0]["state"], "stale")
        lead = (await self.get("/leads"))["items"][0]
        self.assertEqual(lead["status"], "expired")
        self.assertEqual((await self.get("/leads?status=valid"))["items"], [])
        detail = await self.get("/leads/" + lead["id"])
        self.assertEqual(len(detail["assessments"]), 2)
        self.assertEqual(len(detail["revisions"]), 2)
        await self.post(
            "/leads/" + lead["id"] + "/reviews",
            {"version": lead["version"], "status": "valid", "note": "尝试恢复"},
            status=409,
        )
        self.assertEqual((await self.get("/reports/funnel"))["total"]["discovered"], 1)

    async def test_same_discussion_file_preview_errors_and_cursor(self):
        await self.start()
        content = (
            "平台,编号,内容,发布时间\n"
            "小红书,x1,三家摄影棚负责人想要跨店排期询价,2026-12-22\n"
            "抖音,x2,我们卖预约系统,2026-12-22\n"
            "快手,x3,分享跨店排期表格教程,2026-12-22\n"
            "AI问答,x4,,2026-12-22\n"
        )
        body = {
            "product_id": self.pid,
            "product_version": 1,
            "kind": "file",
            "filename": "需求.csv",
            "content": b64encode(content.encode()).decode(),
            "mapping": {"内容": "text", "编号": "external_id"},
        }
        preview = await self.post("/imports/preview", body)
        self.assertEqual(preview["counts"], {"created": 3, "error": 1})
        self.assertFalse((await self.get("/leads"))["items"])
        result = await self.post("/imports", body)
        self.assertEqual(result["counts"], preview["counts"])
        self.assertEqual((await self.get("/imports/" + result["id"]))["counts"], result["counts"])
        self.assertEqual(len((await self.get("/leads?status=excluded"))["items"]), 2)
        a = await self.get("/leads?limit=2")
        b = await self.get("/leads", params={"limit": 2, "cursor": a["next"]})
        self.assertEqual(len({x["id"] for x in a["items"] + b["items"]}), 3)
        self.assertIsNone(b["next"])
        await self.get("/leads?cursor=invalid", 422)
        self.assertEqual(
            len((await self.get("/leads", params={"q": "分享", "channel": "快手"}))["items"]), 1
        )
        await self.post("/imports", body | {"content": "bad"}, status=422)
        self.assertNotIn(self.sample["text"], str(await self.get("/audit")))

    async def test_product_versions_and_analysis_replay(self):
        await self.start()
        created = await self.post("/imports", self.batch)
        lead = created["rows"][0]["lead_id"]
        path = "/products/" + self.pid
        version = {"version": 1, "profile": self.product | {"maximum": 2}}
        preview = await self.post(path + "/preview", version)
        self.assertEqual(preview["items"][0]["before"], 100)
        self.assertEqual(preview["items"][0]["status"], "excluded")
        updated = await self.post(path + "/versions", version, status=201)
        self.assertEqual(updated["version"], 2)
        await self.post(path + "/versions", version, status=409)
        self.assertEqual(len(await self.get(path + "/versions")), 2)
        await self.post("/imports", self.batch, status=409)
        listing = await self.get("/leads/" + lead)
        self.assertEqual(listing["product_version"], 1)
        self.assertTrue(listing["outdated"])
        await self.post(
            "/leads/" + lead + "/reanalyze", {"version": listing["version"], "product_version": 2}
        )
        listing = await self.get("/leads/" + lead)
        self.assertEqual((listing["product_version"], listing["status"]), (2, "excluded"))
        self.assertEqual(listing["assessments"][-1]["result"]["score"], 100)

    async def test_scoring_off_and_human_review_is_versioned(self):
        await self.start()
        await self.set_flags({"lead.score": False})
        await self.post("/imports", self.batch)
        lead = (await self.get("/leads"))["items"][0]
        self.assertEqual(lead["status"], "pending")
        self.assertIsNone(lead["score"])
        url = ROOT + "/leads/" + lead["id"] + "/reviews"

        async def decide(status):
            return await self.client.post(
                url,
                json={"version": lead["version"], "status": status, "note": "核实原始需求"},
                headers={"Idempotency-Key": uuid4().hex},
            )

        self.assertEqual(
            sorted(
                a.status_code for a in await asyncio.gather(decide("valid"), decide("excluded"))
            ),
            [200, 409],
        )
        detail = await self.get("/leads/" + lead["id"])
        self.assertEqual(len(detail["events"]), 1)
        self.assertTrue(detail["reviewed"])
        await self.post("/imports", self.batch)
        self.assertEqual((await self.get("/leads/" + lead["id"]))["status"], detail["status"])

    async def test_cross_workspace_access_and_role_restrictions(self):
        await self.start()
        created = await self.post("/imports", self.batch)
        lead = created["rows"][0]["lead_id"]
        other = {"X-Workspace-ID": str(self.first)}
        await self.get("/leads/" + lead, 404, headers=other)
        await self.get("/imports/" + created["id"], 404, headers=other)
        self.assertFalse(await self.get("/products", headers=other))
        _, user, pwd = await self.seed_other()
        _, owner = self.new_client(team=True)
        await self.login(owner)
        owner.headers["X-Workspace-ID"] = self.ws
        self.assertEqual(
            (
                await owner.post(ROOT + "/members", json={"username": user, "role": "viewer"})
            ).status_code,
            201,
        )
        _, viewer = self.new_client(team=True)
        await self.login(viewer, user, pwd)
        viewer.headers["X-Workspace-ID"] = self.ws
        self.assertEqual((await viewer.get(ROOT + "/leads")).status_code, 403)
        self.assertEqual(
            (
                await viewer.post(
                    ROOT + "/imports", json=self.batch, headers={"Idempotency-Key": "other"}
                )
            ).status_code,
            403,
        )
        async with self.app.state.engine.begin() as db:
            for table in (
                "products",
                "product_versions",
                "signals",
                "signal_revisions",
                "leads",
                "lead_assessments",
                "import_batches",
                "lead_events",
                "sales_customers",
                "deals",
                "outbox",
                "business_requests",
            ):
                self.assertTrue(
                    await db.scalar(
                        text("SELECT relforcerowsecurity FROM pg_class WHERE relname=:n"),
                        {"n": table},
                    )
                )
                self.assertEqual(await db.scalar(text(f"SELECT count(*) FROM {table}")), 0)

    async def test_one_customer_two_needs_and_funnel(self):
        await self.start()
        batch = self.batch | {"rows": [self.sample, self.sample | {"external_id": "thread-2"}]}
        await self.post("/imports", batch)
        leads = (await self.get("/leads"))["items"]
        self.assertEqual(len(leads), 2)
        first = await self.post(
            "/deals",
            {
                "lead_id": leads[0]["id"],
                "version": 1,
                "customer": "星图摄影",
                "amount": "1850.50",
                "note": "确认需求",
            },
            status=201,
        )
        second = await self.post(
            "/deals",
            {
                "lead_id": leads[1]["id"],
                "version": 1,
                "customer_id": first["customer_id"],
                "note": "另一需求",
            },
            status=201,
        )
        self.assertNotEqual(first["id"], second["id"])
        await self.post(
            "/deals/" + first["id"] + "/followups",
            {"version": 1, "stage": "won", "note": "成交", "amount": "1720.00"},
        )
        await self.post(
            "/deals/" + first["id"] + "/followups",
            {"version": 1, "stage": "lost", "note": "过期状态"},
            status=409,
        )
        customers = await self.get("/customers")
        self.assertEqual(len(customers), 1)
        self.assertEqual(customers[0]["deals"], 2)
        deals = (await self.get("/deals"))["items"]
        self.assertEqual({d["stage"] for d in deals}, {"initial", "won"})
        today = datetime.now(BEIJING).date()
        report = await self.get(
            "/reports/funnel", params={"start": today.isoformat(), "end": today.isoformat()}
        )
        self.assertEqual(
            [report["total"][k] for k in ("discovered", "matched", "valid", "followed", "won")],
            [2, 2, 2, 2, 1],
        )
        self.assertEqual(report["total"]["amount"], "1720.00")
        self.assertEqual(report["total"]["valid_rate"], 100)
        self.assertEqual(report["total"]["win_rate"], 50)
        self.assertEqual(len((await self.get("/leads/" + leads[0]["id"]))["events"]), 2)
        yesterday = (today - timedelta(days=1)).isoformat()
        self.assertEqual(
            (await self.get("/reports/funnel?end=" + yesterday))["total"]["discovered"], 0
        )
        await self.get("/reports/funnel?start=2026-12-03&end=2026-12-02", 422)

    async def test_model_job_requires_opt_in_and_never_replaces_human_decisions(self):
        import secrets
        from unittest.mock import patch

        from marketing_platform.adapters.model_extraction import Extraction, ModelEndpoint

        await self.start()
        receipt = await self.post("/imports", self.batch)
        uid = receipt["rows"][0]["lead_id"]
        secret = secrets.token_hex(20)
        self.app.state.settings.model_endpoints = {
            "demo": ModelEndpoint(
                provider="qwen",
                model="sample",
                base_url="https://example.invalid/v1",
                api_key=secret,
            )
        }
        catalog = await self.get("/models")
        self.assertNotIn(secret, str(catalog))
        self.assertNotIn("example.invalid", str(catalog))
        path = "/leads/" + uid + "/model-jobs"
        data = {"version": 1, "endpoint": "demo", "allow_external": True}
        await self.post(path, data, status=403)
        await self.set_flags({"ai.remote": True})
        await self.post(path, data | {"allow_external": False}, status=403)
        await self.post(path, data | {"base_url": "http://example.invalid"}, status=422)
        with patch(
            "marketing_platform.application.model_jobs.extract",
            return_value=Extraction(role="buyer", intent="quote", quote="想询价", fact_ids=["f1"]),
        ) as model:
            job = await self.post(path, data, "model-one", 202)
            self.assertEqual(job, await self.post(path, data, "model-one", 202))
            self.assertEqual(model.await_count, 1)
            self.assertEqual(model.call_args.args[1], self.sample["text"])
        lead = await self.get("/leads/" + uid)
        self.assertEqual(lead["version"], 1)
        self.assertEqual(lead["jobs"][0]["state"], "done")
        self.assertEqual(lead["jobs"][0]["output"]["quote"], "想询价")
        self.assertNotIn(secret, str(await self.get("/audit")))
        await self.get("/model-jobs/" + job["id"], 404, headers={"X-Workspace-ID": str(self.first)})

    async def test_model_calls_outside_transaction_and_discards_superseded_results(self):
        from unittest.mock import patch

        from marketing_platform.adapters.model_extraction import (
            Extraction,
            ModelEndpoint,
            ModelError,
        )

        await self.start()
        receipt = await self.post("/imports", self.batch)
        uid = receipt["rows"][0]["lead_id"]
        self.app.state.settings.model_endpoints = {
            "loop": ModelEndpoint(
                provider="local", model="test", base_url="http://127.0.0.1:9999/v1"
            )
        }
        path = "/leads/" + uid + "/model-jobs"
        data = {"version": 1, "endpoint": "loop"}

        async def stop(*args):
            await self.set_flags({"ai.local": False})
            return Extraction(role="buyer", intent="quote", quote="想询价", fact_ids=["f1"])

        with patch("marketing_platform.application.model_jobs.extract", side_effect=stop):
            receipt = await asyncio.wait_for(self.post(path, data, status=202), timeout=7)
        job = await self.get("/model-jobs/" + receipt["id"])
        self.assertEqual(job["state"], "stale")
        self.assertIsNone(job["output"])
        await self.set_flags({"ai.local": True})
        with patch(
            "marketing_platform.application.model_jobs.extract",
            side_effect=ModelError("模型请求超时"),
        ):
            receipt = await self.post(path, data, status=202)
        job = await self.get("/model-jobs/" + receipt["id"])
        self.assertEqual(job["state"], "failed")
        self.assertIsNone(job["output"])

    async def test_signed_hook_uses_bound_workspace_checks_time_id_and_channel(self):
        import hmac
        import json
        import secrets
        import time

        from httpx import ASGITransport, AsyncClient

        from marketing_platform.settings import HookSource

        await self.start()
        secret = secrets.token_urlsafe(32)
        self.app.state.settings.hook_sources = {
            "website": HookSource(
                workspace_id=self.ws,
                product_id=self.pid,
                channel="网站表单",
                account="web01",
                secret=secret,
            )
        }
        http = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")
        self.addAsyncCleanup(http.aclose)

        async def hook(body, expected, offset=0, valid=True):
            stamp = str(int(time.time()) + offset)
            raw = json.dumps(body).encode()
            sig = hmac.digest(
                secret.encode(), b"website." + stamp.encode() + b"." + raw, "sha256"
            ).hex()
            # Use the configured app with no cookie or workspace as a website would.
            send = await http.post(
                "/hooks/v1/website",
                content=raw,
                headers={
                    "X-AMP-Timestamp": stamp,
                    "X-AMP-Signature": "sha256=" + (sig if valid else "0" * 64),
                    "X-Workspace-ID": str(self.first),
                    "Content-Type": "application/json",
                },
            )
            self.assertEqual(send.status_code, expected, send.text[:200])
            self.assertNotIn(secret, send.text)
            return send.json()

        body = {
            "event_id": "form-1",
            "record": {"text": self.sample["text"], "external_id": "msg-1"},
        }
        await hook(body, 401, valid=False)
        await hook(body, 401, offset=-400)
        await hook(body, 403)
        await self.set_flags({"source.hook": True})
        await hook(body | {"record": self.sample}, 422)
        one = await hook(body, 200)
        self.assertEqual(one, await hook(body, 200))
        await hook(body | {"record": {"text": "改变内容"}}, 409)
        items = (await self.get("/leads"))["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["channel"], items[0]["account"]), ("网站表单", "web01"))
        self.assertEqual(
            (await self.get("/leads", headers={"X-Workspace-ID": str(self.first)}))["items"], []
        )
        self.assertNotIn(secret, str(await self.get("/acquisition")))
        await self.set_flags({"source.hook": False}, {"kind": "account", "id": "web01"})
        await hook(body | {"event_id": "form-2"}, 403)

    async def test_source_rolls_back_on_event_failure_and_outbox_contains_only_identifiers(self):
        from unittest.mock import patch

        await self.start()
        with (
            patch(
                "marketing_platform.application.business.Business.event",
                side_effect=RuntimeError("test rollback"),
            ),
            self.assertRaises(RuntimeError),
        ):
            await self.post("/imports", self.batch, "retryable")
        self.assertFalse((await self.get("/leads"))["items"])
        self.assertFalse(await self.get("/imports"))
        self.assertEqual(
            (await self.post("/imports", self.batch, "retryable"))["counts"], {"created": 1}
        )
        feed = await self.get("/acquisition/events")
        self.assertEqual(
            [e["event_type"] for e in feed],
            ["product.saved.v1", "signal.captured.v1", "lead.assessed.v1"],
        )
        self.assertNotIn(self.sample["text"], str(feed))
        self.assertFalse(await self.get("/acquisition/events?after=" + str(feed[-1]["id"])))

    async def test_event_replayed_across_products_revisions_and_preview_has_no_side_effects(self):
        await self.start()
        second = await self.post("/products", self.product | {"name": "资源预约"}, status=201)
        await self.post("/imports", self.batch)
        await self.post("/imports", self.batch | {"product_id": second["id"]})
        withdraw = self.batch | {
            "rows": [
                {"channel": "小红书", "external_id": "thread-1", "revision": 2, "withdrawn": True}
            ]
        }
        before = await self.get("/acquisition/events")
        await self.post("/imports/preview", withdraw)
        self.assertEqual(before, await self.get("/acquisition/events"))
        self.assertEqual(len((await self.get("/leads?status=valid"))["items"]), 2)
        await self.post("/imports", withdraw)
        self.assertEqual(len((await self.get("/leads?status=expired"))["items"]), 2)
        self.assertFalse((await self.get("/leads?priority=true"))["items"])
