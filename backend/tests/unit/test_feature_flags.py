import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator


class FeatureFlagTests(unittest.TestCase):
    def test_every_catalog_feature_has_its_prerequisites_in_the_installed_core(self):
        path = Path(__file__).parents[3] / "contracts" / "feature-catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        rows = [flag for group in catalog["groups"] for flag in group["flags"]]
        expected = {flag["key"]: tuple(flag["requires"]) for flag in rows}
        self.assertEqual(len(expected), len(rows), "Duplicate key in the feature catalog")
        self.assertEqual(FeatureFlagEvaluator().requirements, expected)

    def test_null_override_preserves_explicit_parent_choice(self):
        decision = FeatureFlagEvaluator().evaluate(
            "lead.score",
            {"workspace": {"lead.score": True}, "account": {"lead.score": None}},
        )
        self.assertTrue(decision.enabled)
        self.assertEqual(decision.source_scope, "workspace")

    def test_omitting_or_replacing_prerequisites_cannot_lift_catalog_requirements(self):
        for extra in (None, {"device.post": ()}, {"device.run": ()}):
            with self.subTest(extra=extra):
                decision = FeatureFlagEvaluator().evaluate(
                    "device.post",
                    {"workspace": {"device.post": True, "device.run": True, "publish.post": True}},
                    extra,
                )
                self.assertFalse(decision.enabled)
                self.assertEqual(decision.missing_dependencies, ("device.run",))

    def test_unknown_feature_cannot_be_turned_on(self):
        with self.assertRaises(ValueError):
            FeatureFlagEvaluator().evaluate("typo.send", {"run": {"typo.send": True}})

    def test_cycle_in_additional_requirements_is_rejected(self):
        with self.assertRaises(ValueError):
            FeatureFlagEvaluator().evaluate(
                "publish.post", {}, {"publish.post": ("publish.schedule",)}
            )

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
