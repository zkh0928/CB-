# -*- coding: utf-8 -*-
"""
Import standardized Phase2 workbook into database.

Priority:
1) Platform + warehouse sheets (收入/支出分别入库，再重算利润)
2) Fallback to summary sheet (综合损益概览)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

from extensions import db
from models.platform_revenue import PlatformRevenue
from models.profit_summary import ProfitSummary
from models.warehouse_cost import WarehouseCost


@dataclass(frozen=True)
class Phase2SummaryRow:
    year_month: str
    currency: str
    revenue: Decimal
    cost: Decimal
    profit: Decimal


@dataclass(frozen=True)
class Phase2PlatformRow:
    platform: str
    store_name: str
    site: str
    year_month: str
    currency: str
    net_settlement: Decimal
    transaction_count: int


@dataclass(frozen=True)
class Phase2WarehouseRow:
    warehouse_name: str
    warehouse_region: str
    year_month: str
    currency: str
    total_cost: Decimal
    record_count: int


class Phase2ImportService:
    """Import Phase2 workbook rows into revenue/cost/profit tables."""

    SUMMARY_SHEET = "综合损益概览"
    PLATFORM_SHEET = "平台收入汇总"
    WAREHOUSE_SHEET = "仓库成本汇总"

    SUMMARY_FIELD_ALIASES = {
        "year_month": ["月份", "month", "年月"],
        "currency": ["币种", "currency"],
        "revenue": ["平台总收入", "收入", "total_revenue"],
        "cost": ["仓库总成本", "成本", "total_cost"],
        "profit": ["毛利(不含商品成本)", "毛利（不含商品成本）", "利润", "profit"],
    }
    PLATFORM_FIELD_ALIASES = {
        "platform": ["平台", "platform"],
        "store_name": ["店铺", "店铺名称", "store", "store_name"],
        "site": ["站点", "站点/国家", "国家", "marketplace", "site"],
        "year_month": ["月份", "month", "年月"],
        "currency": ["币种", "currency"],
        "net_settlement": ["平台净结算", "净结算", "net_settlement", "净额"],
        "transaction_count": ["交易数", "交易笔数", "transaction_count", "参与计算", "count"],
    }
    PLATFORM_REQUIRED_FIELDS = ["platform", "store_name", "year_month", "currency", "net_settlement"]
    WAREHOUSE_FIELD_ALIASES = {
        "warehouse_name": ["仓库", "仓库名称", "warehouse", "warehouse_name"],
        "warehouse_region": ["区域", "region", "仓库区域"],
        "year_month": ["月份", "month", "年月"],
        "currency": ["币种", "currency"],
        "total_cost": ["履约成本合计", "仓库总成本", "仓库费用", "成本合计", "total_cost"],
        "record_count": ["记录数", "记录条数", "record_count", "count"],
    }
    WAREHOUSE_REQUIRED_FIELDS = ["warehouse_name", "year_month", "currency", "total_cost"]

    def import_profit_summary(self, filepath: str) -> dict:
        """
        Import workbook by preferred detailed sheets first.
        Returns a unified result payload for UI/API.
        """
        detailed_result = self._import_from_income_and_cost_sheets(filepath)
        if detailed_result is not None:
            return detailed_result
        return self._import_from_summary_sheet(filepath)

    def _import_from_income_and_cost_sheets(self, filepath: str) -> Optional[dict]:
        loaded = self._load_income_cost_sheets(filepath)
        if loaded is None:
            return None

        platform_sheet, warehouse_sheet, df_platform, df_warehouse = loaded
        platform_rows = self._normalize_platform_rows(df_platform)
        warehouse_rows = self._normalize_warehouse_rows(df_warehouse)
        if not platform_rows and not warehouse_rows:
            raise ValueError("未读取到有效的平台收入或仓库成本记录")

        grouped_platform = self._group_platform_rows(platform_rows)
        grouped_warehouse = self._group_warehouse_rows(warehouse_rows)

        affected_pairs = set()
        for key in grouped_platform.keys():
            affected_pairs.add((key[3], key[4]))  # year_month, currency
        for key in grouped_warehouse.keys():
            affected_pairs.add((key[2], key[3]))  # year_month, currency

        affected_months = {m for m, _ in affected_pairs}
        affected_currencies = {c for _, c in affected_pairs}
        before_summary_keys = self._query_profit_keys(affected_months)

        source_file = self._build_phase2_source_name(filepath)
        platform_deleted, warehouse_deleted = self._replace_monthly_rows(affected_months)
        platform_inserted, platform_updated = self._upsert_platform_rows(grouped_platform, source_file)
        warehouse_inserted, warehouse_updated = self._upsert_warehouse_rows(grouped_warehouse, source_file)

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        if affected_months:
            from services.profit_service import ProfitService

            profit_service = ProfitService()
            for year_month in sorted(affected_months):
                profit_service.calculate_monthly_profit(year_month)

        after_summary_keys = self._query_profit_keys(affected_months)
        inserted = len(after_summary_keys - before_summary_keys)
        updated = len(after_summary_keys & before_summary_keys)

        return {
            "mode": "income_cost_sheets",
            "platform_sheet": platform_sheet,
            "warehouse_sheet": warehouse_sheet,
            "rows_read": len(platform_rows) + len(warehouse_rows),
            "grouped_rows": len(after_summary_keys),
            "inserted": inserted,
            "updated": updated,
            "platform_rows_read": len(platform_rows),
            "platform_grouped_rows": len(grouped_platform),
            "platform_inserted": platform_inserted,
            "platform_updated": platform_updated,
            "platform_deleted": platform_deleted,
            "warehouse_rows_read": len(warehouse_rows),
            "warehouse_grouped_rows": len(grouped_warehouse),
            "warehouse_inserted": warehouse_inserted,
            "warehouse_updated": warehouse_updated,
            "warehouse_deleted": warehouse_deleted,
            "affected_months": sorted(affected_months),
            "affected_currencies": sorted(affected_currencies),
        }

    def _import_from_summary_sheet(self, filepath: str) -> dict:
        """Fallback: read summary rows and upsert `profit_summary` by month+currency."""
        df, sheet_name = self._load_summary_sheet(filepath)
        records = self._normalize_summary_rows(df)
        if not records:
            raise ValueError("未读取到有效的月度汇总记录")

        grouped = self._group_summary_rows(records)
        inserted = 0
        updated = 0
        affected_months = set()
        affected_currencies = set()

        try:
            for (year_month, currency), data in grouped.items():
                revenue = data["revenue"]
                cost = data["cost"]
                profit = revenue - cost

                summary = ProfitSummary.query.filter_by(
                    year_month=year_month,
                    currency=currency,
                ).first()
                if summary:
                    summary.total_revenue = revenue
                    summary.total_cost = cost
                    summary.profit = profit
                    summary.store_count = int(summary.store_count or 0)
                    summary.platform_count = int(summary.platform_count or 0)
                    summary.calculate_profit_margin()
                    updated += 1
                else:
                    summary = ProfitSummary(
                        year_month=year_month,
                        currency=currency,
                        total_revenue=revenue,
                        total_cost=cost,
                        profit=profit,
                        store_count=0,
                        platform_count=0,
                    )
                    summary.calculate_profit_margin()
                    db.session.add(summary)
                    inserted += 1

                affected_months.add(year_month)
                affected_currencies.add(currency)

            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        return {
            "mode": "summary_sheet",
            "sheet_name": sheet_name,
            "rows_read": len(records),
            "grouped_rows": len(grouped),
            "inserted": inserted,
            "updated": updated,
            "affected_months": sorted(affected_months),
            "affected_currencies": sorted(affected_currencies),
        }

    def _load_income_cost_sheets(
        self,
        filepath: str,
    ) -> Optional[Tuple[str, str, pd.DataFrame, pd.DataFrame]]:
        try:
            with pd.ExcelFile(filepath) as excel:
                platform_sheet = self._find_sheet_name(
                    excel,
                    preferred_name=self.PLATFORM_SHEET,
                    aliases=self.PLATFORM_FIELD_ALIASES,
                    required_fields=self.PLATFORM_REQUIRED_FIELDS,
                )
                warehouse_sheet = self._find_sheet_name(
                    excel,
                    preferred_name=self.WAREHOUSE_SHEET,
                    aliases=self.WAREHOUSE_FIELD_ALIASES,
                    required_fields=self.WAREHOUSE_REQUIRED_FIELDS,
                )
                if not platform_sheet or not warehouse_sheet:
                    return None

                df_platform = pd.read_excel(excel, sheet_name=platform_sheet)
                df_warehouse = pd.read_excel(excel, sheet_name=warehouse_sheet)
        except Exception as e:
            raise ValueError(
                f"无法读取Excel文件，请确认文件未损坏且为标准Excel格式（建议使用 .xlsx）：{str(e)}"
            ) from e

        return platform_sheet, warehouse_sheet, df_platform, df_warehouse

    def _find_sheet_name(
        self,
        excel: pd.ExcelFile,
        preferred_name: str,
        aliases: Dict[str, List[str]],
        required_fields: Optional[List[str]] = None,
    ) -> str:
        if preferred_name in excel.sheet_names:
            return preferred_name

        for sheet in excel.sheet_names:
            try:
                df = pd.read_excel(excel, sheet_name=sheet, nrows=2)
            except Exception:
                continue
            if self._resolve_columns(df.columns, aliases, required_fields=required_fields):
                return sheet

        return ""

    def _load_summary_sheet(self, filepath: str) -> Tuple[pd.DataFrame, str]:
        try:
            with pd.ExcelFile(filepath) as excel:
                if self.SUMMARY_SHEET in excel.sheet_names:
                    return pd.read_excel(excel, sheet_name=self.SUMMARY_SHEET), self.SUMMARY_SHEET

                for sheet in excel.sheet_names:
                    df = pd.read_excel(excel, sheet_name=sheet)
                    if self._resolve_columns(df.columns, self.SUMMARY_FIELD_ALIASES):
                        return df, sheet
        except Exception as e:
            raise ValueError(
                f"无法读取Excel文件，请确认文件未损坏且为标准Excel格式（建议使用 .xlsx）：{str(e)}"
            ) from e

        raise ValueError(
            f"未找到可导入的汇总sheet，期望包含 '{self.SUMMARY_SHEET}' 或等价字段列"
        )

    def _normalize_summary_rows(self, df: pd.DataFrame) -> List[Phase2SummaryRow]:
        col_map = self._resolve_columns(df.columns, self.SUMMARY_FIELD_ALIASES)
        if not col_map:
            raise ValueError("汇总表字段不完整，缺少月份/币种/收入/成本/毛利列")

        rows: List[Phase2SummaryRow] = []
        for _, row in df.iterrows():
            year_month = self._parse_year_month(row.get(col_map["year_month"]))
            currency = self._parse_currency(row.get(col_map["currency"]))
            if not year_month or not currency:
                continue

            revenue = self._to_decimal(row.get(col_map["revenue"]))
            cost = self._to_decimal(row.get(col_map["cost"]))
            profit = self._to_decimal(row.get(col_map["profit"]))
            if revenue - cost != profit:
                profit = revenue - cost

            rows.append(
                Phase2SummaryRow(
                    year_month=year_month,
                    currency=currency,
                    revenue=revenue,
                    cost=cost,
                    profit=profit,
                )
            )
        return rows

    def _normalize_platform_rows(self, df: pd.DataFrame) -> List[Phase2PlatformRow]:
        col_map = self._resolve_columns(
            df.columns,
            self.PLATFORM_FIELD_ALIASES,
            required_fields=self.PLATFORM_REQUIRED_FIELDS,
        )
        if not col_map:
            raise ValueError("平台收入汇总字段不完整，缺少平台/店铺/月份/币种/平台净结算等必填字段")

        rows: List[Phase2PlatformRow] = []
        for _, row in df.iterrows():
            year_month = self._parse_year_month(row.get(col_map["year_month"]))
            currency = self._parse_currency(row.get(col_map["currency"]))
            platform = self._clean_text(row.get(col_map["platform"])).lower()
            store_name = self._clean_text(row.get(col_map["store_name"]))
            site = self._clean_text(row.get(col_map.get("site", ""))).upper()

            if not year_month or not currency or not platform or not store_name:
                continue

            net_settlement = self._to_decimal(row.get(col_map["net_settlement"]))
            transaction_count_col = col_map.get("transaction_count")
            transaction_count = self._to_int(row.get(transaction_count_col)) if transaction_count_col else 0
            rows.append(
                Phase2PlatformRow(
                    platform=platform,
                    store_name=store_name,
                    site=site,
                    year_month=year_month,
                    currency=currency,
                    net_settlement=net_settlement,
                    transaction_count=transaction_count,
                )
            )
        return rows

    def _normalize_warehouse_rows(self, df: pd.DataFrame) -> List[Phase2WarehouseRow]:
        col_map = self._resolve_columns(
            df.columns,
            self.WAREHOUSE_FIELD_ALIASES,
            required_fields=self.WAREHOUSE_REQUIRED_FIELDS,
        )
        if not col_map:
            raise ValueError("仓库成本汇总字段不完整，缺少仓库/月份/币种/履约成本合计等必填字段")

        rows: List[Phase2WarehouseRow] = []
        for _, row in df.iterrows():
            year_month = self._parse_year_month(row.get(col_map["year_month"]))
            currency = self._parse_currency(row.get(col_map["currency"]))
            warehouse_name = self._clean_text(row.get(col_map["warehouse_name"]))
            warehouse_region = self._clean_text(row.get(col_map.get("warehouse_region", ""))).upper()
            if not year_month or not currency or not warehouse_name:
                continue

            total_cost = self._to_decimal(row.get(col_map["total_cost"]))
            record_count_col = col_map.get("record_count")
            record_count = self._to_int(row.get(record_count_col)) if record_count_col else 0
            rows.append(
                Phase2WarehouseRow(
                    warehouse_name=warehouse_name,
                    warehouse_region=warehouse_region,
                    year_month=year_month,
                    currency=currency,
                    total_cost=total_cost,
                    record_count=record_count,
                )
            )
        return rows

    def _group_summary_rows(
        self,
        rows: Iterable[Phase2SummaryRow],
    ) -> Dict[Tuple[str, str], Dict[str, Decimal]]:
        grouped: Dict[Tuple[str, str], Dict[str, Decimal]] = {}
        for row in rows:
            key = (row.year_month, row.currency)
            if key not in grouped:
                grouped[key] = {"revenue": Decimal("0"), "cost": Decimal("0")}
            grouped[key]["revenue"] += row.revenue
            grouped[key]["cost"] += row.cost
        return grouped

    def _group_platform_rows(
        self,
        rows: Iterable[Phase2PlatformRow],
    ) -> Dict[Tuple[str, str, str, str, str], Dict[str, Decimal]]:
        grouped: Dict[Tuple[str, str, str, str, str], Dict[str, Decimal]] = {}
        for row in rows:
            key = (row.platform, row.store_name, row.site, row.year_month, row.currency)
            if key not in grouped:
                grouped[key] = {
                    "net_settlement": Decimal("0"),
                    "transaction_count": Decimal("0"),
                }
            grouped[key]["net_settlement"] += row.net_settlement
            grouped[key]["transaction_count"] += Decimal(str(row.transaction_count))
        return grouped

    def _group_warehouse_rows(
        self,
        rows: Iterable[Phase2WarehouseRow],
    ) -> Dict[Tuple[str, str, str, str], Dict[str, Decimal]]:
        grouped: Dict[Tuple[str, str, str, str], Dict[str, Decimal]] = {}
        for row in rows:
            key = (row.warehouse_name, row.warehouse_region, row.year_month, row.currency)
            if key not in grouped:
                grouped[key] = {"total_cost": Decimal("0"), "record_count": Decimal("0")}
            grouped[key]["total_cost"] += row.total_cost
            grouped[key]["record_count"] += Decimal(str(row.record_count))
        return grouped

    def _upsert_platform_rows(
        self,
        grouped: Dict[Tuple[str, str, str, str, str], Dict[str, Decimal]],
        source_file: str,
    ) -> Tuple[int, int]:
        inserted = 0
        updated = 0

        for (platform, store_name, site, year_month, currency), data in grouped.items():
            store_id = self._build_store_id(platform, store_name, site)
            existing = PlatformRevenue.query.filter_by(
                platform=platform,
                store_id=store_id,
                year_month=year_month,
                currency=currency,
            ).first()

            net_settlement = data["net_settlement"]
            transaction_count = int(data["transaction_count"])
            gross_sales = net_settlement if net_settlement > 0 else Decimal("0")
            platform_fees = -net_settlement if net_settlement < 0 else Decimal("0")
            final_store_name = store_name
            if site and site not in store_name.upper():
                final_store_name = f"{store_name} ({site})"

            if existing:
                existing.store_name = final_store_name
                existing.gross_sales = gross_sales
                existing.platform_fees = platform_fees
                existing.other_fees = Decimal("0")
                existing.net_settlement = net_settlement
                existing.transaction_count = transaction_count
                existing.source_file = source_file
                updated += 1
            else:
                db.session.add(
                    PlatformRevenue(
                        platform=platform,
                        store_id=store_id,
                        store_name=final_store_name,
                        year_month=year_month,
                        currency=currency,
                        gross_sales=gross_sales,
                        platform_fees=platform_fees,
                        other_fees=Decimal("0"),
                        net_settlement=net_settlement,
                        transaction_count=transaction_count,
                        source_file=source_file,
                    )
                )
                inserted += 1

        return inserted, updated

    def _upsert_warehouse_rows(
        self,
        grouped: Dict[Tuple[str, str, str, str], Dict[str, Decimal]],
        source_file: str,
    ) -> Tuple[int, int]:
        inserted = 0
        updated = 0

        for (warehouse_name, warehouse_region, year_month, currency), data in grouped.items():
            region_value = warehouse_region or None
            existing = WarehouseCost.query.filter_by(
                warehouse_name=warehouse_name,
                warehouse_region=region_value,
                year_month=year_month,
                currency=currency,
            ).first()

            total_cost = data["total_cost"]
            record_count = int(data["record_count"])

            if existing:
                existing.shipping_cost = Decimal("0")
                existing.storage_cost = Decimal("0")
                existing.handling_cost = Decimal("0")
                existing.other_cost = total_cost
                existing.total_cost = total_cost
                existing.record_count = record_count
                existing.source_file = source_file
                updated += 1
            else:
                db.session.add(
                    WarehouseCost(
                        warehouse_name=warehouse_name,
                        warehouse_region=region_value,
                        year_month=year_month,
                        currency=currency,
                        shipping_cost=Decimal("0"),
                        storage_cost=Decimal("0"),
                        handling_cost=Decimal("0"),
                        other_cost=total_cost,
                        total_cost=total_cost,
                        record_count=record_count,
                        source_file=source_file,
                    )
                )
                inserted += 1

        return inserted, updated

    def _replace_monthly_rows(self, months: set) -> Tuple[int, int]:
        """Replace import scope by month to avoid stale rows after currency corrections."""
        if not months:
            return 0, 0

        month_list = list(months)
        platform_deleted = PlatformRevenue.query.filter(
            PlatformRevenue.year_month.in_(month_list)
        ).delete(synchronize_session=False)
        warehouse_deleted = WarehouseCost.query.filter(
            WarehouseCost.year_month.in_(month_list)
        ).delete(synchronize_session=False)
        return int(platform_deleted or 0), int(warehouse_deleted or 0)

    def _query_profit_keys(self, months: set, currencies: Optional[set] = None) -> set:
        if not months:
            return set()

        query = ProfitSummary.query.filter(ProfitSummary.year_month.in_(list(months)))
        if currencies:
            query = query.filter(ProfitSummary.currency.in_(list(currencies)))
        rows = query.all()
        return {(r.year_month, r.currency) for r in rows}

    def _resolve_columns(
        self,
        columns: Iterable[object],
        aliases: Dict[str, List[str]],
        required_fields: Optional[List[str]] = None,
    ) -> Dict[str, str]:
        normalized_to_raw: Dict[str, str] = {}
        for col in columns:
            raw = str(col)
            normalized_to_raw[self._normalize_text(raw)] = raw

        resolved: Dict[str, str] = {}
        for field, options in aliases.items():
            for alias in options:
                hit = normalized_to_raw.get(self._normalize_text(alias))
                if hit:
                    resolved[field] = hit
                    break

        if required_fields is None:
            required_fields = list(aliases.keys())
        missing = [field for field in required_fields if field not in resolved]
        return {} if missing else resolved

    @staticmethod
    def _normalize_text(value: str) -> str:
        text = str(value or "").strip().lower()
        text = text.replace(" ", "").replace("\n", "")
        text = text.replace("（", "(").replace("）", ")")
        return text

    @staticmethod
    def _clean_text(value) -> str:
        text = str(value or "").strip()
        if not text or text.lower() in {"nan", "none", "null", "-"}:
            return ""
        return text

    @staticmethod
    def _parse_year_month(value) -> str:
        if value is None:
            return ""
        if isinstance(value, (datetime, date, pd.Timestamp)):
            return value.strftime("%Y-%m")

        text = str(value).strip()
        if not text:
            return ""

        match = re.search(r"(\d{4})[-/.年]?(\d{1,2})", text)
        if not match:
            return ""

        year = int(match.group(1))
        month = int(match.group(2))
        if not (1 <= month <= 12):
            return ""
        return f"{year:04d}-{month:02d}"

    @staticmethod
    def _parse_currency(value) -> str:
        text = str(value or "").strip().upper()
        if not text or text in {"NAN", "NONE", "-", "NULL"}:
            return ""
        return text

    @staticmethod
    def _to_decimal(value) -> Decimal:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return Decimal("0")

        text = str(value).strip().replace(",", "")
        if not text or text.lower() in {"nan", "none", "-", "null"}:
            return Decimal("0")

        try:
            return Decimal(text)
        except (InvalidOperation, ValueError):
            return Decimal("0")

    @staticmethod
    def _to_int(value) -> int:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return 0
        text = str(value).strip().replace(",", "")
        if not text or text.lower() in {"nan", "none", "-", "null"}:
            return 0
        try:
            return int(float(text))
        except Exception:
            return 0

    @staticmethod
    def _canonical_source_name(filepath: str) -> str:
        name = str(filepath).split("\\")[-1].split("/")[-1]
        match = re.match(r"^\d{8}_\d{6}_(.+)$", name)
        return match.group(1) if match else name

    @classmethod
    def _build_phase2_source_name(cls, filepath: str) -> str:
        base = cls._canonical_source_name(filepath)
        if str(base).lower().startswith("phase2::"):
            return base
        return f"phase2::{base}"

    @staticmethod
    def _build_store_id(platform: str, store_name: str, site: str) -> str:
        text = f"{platform}_{store_name}_{site}".strip("_").lower()
        text = re.sub(r"\s+", "_", text)
        text = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE)
        text = text.strip("_")
        return text or f"{platform}_store"
