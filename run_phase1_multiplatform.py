# -*- coding: utf-8 -*-
"""
Phase 1 多平台收入核算入口

支持平台:
- Amazon (CSV)
- Temu (Excel)
- SHEIN (Excel)
- 托管店铺 (Excel)
- 速卖通 (Excel)
"""
import sys
import warnings
from pathlib import Path
import pandas as pd

# 忽略 openpyxl 警告
warnings.filterwarnings('ignore', category=UserWarning, module='openpyxl')

# 添加源码路径
sys.path.insert(0, str(Path(__file__).parent))

from src.parser.multi_platform_scanner import MultiPlatformScanner, PlatformFile
from src.parser.amazon_parser import AmazonCSVParser
from src.parser.temu_parser import TemuParser
from src.parser.shein_parser import SheinParser
from src.parser.managed_store_parser import ManagedStoreParser
from src.parser.aliexpress_parser import AliExpressParser
from src.calculator.revenue_calculator import RevenueCalculator


PROJECT_ROOT = Path(__file__).resolve().parent
LEGACY_ROOT = Path(r"C:\Users\EDY\Desktop\CB-Settlement")


def _resolve_data_dir(*parts: str) -> Path:
    """优先使用项目目录，其次兼容旧绝对路径。"""
    project_path = PROJECT_ROOT.joinpath(*parts)
    if project_path.exists():
        return project_path
    return LEGACY_ROOT.joinpath(*parts)


def _resolve_output_dir() -> Path:
    """输出目录默认落在当前项目，旧目录仅作兼容。"""
    project_output = PROJECT_ROOT / "output"
    if project_output.exists():
        return project_output

    legacy_output = LEGACY_ROOT / "output"
    if legacy_output.exists():
        return legacy_output

    return project_output


def _safe_text(value, default: str) -> str:
    text = str(value).strip() if value is not None else ""
    return text if text else default


def run_phase1_multiplatform():
    """运行 Phase 1 多平台核算"""
    
    print("=" * 70)
    print("跨境电商收入核算系统 - Phase 1 多平台版")
    print("=" * 70)
    
    # 1. 扫描文件
    scanner = MultiPlatformScanner([
        str(_resolve_data_dir("data", "部分店铺收入", "亚马逊")),
        str(_resolve_data_dir("data", "部分店铺收入", "多平台")),
        str(_resolve_data_dir("data", "部分店铺收入", "速卖通")),
    ])
    
    platform_files = scanner.scan()
    
    total_files = sum(len(files) for files in platform_files.values())
    print(f"\n扫描到 {total_files} 个文件")
    for platform, files in platform_files.items():
        if files:
            print(f"  - {platform}: {len(files)} 个")
    
    # 2. 解析并计算
    calculator = RevenueCalculator()
    results = []  # (platform, store, month, currency, net_settlement, transfer)
    errors = []
    failed_files = set()
    
    parsers = {
        'amazon': AmazonCSVParser(),
        'temu': TemuParser(),
        'shein': SheinParser(),
        'managed_store': ManagedStoreParser(),
        'aliexpress': AliExpressParser(),
    }
    
    for platform, files in platform_files.items():
        parser = parsers.get(platform)
        if not parser:
            continue
        
        for pf in files:
            try:
                # 解析 - Amazon 返回 ParseResult，其他返回 (txns, meta) 元组
                if platform == 'amazon':
                    parse_result = parser.parse(pf.file_path)
                    if not parse_result.success:
                        error_text = '; '.join(e for e in parse_result.errors if e) or '未知错误'
                        errors.append((pf.file_path, error_text))
                        failed_files.add(pf.file_path)
                        continue
                    txns = parse_result.transactions
                    meta = {
                        'store_name': parse_result.store_name,
                        'site': parse_result.marketplace,
                        'currency': parse_result.currency,
                        'year_month': parse_result.year_month,
                    }
                else:
                    txns, meta = parser.parse(pf.file_path)
                
                if not txns:
                    continue
                
                # 计算 - 分离 Transfer
                included = [t for t in txns if not t.is_excluded_from_revenue()]
                excluded = [t for t in txns if t.is_excluded_from_revenue()]
                
                net_settlement = sum(t.total for t in included)
                transfer_amount = sum(t.total for t in excluded)
                
                store_name = _safe_text(meta.get('store_name', pf.store_name), '未知店铺')
                currency = _safe_text(meta.get('currency', 'USD'), 'USD')
                # 月份口径统一优先采用扫描器结果（来自文件夹/文件名），
                # 避免个别解析器误读表内日期导致跨月。
                year_month = _safe_text(pf.year_month or meta.get('year_month'), '未知月份')
                site = _safe_text(meta.get('site', ''), 'GLOBAL')
                
                results.append({
                    'platform': platform,
                    'store_name': store_name,
                    'site': site,
                    'year_month': year_month,
                    'currency': currency,
                    'total_records': len(txns),
                    'included_records': len(included),
                    'excluded_records': len(excluded),
                    'net_settlement': float(net_settlement),
                    'transfer_amount': float(transfer_amount),
                })
                
                
                print(f"[OK] {platform:12s} | {store_name[:15]:15s} | {year_month:7s} | {net_settlement:>12,.2f} {currency}")
                
            except Exception as e:
                errors.append((pf.file_path, str(e)))
                failed_files.add(pf.file_path)
    
    # 3. 生成报表
    print(f"\n成功处理: {len(results)} 个文件")
    if failed_files:
        print(f"失败: {len(failed_files)} 个文件")
        print("失败样例:")
        for file_path, error_msg in errors[:5]:
            print(f"  - {Path(file_path).name}: {error_msg}")
    
    if results:
        df = pd.DataFrame(results)
        
        # 汇总统计
        print("\n" + "=" * 70)
        print("各平台月度汇总")
        print("=" * 70)
        
        summary = df.groupby(['platform', 'currency']).agg({
            'net_settlement': 'sum',
            'total_records': 'sum',
        }).reset_index()
        
        for _, row in summary.iterrows():
            platform_name = _safe_text(row.get('platform'), '-')
            currency_name = _safe_text(row.get('currency'), 'UNK')
            print(f"{platform_name:15s} | {row['net_settlement']:>15,.2f} {currency_name:3s} | {int(row['total_records']):>6d} 条")
        
        # 输出 Excel
        output_dir = _resolve_output_dir()
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / '月度核算报表_Phase1_多平台.xlsx'
        
        # 详细数据
        df_output = df[['platform', 'store_name', 'site', 'year_month', 'currency', 
                        'total_records', 'included_records', 'net_settlement', 'transfer_amount']]
        df_output.columns = ['平台', '店铺', '站点', '月份', '币种', 
                             '交易数', '参与计算', '平台净结算', '提现金额']
        
        # 如果主输出文件被占用（例如已在 Excel 中打开），
        # 自动退回到带后缀的备份文件，避免整个流程报错中断。
        try:
            with pd.ExcelWriter(output_path, engine='xlsxwriter') as writer:
                df_output.to_excel(writer, sheet_name='详细数据', index=False)
                summary.to_excel(writer, sheet_name='平台汇总', index=False)
            final_path = output_path
        except PermissionError:
            backup_path = output_dir / '月度核算报表_Phase1_多平台_auto.xlsx'
            with pd.ExcelWriter(backup_path, engine='xlsxwriter') as writer:
                df_output.to_excel(writer, sheet_name='详细数据', index=False)
                summary.to_excel(writer, sheet_name='平台汇总', index=False)
            final_path = backup_path
            print(f"\n注意：原始报表文件被占用，已自动写入备份文件: {backup_path}")
        
        print(f"\n报表已生成: {final_path}")
    
    print("=" * 70)


if __name__ == '__main__':
    run_phase1_multiplatform()
