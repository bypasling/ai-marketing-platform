import unittest

from httpx import ASGITransport, AsyncClient

from marketing_platform.main import app


class PreviewApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_manifest_can_be_checked_twice_without_registration_or_access_grants(self):
        manifest = {
            "extension_id": "sample.enrichment",
            "version": "1.0.0",
            "provider": "Example",
            "license_name": "Commercial",
            "core_version": ">=0.1,<1",
            "capabilities": ["lead.enrich"],
            "required_features": ["lead.enrich"],
        }
        for _ in range(2):
            response = await self.client.post("/api/v1/extensions/validate", json=manifest)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                {
                    "extension_id": "sample.enrichment",
                    "compatible": True,
                    "protocol_version": 1,
                },
            )
        for override in (
            {"core_version": ">=99"},
            {"required_features": ["unknown.feature"]},
            {"granted": True},
            {"url": "https://example.invalid"},
            {"protocol_version": 2},
        ):
            with self.subTest(override=override):
                response = await self.client.post(
                    "/api/v1/extensions/validate", json=manifest | override
                )
                self.assertEqual(response.status_code, 422)

    async def test_invalid_and_recursive_configurations_return_validation_error(self):
        for request in (
            {"key": "missing.flag"},
            {"key": "lead.score", "dependencies": {"lead.score": ["lead.score"]}},
            {"key": "lead.score", "dependencies": {"lead.score": ["missing.flag"]}},
            {"key": "lead.score", "overrides": {"wrong": {"lead.score": True}}},
            {"key": "lead.score", "overrides": {"run": {"bad.key": True}}},
            {"key": "lead.score", "overrides": {"run": {"lead.score": "true"}}},
            {"key": "lead.score", "entitlement": True},
        ):
            with self.subTest(request=request):
                response = await self.client.post("/api/v1/features/evaluate", json=request)
                self.assertEqual(response.status_code, 422)

    async def test_catalog_dependency_applies_in_preview_without_commercial_service(self):
        response = await self.client.post(
            "/api/v1/features/evaluate",
            json={"key": "publish.schedule", "overrides": {"run": {"publish.schedule": True}}},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "waiting")
        self.assertEqual(response.json()["missing_dependencies"], ["publish.post"])
