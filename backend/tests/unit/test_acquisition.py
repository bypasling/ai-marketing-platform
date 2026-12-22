"""Reproducible scoring examples from architecture chapters 10–12."""

import unittest
from datetime import datetime, timedelta

from pydantic import ValidationError

from marketing_platform.domain.acquisition import Product, Signal, evaluate


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.clock = datetime.fromisoformat("2026-12-22T00:00:00+08:00")
        self.profile = {
            "name": "门店预约",
            "terms": ["跨店排期", "预约系统"],
            "industries": ["摄影棚"],
            "roles": ["负责人"],
            "regions": ["杭州"],
            "excluded": ["纯公益"],
            "minimum": 2,
            "maximum": 20,
            "size_required": True,
            "facts": [{"text": "支持 2 至 20 家摄影棚跨店排期", "source": "产品手册 3.1"}],
        }
        self.product = Product.model_validate(self.profile)
        self.sample = {
            "channel": "小红书",
            "external_id": "comment-42",
            "text": "我是杭州摄影棚负责人，我们有 3 家摄影棚，需要跨店排期，想看演示并询价",
            "published_at": self.clock.isoformat(),
        }

    def score(self, **values):
        return evaluate(self.product, Signal.model_validate(self.sample | values), self.clock)

    def test_full_and_comparison_samples_are_explainable(self):
        result = self.score()
        self.assertEqual((result["score"], result["grade"], result["status"]), (100, "S", "valid"))
        self.assertEqual(result["fact_ids"], ["f1"])
        self.assertEqual(sum(d["points"] for d in result["dimensions"]), 100)
        self.assertEqual(len(result["dimensions"]), 6)
        self.assertIn(result["quote"], self.sample["text"])
        older = self.score(
            text="杭州摄影棚负责人，三家门店需要跨店排期，正在比较方案",
            published_at=(self.clock - timedelta(days=10)).isoformat(),
        )
        self.assertEqual((older["score"], older["grade"]), (85, "A"))

    def test_known_enquiry_without_decision_role_cannot_get_full_marks(self):
        result = self.score(text="杭州三家摄影棚想选跨店排期，询价")
        self.assertEqual(result["score"], 93)
        self.assertIn("决策角色", result["unknown"])

    def test_hard_constraints_and_unknown_are_not_chased_by_score(self):
        for key, value, status in [
            ("size", 25, "excluded"),
            ("region", "北京", "excluded"),
            ("text", "杭州多家摄影棚想要跨店排期，能报价吗", "missing"),
            ("text", "杭州 3 家摄影棚纯公益，需要跨店排期，询价", "excluded"),
            ("text", "杭州 3 家摄影棚，想买蛋糕，询价", "excluded"),
            ("text", "杭州 3 家摄影棚不需要跨店排期，请勿推销", "excluded"),
            ("withdrawn", True, "expired"),
            ("expires_at", self.clock.isoformat(), "expired"),
        ]:
            with self.subTest(status=status, value=value):
                value = self.score(**{key: value})
                self.assertEqual(value["status"], status)
                self.assertIsNone(value["score"])
                self.assertTrue(value["reason"])

    def test_role_is_separate_from_quoted_pricing(self):
        for text, role in [
            ("我们卖预约系统，跨店排期欢迎询价", "seller"),
            ("分享跨店排期表格教程，含报价模板", "tutorial"),
            ("三家摄影棚跨店排期", "unknown"),
        ]:
            decision = self.score(text=text)
            self.assertEqual(decision["role"], role)
            self.assertNotEqual(decision["status"], "valid")

    def test_day_dates_use_beijing_midnight_and_exclusive_next_day_for_deadline(self):
        signal = Signal.model_validate(
            self.sample | {"published_at": "2026-12-15", "expires_at": "2026-12-22"}
        )
        self.assertEqual(signal.expires_at.isoformat(), "2026-12-23T00:00:00+08:00")
        self.assertEqual(evaluate(self.product, signal, self.clock)["score"], 100)
        self.assertEqual(
            evaluate(self.product, signal, self.clock + timedelta(days=1))["status"], "expired"
        )
        self.assertEqual(self.score(published_at="2026-12-14T15:59:59Z")["score"], 95)
        self.assertEqual(self.score(published_at=None)["score"], 90)

    def test_empty_facts_and_old_facts_do_not_support_full_score(self):
        self.product = Product.model_validate(
            self.profile
            | {"facts": [{"text": "跨店排期", "source": "旧版", "expires_on": "2026-12-21"}]}
        )
        result = self.score()
        self.assertFalse(result["fact_ids"])
        self.assertEqual(result["score"], 80)

    def test_unscored_and_manual_pool(self):
        decision = evaluate(
            self.product,
            Signal.model_validate(self.sample),
            self.clock,
            scoring=False,
            autopool=False,
        )
        self.assertEqual(decision["status"], "pending")
        self.assertIsNone(decision["score"])
        self.assertEqual(decision["dimensions"], [])

    def test_strict_input_and_template(self):
        for invalid in [
            {"weights": [20, 30, 0, 0, 0, 0]},
            {"weights": [-5, 65, 10, 10, 10, 10]},
            {"thresholds": [75, 90, 60, 40]},
            {"terms": ["   "]},
            {"maximum": 1},
            {"extra": "bad"},
        ]:
            with self.assertRaises(ValidationError):
                Product.model_validate(self.profile | invalid)
        for invalid in [
            {"text": "a\x00b"},
            {"revision": 0},
            {"size": True},
            {"workspace_id": "unauthorized"},
            {"url": "javascript:example"},
            {"published_at": "2026-12-22T08:00:00"},
        ]:
            with self.assertRaises(ValidationError):
                Signal.model_validate(self.sample | invalid)

    def test_custom_scoring_and_thresholds(self):
        self.product = Product.model_validate(
            self.profile | {"weights": [20, 25, 20, 10, 15, 10], "thresholds": [80, 70, 60, 30]}
        )
        self.assertEqual(self.score(published_at=None)["grade"], "S")
        self.assertEqual(self.score(published_at=None)["score"], 85)

    def test_b2b_machine_count_is_not_employee_count_or_throughput(self):
        profile = {
            "name": "自动贴标机",
            "terms": ["贴标机", "自动贴标", "圆瓶贴标"],
            "industries": ["食品", "饮料", "日化"],
            "roles": ["采购", "厂长", "负责人"],
            "size_unit": "台",
            "minimum": 2,
            "maximum": 50,
            "size_required": True,
            "facts": [{"text": "自动贴标机支持圆瓶贴标", "source": "设备手册 2.1"}],
        }
        self.product = Product.model_validate(profile)
        matched = self.score(text="我们是 120 人的食品厂，采购负责人需 6 台圆瓶贴标机，想询价")
        self.assertEqual(matched["size"], 6)
        self.assertEqual(matched["score"], 100)
        self.assertEqual(
            self.score(text="食品厂采购需要每分钟 60 瓶的贴标机，想询价")["status"], "missing"
        )
        self.assertEqual(self.score(text="饮料厂求购 100 台自动贴标机")["status"], "excluded")
        self.assertEqual(self.score(text="饮料厂计划采购 2 至 8 台自动贴标机")["status"], "missing")
        self.assertEqual(self.score(text="饮料厂计划采购 1.5 台自动贴标机")["status"], "missing")
