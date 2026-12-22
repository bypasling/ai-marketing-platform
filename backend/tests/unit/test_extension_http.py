import unittest
from datetime import UTC, datetime, timedelta

import httpx

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.extensions.access import ExtensionAccess, Permission
from marketing_platform.extensions.http_adapter import HttpExtensionAdapter
from marketing_platform.extensions.protocol import ExtensionManifest, ExtensionRegistry
from marketing_platform.gateway.action_gateway import ActionGateway, ActionIntent


class HttpExtensionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.intent = ActionIntent("op-1", "lead.enrich", "sample-1", {}, "lead.enrich")
        self.flags = {"workspace": {"lead.enrich": True, "bridge.plugin": True}}
        self.manifest = ExtensionManifest(
            "example.test", "1.0", "Sample", "Example", ">=0.1", ("lead.enrich",)
        )
        registry = ExtensionRegistry()
        registry.register(self.manifest)
        self.access = ExtensionAccess(registry)
        for workspace in ("team-a", "team-b"):
            self.access.grant(
                Permission(workspace, "example.test", "lead.enrich", "lead.enrich"),
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    def adapter(self, response, url="https://extension.invalid"):
        def handle(request):
            self.calls.append(request.url.path)
            if response is None:
                raise httpx.ReadTimeout("timeout", request=request)
            return response

        client = httpx.AsyncClient(
            base_url=url,
            transport=httpx.MockTransport(handle),
            follow_redirects=True,
        )
        self.addAsyncCleanup(client.aclose)
        return HttpExtensionAdapter(client, extension_id="example.test", workspace_id="team-a")

    def test_remote_plaintext_and_url_credentials_rejected(self):
        for url in ("http://extension.invalid", "https://name@example.invalid"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.adapter(None, url)

    async def test_binding_cannot_be_downgraded_to_local_or_different_workspace(self):
        adapter = self.adapter(httpx.Response(200))
        with self.assertRaises(ValueError):
            ActionGateway(FeatureFlagEvaluator(), adapter, extension_id="other.test")
        for access, workspace in ((None, "team-a"), (self.access, "team-b")):
            gateway = ActionGateway(FeatureFlagEvaluator(), adapter, access=access)
            result = await gateway.submit(self.intent, self.flags, workspace_id=workspace)
            self.assertEqual(result.status, "blocked")
        self.assertEqual(self.calls, [])

    async def test_untrusted_manifest_identity_cannot_switch_route(self):
        adapter = self.adapter(
            httpx.Response(
                200,
                json={
                    "extension_id": "different.name",
                    "version": "1.0",
                    "provider": "Example",
                    "core_version": ">=0.1",
                    "license_name": "Example",
                },
            )
        )
        with self.assertRaises(ValueError):
            await adapter.manifest()

    async def test_ambiguous_outcome_never_retries_or_follows_redirect(self):
        for response, status in (
            (None, "unknown"),
            (httpx.Response(502), "unknown"),
            (httpx.Response(307, headers={"location": "https://other.invalid/next"}), "unknown"),
            (httpx.Response(200, text="bad response"), "unknown"),
            (
                httpx.Response(200, json={"idempotency_key": "op-2", "status": "submitted"}),
                "unknown",
            ),
            (httpx.Response(200, json={"idempotency_key": "op-1", "status": "invalid"}), "unknown"),
            (httpx.Response(409), "conflict"),
            (httpx.Response(403), "blocked"),
        ):
            with self.subTest(response=response):
                self.calls.clear()
                gateway = ActionGateway(
                    FeatureFlagEvaluator(), self.adapter(response), access=self.access
                )
                result = await gateway.submit(self.intent, self.flags, workspace_id="team-a")
                self.assertEqual(result.status, status)
                self.assertEqual(result.idempotency_key, "op-1")
                self.assertEqual(self.calls, ["/actions/submit"])

    async def test_missing_receipt_only_requests_reconciliation(self):
        result = await self.adapter(httpx.Response(404)).reconcile("op-1")
        self.assertEqual(result.status, "unknown")
        self.assertEqual(self.calls, ["/receipts/reconcile"])
