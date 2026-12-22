import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.gateway.action_gateway import ActionGateway, ActionIntent, ActionReceipt


class FakeAdapter:
    async def submit(self, intent):
        return ActionReceipt(intent.idempotency_key, "submitted", "fake-1")


class ActionGatewayTests(unittest.TestCase):
    def test_gateway_rechecks_feature_before_submit(self):
        gateway = ActionGateway(FeatureFlagEvaluator(), FakeAdapter())
        intent = ActionIntent("idem-1", "publish", "account-1", {}, "publish.post")
        receipt = asyncio.run(gateway.submit(intent, {"workspace": {"publish.post": False}}, {}))
        self.assertEqual(receipt.status, "blocked")


if __name__ == "__main__":
    unittest.main()
