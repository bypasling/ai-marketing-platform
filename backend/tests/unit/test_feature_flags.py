import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator


class FeatureFlagTests(unittest.TestCase):
    def test_enabled_feature_with_dependencies(self):
        evaluator = FeatureFlagEvaluator()
        decision = evaluator.evaluate(
            "publish.schedule",
            {"workspace": {"publish.post": True, "publish.schedule": True}},
            {"publish.schedule": ("publish.post",)},
        )
        self.assertTrue(decision.enabled)
        self.assertEqual(decision.state, "enabled")

    def test_disabled_dependency_waits(self):
        evaluator = FeatureFlagEvaluator()
        decision = evaluator.evaluate(
            "publish.schedule",
            {"workspace": {"publish.post": False, "publish.schedule": True}},
            {"publish.schedule": ("publish.post",)},
        )
        self.assertFalse(decision.enabled)
        self.assertEqual(decision.state, "waiting")
        self.assertEqual(decision.missing_dependencies, ("publish.post",))


if __name__ == "__main__":
    unittest.main()
