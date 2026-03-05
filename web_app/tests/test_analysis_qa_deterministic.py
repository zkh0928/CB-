# -*- coding: utf-8 -*-
import sys
import unittest
from decimal import Decimal
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
WEB_APP_DIR = ROOT_DIR / "web_app"
if str(WEB_APP_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_APP_DIR))

from app import create_app  # noqa: E402
from extensions import db  # noqa: E402
from models.profit_summary import ProfitSummary  # noqa: E402


class AnalysisQaDeterministicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.app.config.update(TESTING=True)

    def setUp(self):
        self.client = self.app.test_client()
        self._login_admin()
        self._cleanup_seed_data()

    def tearDown(self):
        self._cleanup_seed_data()

    def _login_admin(self):
        resp = self.client.post(
            "/auth/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=False,
        )
        self.assertIn(resp.status_code, (302, 303))

    def _cleanup_seed_data(self):
        with self.app.app_context():
            ProfitSummary.query.filter(
                ProfitSummary.year_month.in_(["2099-11", "2099-12"]),
                ProfitSummary.currency.in_(["TST", "TSU", "TSV"]),
            ).delete(synchronize_session=False)
            db.session.commit()

    def _insert_profit_summary(self, year_month: str, currency: str, revenue: str, cost: str):
        with self.app.app_context():
            rev = Decimal(revenue)
            cst = Decimal(cost)
            summary = ProfitSummary(
                year_month=year_month,
                currency=currency,
                total_revenue=rev,
                total_cost=cst,
                profit=rev - cst,
                store_count=1,
                platform_count=1,
            )
            summary.calculate_profit_margin()
            db.session.add(summary)
            db.session.commit()

    def test_qa_returns_deterministic_profit_answer_for_explicit_month(self):
        self._insert_profit_summary("2099-12", "TST", "1200.50", "200.10")
        self._insert_profit_summary("2099-12", "TSU", "500.00", "100.00")

        resp = self.client.post(
            "/api/analysis/qa",
            json={"question": "请快速计算2099-12利润"},
        )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("success"))
        self.assertEqual(payload.get("mode"), "deterministic")
        answer = str(payload.get("answer", ""))
        self.assertIn("2099-12", answer)
        self.assertIn("TST", answer)
        self.assertIn("TSU", answer)
        self.assertIn("按币种", answer)

    def test_qa_returns_hint_when_target_month_missing(self):
        resp = self.client.post(
            "/api/analysis/qa",
            json={"question": "请计算2099-11利润"},
        )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("success"))
        self.assertEqual(payload.get("mode"), "deterministic")
        self.assertIn("未找到 2099-11 的利润汇总数据", str(payload.get("answer", "")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
