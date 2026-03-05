# -*- coding: utf-8 -*-
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[2]
WEB_APP_DIR = ROOT_DIR / "web_app"
if str(WEB_APP_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_APP_DIR))

from app import create_app  # noqa: E402
from extensions import db  # noqa: E402
from models.platform_revenue import PlatformRevenue  # noqa: E402
from models.profit_summary import ProfitSummary  # noqa: E402
from models.warehouse_cost import WarehouseCost  # noqa: E402


class Phase2SummaryImportApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.app.config.update(TESTING=True)

    def setUp(self):
        self.client = self.app.test_client()
        self._login_admin()
        with self.app.app_context():
            PlatformRevenue.query.filter(
                PlatformRevenue.year_month.in_(["2099-11", "2099-12"]),
                PlatformRevenue.currency.in_(["TSA", "TSB", "TSC"]),
            ).delete(synchronize_session=False)
            WarehouseCost.query.filter(
                WarehouseCost.year_month.in_(["2099-11", "2099-12"]),
                WarehouseCost.currency.in_(["TSA", "TSB", "TSC"]),
            ).delete(synchronize_session=False)
            ProfitSummary.query.filter(
                ProfitSummary.year_month.in_(["2099-11", "2099-12"]),
                ProfitSummary.currency.in_(["TSA", "TSB", "TSC"]),
            ).delete(synchronize_session=False)
            db.session.commit()

    def _login_admin(self):
        resp = self.client.post(
            "/auth/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=False,
        )
        self.assertIn(resp.status_code, (302, 303))

    def _build_excel_file(self, rows, columns=None, sheet_name="综合损益概览"):
        fd, file_path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)

        df = pd.DataFrame(rows)
        if columns is not None:
            df = df.reindex(columns=columns)

        with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name=sheet_name, index=False)

        self.addCleanup(lambda p=file_path: os.path.exists(p) and os.remove(p))
        return file_path

    def _build_two_sheet_phase2_excel(self, platform_rows, warehouse_rows):
        fd, file_path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)

        df_platform = pd.DataFrame(platform_rows)
        df_warehouse = pd.DataFrame(warehouse_rows)

        with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
            df_platform.to_excel(writer, sheet_name="平台收入汇总", index=False)
            df_warehouse.to_excel(writer, sheet_name="仓库成本汇总", index=False)

        self.addCleanup(lambda p=file_path: os.path.exists(p) and os.remove(p))
        return file_path

    def test_phase2_two_sheet_import_recalculates_profit(self):
        file_path = self._build_two_sheet_phase2_excel(
            platform_rows=[
                {
                    "平台": "amazon",
                    "店铺": "store-A",
                    "站点": "US",
                    "月份": "2099-12",
                    "币种": "TSA",
                    "交易数": 10,
                    "参与计算": 10,
                    "平台净结算": 120.0,
                    "提现金额": -100.0,
                },
                {
                    "平台": "temu",
                    "店铺": "store-B",
                    "站点": "DE",
                    "月份": "2099-12",
                    "币种": "TSB",
                    "交易数": 8,
                    "参与计算": 8,
                    "平台净结算": 80.0,
                    "提现金额": -70.0,
                },
            ],
            warehouse_rows=[
                {
                    "月份": "2099-12",
                    "仓库": "京东",
                    "区域": "US",
                    "履约成本合计": 20.0,
                    "币种": "TSA",
                    "记录数": 2,
                    "文件数": 1,
                },
                {
                    "月份": "2099-12",
                    "仓库": "海洋",
                    "区域": "DE",
                    "履约成本合计": 30.0,
                    "币种": "TSB",
                    "记录数": 3,
                    "文件数": 1,
                },
            ],
        )

        with open(file_path, "rb") as f:
            resp = self.client.post(
                "/api/upload/phase2-summary",
                data={"file": (f, "月度核算报表_Phase2.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("success"))
        result = payload.get("result", {})
        self.assertEqual(result.get("mode"), "income_cost_sheets")
        self.assertIn("2099-12", result.get("affected_months", []))
        self.assertIn("TSA", result.get("affected_currencies", []))
        self.assertIn("TSB", result.get("affected_currencies", []))

        with self.app.app_context():
            tsa_summary = ProfitSummary.query.filter_by(year_month="2099-12", currency="TSA").first()
            tsb_summary = ProfitSummary.query.filter_by(year_month="2099-12", currency="TSB").first()
            self.assertIsNotNone(tsa_summary)
            self.assertIsNotNone(tsb_summary)
            self.assertAlmostEqual(float(tsa_summary.total_revenue), 120.0, places=2)
            self.assertAlmostEqual(float(tsa_summary.total_cost), 20.0, places=2)
            self.assertAlmostEqual(float(tsa_summary.profit), 100.0, places=2)
            self.assertAlmostEqual(float(tsb_summary.total_revenue), 80.0, places=2)
            self.assertAlmostEqual(float(tsb_summary.total_cost), 30.0, places=2)
            self.assertAlmostEqual(float(tsb_summary.profit), 50.0, places=2)

            platform_rows = PlatformRevenue.query.filter_by(year_month="2099-12").all()
            warehouse_rows = WarehouseCost.query.filter_by(year_month="2099-12").all()
            self.assertGreaterEqual(len(platform_rows), 2)
            self.assertGreaterEqual(len(warehouse_rows), 2)

    def test_phase2_two_sheet_import_replaces_month_data_and_allows_optional_columns_missing(self):
        with self.app.app_context():
            old_revenue = PlatformRevenue(
                platform="amazon",
                store_id="old_store",
                store_name="old-store",
                year_month="2099-12",
                currency="TSC",
                gross_sales=Decimal("50"),
                platform_fees=Decimal("0"),
                other_fees=Decimal("0"),
                net_settlement=Decimal("50"),
                transaction_count=1,
                source_file="old.xlsx",
            )
            old_cost = WarehouseCost(
                warehouse_name="旧仓",
                warehouse_region="US",
                year_month="2099-12",
                currency="TSC",
                shipping_cost=Decimal("0"),
                storage_cost=Decimal("0"),
                handling_cost=Decimal("0"),
                other_cost=Decimal("10"),
                total_cost=Decimal("10"),
                record_count=1,
                source_file="old.xlsx",
            )
            old_summary = ProfitSummary(
                year_month="2099-12",
                currency="TSC",
                total_revenue=Decimal("50"),
                total_cost=Decimal("10"),
                profit=Decimal("40"),
                store_count=1,
                platform_count=1,
            )
            old_summary.calculate_profit_margin()
            db.session.add(old_revenue)
            db.session.add(old_cost)
            db.session.add(old_summary)
            db.session.commit()

        # "站点"、"交易数"、"记录数" 均缺失，验证可选字段容错
        file_path = self._build_two_sheet_phase2_excel(
            platform_rows=[
                {
                    "平台": "amazon",
                    "店铺": "store-new",
                    "月份": "2099-12",
                    "币种": "TSA",
                    "平台净结算": 150.0,
                },
            ],
            warehouse_rows=[
                {
                    "月份": "2099-12",
                    "仓库": "京东",
                    "币种": "TSA",
                    "履约成本合计": 20.0,
                },
            ],
        )

        with open(file_path, "rb") as f:
            resp = self.client.post(
                "/api/upload/phase2-summary",
                data={"file": (f, "月度核算报表_Phase2.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("success"))
        result = payload.get("result", {})
        self.assertEqual(result.get("mode"), "income_cost_sheets")
        self.assertGreaterEqual(int(result.get("platform_deleted", 0)), 1)
        self.assertGreaterEqual(int(result.get("warehouse_deleted", 0)), 1)

        with self.app.app_context():
            month_revenues = PlatformRevenue.query.filter_by(year_month="2099-12").all()
            month_costs = WarehouseCost.query.filter_by(year_month="2099-12").all()
            self.assertEqual(len(month_revenues), 1)
            self.assertEqual(len(month_costs), 1)

            revenue_row = month_revenues[0]
            cost_row = month_costs[0]
            self.assertEqual(revenue_row.currency, "TSA")
            self.assertEqual(revenue_row.transaction_count, 0)
            self.assertEqual(cost_row.currency, "TSA")
            self.assertEqual(cost_row.record_count, 0)
            self.assertTrue(cost_row.warehouse_region in (None, ""))

            # 旧币种汇总应被清理
            old_summary = ProfitSummary.query.filter_by(year_month="2099-12", currency="TSC").first()
            self.assertIsNone(old_summary)

            new_summary = ProfitSummary.query.filter_by(year_month="2099-12", currency="TSA").first()
            self.assertIsNotNone(new_summary)
            self.assertAlmostEqual(float(new_summary.total_revenue), 150.0, places=2)
            self.assertAlmostEqual(float(new_summary.total_cost), 20.0, places=2)
            self.assertAlmostEqual(float(new_summary.profit), 130.0, places=2)

    def test_phase2_summary_import_success(self):
        file_path = self._build_excel_file(
            rows=[
                {
                    "月份": "2099-12",
                    "币种": "TSA",
                    "平台总收入": 100.5,
                    "仓库总成本": 40.25,
                    "毛利(不含商品成本)": 60.25,
                }
            ]
        )

        with open(file_path, "rb") as f:
            resp = self.client.post(
                "/api/upload/phase2-summary",
                data={"file": (f, "月度核算报表_Phase2.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertIsInstance(payload, dict)
        self.assertTrue(payload.get("success"))
        result = payload.get("result", {})
        for key in ["inserted", "updated", "grouped_rows", "rows_read", "affected_months", "affected_currencies"]:
            self.assertIn(key, result)
        self.assertEqual(result.get("grouped_rows"), 1)
        self.assertIn("2099-12", result.get("affected_months", []))
        self.assertIn("TSA", result.get("affected_currencies", []))

        with self.app.app_context():
            summary = ProfitSummary.query.filter_by(year_month="2099-12", currency="TSA").first()
            self.assertIsNotNone(summary)
            self.assertAlmostEqual(float(summary.total_revenue), 100.5, places=2)
            self.assertAlmostEqual(float(summary.total_cost), 40.25, places=2)
            self.assertAlmostEqual(float(summary.profit), 60.25, places=2)

    def test_phase2_summary_import_rejects_temp_lock_file(self):
        file_path = self._build_excel_file(
            rows=[
                {
                    "月份": "2099-11",
                    "币种": "TSB",
                    "平台总收入": 88,
                    "仓库总成本": 20,
                    "毛利(不含商品成本)": 68,
                }
            ]
        )

        with open(file_path, "rb") as f:
            resp = self.client.post(
                "/api/upload/phase2-summary",
                data={"file": (f, "~$月度核算报表_Phase2.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 400)
        payload = resp.get_json()
        self.assertIsInstance(payload, dict)
        self.assertFalse(payload.get("success"))
        self.assertIn("临时锁文件", payload.get("error", ""))

    def test_phase2_summary_import_missing_required_columns(self):
        file_path = self._build_excel_file(
            rows=[{"foo": 1, "bar": 2}],
            columns=["foo", "bar"],
            sheet_name="综合损益概览",
        )

        with open(file_path, "rb") as f:
            resp = self.client.post(
                "/api/upload/phase2-summary",
                data={"file": (f, "月度核算报表_Phase2.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 400)
        payload = resp.get_json()
        self.assertIsInstance(payload, dict)
        self.assertFalse(payload.get("success"))
        self.assertIn("字段不完整", payload.get("error", ""))

    def test_regression_existing_upload_and_report_endpoints(self):
        upload_dir = WEB_APP_DIR / "uploads"
        csv_file = next((p for p in upload_dir.glob("*.csv") if not p.name.startswith("~$")), None)
        xlsx_file = next((p for p in upload_dir.glob("*.xlsx") if not p.name.startswith("~$")), None)
        if csv_file is None or xlsx_file is None:
            self.skipTest("缺少可用的回归样例文件（uploads/*.csv 或 uploads/*.xlsx）")

        with open(csv_file, "rb") as f:
            resp = self.client.post(
                "/api/upload/platform",
                data={"platform": "amazon", "file": (f, csv_file.name)},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue((resp.get_json() or {}).get("success"))

        with open(xlsx_file, "rb") as f:
            resp = self.client.post(
                "/api/upload/warehouse",
                data={"warehouse": "", "file": (f, xlsx_file.name)},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue((resp.get_json() or {}).get("success"))

        with open(csv_file, "rb") as f1, open(xlsx_file, "rb") as f2:
            resp = self.client.post(
                "/api/upload/batch",
                data={"batch_type": "auto", "files": [(f1, csv_file.name), (f2, xlsx_file.name)]},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        batch_payload = resp.get_json() or {}
        self.assertTrue(batch_payload.get("success"))
        self.assertGreaterEqual(int(batch_payload.get("parsed_count", 0)), 1)

        resp = self.client.get("/api/report/monthly")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue((resp.get_json() or {}).get("success"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
