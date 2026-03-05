# -*- coding: utf-8 -*-
"""
文件处理服务

复用现有解析器逻辑
"""
import os
import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from typing import Dict, List, Tuple
import re

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from models.platform_revenue import PlatformRevenue
from models.warehouse_cost import WarehouseCost
from extensions import db


class FileService:
    """文件处理服务"""
    
    def __init__(self):
        self.parsers = {
            'amazon': self._parse_amazon,
            'temu': self._parse_temu,
            'shein': self._parse_shein,
            'aliexpress': self._parse_aliexpress,
        }
    
    def parse_platform_file(self, filepath: str, platform: str) -> dict:
        """
        解析平台账单文件
        
        Args:
            filepath: 文件路径
            platform: 平台类型（amazon/temu/shein/aliexpress）
        
        Returns:
            解析结果字典
        """
        parser = self.parsers.get((platform or "").lower())
        if not parser:
            raise ValueError(f"不支持的平台: {platform}")
        
        return parser(filepath)
    
    def _parse_amazon(self, filepath: str) -> dict:
        """解析Amazon账单"""
        from src.parser.amazon_parser import AmazonCSVParser
        from src.calculator.revenue_calculator import RevenueCalculator
        
        # 使用现有解析器
        parser = AmazonCSVParser()
        result = parser.parse(filepath)
        
        if not result.success:
            raise Exception(result.errors[0] if result.errors else "解析失败")
        
        # 计算收入
        calculator = RevenueCalculator()
        calc_result = calculator.calculate(
            transactions=result.transactions,
            store_id=result.store_id,
            store_name=result.store_name,
            year_month=result.year_month,
            currency=result.currency
        )
        
        # 保存到数据库
        source_file = self._canonical_source_name(filepath)
        year_month = result.year_month or self._infer_year_month(result.transactions) or datetime.now().strftime('%Y-%m')
        normalized_store_name = self._strip_upload_prefix(result.store_name)
        marketplace = (result.marketplace or '').strip().upper()
        normalized_store_id = (
            f"{normalized_store_name}_{marketplace}".lower().replace(' ', '_')
            if marketplace else normalized_store_name.lower().replace(' ', '_')
        )
        can_write = self._delete_existing_platform_rows(
            platform='amazon',
            year_month=year_month,
            currency=result.currency,
            source_file=source_file,
            store_id=normalized_store_id,
            store_name=normalized_store_name,
        )
        if not can_write:
            return {
                'count': 0,
                'store_name': result.store_name,
                'year_month': year_month,
                'skipped_due_to_phase2': True,
            }

        revenue_record = PlatformRevenue(
            platform='amazon',
            store_id=normalized_store_id,
            store_name=normalized_store_name,
            year_month=year_month,
            currency=result.currency,
            gross_sales=calc_result.field_totals.get('product_sales', Decimal('0')),
            platform_fees=calc_result.field_totals.get('selling_fees', Decimal('0')) + 
                         calc_result.field_totals.get('fba_fees', Decimal('0')),
            other_fees=calc_result.field_totals.get('other_transaction_fees', Decimal('0')),
            net_settlement=calc_result.platform_net_settlement,
            transaction_count=len(calc_result.included_transactions),
            source_file=source_file
        )
        
        db.session.add(revenue_record)
        db.session.commit()
        self._recalculate_profit_for_months({year_month})
        
        return {
            'count': len(calc_result.included_transactions),
            'store_name': result.store_name,
            'year_month': year_month
        }
    
    def _parse_temu(self, filepath: str) -> dict:
        """解析Temu账单"""
        from src.parser.temu_parser import TemuParser

        parser = TemuParser()
        txns, meta = parser.parse(filepath)
        return self._save_platform_transactions('temu', filepath, txns, meta)
    
    def _parse_shein(self, filepath: str) -> dict:
        """解析SHEIN账单"""
        from src.parser.shein_parser import SheinParser

        parser = SheinParser()
        txns, meta = parser.parse(filepath)
        return self._save_platform_transactions('shein', filepath, txns, meta)
    
    def _parse_aliexpress(self, filepath: str) -> dict:
        """解析速卖通账单"""
        from src.parser.aliexpress_parser import AliExpressParser

        parser = AliExpressParser()
        txns, meta = parser.parse(filepath)
        return self._save_platform_transactions('aliexpress', filepath, txns, meta)
    
    def parse_warehouse_file(self, filepath: str, warehouse: str) -> dict:
        """Parse warehouse bill file by explicit warehouse or auto-detection."""
        warehouse_name = (warehouse or '').strip()
        if warehouse_name and warehouse_name.lower() != 'auto':
            if '上海货盘' in warehouse_name or 'shanghai' in warehouse_name.lower():
                return self._parse_shanghai_huopan(filepath)
            return self._parse_general_warehouse(filepath, warehouse_name)

        return self._auto_parse_warehouse(filepath)

    def get_supported_warehouse_types(self) -> List[str]:
        """Return warehouse types exposed to UI, with Shanghai Huopan pinned first."""
        options: List[str] = ['上海货盘']
        for name, _parser in self._build_warehouse_parser_candidates():
            if name and name not in options:
                options.append(name)
        return options

    def _auto_parse_warehouse(self, filepath: str) -> dict:
        """Try warehouse parsers in priority order and persist the first successful result."""
        file_path = Path(filepath)
        errors: List[str] = []
        filename_lower = file_path.name.lower()

        def is_match(name: str, key: str) -> bool:
            return key.lower() in (name or '').lower()

        def try_shanghai():
            try:
                result = self._parse_shanghai_huopan(filepath)
                result['warehouse_name'] = '上海货盘'
                result['detected'] = True
                return result
            except Exception as e:
                errors.append(f'上海货盘: {str(e)}')
                return None

        candidates = self._build_warehouse_parser_candidates()

        # Filename-driven priority to reduce probing time.
        priority_keys: List[str] = []
        if 'statement' in filename_lower or 'tsp' in filename_lower:
            priority_keys.append('TSP')
        if '1510' in filename_lower:
            priority_keys.append('1510')
        if 'g7' in filename_lower:
            priority_keys.append('G7')
        if 'jd' in filename_lower or '京东' in filename_lower:
            priority_keys.append('京东')
        if 'lhz' in filename_lower:
            priority_keys.append('LHZ')
        if 'mic' in filename_lower:
            priority_keys.append('mic')
        if 'sphere' in filename_lower:
            priority_keys.append('sphere freight')

        common_keys = ['TSP', '1510', '京东', '海洋', 'LHZ', '上海货盘', 'G7', '澳洲']
        for key in common_keys:
            if key not in priority_keys:
                priority_keys.append(key)

        ordered: List[Tuple[str, object]] = []
        used = set()
        for key in priority_keys:
            for name, parser in candidates:
                if id(parser) in used:
                    continue
                if is_match(name, key):
                    ordered.append((name, parser))
                    used.add(id(parser))
        for name, parser in candidates:
            if id(parser) not in used:
                ordered.append((name, parser))
                used.add(id(parser))

        # Probe a limited number first; fallback to Shanghai to avoid very long request latency.
        max_probe = 10
        for warehouse_name, parser in ordered[:max_probe]:
            try:
                monthly_results = self._collect_monthly_results_from_parser(parser, file_path)
                if not monthly_results:
                    continue
                result = self._persist_warehouse_results(parser, file_path, monthly_results)
                result['warehouse_name'] = warehouse_name
                result['detected'] = True
                return result
            except Exception as e:
                errors.append(f'{warehouse_name}: {str(e)}')

        sh_result = try_shanghai()
        if sh_result:
            return sh_result

        # Last fallback: continue trying remaining parsers.
        for warehouse_name, parser in ordered[max_probe:]:
            try:
                monthly_results = self._collect_monthly_results_from_parser(parser, file_path)
                if not monthly_results:
                    continue
                result = self._persist_warehouse_results(parser, file_path, monthly_results)
                result['warehouse_name'] = warehouse_name
                result['detected'] = True
                return result
            except Exception as e:
                errors.append(f'{warehouse_name}: {str(e)}')

        raise Exception(
            '自动识别失败：未找到可用的仓库解析器'
            + (f'。错误摘要: {" | ".join(errors[:3])}' if errors else '')
        )

    def _build_warehouse_parser_candidates(self) -> List[Tuple[str, object]]:
        """Build available warehouse parser candidates by introspecting parser classes."""
        from src.parser import warehouse_parser as wp

        base_cls = getattr(wp, 'BaseWarehouseParser', None)
        if base_cls is None:
            return []

        seen = set()
        candidates: List[Tuple[str, object]] = []

        for _name, cls in vars(wp).items():
            if not isinstance(cls, type):
                continue
            if cls is base_cls:
                continue
            try:
                if not issubclass(cls, base_cls):
                    continue
            except Exception:
                continue

            try:
                parser = cls()
            except Exception:
                continue

            warehouse_name = str(getattr(parser, 'warehouse_name', '') or '').strip()
            if not warehouse_name:
                continue

            key = (warehouse_name, parser.__class__.__name__)
            if key in seen:
                continue
            seen.add(key)
            candidates.append((warehouse_name, parser))

        candidates.sort(key=lambda x: (x[0].lower(), x[1].__class__.__name__.lower()))
        return candidates

    def _parse_shanghai_huopan(self, filepath: str) -> dict:
        """解析上海货盘账单"""
        from src.parser import shanghai_huopan_parser as sh_parser

        file_path = Path(filepath)
        ext = file_path.suffix.lower()
        warehouse_name = "上海货盘"
        default_currency = "USD"

        if ext == '.pdf':
            detail_rows = sh_parser._parse_pdf_file(str(file_path), warehouse_name, default_currency)
        elif ext in {'.xlsx', '.xls'}:
            detail_rows = sh_parser._parse_excel_file(str(file_path), warehouse_name, default_currency)
        else:
            raise ValueError("上海货盘仅支持 PDF/Excel 文件")

        if not detail_rows:
            raise Exception("未解析到有效明细数据")

        monthly_costs = sh_parser._aggregate_monthly_costs(detail_rows, warehouse_name, default_currency)
        if not monthly_costs:
            raise Exception("未生成月度成本汇总")

        parsed_records = 0
        affected_months = set()
        source_file = self._canonical_source_name(str(file_path))
        for cost in monthly_costs:
            shipping_cost, storage_cost, handling_cost, other_cost = self._split_warehouse_costs(
                cost.total_cost, cost.cost_breakdown
            )
            can_write = self._delete_existing_warehouse_rows(
                warehouse_name=cost.warehouse_name or warehouse_name,
                year_month=cost.year_month,
                currency=cost.currency or default_currency,
                source_file=source_file,
                warehouse_region='CN',
            )
            if not can_write:
                continue

            db.session.add(
                WarehouseCost(
                    warehouse_name=cost.warehouse_name or warehouse_name,
                    warehouse_region='CN',
                    year_month=cost.year_month,
                    currency=cost.currency or default_currency,
                    shipping_cost=shipping_cost,
                    storage_cost=storage_cost,
                    handling_cost=handling_cost,
                    other_cost=other_cost,
                    total_cost=cost.total_cost,
                    record_count=cost.record_count,
                    source_file=source_file,
                )
            )
            parsed_records += max(1, int(cost.record_count or 0))
            affected_months.add(cost.year_month)

        if affected_months:
            db.session.commit()
            self._recalculate_profit_for_months(affected_months)
            return {'count': parsed_records}

        db.session.rollback()
        return {'count': 0, 'skipped_due_to_phase2': True}
    
    def _parse_general_warehouse(self, filepath: str, warehouse: str) -> dict:
        """Parse one warehouse file with a named parser."""
        from src.parser.warehouse_parser import get_parser

        parser = get_parser(warehouse)
        if not parser:
            raise ValueError(f'不支持的仓库类型: {warehouse}')

        file_path = Path(filepath)
        monthly_results = self._collect_monthly_results_from_parser(parser, file_path)
        if not monthly_results:
            raise Exception('未解析到有效仓库成本数据')

        result = self._persist_warehouse_results(parser, file_path, monthly_results)
        result['warehouse_name'] = str(getattr(parser, 'warehouse_name', warehouse) or warehouse)
        return result

    def _collect_monthly_results_from_parser(
        self,
        parser,
        file_path: Path,
    ) -> Dict[str, Tuple[Decimal, Dict[str, Decimal], int]]:
        """Collect normalized monthly totals from parser output."""
        monthly: Dict[str, Tuple[Decimal, Dict[str, Decimal], int]] = {}

        if hasattr(parser, 'parse_file_by_month'):
            raw = parser.parse_file_by_month(str(file_path))  # type: ignore
            for year_month, values in (raw or {}).items():
                if not year_month or not values:
                    continue
                try:
                    total, breakdown, count = values
                except Exception:
                    continue

                total_amount = Decimal(str(total or 0))
                breakdown_dict = dict(breakdown or {})
                record_count = int(count or 0)

                has_breakdown = any(Decimal(str(v or 0)) != 0 for v in breakdown_dict.values())
                if total_amount != 0 or record_count > 0 or has_breakdown:
                    monthly[year_month] = (total_amount, breakdown_dict, record_count)

            return monthly

        year_month = parser.extract_month(str(file_path))
        if not year_month:
            return monthly

        total, breakdown, count = parser.parse_file(str(file_path))
        total_amount = Decimal(str(total or 0))
        breakdown_dict = dict(breakdown or {})
        record_count = int(count or 0)
        has_breakdown = any(Decimal(str(v or 0)) != 0 for v in breakdown_dict.values())

        if total_amount != 0 or record_count > 0 or has_breakdown:
            monthly[year_month] = (total_amount, breakdown_dict, record_count)

        return monthly

    def _persist_warehouse_results(
        self,
        parser,
        file_path: Path,
        monthly_results: Dict[str, Tuple[Decimal, Dict[str, Decimal], int]],
    ) -> dict:
        """Persist parsed monthly warehouse costs and trigger profit recalculation."""
        parsed_rows = 0
        inserted_months = 0
        affected_months = set()
        source_file = self._canonical_source_name(str(file_path))

        for year_month, (total_cost, breakdown, record_count) in monthly_results.items():
            if not year_month:
                continue

            written = self._insert_warehouse_cost(
                parser=parser,
                file_path=file_path,
                year_month=year_month,
                total_cost=total_cost or Decimal('0'),
                breakdown=breakdown or {},
                record_count=record_count or 0,
                source_file=source_file,
            )
            if not written:
                continue
            inserted_months += 1
            parsed_rows += int(record_count or 0)
            affected_months.add(year_month)

        if inserted_months == 0:
            db.session.rollback()
            return {
                'count': 0,
                'year_months': [],
                'skipped_due_to_phase2': True,
            }

        db.session.commit()
        self._recalculate_profit_for_months(affected_months)

        return {
            'count': parsed_rows if parsed_rows > 0 else inserted_months,
            'year_months': sorted(affected_months),
        }

    def _save_platform_transactions(
        self,
        platform: str,
        filepath: str,
        transactions: List[object],
        meta: Dict[str, object],
    ) -> dict:
        """将多平台交易结果统一写入数据库。"""
        if meta and meta.get('error'):
            raise Exception(str(meta.get('error')))
        if not transactions:
            raise Exception("未解析到有效交易数据")

        included = [t for t in transactions if not t.is_excluded_from_revenue()]

        net_settlement = sum((t.total for t in included), Decimal('0'))
        gross_sales = sum((t.total for t in included if t.total > 0), Decimal('0'))
        fees_total = sum((-t.total for t in included if t.total < 0), Decimal('0'))

        raw_store_name = str(meta.get('store_name') or platform.upper()).strip()
        store_name = self._strip_upload_prefix(raw_store_name) or raw_store_name
        store_id = f"{platform}_{store_name}".lower().replace(' ', '_')

        year_month = str(meta.get('year_month') or '').strip()
        if not year_month:
            year_month = self._infer_year_month(transactions)
        if not year_month:
            year_month = datetime.now().strftime('%Y-%m')

        currency = str(meta.get('currency') or '').strip().upper() or 'USD'
        source_file = self._canonical_source_name(filepath)

        can_write = self._delete_existing_platform_rows(
            platform=platform,
            year_month=year_month,
            currency=currency,
            source_file=source_file,
            store_id=store_id,
            store_name=store_name,
        )
        if not can_write:
            return {
                'count': 0,
                'store_name': store_name,
                'year_month': year_month,
                'skipped_due_to_phase2': True,
            }

        db.session.add(
            PlatformRevenue(
                platform=platform,
                store_id=store_id,
                store_name=store_name,
                year_month=year_month,
                currency=currency,
                gross_sales=gross_sales,
                platform_fees=fees_total,
                other_fees=Decimal('0'),
                net_settlement=net_settlement,
                transaction_count=len(included),
                source_file=source_file,
            )
        )
        db.session.commit()
        self._recalculate_profit_for_months({year_month})

        return {
            'count': len(included),
            'store_name': store_name,
            'year_month': year_month,
        }

    def _infer_year_month(self, transactions: List[object]) -> str:
        for txn in transactions:
            dt = getattr(txn, 'date_time', None)
            if dt is not None:
                return dt.strftime('%Y-%m')
        return ''

    def _insert_warehouse_cost(
        self,
        parser,
        file_path: Path,
        year_month: str,
        total_cost: Decimal,
        breakdown: Dict[str, Decimal],
        record_count: int,
        source_file: str,
    ) -> bool:
        warehouse_name = parser.get_warehouse_name_for_file(str(file_path))
        currency = parser.get_currency_for_file(str(file_path))
        can_write = self._delete_existing_warehouse_rows(
            warehouse_name=warehouse_name,
            year_month=year_month,
            currency=currency,
            source_file=source_file,
            warehouse_region=getattr(parser, 'region', None),
        )
        if not can_write:
            return False
        shipping_cost, storage_cost, handling_cost, other_cost = self._split_warehouse_costs(
            total_cost, breakdown
        )

        db.session.add(
            WarehouseCost(
                warehouse_name=warehouse_name,
                warehouse_region=getattr(parser, 'region', None),
                year_month=year_month,
                currency=currency,
                shipping_cost=shipping_cost,
                storage_cost=storage_cost,
                handling_cost=handling_cost,
                other_cost=other_cost,
                total_cost=total_cost,
                record_count=record_count,
                source_file=source_file,
            )
        )
        return True

    def _canonical_source_name(self, filepath: str) -> str:
        """统一源文件名，去掉上传时追加的时间戳前缀。"""
        name = os.path.basename(filepath)
        match = re.match(r'^\d{8}_\d{6}_(.+)$', name)
        return match.group(1) if match else name

    def _delete_existing_platform_rows(
        self,
        platform: str,
        year_month: str,
        currency: str,
        source_file: str,
        store_id: str = '',
        store_name: str = '',
    ) -> bool:
        incoming_is_phase2 = self._is_phase2_source_name(source_file)
        target_store_id = self._normalize_store_key(store_id)
        target_store_name = self._normalize_store_key(store_name)

        existing_rows = PlatformRevenue.query.filter_by(
            platform=platform,
            year_month=year_month,
            currency=currency,
        ).all()
        protected_by_phase2 = False
        for row in existing_rows:
            row_store_id = self._normalize_store_key(row.store_id)
            row_store_name = self._normalize_store_key(row.store_name)

            match_by_store = False
            if target_store_id:
                match_by_store = (row_store_id == target_store_id) or (row_store_name == target_store_id)
            if (not match_by_store) and target_store_name:
                match_by_store = (row_store_name == target_store_name) or (row_store_id == target_store_name)

            # Fallback for legacy behavior when store key is unavailable.
            fallback_match = (not target_store_id and not target_store_name and row.source_file == source_file)

            same_source_match = (row.source_file == source_file)
            if not (match_by_store or fallback_match or same_source_match):
                continue

            row_is_phase2 = self._is_phase2_source_name(row.source_file)
            if row_is_phase2 and not incoming_is_phase2:
                protected_by_phase2 = True
                continue

            db.session.delete(row)

        return not protected_by_phase2

    def _delete_existing_warehouse_rows(
        self,
        warehouse_name: str,
        year_month: str,
        currency: str,
        source_file: str,
        warehouse_region: str = '',
    ) -> bool:
        incoming_is_phase2 = self._is_phase2_source_name(source_file)
        target_warehouse = self._normalize_warehouse_key(warehouse_name)
        target_region = str(warehouse_region or '').strip().upper()

        existing_rows = WarehouseCost.query.filter_by(
            year_month=year_month,
            currency=currency,
        ).all()
        protected_by_phase2 = False
        for row in existing_rows:
            row_warehouse = self._normalize_warehouse_key(row.warehouse_name)
            row_region = str(row.warehouse_region or '').strip().upper()

            same_warehouse = bool(target_warehouse and row_warehouse == target_warehouse)
            region_compatible = (not target_region) or (row_region in {target_region, ''})

            # Fallback for legacy behavior when warehouse key is unavailable.
            fallback_match = (not target_warehouse and row.source_file == source_file)

            same_source_match = (row.source_file == source_file)
            if not ((same_warehouse and region_compatible) or fallback_match or same_source_match):
                continue

            row_is_phase2 = self._is_phase2_source_name(row.source_file)
            if row_is_phase2 and not incoming_is_phase2:
                protected_by_phase2 = True
                continue

            db.session.delete(row)

        return not protected_by_phase2

    def _recalculate_profit_for_months(self, months: set) -> None:
        from services.profit_service import ProfitService

        service = ProfitService()
        for month in sorted({m for m in months if m}):
            service.calculate_monthly_profit(month)

    def _strip_upload_prefix(self, value: str) -> str:
        """去掉上传文件名附加的时间戳前缀。"""
        text = str(value or '').strip()
        return re.sub(r'^\d{8}_\d{6}_', '', text)

    def _normalize_store_key(self, value: str) -> str:
        """Normalize store identifier/name for cross-source deduplication."""
        text = self._strip_upload_prefix(value or '')
        text = text.strip().lower()
        text = re.sub(r'\s*\([^)]*\)\s*$', '', text)
        return re.sub(r'[\W_]+', '', text, flags=re.UNICODE)

    def _normalize_warehouse_key(self, value: str) -> str:
        """Normalize warehouse name for cross-source deduplication."""
        text = self._strip_upload_prefix(value or '')
        text = text.strip().lower()
        return re.sub(r'[\W_]+', '', text, flags=re.UNICODE)

    def _is_phase2_source_name(self, value: str) -> bool:
        text = str(value or '').strip().lower()
        if not text:
            return False
        if text.startswith('phase2::'):
            return True
        return ('phase2' in text) or ('月度核算报表' in text) or ('标准化报表' in text)

    def _split_warehouse_costs(
        self,
        total_cost: Decimal,
        breakdown: Dict[str, Decimal],
    ) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
        """将仓库费用拆分为发货/仓储/操作/其他，保证四项合计=total_cost。"""
        shipping = Decimal('0')
        storage = Decimal('0')
        handling = Decimal('0')
        other = Decimal('0')

        for key, value in (breakdown or {}).items():
            amount = Decimal(str(value or 0))
            label = str(key or '').lower()
            if any(k in label for k in ('shipping', '运费', '尾程', '头程', '海运', '派送', '拖车')):
                shipping += amount
            elif any(k in label for k in ('storage', '仓储')):
                storage += amount
            elif any(k in label for k in ('handling', '操作', '卸货', '入库', '贴标')):
                handling += amount
            else:
                other += amount

        diff = total_cost - (shipping + storage + handling + other)
        if diff != 0:
            other += diff

        return shipping, storage, handling, other
    
    def validate_file(self, filepath: str) -> bool:
        """验证文件格式"""
        if not os.path.exists(filepath):
            return False
        
        ext = os.path.splitext(filepath)[1].lower()
        return ext in ['.csv', '.xlsx', '.xls', '.pdf']
