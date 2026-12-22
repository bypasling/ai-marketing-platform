import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.extensions import protocol
from marketing_platform.gateway.action_gateway import ActionGateway, ActionIntent, ActionReceipt


class RecordingAdapter:
    def __init__(self):
        self.delivered = []

    async def submit(self, intent):
        self.delivered.append(intent.idempotency_key)
        return ActionReceipt(intent.idempotency_key, "submitted")


class ExtensionGatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.adapter = RecordingAdapter()
        self.intent = ActionIntent("example-1", "enrich", "lead-1", {}, "lead.enrich")
        self.choices = {"workspace": {"bridge.plugin": True, "lead.enrich": True, "kb.fact": True}}
        self.now = datetime.fromisoformat("2026-12-22T23:59:59+08:00")
        self.expiry = datetime(2026, 12, 22, 16, 0, tzinfo=UTC)

    def configure(self):
        from marketing_platform.extensions.access import ExtensionAccess, Permission

        registry = protocol.ExtensionRegistry()
        for name in ("sample.one", "sample.two"):
            registry.register(
                protocol.ExtensionManifest(
                    name, "1.0", "Example", "Commercial", ">=0.1", ("enrich",), ("kb.fact",)
                )
            )
        self.access = ExtensionAccess(registry, clock=lambda: self.now)
        self.permission = Permission("team-a", "sample.one", "enrich", "lead.enrich")
        return ActionGateway(
            FeatureFlagEvaluator(), self.adapter, extension_id="sample.one", access=self.access
        )

    async def test_local_core_stays_usable_without_any_extension_service(self):
        gateway = ActionGateway(FeatureFlagEvaluator(), self.adapter)
        result = await gateway.submit(self.intent, {"workspace": {"lead.enrich": True}}, {})
        self.assertEqual(result.status, "submitted")

    async def test_bound_extension_without_access_provider_fails_closed(self):
        gateway = ActionGateway(FeatureFlagEvaluator(), self.adapter, extension_id="sample.one")
        receipt = await gateway.submit(self.intent, self.choices, {}, workspace_id="team-a")
        self.assertEqual(receipt.status, "blocked")
        self.assertEqual(self.adapter.delivered, [])

    async def test_all_switches_on_or_self_claimed_permission_cannot_grant_access(self):
        gateway = self.configure()
        intent = replace(self.intent, payload={"granted": True, "workspace_id": "team-a"})
        result = await gateway.submit(intent, self.choices, {}, workspace_id="team-a")
        self.assertEqual(result.status, "blocked")
        self.assertEqual(self.adapter.delivered, [])

    async def test_access_is_scoped_to_workspace_extension_capability_and_feature(self):
        gateway = self.configure()
        for change in (
            {"workspace_id": "team-b"},
            {"extension_id": "sample.two"},
            {"feature_key": "kb.fact"},
        ):
            with self.subTest(change=change):
                other = replace(self.permission, **change)
                self.access.grant(other, expires_at=self.expiry)
                result = await gateway.submit(self.intent, self.choices, {}, workspace_id="team-a")
                self.assertEqual(result.status, "blocked")
        self.access.grant(self.permission, expires_at=self.expiry)
        for intent, workspace in (
            (self.intent, None),
            (replace(self.intent, action_type="export"), "team-a"),
        ):
            result = await gateway.submit(intent, self.choices, {}, workspace_id=workspace)
            self.assertEqual(result.status, "blocked")
        self.assertEqual(self.adapter.delivered, [])

    async def test_expiry_is_exclusive_across_timezones(self):
        gateway = self.configure()
        self.access.grant(self.permission, expires_at=self.expiry)
        ok = await gateway.submit(self.intent, self.choices, {}, workspace_id="team-a")
        self.assertEqual(ok.status, "submitted")
        self.now += timedelta(seconds=1)
        expired = await gateway.submit(
            replace(self.intent, idempotency_key="example-2"),
            self.choices,
            {},
            workspace_id="team-a",
        )
        self.assertEqual(expired.status, "blocked")
        self.assertEqual(self.adapter.delivered, ["example-1"])

    async def test_feature_switches_and_revocation_override_active_grant(self):
        gateway = self.configure()
        self.access.grant(self.permission, expires_at=self.expiry)
        for feature in ("bridge.plugin", "kb.fact", "lead.enrich"):
            with self.subTest(feature=feature):
                choices = self.choices | {"account": {feature: False}}
                result = await gateway.submit(self.intent, choices, {}, workspace_id="team-a")
                self.assertEqual(result.status, "blocked")
        self.access.revoke(self.permission)
        result = await gateway.submit(self.intent, self.choices, {}, workspace_id="team-a")
        self.assertEqual(result.status, "blocked")
        self.assertEqual(self.adapter.delivered, [])

    def test_rejects_unregistered_capabilities_and_ambiguous_expiry(self):
        self.configure()
        for change in (
            {"workspace_id": " "},
            {"capability": "export"},
            {"extension_id": "unknown"},
            {"feature_key": "ghost.feature"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.access.grant(replace(self.permission, **change), expires_at=self.expiry)
        with self.assertRaises(ValueError):
            self.access.grant(self.permission, expires_at=datetime(2027, 1, 1))
