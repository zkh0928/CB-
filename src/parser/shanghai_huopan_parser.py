# -*- coding: utf-8 -*-
"""
上海货盘费用账单解析器

规则：
1. 仅处理 2024/*月/ 下的 PDF/Excel；
2. 跳过报价单（文件名或正文包含 quote/quotation/报价）；
3. 抽取账单头信息与行项目；
4. 按关键词映射费用科目；
5. 按月份汇总费用总额，同时保留明细记录。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import os
import re
import subprocess
import uuid

import pandas as pd

from src.parser.warehouse_parser import WarehouseMonthlyCost

try:
    import pdfplumber  # type: ignore
except Exception:
    pdfplumber = None

try:
    import PyPDF2  # type: ignore
except Exception:
    PyPDF2 = None

try:
    import pypdfium2 as pdfium  # type: ignore
except Exception:
    pdfium = None


SUBJECT_UNSTUFF = "拆柜费"
SUBJECT_DRAYAGE = "港口短驳拖车费"
SUBJECT_UNLOAD = "卸货费/入库卸柜费"
SUBJECT_STORAGE = "仓储费"
SUBJECT_OPERATION = "仓库操作费"
SUBJECT_LABEL = "贴标费"
SUBJECT_LAST_MILE_DELIVERY = "尾程派送费"
SUBJECT_FIRST_LEG_OCEAN = "头程海运费"
SUBJECT_DUTY = "关税"
SUBJECT_CUSTOMS_CLEARANCE = "清关费"
SUBJECT_ISF = "ISF申报费"
SUBJECT_LAST_MILE_OP = "尾程操作费"
SUBJECT_FDA = "FDA申报费"
SUBJECT_LACEY = "LACEY申报费"
SUBJECT_DIT_SUMMARY = "尾程综合费(未分项)"
SUBJECTS = [
    SUBJECT_UNSTUFF,
    SUBJECT_DRAYAGE,
    SUBJECT_UNLOAD,
    SUBJECT_STORAGE,
    SUBJECT_OPERATION,
    SUBJECT_LABEL,
    SUBJECT_LAST_MILE_DELIVERY,
    SUBJECT_FIRST_LEG_OCEAN,
    SUBJECT_DUTY,
    SUBJECT_CUSTOMS_CLEARANCE,
    SUBJECT_ISF,
    SUBJECT_LAST_MILE_OP,
    SUBJECT_FDA,
    SUBJECT_LACEY,
    SUBJECT_DIT_SUMMARY,
]

QUOTE_KEYWORDS = ("quote", "quotation", "\u62a5\u4ef7")
COMPANY_KEYWORDS = {
    "GAO": ("gao logistics", "gao", "高物流"),
    "AGL": ("beijing century joyo", "世纪卓越快递", "agl"),
    "DIT CHICAGO CORP": ("dit chicago corp", "dit\xa0chicago\xa0corp"),
    "U SPEED": ("u speed logistics", "u speed", "uspeed"),
    "SARR": ("sarr logistics", "sarr"),
    "FREIGHT ADVISOR": ("freight advisor", "freight advisor co.,ltd"),
    "JNZ IMPORTS": ("jnz imports", "jnzmovers"),
    "MAERSK": ("maersk", "logistics & services"),
    "八爪鱼": ("八爪鱼", "octopus"),
    "中宇": ("中宇诚信物流", "上海中宇诚信物流"),
    "森奥": ("森奥国际物流", "上海森奥国际物流"),
    "雷迪": ("雷迪国际货物运输代理", "上海雷迪国际货物运输代理"),
    "叶水福": ("叶水福", "ych free port", "yshupper"),
    "FORTUNE SPRINGS": ("fortune springs",),
    "CPI": ("cpi",),
}
COMPANY_ALIAS_PATTERNS = [
    (re.compile(r"(?:dit\s+chicago\s+corp)", flags=re.IGNORECASE), "DIT CHICAGO CORP"),
    (re.compile(r"(?:u\s*speed\s*logistics|u\s*speed|uspeed)", flags=re.IGNORECASE), "U SPEED"),
    (re.compile(r"(?:beijing\s+century\s+joyo|世纪卓越快递)", flags=re.IGNORECASE), "AGL"),
    (re.compile(r"(?:中国外运华东|sinotrans)", flags=re.IGNORECASE), "中国外运华东"),
    (re.compile(r"(?:上海中宇诚信物流|中宇诚信物流|shanghai\s*cms\s*logistics|cms\s*logistics)", flags=re.IGNORECASE), "中宇"),
    (re.compile(r"(?:上海森奥国际物流|森奥国际物流)", flags=re.IGNORECASE), "森奥"),
    (re.compile(r"(?:上海雷迪国际货物运输代理|雷迪国际货物运输代理)", flags=re.IGNORECASE), "雷迪"),
    (re.compile(r"(?:叶水福|ych\s*free\s*port|yshupper)", flags=re.IGNORECASE), "叶水福"),
    (re.compile(r"(?:sarr\s+logistics|sarr)", flags=re.IGNORECASE), "SARR"),
]
SUPPORTED_SUFFIX = {".pdf", ".xlsx", ".xls"}
HEAD_SEA_IMAGE_SUFFIX = {".tif", ".tiff"}
YEESHIFU_IMAGE_SUFFIX = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
MONTH_DIR_PATTERN = re.compile(r"^(1[0-2]|0?[1-9])月$")
CONTAINER_PATTERN = re.compile(r"\b([A-Z]{4}\d{7})\b")
HEAD_SEA_DIR_MARKER = "头程海运费"
HEAD_SEA_SPEND_DOC_KEYWORDS = (
    "invoice",
    "发票",
    "statement",
    "账单",
    "费用结算单",
    "debit note",
    "费用确认单",
    "确认单",
    "回单",
    "转账支出",
    "sales by customer detail",
    "customer detail",
)
HEAD_SEA_NEGATIVE_MARKERS = ("credit", "refund", "贷记", "冲减")
HEAD_SEA_TOTAL_KEYWORDS = (
    "total",
    "balance due",
    "current balance",
    "amount due",
    "amount",
    "合计",
    "价税合计",
    "金额",
    "应收",
    "应付",
    "费用合计",
    "转账支出",
)
HEAD_SEA_COUNTRY_HINTS = [
    ("US", (" US", ",US", ", US", "USA", "UNITED STATES", "LOS ANGELES", "ANGELES", "SAN BERNARDINO", "LONG BEACH", "NEW YORK", "NEWARK", "美国")),
    ("UK", (" UK", ",UK", ", UK", "UNITED KINGDOM", "ENGLAND", "LONDON", "SOUTHAMPTON", "英国")),
    ("DE", (" DE", ",DE", ", DE", "GERMANY", "HAMBURG", "德国")),
    ("AU", (" AU", ",AU", ", AU", "AUSTRALIA", "SYDNEY", "MELBOURNE", "澳大利亚", "澳洲")),
    ("CA", (" CA", ",CA", ", CA", "CANADA", "TORONTO", "VANCOUVER", "加拿大")),
    ("CN", (" CHINA", "中国", "SHANGHAI", "SHENZHEN", "NINGBO", "QINGDAO", "XIAMEN")),
]
TESSERACT_EXE = Path(r"C:\Users\EDY\tesseract.exe")
TESSDATA_DIR = Path(r"C:\Users\EDY\tessdata")

LINE_ITEM_PATTERN = re.compile(
    r"^(?P<prefix>.+?)\s+"
    r"(?P<qty>-?\d[\d,]*(?:\.\d+)?)\s+"
    r"(?P<rate>-?\d[\d,]*(?:\.\d+)?)\s+"
    r"(?P<amount>\(?-?\$?\d[\d,]*\.\d{2}\)?)$",
    flags=re.IGNORECASE,
)
LINE_ITEM_PATTERN_SPACED_DOLLAR = re.compile(
    r"^(?P<prefix>.+?)\s+"
    r"(?P<qty>-?\d[\d,]*(?:\.\d+)?)\s+"
    r"(?P<rate>-?\d[\d,]*(?:\.\d+)?)\s+"
    r"\$?\s*(?P<amount>-?\d[\d,]*\.\d{2})$",
    flags=re.IGNORECASE,
)
TRAILING_TWO_DECIMAL_PATTERN = re.compile(
    r"^(?P<prefix>.*?)\s*(?P<rate>-?\d[\d,]*\.\d+)\s+(?P<amount>-?\d[\d,]*\.\d{2})$",
    flags=re.IGNORECASE,
)
AMOUNT_ONLY_LINE_PATTERN = re.compile(
    r"^(?P<prefix>.+?)\s+\$?\s*(?P<amount>\(?-?\d[\d,]*\.\d{2}\)?)$",
    flags=re.IGNORECASE,
)
AMOUNT_STATUS_LINE_PATTERN = re.compile(
    r"^(?P<prefix>.+?)\s+(?:[A-Z]{3}\s+)?(?P<amount>\(?-?\d[\d,]*\.\d{2}\)?)\s*(?:NOT_CONFIRMED|CONFIRMED|PAID)?$",
    flags=re.IGNORECASE,
)
DECIMAL_TOKEN_PATTERN = re.compile(r"\$?\s*-?\d[\d,]*\.\d{2}")
DIT_CHARGE_LINE_PATTERN = re.compile(
    r"^(?P<desc>.+?)\s*-\s*(?P<rate>\d[\d,]*\.\d{2})\s+(?P<qty>\d[\d,]*\.\d{2})\s+[A-Za-z]\s+(?P<amount>\d[\d,]*\.\d{2})$",
    flags=re.IGNORECASE,
)
SARR_CHARGE_LINE_PATTERN = re.compile(
    r"^(?P<desc>.+?)\s+(?P<charge>-?\d[\d,]*\.\d+)\s+(?P<currency>[A-Z]{3})\s+(?P<roe>-?\d[\d,]*\.\d+)\s+(?P<vat>-?\d[\d,]*\.\d+)\s+(?P<total>-?\d[\d,]*\.\d+)$",
    flags=re.IGNORECASE,
)

SKIP_LINE_KEYWORDS = (
    "invoice #",
    "invoice no",
    "bill to",
    "balance due",
    "amount due",
    "subtotal",
    "total amount",
    "grand total",
    "due date",
    "request search performance account",
    "appointment reference",
    "scheduled time",
    "arrival time",
    "checkin time",
    "closed time",
)

SUBJECT_RULES = [
    # Mixed lines like "贴标打板 FBA卡派" should prioritize delivery when delivery keywords exist.
    (
        re.compile(
            r"(?:\bdrayage\b|提拆派|提柜|拖车|短驳|落箱|chassis|chassis\s*fee|车架费|cartage|trucking|terminal\s*handling|origin\s*thc|码头费|港杂)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_DRAYAGE,
    ),
    (
        re.compile(
            r"(?:卡派|派送|送私仓|尾程派送|\bdelivery\b|\bfba\s*delivery\b|inland\s*haulage)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_LAST_MILE_DELIVERY,
    ),
    (
        re.compile(
            r"\bover\s+\d+\s*(ctn|cartons?)\b|\bexcess\s*carton\b|\badditional\s*carton\b",
            flags=re.IGNORECASE,
        ),
        SUBJECT_DRAYAGE,
    ),
    (re.compile(r"(?:海运费|\b(ocean|sea)\s*freight\b)", flags=re.IGNORECASE), SUBJECT_FIRST_LEG_OCEAN),
    (re.compile(r"(?:\bseafreight\b|\bfreight\s*related\b)", flags=re.IGNORECASE), SUBJECT_FIRST_LEG_OCEAN),
    (re.compile(r"(?:\ball\s*in\s*freight\b|头程)", flags=re.IGNORECASE), SUBJECT_FIRST_LEG_OCEAN),
    (re.compile(r"(?:二程|\bsecond\s*leg\b)", flags=re.IGNORECASE), SUBJECT_LAST_MILE_DELIVERY),
    (re.compile(r"(?:\bhandling\s*in\b|进仓项目|入仓|入库处理)", flags=re.IGNORECASE), SUBJECT_UNLOAD),
    (re.compile(r"(?:\bhandling\s*out\b|\bhandling\s*vas\b|出仓项目|理货费|备货费)", flags=re.IGNORECASE), SUBJECT_OPERATION),
    (
        re.compile(
            r"(?:\b(product\s*label|fba\s*label|sku\s*label|labeling)\b|贴标|贴标签|贴箱唛|条码标|箱唛|重标|英标)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_LABEL,
    ),
    (
        re.compile(
            r"(?:\b(sorting(\s*fee)?|warehouse\s*operation)\b|分拣|打板|重新打板|托盘|换箱|换卡|拆箱|封箱|套袋|拣货|操作|\b(re-?\s*palletizing|palletizing)\b)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_OPERATION,
    ),
    (re.compile(r"\bover\s+\d+\s*fba\s*dest\b", flags=re.IGNORECASE), SUBJECT_OPERATION),
    (re.compile(r"(?:\bstorage\b|仓储)", flags=re.IGNORECASE), SUBJECT_STORAGE),
    (re.compile(r"(?:\b(container\s*unloading|warehouse\s*unload)\b|卸柜|卸货)", flags=re.IGNORECASE), SUBJECT_UNLOAD),
    (re.compile(r"(?:\b(devanning|destuff|unstuff|stripping)\b|拆柜)", flags=re.IGNORECASE), SUBJECT_UNSTUFF),
    (
        re.compile(
            r"(?:报关|清关|documentation|bill\s*of\s*lading|b/l\s*fee|licenses?\s*fee|hs\s*code|admin\s*fees?)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_CUSTOMS_CLEARANCE,
    ),
    (
        re.compile(
            r"(?:\bcustoms\s*clearance\b|inspection(\s*service)?|ciq|gateway\s*releasing\s*proof|additional\s*sheet|联单费|提发货凭证|查验|换单费)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_CUSTOMS_CLEARANCE,
    ),
    (
        re.compile(
            r"(?:\b(container\s*(discharge|pre-?pick))\b|detention|local\s*fees?|local\s*charges?|港杂费|搬移费|打单费|坏污箱费|盯箱费|滞箱费|换单费服务费)",
            flags=re.IGNORECASE,
        ),
        SUBJECT_DRAYAGE,
    ),
    (
        re.compile(r"\b(?:fba\s*dest(?:ination)?|destination)\s*[:\-]?\s*[A-Z]{3}\d\b", flags=re.IGNORECASE),
        SUBJECT_LAST_MILE_DELIVERY,
    ),
]

ACTIVITY_PATTERNS = [
    "warehouse operation",
    "warehouse unload",
    "labeling",
    "sorting",
    "palletizing",
    "re-palletizing",
    "sorting fee",
    "product label",
    "fba label",
    "sku label",
    "devanning",
    "destuff",
    "unstuff",
    "stripping",
    "drayage",
    "storage",
    "提拆派",
    "卡派",
    "分拣",
    "贴标",
    "贴标签",
    "打板",
    "重新打板",
    "拆箱封箱",
    "送私仓",
]


@dataclass
class ParsedLineItem:
    activity: str
    description: str
    qty: Optional[Decimal]
    rate: Optional[Decimal]
    amount: Decimal
    subject: str
    container_no: str
    raw_line: str
    parse_mode: str
    line_date: str = ""
    line_year_month: str = ""
    currency: str = ""


@dataclass
class ParsedDetail:
    year_month: str
    warehouse: str
    logistics_company: str
    file_name: str
    file_path: str
    sheet_name: str
    invoice_no: str
    invoice_date: str
    container_no: str
    activity: str
    description: str
    qty: Optional[Decimal]
    rate: Optional[Decimal]
    amount: Optional[Decimal]
    balance_due: Optional[Decimal]
    subject: str
    currency: str
    parse_mode: str
    status: str
    note: str
    raw_line: str
    country: str = ""
    sign: str = ""
    doc_type: str = ""
    fx_rate: Optional[Decimal] = None


def aggregate_shanghai_huopan_costs(
    base_path: str,
    warehouse_name: str = "上海货盘",
    currency: str = "USD",
) -> Tuple[List[WarehouseMonthlyCost], List[Dict[str, object]]]:
    files = _scan_target_files(base_path)
    detail_rows: List[ParsedDetail] = []

    for fp in files:
        ext = Path(fp).suffix.lower()
        if ext == ".pdf":
            detail_rows.extend(_parse_pdf_file(fp, warehouse_name, currency))
        elif ext in {".xlsx", ".xls"}:
            detail_rows.extend(_parse_excel_file(fp, warehouse_name, currency))
        elif ext in YEESHIFU_IMAGE_SUFFIX and _is_yeeshifu_path(fp):
            detail_rows.extend(_parse_yeeshifu_image_file(fp, warehouse_name, currency))
        elif ext in HEAD_SEA_IMAGE_SUFFIX and _is_head_sea_path(fp):
            detail_rows.extend(_parse_head_sea_image_file(fp, warehouse_name, currency))

    _mark_yeeshifu_image_duplicates(detail_rows)
    detail_rows = _deduplicate_summary_details(detail_rows)
    monthly_costs = _aggregate_monthly_costs(detail_rows, warehouse_name, currency)
    return monthly_costs, [_detail_to_row(x) for x in detail_rows]


def _scan_target_files(base_path: str) -> List[str]:
    root = Path(base_path)
    if not root.exists():
        return []

    files: List[str] = []
    seen_paths = set()

    def add_file(p: Path) -> None:
        if not p.is_file():
            return
        if p.name.startswith("~$"):
            return
        rp = str(p.resolve()).lower()
        if rp in seen_paths:
            return
        seen_paths.add(rp)
        files.append(str(p))

    month_dirs: List[Path] = []
    seen_month_dirs = set()
    for d in root.rglob("*"):
        if not d.is_dir():
            continue
        if not MONTH_DIR_PATTERN.fullmatch(d.name):
            continue
        if "2024" not in d.parts:
            continue
        key = str(d.resolve())
        if key in seen_month_dirs:
            continue
        seen_month_dirs.add(key)
        month_dirs.append(d)

    if month_dirs:
        for md in sorted(month_dirs, key=lambda x: str(x)):
            for p in md.rglob("*"):
                if p.suffix.lower() in SUPPORTED_SUFFIX:
                    add_file(p)
    else:
        # 回退：如果目录结构不标准，至少保证处理路径中包含 2024 的 PDF/Excel。
        for p in root.rglob("*"):
            if p.suffix.lower() not in SUPPORTED_SUFFIX:
                continue
            if "2024" in p.parts:
                add_file(p)

    # 新增：纳入 2025/美国尾程派送/GAO 下的 PDF（只解析 PDF）
    target_2025_gao = root / "2024-2025.4账单其他账单" / "2025" / "美国尾程派送" / "GAO"
    if target_2025_gao.exists():
        for p in target_2025_gao.rglob("*.pdf"):
            add_file(p)
    else:
        # 路径名有变化时的兜底匹配
        for p in root.rglob("*.pdf"):
            parts_lower = [x.lower() for x in p.parts]
            if "2025" in parts_lower and "美国尾程派送" in parts_lower and "gao" in parts_lower:
                add_file(p)

    # 新增：纳入 2025/美国尾程派送/DIT CHICAGO CORP 下的 PDF（只解析 PDF）
    target_2025_dit = root / "2024-2025.4账单其他账单" / "2025" / "美国尾程派送" / "DIT CHICAGO CORP"
    if target_2025_dit.exists():
        for p in target_2025_dit.rglob("*.pdf"):
            add_file(p)
    else:
        for p in root.rglob("*.pdf"):
            parts_lower = [x.lower() for x in p.parts]
            if "2025" in parts_lower and "美国尾程派送" in parts_lower and "dit chicago corp" in parts_lower:
                add_file(p)

    # 新增：纳入 2025/美国尾程派送/U speed 下的 Statement Excel（仅账单）
    target_2025_uspeed = root / "2024-2025.4账单其他账单" / "2025" / "美国尾程派送" / "U speed"
    if target_2025_uspeed.exists():
        for p in target_2025_uspeed.rglob("*"):
            if p.suffix.lower() not in {".xlsx", ".xls"}:
                continue
            if "statement" not in p.name.lower():
                continue
            add_file(p)
    else:
        for p in root.rglob("*"):
            if p.suffix.lower() not in {".xlsx", ".xls"}:
                continue
            parts_lower = [x.lower() for x in p.parts]
            if "2025" not in parts_lower:
                continue
            if "美国尾程派送" not in parts_lower:
                continue
            if "u speed" not in parts_lower and "uspeed" not in parts_lower:
                continue
            if "statement" not in p.name.lower():
                continue
            add_file(p)

    # 新增：纳入 2025/美国尾程派送 下其它物流目录（如八爪鱼）的账单文件
    target_2025_tail_delivery = target_2025_uspeed.parent if target_2025_uspeed.exists() else None
    if target_2025_tail_delivery is not None and target_2025_tail_delivery.exists():
        # 新增：纳入 2025/美国尾程派送 根目录下 SARR 相关 PDF
        for p in target_2025_tail_delivery.glob("*.pdf"):
            name = p.name.lower().replace("\xa0", " ")
            if "sarr" in name or "invoice" in name or "credit note" in name:
                add_file(p)

        known_vendor_dirs = {"GAO", "DIT CHICAGO CORP", "U speed"}
        for vendor_dir in target_2025_tail_delivery.iterdir():
            if not vendor_dir.is_dir():
                continue
            if vendor_dir.name in known_vendor_dirs:
                continue

            candidates: List[Path] = []
            for p in vendor_dir.rglob("*"):
                if p.suffix.lower() not in SUPPORTED_SUFFIX:
                    continue
                if not _is_tail_delivery_bill_candidate(p):
                    continue
                candidates.append(p)

            for picked in _select_latest_bill_versions(candidates):
                add_file(picked)

    # 新增：纳入 2025/头程海运费 下 PDF/Excel 账单
    target_2025_head_sea = root / "2024-2025.4账单其他账单" / "2025" / HEAD_SEA_DIR_MARKER
    if target_2025_head_sea.exists():
        for p in target_2025_head_sea.rglob("*"):
            if p.suffix.lower() not in (SUPPORTED_SUFFIX | HEAD_SEA_IMAGE_SUFFIX):
                continue
            add_file(p)
    else:
        for p in root.rglob("*"):
            if p.suffix.lower() not in (SUPPORTED_SUFFIX | HEAD_SEA_IMAGE_SUFFIX):
                continue
            parts_text = "/".join(str(x) for x in p.parts)
            if "2025" not in parts_text:
                continue
            if HEAD_SEA_DIR_MARKER not in parts_text:
                continue
            add_file(p)

    # 2025 根目录散落账单（不在子目录中）也需要纳入解析。
    target_2025_root = root / "2024-2025.4账单其他账单" / "2025"
    if target_2025_root.exists():
        for p in target_2025_root.glob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in (SUPPORTED_SUFFIX | HEAD_SEA_IMAGE_SUFFIX):
                continue
            add_file(p)

    # 新增：纳入 叶水福 目录账单（PDF/Excel），并按“最新版本”去重。
    target_yeeshifu = root / "叶水福"
    if target_yeeshifu.exists():
        ych_candidates: List[Path] = []
        for p in target_yeeshifu.rglob("*"):
            if p.suffix.lower() not in (SUPPORTED_SUFFIX | YEESHIFU_IMAGE_SUFFIX):
                continue
            if not _is_yeeshifu_bill_candidate(p):
                continue
            ych_candidates.append(p)
        for picked in _select_latest_bill_versions(ych_candidates):
            add_file(picked)

    return sorted(files)


def _is_tail_delivery_bill_candidate(path_obj: Path) -> bool:
    if not path_obj.is_file():
        return False
    if path_obj.name.startswith("~$"):
        return False
    if path_obj.suffix.lower() not in SUPPORTED_SUFFIX:
        return False

    name = path_obj.name.lower().replace("\xa0", " ")
    if "已分配" in path_obj.name:
        return False
    bill_keywords = ("账单", "statement", "invoice", "对账")
    if any(k in name for k in bill_keywords):
        return True

    # PDFs in these目录大多是标签/箱唛，默认不纳入，除非文件名明确是账单。
    return False


def _is_yeeshifu_bill_candidate(path_obj: Path) -> bool:
    if not path_obj.is_file():
        return False
    if path_obj.name.startswith("~$"):
        return False
    if path_obj.suffix.lower() not in (SUPPORTED_SUFFIX | YEESHIFU_IMAGE_SUFFIX):
        return False

    name = path_obj.name.lower().replace("\xa0", " ")
    if any(k in name for k in QUOTE_KEYWORDS):
        return False

    if path_obj.suffix.lower() in YEESHIFU_IMAGE_SUFFIX:
        # 图片先全量进入OCR识别，是否入账由金额/科目与防重复规则决定。
        return True

    bill_keywords = (
        "invoice",
        "invoicebillreport",
        "statement",
        "对账单",
        "账单",
        "发票",
        "import",
        "local charges",
        "sea freight",
        "港杂费",
        "换单费",
        "搬移",
        "打单",
        "收据",
        "reminder",
    )
    return any(k in name for k in bill_keywords)


def _select_latest_bill_versions(candidates: List[Path]) -> List[Path]:
    if not candidates:
        return []

    grouped: Dict[str, List[Path]] = {}
    for p in candidates:
        key = _bill_family_key(p)
        grouped.setdefault(key, []).append(p)

    selected: List[Path] = []
    for _, paths in grouped.items():
        best = max(paths, key=_bill_file_priority)
        selected.append(best)
    return selected


def _bill_family_key(path_obj: Path) -> str:
    stem = path_obj.stem.lower().replace("\xa0", " ")
    stem = re.sub(r"^(更新准|更新版|更新|调整|修正|最新)\s*", "", stem)
    stem = re.sub(r"\s*(更新准|更新版|更新|调整|修正|最新)\s*$", "", stem)
    stem = re.sub(r"[（(]\d+[）)]\s*$", "", stem)
    stem = re.sub(r"^八爪鱼\s*\d{1,2}\s*月账单[-\s_]*", "", stem)
    stem = stem.replace("附清单", "")
    stem = stem.replace("进口对账单", "")
    stem = stem.replace("对账单", "")
    stem = stem.replace("账单", "")
    stem = re.sub(r"[-_\s]+", "", stem)
    if "叶水福" in path_obj.parts:
        parent_stem = path_obj.parent.name.lower().replace("\xa0", " ")
        parent_stem = re.sub(r"[-_\s]+", "", parent_stem)
        if parent_stem:
            return f"{parent_stem}::{stem or path_obj.stem.lower()}"
    return stem or path_obj.stem.lower()


def _bill_file_priority(path_obj: Path) -> Tuple[int, float, int, int]:
    stem = path_obj.stem.lower().replace("\xa0", " ")
    score = 0
    if "更新" in stem:
        score += 100
    if "已分配" in stem:
        score -= 300

    m_ver = re.search(r"[（(](\d+)[）)]\s*$", stem)
    if m_ver:
        score += int(m_ver.group(1)) * 5

    try:
        st = path_obj.stat()
        return score, st.st_mtime, st.st_size, len(path_obj.name)
    except Exception:
        return score, 0.0, 0, len(path_obj.name)


def _parse_pdf_file(file_path: str, warehouse_name: str, currency: str) -> List[ParsedDetail]:
    if _is_head_sea_path(file_path):
        return _parse_head_sea_pdf_file(file_path, warehouse_name, currency)

    file_name = os.path.basename(file_path)
    year_month = _extract_year_month_from_path(Path(file_path))
    text = _extract_pdf_text(file_path)
    if not text.strip():
        text = _extract_pdf_text_via_ocr(file_path, max_pages=2)
    logistics_company = _infer_logistics_company(file_path, text)

    if _is_non_cost_document(file_name, text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="pdf_non_cost_filter",
                status="skipped_non_bill",
                note="非费用账单或疑似重复汇总文件，已跳过",
                raw_line="",
            )
        ]

    if _is_quote_document(file_name, text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="pdf_quote_filter",
                status="skipped_quote",
                note="命中报价单关键字，已跳过",
                raw_line="",
            )
        ]

    if not text.strip():
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="pdf_open",
                status="error",
                note="PDF 文本提取失败",
                raw_line="",
            )
        ]

    invoice_no = _extract_invoice_no(text, file_name)
    invoice_date = _extract_invoice_date(text)
    balance_due = _extract_balance_due(text)
    containers = _extract_container_numbers(f"{file_name} {text}")
    default_container = containers[0] if containers else ""
    file_currency = _infer_document_currency(text, fallback_currency=currency)
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    if not year_month:
        m_name_ymd = re.search(r"(20\d{2})(\d{2})(\d{2})", file_name)
        if m_name_ymd:
            year_month = f"{int(m_name_ymd.group(1)):04d}-{int(m_name_ymd.group(2)):02d}"
        else:
            m_name_ym = re.search(r"(20\d{2})[-_/年](1[0-2]|0?[1-9])(?:月)?", file_name)
            if m_name_ym:
                year_month = f"{int(m_name_ym.group(1)):04d}-{int(m_name_ym.group(2)):02d}"

    items: List[ParsedLineItem] = []
    if logistics_company == "SARR":
        items, sarr_doc_no, sarr_doc_date, sarr_currency = _extract_sarr_charge_items(text, file_name)
        if sarr_doc_no:
            invoice_no = sarr_doc_no
        if sarr_doc_date:
            invoice_date = sarr_doc_date
            if not year_month:
                year_month = sarr_doc_date[:7]
        if sarr_currency:
            file_currency = sarr_currency

    if logistics_company == "DIT CHICAGO CORP":
        items = _extract_dit_charge_items(text, file_name)
        if not items and _is_accounting_statement_document(file_name, text):
            return [
                ParsedDetail(
                    year_month=year_month,
                    warehouse=warehouse_name,
                    logistics_company=logistics_company,
                    file_name=file_name,
                    file_path=file_path,
                    sheet_name="pdf",
                    invoice_no=invoice_no,
                    invoice_date=invoice_date,
                    container_no=default_container,
                    activity="",
                    description="",
                    qty=None,
                    rate=None,
                    amount=None,
                    balance_due=balance_due,
                    subject="",
                    currency=currency,
                    parse_mode="pdf_accounting_statement_filter",
                    status="skipped_non_bill",
                    note="Accounting statement without embedded debit-note detail lines.",
                    raw_line="",
                )
            ]

    if not items:
        if logistics_company != "SARR":
            items = _extract_pdf_line_items(text)
    if not items:
        summary_item = _extract_summary_total_item(text, file_name, logistics_company)
        if summary_item is not None:
            items = [summary_item]
    if items:
        file_name_low = file_name.lower().replace("\xa0", " ")
        if "港杂费" in file_name or "port charges" in file_name_low:
            doc_total = _extract_doc_total_amount(text)
            if doc_total is not None and doc_total != 0:
                item_total = sum((x.amount for x in items), Decimal("0"))
                diff = doc_total - item_total
                if abs(diff) >= Decimal("0.01"):
                    items.append(
                        ParsedLineItem(
                            activity="Port Charges Reconciliation",
                            description="port_misc_adjustment_to_invoice_total",
                            qty=None,
                            rate=None,
                            amount=diff,
                            subject=SUBJECT_DRAYAGE,
                            container_no=default_container,
                            raw_line=f"PORT_MISC_ADJUST doc_total={doc_total} item_total={item_total} diff={diff}",
                            parse_mode="pdf_port_misc_adjust",
                            currency=_infer_line_currency_from_text(text) or file_currency,
                        )
                    )

    if not items:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=default_container,
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=balance_due,
                subject="",
                currency=currency,
                parse_mode="pdf_line_item",
                status="skipped_no_line_item",
                note="未识别到可入账行项目",
                raw_line="",
            )
        ]

    out: List[ParsedDetail] = []
    for item in items:
        ym = item.line_year_month or year_month
        status = "parsed"
        note = ""
        if not ym:
            status = "skipped_no_month"
            note = "未识别月份，未计入月度汇总"
        out.append(
            ParsedDetail(
                year_month=ym,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no=invoice_no,
                invoice_date=item.line_date or invoice_date,
                container_no=item.container_no or default_container,
                activity=item.activity,
                description=item.description,
                qty=item.qty,
                rate=item.rate,
                amount=item.amount,
                balance_due=balance_due,
                subject=item.subject,
                currency=item.currency or file_currency,
                parse_mode=item.parse_mode,
                status=status,
                note=note,
                raw_line=item.raw_line,
            )
        )

    return out


def _parse_excel_file(file_path: str, warehouse_name: str, currency: str) -> List[ParsedDetail]:
    if _is_head_sea_path(file_path):
        return _parse_head_sea_excel_file(file_path, warehouse_name, currency)

    file_name = os.path.basename(file_path)
    year_month = _extract_year_month_from_path(Path(file_path))
    logistics_company = _infer_logistics_company(file_path, "")

    try:
        xl = pd.ExcelFile(file_path)
    except Exception as e:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="excel_open",
                status="error",
                note=f"Excel 打开失败: {e}",
                raw_line="",
            )
        ]

    sheet_frames: Dict[str, pd.DataFrame] = {}
    text_parts: List[str] = []
    for sn in xl.sheet_names:
        try:
            df = pd.read_excel(file_path, sheet_name=sn, header=None, dtype=str)
        except Exception:
            continue
        sheet_frames[sn] = df
        text_parts.append(_frame_to_text(df, max_rows=120))

    doc_text = "\n".join(text_parts)
    logistics_company = _infer_logistics_company(file_path, doc_text)
    if _is_quote_document(file_name, doc_text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="excel_quote_filter",
                status="skipped_quote",
                note="命中报价单关键字，已跳过",
                raw_line="",
            )
        ]

    if _is_non_cost_document(file_name, doc_text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=currency,
                parse_mode="excel_non_cost_filter",
                status="skipped_non_bill",
                note="非费用账单或疑似重复汇总文件，已跳过",
                raw_line="",
            )
        ]

    invoice_no = _extract_invoice_no(doc_text, file_name)
    invoice_date = _extract_invoice_date(doc_text)
    balance_due = _extract_balance_due(doc_text)
    containers = _extract_container_numbers(f"{file_name} {doc_text}")
    default_container = containers[0] if containers else ""
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    if logistics_company == "叶水福" and not year_month:
        year_month = _infer_year_month_from_bill_file(file_path, file_name, year_month)

    # 叶水福 invoiceBillReport：优先仅取 Invoice 汇总页，避免明细分页重复入账。
    if logistics_company == "叶水福":
        ych_out: List[ParsedDetail] = []
        for sn, df in sheet_frames.items():
            ych_items = _extract_ych_invoice_summary_items(df)
            if not ych_items:
                continue
            for item in ych_items:
                ym = item.line_year_month or year_month
                status = "parsed"
                note = ""
                if not ym:
                    status = "skipped_no_month"
                    note = "未识别月份，未计入月度汇总"
                ych_out.append(
                    ParsedDetail(
                        year_month=ym,
                        warehouse=warehouse_name,
                        logistics_company=logistics_company,
                        file_name=file_name,
                        file_path=file_path,
                        sheet_name=sn,
                        invoice_no=invoice_no,
                        invoice_date=item.line_date or invoice_date,
                        container_no=item.container_no or default_container,
                        activity=item.activity,
                        description=item.description,
                        qty=item.qty,
                        rate=item.rate,
                        amount=item.amount,
                        balance_due=balance_due,
                        subject=item.subject,
                        currency=item.currency or currency,
                        parse_mode=item.parse_mode,
                        status=status,
                        note=note,
                        raw_line=item.raw_line,
                    )
                )
        if ych_out:
            return ych_out

    out: List[ParsedDetail] = []
    for sn, df in sheet_frames.items():
        if logistics_company == "八爪鱼":
            items = _extract_octopus_excel_items(
                file_path=file_path,
                file_name=file_name,
                sheet_name=sn,
                df=df,
                fallback_year_month=year_month,
            )
        elif logistics_company == "叶水福":
            items = _extract_ych_getpaid_items(df, fallback_year_month=year_month, file_name=file_name)
            if items:
                pass
            else:
                if _should_skip_yeeshifu_sheet(sn):
                    continue
                items = _extract_ych_receivable_statement_items(df, fallback_year_month=year_month)
                if not items:
                    items = _extract_excel_line_items(df)
        else:
            items = _extract_excel_line_items(df)

        for item in items:
            ym = item.line_year_month or year_month
            status = "parsed"
            note = ""
            if not ym:
                status = "skipped_no_month"
                note = "未识别月份，未计入月度汇总"
            out.append(
                ParsedDetail(
                    year_month=ym,
                    warehouse=warehouse_name,
                    logistics_company=logistics_company,
                    file_name=file_name,
                    file_path=file_path,
                    sheet_name=sn,
                    invoice_no=invoice_no,
                    invoice_date=item.line_date or invoice_date,
                    container_no=item.container_no or default_container,
                    activity=item.activity,
                    description=item.description,
                    qty=item.qty,
                    rate=item.rate,
                    amount=item.amount,
                    balance_due=balance_due,
                    subject=item.subject,
                    currency=item.currency or currency,
                    parse_mode=item.parse_mode,
                    status=status,
                    note=note,
                    raw_line=item.raw_line,
                )
            )

    if out:
        return out

    return [
        ParsedDetail(
            year_month=year_month,
            warehouse=warehouse_name,
            logistics_company=logistics_company,
            file_name=file_name,
            file_path=file_path,
            sheet_name="",
            invoice_no=invoice_no,
            invoice_date=invoice_date,
            container_no=default_container,
            activity="",
            description="",
            qty=None,
            rate=None,
            amount=None,
            balance_due=balance_due,
            subject="",
            currency=currency,
            parse_mode="excel_line_item",
            status="skipped_no_line_item",
            note="未识别到可入账行项目",
            raw_line="",
        )
    ]


def _extract_pdf_text(file_path: str, max_pages: int = 10) -> str:
    texts: List[str] = []

    if pdfplumber is not None:
        try:
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages[:max_pages]:
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        texts.append(txt)
        except Exception:
            pass

    if not texts and PyPDF2 is not None:
        try:
            with open(file_path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages[:max_pages]:
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        texts.append(txt)
        except Exception:
            pass

    return "\n".join(texts)


def _extract_pdf_text_via_ocr(file_path: str, max_pages: int = 2) -> str:
    if pdfium is None:
        return ""
    if not TESSERACT_EXE.exists() or not TESSDATA_DIR.exists():
        return ""

    texts: List[str] = []
    try:
        doc = pdfium.PdfDocument(str(file_path))
    except Exception:
        return ""

    output_dir = Path.cwd() / "output"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        output_dir = Path.cwd()

    for page_idx in range(min(len(doc), max_pages)):
        img_path = output_dir / f"tmp_ocr_{uuid.uuid4().hex}.png"
        try:
            page = doc[page_idx]
            page.render(scale=3.0).to_pil().save(img_path)
            cmd = [
                str(TESSERACT_EXE),
                str(img_path),
                "stdout",
                "-l",
                "eng+chi_sim",
                "--tessdata-dir",
                str(TESSDATA_DIR),
                "--psm",
                "6",
            ]
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            if proc.returncode == 0 and proc.stdout:
                texts.append(proc.stdout)
        except Exception:
            continue
        finally:
            try:
                if img_path.exists():
                    img_path.unlink()
            except Exception:
                pass

    if texts:
        return "\n".join(texts)
    return ""


def _extract_image_text_via_ocr(file_path: str) -> str:
    if not TESSERACT_EXE.exists() or not TESSDATA_DIR.exists():
        return ""
    cmd = [
        str(TESSERACT_EXE),
        str(file_path),
        "stdout",
        "-l",
        "eng+chi_sim",
        "--tessdata-dir",
        str(TESSDATA_DIR),
        "--psm",
        "6",
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
    except Exception:
        return ""
    if proc.returncode == 0 and proc.stdout:
        return proc.stdout
    return ""


def _is_head_sea_path(file_path: str) -> bool:
    normalized = str(file_path).replace("\\", "/")
    return "/2025/" in normalized and f"/{HEAD_SEA_DIR_MARKER}/" in normalized


def _is_yeeshifu_path(file_path: str) -> bool:
    normalized = str(file_path).replace("\\", "/").replace("\xa0", " ")
    return "/叶水福/" in normalized


def _parse_yeeshifu_image_file(file_path: str, warehouse_name: str, fallback_currency: str) -> List[ParsedDetail]:
    file_name = os.path.basename(file_path)
    year_month = _extract_year_month_from_path(Path(file_path))
    text = _extract_image_text_via_ocr(file_path)
    logistics_company = _infer_logistics_company(file_path, text)

    invoice_no = _extract_invoice_no(text, file_name)
    if not invoice_no:
        m_inv = re.search(r"发票号码[:：]?\s*(\d{8,20})", text)
        if m_inv:
            invoice_no = m_inv.group(1)
    invoice_date = _extract_head_sea_invoice_date(text) or _extract_invoice_date(text)
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    if not year_month:
        year_month = _infer_year_month_from_bill_file(file_path, file_name, "")

    amount = _extract_doc_total_amount(text)
    if amount is None:
        amount = _extract_yeeshifu_image_amount(text)

    subject = _map_subject(f"{file_name} {text}")
    if not subject:
        subject = _map_ych_statement_header_subject(file_name)

    if amount is None or amount == 0 or not subject:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="image",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {text}"),
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject="",
                currency=_infer_document_currency(text, fallback_currency="CNY"),
                parse_mode="yeeshifu_image_ocr",
                status="skipped_no_line_item",
                note="图片OCR未识别到可入账金额/费用科目",
                raw_line=text[:500],
            )
        ]

    row_currency = _infer_document_currency(text, fallback_currency="CNY")
    sign = "冲减" if amount < 0 else "支出"
    status = "parsed"
    note = ""
    if not year_month:
        status = "skipped_no_month"
        note = "未识别月份，未计入月度汇总"

    return [
        ParsedDetail(
            year_month=year_month,
            warehouse=warehouse_name,
            logistics_company=logistics_company,
            file_name=file_name,
            file_path=file_path,
            sheet_name="image",
            invoice_no=invoice_no,
            invoice_date=invoice_date,
            container_no=_extract_first_container(f"{file_name} {text}"),
            activity="IMAGE_RECEIPT",
            description=file_name,
            qty=None,
            rate=None,
            amount=amount,
            balance_due=None,
            subject=subject,
            currency=row_currency,
            parse_mode="yeeshifu_image_ocr",
            status=status,
            note=note,
            raw_line=text[:800],
            sign=sign,
            doc_type="RECEIPT",
        )
    ]


def _extract_yeeshifu_image_amount(text: str) -> Optional[Decimal]:
    src = str(text or "").replace("\xa0", " ")
    if not src:
        return None
    # OCR 常见噪声：金额内部夹空格（如 5190. 00 / 5 190.00）
    src = re.sub(r"(?<=\d)\s+(?=\d)", "", src)
    src = re.sub(r"(?<=\d)\.\s+(?=\d{2}\b)", ".", src)

    key_patterns = [
        r"(?:价\s*税\s*合\s*计|总\s*金\s*额|合\s*计|Amount\s*Due|Total\s*Amount)",
        r"(?:应\s*收\s*合\s*计|应\s*付\s*合\s*计|税\s*额\s*合\s*计)",
    ]
    for kp in key_patterns:
        m = re.search(
            rf"{kp}[^0-9\-]*(?:USD|US\$|CNY|RMB|¥|￥)?\s*([\-]?\d[\d,]*(?:\.\d{{2}})?)",
            src,
            flags=re.IGNORECASE,
        )
        if not m:
            continue
        val = _to_decimal(m.group(1))
        if val is not None and val != 0:
            return val

    # OCR 兜底：优先取金额关键词附近的最后一个金额
    lines = [ln.strip() for ln in src.splitlines() if ln.strip()]
    candidates: List[Decimal] = []
    for ln in lines:
        if not re.search(r"(合\s*计|total|amount\s*due|价\s*税)", ln, flags=re.IGNORECASE):
            continue
        for m in re.finditer(r"(?:USD|US\$|CNY|RMB|¥|￥)?\s*([\-]?\d[\d,]*(?:\.\d{2})?)", ln, flags=re.IGNORECASE):
            val = _to_decimal(m.group(1))
            if val is not None and val != 0:
                candidates.append(val)
    if candidates:
        return candidates[-1]

    return None


def _parse_head_sea_pdf_file(file_path: str, warehouse_name: str, fallback_currency: str) -> List[ParsedDetail]:
    file_name = os.path.basename(file_path)
    text = _extract_pdf_text(file_path, max_pages=12)
    if not text.strip():
        text = _extract_pdf_text_via_ocr(file_path, max_pages=2)
    year_month = _extract_year_month_from_path(Path(file_path))
    doc_type = _detect_head_sea_doc_type(file_name, text)
    logistics_company = _extract_head_sea_logistics_company(text, file_name, file_path)
    fx_rate = _extract_head_sea_exchange_rate(text)

    if _is_head_sea_quote_document(file_name, text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_pdf_quote_filter",
                status="skipped_quote",
                note="命中报价单关键字，已跳过",
                raw_line="",
                country="UNKNOWN",
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    invoice_no = _extract_invoice_no(text, file_name)
    invoice_date = _extract_head_sea_invoice_date(text)
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    year_month = _extract_head_sea_month(file_path, file_name, text, invoice_date, year_month)
    country = _extract_head_sea_country(file_path, file_name, text)
    if country == "UNKNOWN":
        print(f"[HEADSEA][WARNING] 国家无法识别: file={file_name}")

    amount_entries = _extract_head_sea_amount_entries(text, file_name, file_path, fallback_currency)
    if not amount_entries:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {text}"),
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_pdf_amount",
                status="skipped_no_line_item",
                note="未识别到金额，未计入月度汇总",
                raw_line="",
                country=country,
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    subject = _map_head_sea_subject(f"{file_name} {text}")
    out: List[ParsedDetail] = []
    for amount, curr in amount_entries:
        status = "parsed"
        note = ""
        if not year_month:
            status = "skipped_no_month"
            note = "未识别月份，未计入月度汇总"
        sign = "冲减" if amount < 0 else "支出"
        out.append(
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="pdf",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {text}"),
                activity=doc_type,
                description=f"headsea_file_total {doc_type}".strip(),
                qty=None,
                rate=None,
                amount=amount,
                balance_due=None,
                subject=subject,
                currency=curr,
                parse_mode="headsea_pdf_total",
                status=status,
                note=note,
                raw_line=f"HEADSEA_TOTAL amount={amount} currency={curr}",
                country=country,
                sign=sign,
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        )
    return out


def _parse_head_sea_image_file(file_path: str, warehouse_name: str, fallback_currency: str) -> List[ParsedDetail]:
    file_name = os.path.basename(file_path)
    text = _extract_image_text_via_ocr(file_path)
    year_month = _extract_year_month_from_path(Path(file_path))
    doc_type = _detect_head_sea_doc_type(file_name, text)
    logistics_company = _extract_head_sea_logistics_company(text, file_name, file_path)
    fx_rate = _extract_head_sea_exchange_rate(text)

    if _is_head_sea_quote_document(file_name, text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="image",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_image_quote_filter",
                status="skipped_quote",
                note="命中报价单关键字，已跳过",
                raw_line="",
                country="UNKNOWN",
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    invoice_no = _extract_invoice_no(text, file_name)
    invoice_date = _extract_head_sea_invoice_date(text)
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    year_month = _extract_head_sea_month(file_path, file_name, text, invoice_date, year_month)
    country = _extract_head_sea_country(file_path, file_name, text)
    if country == "UNKNOWN":
        print(f"[HEADSEA][WARNING] 国家无法识别: file={file_name}")

    amount_entries = _extract_head_sea_amount_entries(text, file_name, file_path, fallback_currency)
    if not amount_entries:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="image",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {text}"),
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_image_amount",
                status="skipped_no_line_item",
                note="未识别到金额，未计入月度汇总",
                raw_line="",
                country=country,
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    subject = _map_head_sea_subject(f"{file_name} {text}")
    out: List[ParsedDetail] = []
    for amount, curr in amount_entries:
        status = "parsed"
        note = ""
        if not year_month:
            status = "skipped_no_month"
            note = "未识别月份，未计入月度汇总"
        sign = "冲减" if amount < 0 else "支出"
        out.append(
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="image",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {text}"),
                activity=doc_type or "IMAGE",
                description=f"headsea_image_total {doc_type}".strip(),
                qty=None,
                rate=None,
                amount=amount,
                balance_due=None,
                subject=subject,
                currency=curr,
                parse_mode="headsea_image_total",
                status=status,
                note=note,
                raw_line=f"HEADSEA_IMAGE_TOTAL amount={amount} currency={curr}",
                country=country,
                sign=sign,
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        )
    return out


def _parse_head_sea_excel_file(file_path: str, warehouse_name: str, fallback_currency: str) -> List[ParsedDetail]:
    file_name = os.path.basename(file_path)
    year_month = _extract_year_month_from_path(Path(file_path))
    try:
        xl = pd.ExcelFile(file_path)
    except Exception as e:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=_extract_head_sea_logistics_company("", file_name, file_path),
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_excel_open",
                status="error",
                note=f"Excel 打开失败: {e}",
                raw_line="",
                country="UNKNOWN",
                sign="",
                doc_type="UNKNOWN",
            )
        ]

    sheet_frames: Dict[str, pd.DataFrame] = {}
    text_parts: List[str] = []
    for sn in xl.sheet_names:
        try:
            df = pd.read_excel(file_path, sheet_name=sn, header=None, dtype=str)
        except Exception:
            continue
        sheet_frames[sn] = df
        text_parts.append(_frame_to_text(df, max_rows=200))

    doc_text = "\n".join(text_parts)
    doc_type = _detect_head_sea_doc_type(file_name, doc_text)
    logistics_company = _extract_head_sea_logistics_company(doc_text, file_name, file_path)
    fx_rate = _extract_head_sea_exchange_rate(doc_text)
    if _is_head_sea_quote_document(file_name, doc_text):
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no="",
                invoice_date="",
                container_no="",
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=fallback_currency,
                parse_mode="headsea_excel_quote_filter",
                status="skipped_quote",
                note="命中报价单关键字，已跳过",
                raw_line="",
                country="UNKNOWN",
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    invoice_no = _extract_invoice_no(doc_text, file_name)
    invoice_date = _extract_head_sea_invoice_date(doc_text)
    if not year_month and invoice_date:
        year_month = invoice_date[:7]
    year_month = _extract_head_sea_month(
        file_path,
        file_name,
        doc_text,
        invoice_date,
        year_month,
        prefer_path_first=False,
    )
    country = _extract_head_sea_country(file_path, file_name, doc_text)
    if country == "UNKNOWN":
        print(f"[HEADSEA][WARNING] 国家无法识别: file={file_name}")

    file_default_currency = _infer_head_sea_default_currency(
        f"{file_name} {doc_text} {file_path}",
        fallback_currency=fallback_currency,
    )
    negative_doc = any(x in f"{file_name} {doc_text}".lower() for x in HEAD_SEA_NEGATIVE_MARKERS)
    out: List[ParsedDetail] = []
    for sn, df in sheet_frames.items():
        items = _extract_excel_line_items(df)
        for item in items:
            amount = item.amount
            if negative_doc and amount > 0:
                amount = -amount
            curr = item.currency or _infer_head_sea_default_currency(item.raw_line, fallback_currency=file_default_currency)
            sign = "冲减" if amount < 0 else "支出"
            ym = item.line_year_month or year_month
            status = "parsed"
            note = ""
            if not ym:
                status = "skipped_no_month"
                note = "未识别月份，未计入月度汇总"

            out.append(
                ParsedDetail(
                    year_month=ym,
                    warehouse=warehouse_name,
                    logistics_company=logistics_company,
                    file_name=file_name,
                    file_path=file_path,
                    sheet_name=sn,
                    invoice_no=invoice_no,
                    invoice_date=item.line_date or invoice_date,
                    container_no=item.container_no,
                    activity=item.activity,
                    description=item.description,
                    qty=item.qty,
                    rate=item.rate,
                    amount=amount,
                    balance_due=None,
                    subject=item.subject or _map_head_sea_subject(f"{file_name} {doc_text}"),
                    currency=curr,
                    parse_mode="headsea_excel_line",
                    status=status,
                    note=note,
                    raw_line=item.raw_line,
                    country=country,
                    sign=sign,
                    doc_type=doc_type,
                    fx_rate=fx_rate,
                )
            )

    if out:
        return out

    amount_entries = _extract_head_sea_amount_entries(doc_text, file_name, file_path, fallback_currency)
    if not amount_entries:
        return [
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {doc_text}"),
                activity="",
                description="",
                qty=None,
                rate=None,
                amount=None,
                balance_due=None,
                subject=SUBJECT_FIRST_LEG_OCEAN,
                currency=file_default_currency,
                parse_mode="headsea_excel_amount",
                status="skipped_no_line_item",
                note="未识别到金额，未计入月度汇总",
                raw_line="",
                country=country,
                sign="",
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        ]

    subject = _map_head_sea_subject(f"{file_name} {doc_text}")
    out = []
    for amount, curr in amount_entries:
        status = "parsed"
        note = ""
        if not year_month:
            status = "skipped_no_month"
            note = "未识别月份，未计入月度汇总"
        sign = "冲减" if amount < 0 else "支出"
        out.append(
            ParsedDetail(
                year_month=year_month,
                warehouse=warehouse_name,
                logistics_company=logistics_company,
                file_name=file_name,
                file_path=file_path,
                sheet_name="",
                invoice_no=invoice_no,
                invoice_date=invoice_date,
                container_no=_extract_first_container(f"{file_name} {doc_text}"),
                activity=doc_type,
                description=f"headsea_file_total {doc_type}".strip(),
                qty=None,
                rate=None,
                amount=amount,
                balance_due=None,
                subject=subject,
                currency=curr,
                parse_mode="headsea_excel_total",
                status=status,
                note=note,
                raw_line=f"HEADSEA_TOTAL amount={amount} currency={curr}",
                country=country,
                sign=sign,
                doc_type=doc_type,
                fx_rate=fx_rate,
            )
        )
    return out


def _detect_head_sea_doc_type(file_name: str, text: str) -> str:
    merged = f"{file_name} {text}".lower().replace("\xa0", " ")
    if any(k in merged for k in HEAD_SEA_NEGATIVE_MARKERS):
        return "CREDIT_NOTE"
    if "accounting statement" in merged or "statement" in merged:
        return "STATEMENT"
    if "费用确认单" in merged or "确认单" in merged:
        return "CONFIRMATION"
    if "回单" in merged or "转账支出" in merged:
        return "RECEIPT"
    if any(k in merged for k in ("invoice", "发票", "debit note", "费用结算单")):
        return "INVOICE"
    return "UNKNOWN"


def _is_head_sea_spend_doc(file_name: str, text: str) -> bool:
    merged = f"{file_name} {text}".lower().replace("\xa0", " ")
    if any(k in merged for k in QUOTE_KEYWORDS):
        return False
    return any(k in merged for k in HEAD_SEA_SPEND_DOC_KEYWORDS)


def _is_head_sea_quote_document(file_name: str, text: str) -> bool:
    fn = str(file_name or "").lower().replace("\xa0", " ")
    tx = str(text or "").lower().replace("\xa0", " ")
    quote_tokens = ("quote", "quotation", "报价", "报价单")
    spend_tokens = ("invoice", "debit note", "accounting statement", "statement", "发票", "账单", "费用结算单", "回单")

    # 文件名显式为报价单时直接过滤；若文件名同时含发票特征，则按支出单处理。
    if any(token in fn for token in quote_tokens):
        if not any(token in fn for token in spend_tokens):
            return True

    # 正文中仅出现“报价相关词”但无发票/账单特征时，才判定为报价单，避免误伤条款备注。
    if any(token in tx for token in quote_tokens):
        if any(token in tx for token in spend_tokens):
            return False
        top_lines = [re.sub(r"\s+", " ", x).strip().lower() for x in tx.splitlines()[:25]]
        top_text = "\n".join([x for x in top_lines if x])
        return any(token in top_text for token in quote_tokens)
    return False


def _extract_head_sea_exchange_rate(text: str) -> Optional[Decimal]:
    src = str(text or "").replace("\xa0", " ")
    patterns = [
        r"(?:开票|结算|折算)\s*汇率\s*[:：]?\s*([0-9]+(?:\.[0-9]{2,6})?)",
        r"(?:ex\.?\s*rate|exchange\s*rate)\s*[:：]?\s*usd\s*1\s*[=:]?\s*rmb\s*[=:]?\s*([0-9]+(?:\.[0-9]{2,6})?)",
        r"usd\s*1\s*[=:]?\s*rmb\s*[=:]?\s*([0-9]+(?:\.[0-9]{2,6})?)",
        r"(?:ex\.?\s*rate|exchange\s*rate)\s*[:：]?\s*([0-9]+(?:\.[0-9]{2,6})?)",
    ]
    for p in patterns:
        m = re.search(p, src, flags=re.IGNORECASE)
        if not m:
            continue
        d = _to_decimal(m.group(1))
        if d is None:
            continue
        # 汇率合理区间：避免误读金额字段
        if Decimal("2") <= d <= Decimal("20"):
            return d
    return None


def _extract_head_sea_logistics_company(text: str, file_name: str, file_path: str) -> str:
    src_text = str(text or "")
    label_patterns = [
        r"(?:beneficiary|payee|seller|invoice\s+from|from)\s*[:：]\s*([^\n\r]+)",
        r"(?:收款人名称|收款人|销售方|销\s*名称|销方名称|抬头(?:公司)?)\s*[:：]\s*([^\n\r]+)",
    ]
    for p in label_patterns:
        for m in re.finditer(p, src_text, flags=re.IGNORECASE):
            candidate = _normalize_company_text(m.group(1))
            normalized = _normalize_logistics_company_name(candidate)
            if normalized:
                return normalized

    for line in src_text.splitlines()[:80]:
        cleaned = _normalize_company_text(line)
        if not cleaned:
            continue
        if "深圳市哈贝尔" in cleaned:
            continue
        if "有限公司" in cleaned or re.search(r"\b(corp|inc|ltd|logistics|freight)\b", cleaned, flags=re.IGNORECASE):
            normalized = _normalize_logistics_company_name(cleaned)
            if normalized:
                return normalized

    normalized = _normalize_logistics_company_name(f"{file_name} {file_path}")
    if normalized:
        return normalized

    return _infer_logistics_company(file_path, text)


def _normalize_company_text(raw: str) -> str:
    s = re.sub(r"\s+", " ", str(raw or "")).strip(" :：-")
    s = re.sub(r"\b(unified social credit code|taxpayer identification no\.?)\b.*$", "", s, flags=re.IGNORECASE)
    return s.strip()


def _normalize_logistics_company_name(raw: str) -> str:
    text = _normalize_company_text(raw)
    if not text:
        return ""
    compact = re.sub(r"\s+", "", text)
    if "中宇诚信物流" in compact or "上海中宇诚信物流" in compact:
        return "中宇"
    if "森奥国际物流" in compact or "上海森奥国际物流" in compact:
        return "森奥"
    if "雷迪国际货物运输代理" in compact or "上海雷迪国际货物运输代理" in compact:
        return "雷迪"
    if "世纪卓越快递" in compact:
        return "AGL"
    if "中国外运华东" in compact:
        return "中国外运华东"
    for pattern, name in COMPANY_ALIAS_PATTERNS:
        if pattern.search(text):
            return name
    return ""


def _extract_head_sea_invoice_date(text: str) -> str:
    t = str(text or "")
    zh_patterns = [
        r"(?:开票日期|付款日期|账单日期|委托日期)\s*[:：]?\s*(20\d{2})年\s*(1[0-2]|0?[1-9])月\s*(3[01]|[0-2]?\d)日",
        r"(20\d{2})年\s*(1[0-2]|0?[1-9])月\s*(3[01]|[0-2]?\d)日",
    ]
    for p in zh_patterns:
        m = re.search(p, t, flags=re.IGNORECASE)
        if not m:
            continue
        yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{yy:04d}-{mm:02d}-{dd:02d}"

    line_first = [
        r"(?:invoice date|statement date|payment date|date)\s*[:：]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
    ]
    for p in line_first:
        m = re.search(p, t, flags=re.IGNORECASE)
        if not m:
            continue
        normalized = _normalize_date(m.group(1))
        if normalized:
            return normalized

    return _extract_invoice_date(t)


def _extract_head_sea_month(
    file_path: str,
    file_name: str,
    text: str,
    invoice_date: str,
    fallback_year_month: str,
    prefer_path_first: bool = True,
) -> str:
    from_path = _extract_year_month_from_path(Path(file_path))
    if prefer_path_first:
        if from_path:
            return from_path
        if invoice_date:
            return invoice_date[:7]
    else:
        if invoice_date:
            return invoice_date[:7]
        if from_path:
            return from_path

    name = str(file_name or "")
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", name)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"

    m_ym = re.search(r"(20\d{2})[-_/年](1[0-2]|0?[1-9])(?:月)?", f"{name} {text}")
    if m_ym:
        return f"{int(m_ym.group(1)):04d}-{int(m_ym.group(2)):02d}"

    return fallback_year_month


def _extract_head_sea_country(file_path: str, file_name: str, text: str) -> str:
    merged = f"{file_name}\n{text}"
    location_patterns = [
        r"(?:place\s+of\s+delivery|port\s+of\s+discharge|destination|delivery\s+to)\s*[:：]?\s*([^\n\r]+)",
        r"(?:目的港|目的地|卸货港)\s*[:：]?\s*([^\n\r]+)",
    ]

    for p in location_patterns:
        for m in re.finditer(p, merged, flags=re.IGNORECASE):
            country = _infer_country_from_text(m.group(1))
            if country:
                return country

    path_hint = "/".join(Path(file_path).parts)
    country = _infer_country_from_text(path_hint)
    if country:
        return country

    return "UNKNOWN"


def _infer_country_from_text(text: str) -> str:
    s = str(text or "")
    if not s:
        return ""
    upper = s.upper().replace("\xa0", " ")
    if re.search(r"\b[A-Z]{2}\s*,\s*US\b", upper):
        return "US"

    for country, hints in HEAD_SEA_COUNTRY_HINTS:
        for hint in hints:
            if hint in upper:
                # 仅在明确出现 CANADA 时识别 CA，避免将美国州缩写 CA 误判为加拿大。
                if country == "CA" and "CANADA" not in upper and "加拿大" not in upper:
                    continue
                return country
    return ""


def _extract_head_sea_amount_entries(
    text: str,
    file_name: str,
    file_path: str,
    fallback_currency: str,
) -> List[Tuple[Decimal, str]]:
    doc_text = str(text or "")
    merged = f"{file_name}\n{doc_text}\n{file_path}"
    default_currency = _infer_head_sea_default_currency(merged, fallback_currency=fallback_currency)
    negative_doc = any(x in merged.lower() for x in HEAD_SEA_NEGATIVE_MARKERS)
    amount_token_re = re.compile(r"(?<![A-Za-z0-9])\(?-?\$?\s*\d[\d,]*(?:\.\d{1,2})?\)?(?![A-Za-z0-9])")

    by_currency: Dict[str, List[Decimal]] = {}
    lines = [re.sub(r"\s+", " ", x).strip() for x in doc_text.splitlines()]
    lines = [x for x in lines if x]

    for line in lines:
        low = line.lower()
        if not any(k in low for k in HEAD_SEA_TOTAL_KEYWORDS):
            continue
        # 跳过“总件数/总箱数”类非金额行。
        has_currency_hint = bool(re.search(r"(USD|CNY|RMB|¥|￥|\$|人民币|美元)", line, flags=re.IGNORECASE))
        if re.search(r"(quantity|qty|ctn|carton|pcs|件|箱)", low) and not has_currency_hint:
            continue
        nums: List[Decimal] = []
        for m in amount_token_re.finditer(line):
            d = _to_decimal(m.group(0))
            if d is None:
                continue
            nums.append(abs(d))
        if not nums:
            continue
        curr = _infer_head_sea_default_currency(line, fallback_currency=default_currency)
        by_currency.setdefault(curr, []).append(max(nums))

    if not by_currency:
        for line in lines:
            if not re.search(r"(USD|CNY|RMB|¥|￥|\$|人民币|美元)", line, flags=re.IGNORECASE):
                continue
            if re.search(r"(?:\bex\.?\s*rate\b|\bexchange\s*rate\b|汇率)", line, flags=re.IGNORECASE):
                continue
            nums: List[Decimal] = []
            for m in amount_token_re.finditer(line):
                d = _to_decimal(m.group(0))
                if d is None:
                    continue
                nums.append(abs(d))
            if not nums:
                continue
            curr = _infer_head_sea_default_currency(line, fallback_currency=default_currency)
            by_currency.setdefault(curr, []).append(max(nums))

    if not by_currency:
        filename_nums: List[Decimal] = []
        for m in amount_token_re.finditer(file_name):
            d = _to_decimal(m.group(0))
            if d is None:
                continue
            filename_nums.append(abs(d))
        if filename_nums:
            by_currency[default_currency] = [max(filename_nums)]

    out: List[Tuple[Decimal, str]] = []
    for curr, vals in by_currency.items():
        if not vals:
            continue
        amount = max(vals, key=lambda x: abs(x))
        if amount == 0:
            continue
        if negative_doc and amount > 0:
            amount = -amount
        out.append((amount, curr))
    return out


def _infer_head_sea_default_currency(text: str, fallback_currency: str = "USD") -> str:
    src = str(text or "").lower()
    has_cny = any(x in src for x in ("cny", "rmb", "人民币", "¥", "￥"))
    has_usd = any(x in src for x in ("usd", "美元", "us$"))
    if has_cny and not has_usd:
        return "CNY"
    if has_usd and not has_cny:
        return "USD"
    if "电子发票" in src and not has_usd:
        return "CNY"
    if fallback_currency:
        return fallback_currency.upper()
    return "USD"


def _map_head_sea_subject(text: str) -> str:
    low = str(text or "").lower()
    if "关税" in low or "duty" in low:
        return SUBJECT_DUTY
    if re.search(r"(?:清关|报关|customs\s+clearance|customs\s+entry)", low, flags=re.IGNORECASE):
        return SUBJECT_CUSTOMS_CLEARANCE
    return SUBJECT_FIRST_LEG_OCEAN


def _extract_pdf_line_items(text: str) -> List[ParsedLineItem]:
    out: List[ParsedLineItem] = []
    lines = [re.sub(r"\s+", " ", str(x or "")).strip() for x in text.splitlines()]
    lines = [x for x in lines if x]

    for idx, raw in enumerate(lines):
        row = _parse_line_item_from_text(raw)
        if row is not None:
            out.append(row)
            continue

        row = _parse_line_item_with_context(lines, idx)
        if row is not None:
            out.append(row)
            continue

        row = _parse_amount_only_line_with_context(lines, idx)
        if row is not None:
            out.append(row)
    return out


def _extract_excel_line_items(df: pd.DataFrame) -> List[ParsedLineItem]:
    items = _extract_excel_table_items(df)
    if items:
        return items

    out: List[ParsedLineItem] = []
    for _, row in df.iterrows():
        line = " ".join(str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip())
        if not line:
            continue
        item = _parse_line_item_from_text(line)
        if item is not None:
            item.parse_mode = "excel_row_text"
            out.append(item)
    return out


def _should_skip_yeeshifu_sheet(sheet_name: str) -> bool:
    low = str(sheet_name or "").lower().replace("\xa0", " ").strip()
    if not low:
        return False
    # 这些 sheet 是明细分页，金额会与 Invoice 汇总重复。
    heavy_tokens = (
        "handlingbillingreport",
        "storagebilling",
        "storagebillingrpt",
        "handling in",
        "handling out",
    )
    if any(tok in low for tok in heavy_tokens):
        return True
    if re.fullmatch(r"[a-z]{4}\d{7,}", low):
        return True
    return False


def _extract_ych_invoice_summary_items(df: pd.DataFrame) -> List[ParsedLineItem]:
    if df.empty:
        return []

    header_idx = None
    for i in range(min(len(df), 80)):
        vals = [_normalize_header_value(x) for x in df.iloc[i].tolist()]
        line = " ".join(v for v in vals if v)
        if "details of charges" in line and "amount" in line:
            header_idx = i
            break

    if header_idx is None:
        return []

    headers = [_normalize_header_value(x) for x in df.iloc[header_idx].tolist()]
    desc_col = _find_col_index(headers, ("details of charges", "description", "service"))
    qty_col = _find_col_index(headers, ("qty", "quantity", "数量"))
    rate_col = _find_col_index(headers, ("rate", "unit rate", "price", "单价"))
    curr_col = _find_col_index(headers, ("currency", "币种"))
    amount_col = _find_col_index(headers, ("amount", "金额", "total amount", "应收合计", "合计"))
    if desc_col is None or amount_col is None:
        return []

    out: List[ParsedLineItem] = []
    for _, row in df.iloc[header_idx + 1 :].iterrows():
        row_vals = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip()]
        if not row_vals:
            continue

        description = _pick_cell_str(row, desc_col)
        row_text = " ".join(row_vals)
        low = f"{description} {row_text}".lower()
        if low.startswith("total") or "total :" in low or "合计" in low:
            break
        if any(k in low for k in ("for remittances", "swift code", "bank of", "telephone", "invoice no", "email")):
            if out:
                break
            continue

        amount = _to_decimal(_pick_cell(row, amount_col))
        if amount is None:
            nums = [_to_decimal(m.group(0)) for m in re.finditer(r"-?\d[\d,]*\.\d+", row_text)]
            nums = [x for x in nums if x is not None]
            amount = nums[-1] if nums else None
        if amount is None or amount == 0:
            continue

        subject = _map_subject(f"{description} {row_text}")
        if not subject:
            continue

        qty = _to_decimal(_pick_cell(row, qty_col))
        rate = _to_decimal(_pick_cell(row, rate_col))
        curr = _infer_line_currency_from_text(f"{_pick_cell_str(row, curr_col)} {row_text}") or "CNY"
        out.append(
            ParsedLineItem(
                activity=description or "Invoice Charge",
                description=description or row_text,
                qty=qty,
                rate=rate,
                amount=amount,
                subject=subject,
                container_no=_extract_first_container(row_text),
                raw_line=row_text,
                parse_mode="excel_ych_invoice",
                currency=curr,
            )
        )

    return out


def _map_ych_statement_header_subject(raw_header: str) -> str:
    h = str(raw_header or "").lower().replace("\xa0", " ").replace("\n", " ").strip()
    if not h:
        return ""
    if "序号" in h or "提单号" in h or "箱号" in h or "合计" in h:
        return ""

    if any(k in h for k in ("仓储", "storage")):
        return SUBJECT_STORAGE
    if any(k in h for k in ("贴标", "标签", "labelling", "label")):
        return SUBJECT_LABEL
    if any(k in h for k in ("海运", "seafreight", "sea freight", "freight")):
        return SUBJECT_FIRST_LEG_OCEAN
    if any(k in h for k in ("进仓项目", "出仓项目", "理货", "备货", "操作", "handling")):
        return SUBJECT_OPERATION
    if any(
        k in h
        for k in (
            "换单",
            "联单",
            "提发货凭证",
            "报关",
            "查验",
            "商检",
            "ciq",
            "inspection",
            "customs",
            "管理费",
        )
    ):
        return SUBJECT_CUSTOMS_CLEARANCE
    if any(
        k in h
        for k in (
            "港杂",
            "搬移",
            "打单",
            "坏污箱",
            "盯箱",
            "滞箱",
            "提箱",
            "装卸",
            "拖车",
            "短驳",
            "local fee",
            "detention",
            "container discharge",
        )
    ):
        return SUBJECT_DRAYAGE
    return ""


def _extract_ych_receivable_statement_items(df: pd.DataFrame, fallback_year_month: str) -> List[ParsedLineItem]:
    if df.empty:
        return []

    out: List[ParsedLineItem] = []
    max_rows = min(len(df), 500)
    for i in range(max_rows):
        header_row = [str(v).strip() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if not any(header_row):
            continue

        has_total_col = any(("应收合计" in x) or (x.strip() == "合计") for x in header_row if x)
        if not has_total_col:
            continue

        fee_cols: Dict[int, Tuple[str, str]] = {}
        for idx, h in enumerate(header_row):
            subject = _map_ych_statement_header_subject(h)
            if not subject:
                continue
            fee_cols[idx] = (subject, h.strip())
        if not fee_cols:
            continue

        date_col = None
        for idx, h in enumerate(header_row):
            h_low = h.lower()
            if "做箱日期" in h or "日期" in h or "date" in h_low:
                date_col = idx
                break

        seen_data = False
        for r in range(i + 1, max_rows):
            row = df.iloc[r]
            row_vals = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip()]
            if not row_vals:
                if seen_data:
                    break
                continue

            row_text = " ".join(row_vals)
            low = row_text.lower()
            if "序号" in row_text and ("应收合计" in row_text or "提单号" in row_text):
                break
            if re.search(r"合计[:：]?", row_text):
                if seen_data:
                    break
                continue
            if low == "ok":
                if seen_data:
                    break
                continue

            row_has_amount = False
            for col_idx, (subject, header_name) in fee_cols.items():
                if col_idx >= len(row):
                    continue
                amount = _to_decimal(row.iloc[col_idx])
                if amount is None or amount == 0:
                    continue
                row_has_amount = True

                date_raw = ""
                if date_col is not None and date_col < len(row):
                    date_raw = str(row.iloc[date_col] or "").strip()
                line_date = _normalize_date(date_raw) or _normalize_date_day_first(date_raw)
                line_year_month = line_date[:7] if line_date else fallback_year_month

                out.append(
                    ParsedLineItem(
                        activity=header_name or "应收费用",
                        description=header_name or "应收费用",
                        qty=None,
                        rate=None,
                        amount=amount,
                        subject=subject,
                        container_no=_extract_first_container(row_text),
                        raw_line=row_text,
                        parse_mode="excel_ych_receivable",
                        line_date=line_date,
                        line_year_month=line_year_month,
                        currency="CNY",
                    )
                )

            if row_has_amount:
                seen_data = True

    return out


def _extract_ych_getpaid_items(df: pd.DataFrame, fallback_year_month: str, file_name: str = "") -> List[ParsedLineItem]:
    if df.empty:
        return []

    header_idx = None
    headers: List[str] = []
    for i in range(min(len(df), 80)):
        row = [_normalize_header_value(x) for x in df.iloc[i].tolist()]
        line = " ".join(x for x in row if x)
        if not line:
            continue
        if "trans amount" in line or ("trans" in line and "amount" in line):
            header_idx = i
            headers = row
            break

    if header_idx is None:
        return []

    amount_col = _find_col_index(headers, ("trans amount", "amount", "金额", "费用", "应收", "应付"))
    if amount_col is None:
        return []

    date_col = _find_col_index(headers, ("date", "交易日期", "账单日期", "开票日期", "invoice date"))
    desc_col = _find_col_index(headers, ("description", "remark", "memo", "reason", "项目", "费用项", "类型"))

    out: List[ParsedLineItem] = []
    seen_data = False
    for _, row in df.iloc[header_idx + 1 :].iterrows():
        row_vals = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip()]
        if not row_vals:
            if seen_data:
                break
            continue

        row_text = " ".join(row_vals)
        amount = _to_decimal(_pick_cell(row, amount_col))
        if amount is None or amount == 0:
            if seen_data and re.search(r"(total|合计)", row_text, flags=re.IGNORECASE):
                break
            continue

        seen_data = True
        desc = _pick_cell_str(row, desc_col) if desc_col is not None else ""
        merged = f"{file_name} {desc} {row_text}"
        subject = _map_subject(merged)
        if not subject:
            # GETPAID 常见滞箱/滞港/超期附加
            if re.search(r"(滞箱|滞港|detention|demurrage)", merged, flags=re.IGNORECASE):
                subject = SUBJECT_DRAYAGE
            else:
                subject = SUBJECT_OPERATION

        date_raw = _pick_cell_str(row, date_col) if date_col is not None else ""
        line_date = _normalize_date(date_raw) or _normalize_date_day_first(date_raw) or _normalize_date_with_month_name(date_raw)
        line_year_month = line_date[:7] if line_date else fallback_year_month
        row_currency = _infer_line_currency_from_text(merged) or "CNY"

        out.append(
            ParsedLineItem(
                activity=desc or "GETPAID",
                description=desc or row_text,
                qty=None,
                rate=None,
                amount=amount,
                subject=subject,
                container_no=_extract_first_container(row_text),
                raw_line=row_text,
                parse_mode="excel_ych_getpaid",
                line_date=line_date,
                line_year_month=line_year_month,
                currency=row_currency,
            )
        )

    return out


def _extract_octopus_excel_items(
    file_path: str,
    file_name: str,
    sheet_name: str,
    df: pd.DataFrame,
    fallback_year_month: str,
) -> List[ParsedLineItem]:
    name_low = (file_name or "").lower().replace("\xa0", " ")
    if not any(k in name_low for k in ("账单", "statement", "invoice", "对账")):
        return []

    sn = str(sheet_name or "").strip()
    if any(k in sn for k in ("费用总计", "总计", "工作交接")):
        return []

    inferred_ym = _infer_year_month_from_bill_file(file_path, file_name, fallback_year_month)

    wide_items = _extract_octopus_wide_sheet_items(df, file_name, sn, inferred_ym)
    if wide_items:
        return wide_items

    return _extract_octopus_standard_sheet_items(df, file_name, sn, inferred_ym)


def _extract_octopus_standard_sheet_items(
    df: pd.DataFrame,
    file_name: str,
    sheet_name: str,
    fallback_year_month: str,
) -> List[ParsedLineItem]:
    header_idx = None
    for i in range(min(len(df), 30)):
        vals = [_normalize_header_value(x) for x in df.iloc[i].tolist()]
        vals = [v for v in vals if v]
        if not vals:
            continue
        has_date = any(v == "date" or v == "日期" or "date" in v for v in vals)
        has_desc = any("description" in v or "描述" in v or "说明" in v for v in vals)
        has_amount = any("amount" in v or "金额" in v or "价格" in v or v == "fee" for v in vals)
        if has_date and has_desc and has_amount:
            header_idx = i
            break

    if header_idx is None:
        return []

    headers = [_normalize_header_value(x) for x in df.iloc[header_idx].tolist()]
    date_col = _find_col_index(headers, ("date", "日期"))
    desc_col = _find_col_index(headers, ("description", "desc", "描述", "说明"))
    qty_col = _find_col_index(headers, ("qty", "quantity", "数量"))
    rate_col = _find_col_index(headers, ("rate", "price", "单价"))
    amount_col = _find_col_index(headers, ("amount", "金额", "价格", "fee"))
    if desc_col is None:
        return []

    out: List[ParsedLineItem] = []
    for _, row in df.iloc[header_idx + 1 :].iterrows():
        row_vals = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip()]
        if not row_vals:
            continue

        row_text = " ".join(row_vals)
        if any(k in row_text for k in ("总计", "费用总计", "工作交接表记录", "核对数量")):
            continue

        description = _pick_cell_str(row, desc_col)
        if not description:
            description = row_text

        amount = _pick_octopus_row_amount(row, amount_col, date_col)
        if amount is None or amount == 0:
            continue

        subject = _map_subject(f"{description} {row_text}")
        if not subject:
            continue

        qty = _to_decimal(_pick_cell(row, qty_col))
        rate = _to_decimal(_pick_cell(row, rate_col))
        line_date = _parse_excel_date_cell(_pick_cell(row, date_col))
        line_year_month = line_date[:7] if line_date else fallback_year_month
        activity = _build_octopus_activity(description, subject)
        container_no = _extract_first_container(f"{sheet_name} {description} {row_text} {file_name}")

        out.append(
            ParsedLineItem(
                activity=activity,
                description=description,
                qty=qty,
                rate=rate,
                amount=amount,
                subject=subject,
                container_no=container_no,
                raw_line=row_text,
                parse_mode="excel_octopus_table",
                line_date=line_date,
                line_year_month=line_year_month,
            )
        )

    return out


def _extract_octopus_wide_sheet_items(
    df: pd.DataFrame,
    file_name: str,
    sheet_name: str,
    fallback_year_month: str,
) -> List[ParsedLineItem]:
    if df.empty:
        return []

    header_idx = None
    for i in range(min(len(df), 5)):
        row_text = " ".join(str(v).strip() for v in df.iloc[i].tolist() if pd.notna(v) and str(v).strip())
        if "运营人员" in row_text and "费用" in row_text and ("提拆" in row_text or "派送费" in row_text):
            header_idx = i
            break
    if header_idx is None:
        return []

    headers_raw = [str(v).strip() if pd.notna(v) else "" for v in df.iloc[header_idx].tolist()]
    fee_columns: List[Tuple[int, str]] = []
    direct_money_keywords = (
        "国内运输",
        "local+卡车",
        "海运费",
        "清关代理费",
        "提拆、派送费",
        "派送费",
    )

    for idx, raw in enumerate(headers_raw):
        h = str(raw or "").strip()
        if not h:
            continue
        low = h.lower()
        if "合计" in h or "累计" in h:
            continue

        label = ""
        if "费用" in h:
            if h == "费用" and idx > 0:
                prev = str(headers_raw[idx - 1] or "").strip()
                if prev and "合计" not in prev:
                    label = prev if "费用" in prev else f"{prev}费用"
            elif "合计" not in h:
                label = h
        elif any(k in h for k in direct_money_keywords):
            label = h
        elif h == "其他费用" and idx > 0:
            prev = str(headers_raw[idx - 1] or "").strip()
            if prev and "合计" not in prev:
                label = prev if "费用" in prev else f"{prev}费用"

        if not label:
            continue
        if "税金" in label or "申报个数" in label:
            continue
        fee_columns.append((idx, label))

    if not fee_columns:
        return []

    out: List[ParsedLineItem] = []
    for _, row in df.iloc[header_idx + 1 :].iterrows():
        company_cell = _pick_cell_str(row, 0)
        if company_cell in {"", "运营人员", "合计"}:
            continue

        row_product = _pick_cell_str(row, 2)
        row_sku = _pick_cell_str(row, 3)
        row_ref = " ".join(x for x in [row_product, row_sku] if x)
        container_no = _extract_first_container(f"{sheet_name} {file_name} {row_ref}")

        for col_idx, label in fee_columns:
            amount = _to_decimal(_pick_cell(row, col_idx))
            if amount is None or amount == 0:
                continue

            subject = _map_subject(label)
            if not subject:
                continue

            raw_line = f"{label} {amount} {row_ref}".strip()
            out.append(
                ParsedLineItem(
                    activity=label,
                    description=label,
                    qty=None,
                    rate=None,
                    amount=amount,
                    subject=subject,
                    container_no=container_no,
                    raw_line=raw_line,
                    parse_mode="excel_octopus_wide",
                    line_date="",
                    line_year_month=fallback_year_month,
                )
            )

    return out


def _pick_octopus_row_amount(row: pd.Series, amount_col: Optional[int], date_col: Optional[int]) -> Optional[Decimal]:
    amount = _to_decimal(_pick_cell(row, amount_col))
    if amount is not None and amount != 0:
        return amount

    candidates: List[Decimal] = []
    for idx, cell in enumerate(row.tolist()):
        d = _to_decimal(cell)
        if d is None or d == 0:
            continue
        # 排除 Excel 日期序号，避免将日期误判为金额。
        if date_col is not None and idx == date_col and Decimal("30000") <= abs(d) <= Decimal("70000"):
            continue
        candidates.append(d)
    if not candidates:
        return None
    return candidates[-1]


def _build_octopus_activity(description: str, subject: str) -> str:
    desc = str(description or "")
    if "提拆派" in desc:
        return "提拆派"
    if "卡派" in desc:
        return "卡派"
    if "送私仓" in desc:
        return "送私仓"
    if "贴标" in desc or "贴标签" in desc:
        return "贴标"
    if "分拣" in desc:
        return "分拣"
    if "打板" in desc:
        return "打板"
    activity, _ = _split_activity_description(desc)
    if activity:
        return activity
    return subject or "Unknown"


def _parse_excel_date_cell(value) -> str:
    normalized = _normalize_date(str(value or "").strip())
    if normalized:
        return normalized

    d = _to_decimal(value)
    if d is None:
        return ""
    if not (Decimal("30000") <= d <= Decimal("70000")):
        return ""
    try:
        dt = pd.Timestamp("1899-12-30") + pd.to_timedelta(float(d), unit="D")
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return ""


def _infer_year_month_from_bill_file(file_path: str, file_name: str, fallback: str) -> str:
    if fallback and re.fullmatch(r"\d{4}-\d{2}", fallback):
        return fallback

    year = ""
    for seg in reversed(Path(file_path).parts):
        m = re.fullmatch(r"(20\d{2})", seg)
        if m:
            year = m.group(1)
            break

    m_month = re.search(r"(1[0-2]|0?[1-9])\s*月账单", file_name)
    if m_month and year:
        return f"{year}-{int(m_month.group(1)):02d}"

    m_range = re.search(r"(1[0-2]|0?[1-9])\s*-\s*(1[0-2]|0?[1-9])\s*月", file_name)
    if m_range and year:
        return f"{year}-{int(m_range.group(1)):02d}"

    m_yyyymmdd = re.search(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", file_name)
    if m_yyyymmdd:
        return f"{int(m_yyyymmdd.group(1)):04d}-{int(m_yyyymmdd.group(2)):02d}"

    m_dot = re.search(r"(?<!\d)(20\d{2})\.(1[0-2]|0?[1-9])(?!\d)", file_name)
    if m_dot:
        return f"{int(m_dot.group(1)):04d}-{int(m_dot.group(2)):02d}"

    m_yymmdd = re.search(r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)", file_name)
    if m_yymmdd:
        yy = 2000 + int(m_yymmdd.group(1))
        mm = int(m_yymmdd.group(2))
        if 1 <= mm <= 12:
            return f"{yy:04d}-{mm:02d}"

    for seg in Path(file_path).parts:
        m = re.fullmatch(r"(1[0-2]|0?[1-9])\s*-\s*(1[0-2]|0?[1-9])月", seg)
        if m and year:
            return f"{year}-{int(m.group(1)):02d}"

    return fallback


def _extract_excel_table_items(df: pd.DataFrame) -> List[ParsedLineItem]:
    header_idx = _find_excel_header_row(df)
    if header_idx is None:
        return []

    header_vals = [_normalize_header_value(x) for x in df.iloc[header_idx].tolist()]
    amount_col = _find_col_index(header_vals, ("amount", "金额", "fee"))
    if amount_col is None:
        return []
    activity_col = _find_col_index(header_vals, ("activity", "项目", "费用项"))
    desc_col = _find_col_index(header_vals, ("description", "desc", "说明", "描述"))
    qty_col = _find_col_index(header_vals, ("qty", "quantity", "数量"))
    rate_col = _find_col_index(header_vals, ("rate", "sales price", "price", "单价"))

    out: List[ParsedLineItem] = []
    for _, row in df.iloc[header_idx + 1 :].iterrows():
        amount = _to_decimal(_pick_cell(row, amount_col))
        if amount is None or amount == 0:
            continue

        activity = _pick_cell_str(row, activity_col)
        description = _pick_cell_str(row, desc_col)
        qty = _to_decimal(_pick_cell(row, qty_col))
        rate = _to_decimal(_pick_cell(row, rate_col))
        raw_line = " ".join(str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip())
        if not raw_line:
            continue

        subject = _map_subject(f"{activity} {description} {raw_line}")
        if not subject:
            continue

        if not activity:
            activity, description2 = _split_activity_description(f"{description} {raw_line}".strip())
            if not description:
                description = description2

        out.append(
            ParsedLineItem(
                activity=activity or "Unknown",
                description=description,
                qty=qty,
                rate=rate,
                amount=amount,
                subject=subject,
                container_no=_extract_first_container(raw_line),
                raw_line=raw_line,
                parse_mode="excel_table",
            )
        )

    return out


def _parse_line_item_from_text(raw_line: str) -> Optional[ParsedLineItem]:
    line = re.sub(r"\s+", " ", str(raw_line or "")).strip()
    if not line:
        return None

    low = line.lower()
    if any(k in low for k in SKIP_LINE_KEYWORDS):
        return None

    m = LINE_ITEM_PATTERN.match(line)
    if m is None:
        m = LINE_ITEM_PATTERN_SPACED_DOLLAR.match(line)
    if m is None:
        return None

    prefix = m.group("prefix").strip()
    subject = _map_subject(prefix if prefix else line)
    if not subject:
        return None

    qty = _to_decimal(m.group("qty"))
    rate = _to_decimal(m.group("rate"))
    amount = _to_decimal(m.group("amount"))
    if amount is None or amount == 0:
        return None

    activity, description = _split_activity_description(prefix)
    return ParsedLineItem(
        activity=activity,
        description=description,
        qty=qty,
        rate=rate,
        amount=amount,
        subject=subject,
        container_no=_extract_first_container(prefix),
        raw_line=line,
        parse_mode="pdf_line",
        currency=_infer_line_currency_from_text(line),
    )


def _parse_line_item_with_context(lines: List[str], idx: int) -> Optional[ParsedLineItem]:
    line = lines[idx]
    low = line.lower()
    if any(k in low for k in SKIP_LINE_KEYWORDS):
        return None
    if "quantity description rate amount" in low or "date description quantity rate amount" in low:
        return None

    m = TRAILING_TWO_DECIMAL_PATTERN.match(line)
    if m is None:
        return None

    prefix = (m.group("prefix") or "").strip()
    rate = _to_decimal(m.group("rate"))
    amount = _to_decimal(m.group("amount"))
    if amount is None or amount == 0:
        return None

    prev_line = lines[idx - 1] if idx > 0 else ""
    next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
    context = f"{prev_line} {line} {next_line}".strip()

    subject = _map_subject(context)
    if not subject:
        return None

    qty = _infer_qty_from_prefix(prefix)
    activity_source = prefix if prefix else next_line if next_line else prev_line
    activity, description = _split_activity_description(activity_source)
    if not activity:
        activity = "Unknown"
    if not description and prefix and prefix != activity:
        description = prefix

    return ParsedLineItem(
        activity=activity,
        description=description,
        qty=qty,
        rate=rate,
        amount=amount,
        subject=subject,
        container_no=_extract_first_container(context),
        raw_line=line,
        parse_mode="pdf_line_fallback",
        currency=_infer_line_currency_from_text(f"{line} {context}"),
    )


def _parse_amount_only_line_with_context(lines: List[str], idx: int) -> Optional[ParsedLineItem]:
    line = re.sub(r"\s+", " ", str(lines[idx] or "")).strip()
    if not line:
        return None

    low = line.lower()
    if any(k in low for k in SKIP_LINE_KEYWORDS):
        return None
    if low.startswith("total ") or low.startswith("sub total") or low.startswith("subtotal") or low.startswith("balance due") or low.startswith("合计"):
        return None

    m = AMOUNT_STATUS_LINE_PATTERN.match(line)
    if m is None:
        m = AMOUNT_ONLY_LINE_PATTERN.match(line)
    if m is None:
        return None

    prefix = (m.group("prefix") or "").strip()
    amount = _to_decimal(m.group("amount"))
    if amount is None or amount == 0:
        return None

    prev_line = lines[idx - 1] if idx > 0 else ""
    next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
    context = f"{prev_line} {line} {next_line}".strip()

    subject = _map_subject(prefix if prefix else line)
    if not subject:
        subject = _map_subject(context)
    if not subject:
        return None

    activity, description = _split_activity_description(prefix if prefix else line)
    if not activity:
        activity = "Unknown"
    if not description:
        description = prefix

    return ParsedLineItem(
        activity=activity,
        description=description,
        qty=None,
        rate=None,
        amount=amount,
        subject=subject,
        container_no=_extract_first_container(context),
        raw_line=line,
        parse_mode="pdf_amount_only",
        currency=_infer_line_currency_from_text(line),
    )


def _extract_summary_total_item(text: str, file_name: str, logistics_company: str) -> Optional[ParsedLineItem]:
    low = str(text or "").lower()
    if not any(k in low for k in ("invoice", "debit note", "statement", "对账单", "发票", "费用结算单")):
        return None

    amount = _extract_doc_total_amount(text)
    if amount is None or amount == 0:
        return None

    invoice_no = _extract_invoice_no(text, file_name)
    if logistics_company == "DIT CHICAGO CORP":
        subject = SUBJECT_DIT_SUMMARY
    else:
        subject = _map_subject(f"{file_name} {text}")
    if not subject:
        return None

    activity = "Debit Note Total" if "debit note" in low else "Invoice Total"
    desc_parts = []
    if invoice_no:
        desc_parts.append(f"invoice_no={invoice_no}")
    dc_no = _extract_debit_dc_no(text)
    if dc_no:
        desc_parts.append(f"dc_no={dc_no}")
    description = " ".join(desc_parts).strip()
    raw_line = f"DOC_TOTAL invoice_no={invoice_no} dc_no={dc_no} amount={amount}"

    return ParsedLineItem(
        activity=activity,
        description=description,
        qty=None,
        rate=None,
        amount=amount,
        subject=subject,
        container_no=_extract_first_container(f"{file_name} {text}"),
        raw_line=raw_line,
        parse_mode="pdf_doc_total",
    )


def _extract_dit_charge_items(text: str, file_name: str) -> List[ParsedLineItem]:
    normalized_text = str(text or "").replace("|", "\n")
    lines = [re.sub(r"\s+", " ", str(x or "")).strip() for x in normalized_text.splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return []

    invoice_no = _extract_invoice_no(text, file_name)
    items: List[ParsedLineItem] = []
    seen = set()
    in_charge_table = False
    current_dc_no = ""

    for idx, line in enumerate(lines):
        low = line.lower()

        m_dc = re.search(
            r"(?:agent\s+d/c\s+no\.?\s*:\s*|debit\s+note\s+d/c\s+no\.?\s*:?\s*)([A-Za-z0-9\-_/.]+)",
            line,
            flags=re.IGNORECASE,
        )
        if m_dc:
            current_dc_no = m_dc.group(1).strip()

        if "description unit rate qty p/c debit(+) credit(-)" in low:
            in_charge_table = True
            continue

        if not in_charge_table:
            continue

        if low.startswith("total ") or low.startswith("paid amount") or "grand total balance due" in low:
            in_charge_table = False
            continue

        m = DIT_CHARGE_LINE_PATTERN.match(line)
        if not m:
            continue

        charge_desc = (m.group("desc") or "").strip(" -")
        if not charge_desc:
            continue

        amount = _to_decimal(m.group("amount"))
        if amount is None or amount == 0:
            continue

        rate = _to_decimal(m.group("rate"))
        qty = _to_decimal(m.group("qty"))
        subject = _map_dit_charge_subject(charge_desc)
        activity = _normalize_dit_charge_name(charge_desc)
        item_dc_no = current_dc_no
        if not item_dc_no:
            near_context = " ".join(lines[max(0, idx - 15) : min(len(lines), idx + 15)])
            m_ctx_dc = re.search(r"\b(CHIDC[-_/]?\d+)\b", near_context, flags=re.IGNORECASE)
            if m_ctx_dc:
                item_dc_no = m_ctx_dc.group(1).upper()

        dc_marker = item_dc_no.lower() if item_dc_no else ""
        dedup_key = (dc_marker, activity.lower(), subject, str(amount))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        desc_parts = []
        if invoice_no:
            desc_parts.append(f"invoice_no={invoice_no}")
        if item_dc_no:
            desc_parts.append(f"dc_no={item_dc_no}")
        desc_parts.append(f"charge={activity}")
        description = " ".join(desc_parts)

        context = " ".join(lines[max(0, idx - 5) : min(len(lines), idx + 5)])
        items.append(
            ParsedLineItem(
                activity=activity,
                description=description,
                qty=qty,
                rate=rate,
                amount=amount,
                subject=subject,
                container_no=_extract_first_container(f"{file_name} {context}"),
                raw_line=line,
                parse_mode="pdf_dit_charge_line",
            )
        )

    return items


def _extract_sarr_charge_items(text: str, file_name: str) -> Tuple[List[ParsedLineItem], str, str, str]:
    doc_type = _detect_sarr_doc_type(text, file_name)
    doc_no = _extract_sarr_doc_no(text, file_name, doc_type)
    doc_date = _extract_sarr_doc_date(text, doc_type)
    doc_currency = _extract_sarr_currency(text, doc_type) or "USD"
    line_year_month = doc_date[:7] if doc_date else ""
    default_container = _extract_first_container(f"{file_name} {text}")

    lines = [re.sub(r"\s+", " ", str(x or "")).strip() for x in str(text or "").splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return [], doc_no, doc_date, doc_currency

    items: List[ParsedLineItem] = []
    warned_unknown = set()
    line_occurrence: Dict[str, int] = {}
    for line in lines:
        parsed = _parse_sarr_charge_line(line)
        if parsed is None:
            continue

        description, amount = parsed
        if doc_type == "CREDIT_NOTE":
            amount = amount if amount <= 0 else -amount
        else:
            amount = abs(amount)

        subject = _map_sarr_charge_subject(description, doc_type)
        if not subject:
            unknown_key = description.lower().strip()
            if unknown_key and unknown_key not in warned_unknown:
                warned_unknown.add(unknown_key)
                print(
                    f"[SARR][WARNING] 未匹配费用类型，已跳过: "
                    f"file={file_name}, doc_no={doc_no or '-'}, desc={description}"
                )
            continue

        activity = _normalize_sarr_charge_name(description)
        line_key = re.sub(r"\s+", " ", line.strip().lower())
        seq = line_occurrence.get(line_key, 0) + 1
        line_occurrence[line_key] = seq
        raw_line = f"{line} [seq={seq}]"
        items.append(
            ParsedLineItem(
                activity=activity,
                description=description,
                qty=None,
                rate=None,
                amount=amount,
                subject=subject,
                container_no=default_container,
                raw_line=raw_line,
                parse_mode="pdf_sarr_charge_line",
                line_date=doc_date,
                line_year_month=line_year_month,
            )
        )

    return items, doc_no, doc_date, doc_currency


def _parse_sarr_charge_line(line: str) -> Optional[Tuple[str, Decimal]]:
    text = re.sub(r"\s+", " ", str(line or "")).strip()
    if not text:
        return None

    m_currency = re.search(r"\b(USD|CNY|RMB|GBP|EUR|AUD)\b", text, flags=re.IGNORECASE)
    if not m_currency:
        return None

    left = text[: m_currency.start()].strip()
    right = text[m_currency.end() :].strip()
    left_amounts = list(re.finditer(r"-?\d[\d,]*\.\d+", left))
    if not left_amounts:
        return None

    last_left = left_amounts[-1]
    description = left[: last_left.start()].strip(" -:")
    if not description:
        return None

    right_amounts = [_to_decimal(m.group(0)) for m in re.finditer(r"-?\d[\d,]*\.\d+", right)]
    right_amounts = [x for x in right_amounts if x is not None]
    amount = right_amounts[-1] if right_amounts else _to_decimal(last_left.group(0))
    if amount is None or amount == 0:
        return None
    return description, amount


def _detect_sarr_doc_type(text: str, file_name: str) -> str:
    src = f"{text}\n{file_name}".lower()
    if "duty/vat invoice" in src:
        return "DUTY_VAT_INVOICE"
    if "credit note" in src:
        return "CREDIT_NOTE"
    return "INVOICE"


def _extract_sarr_doc_no(text: str, file_name: str, doc_type: str) -> str:
    type_patterns = {
        "DUTY_VAT_INVOICE": [
            r"duty/vat\s*invoice\s*no\.?\s*[:#]?\s*([^\n\r]+)",
            r"duty/vat\s*invoice\s*no\.?\s*[:#]?\s*[\r\n]+\s*([^\n\r]+)",
        ],
        "CREDIT_NOTE": [
            r"credit\s*note\s*no\.?\s*[:#]?\s*([^\n\r]+)",
            r"credit\s*note\s*no\.?\s*[:#]?\s*[\r\n]+\s*([^\n\r]+)",
        ],
        "INVOICE": [
            r"invoice\s*no\.?\s*[:#]?\s*([^\n\r]+)",
            r"invoice\s*no\.?\s*[:#]?\s*[\r\n]+\s*([^\n\r]+)",
        ],
    }

    for p in type_patterns.get(doc_type, []):
        m = re.search(p, text, flags=re.IGNORECASE)
        if not m:
            continue
        picked = _select_invoice_token(m.group(1))
        if picked:
            return picked

    m = re.search(r"\b(SARR\d+)\b", f"{file_name} {text}", flags=re.IGNORECASE)
    if m:
        return m.group(1).upper()
    return ""


def _extract_sarr_doc_date(text: str, doc_type: str) -> str:
    label_map = {
        "DUTY_VAT_INVOICE": "duty/vat invoice date",
        "CREDIT_NOTE": "credit note date",
        "INVOICE": "invoice date",
    }
    label = label_map.get(doc_type, "invoice date")
    patterns = [
        rf"{label}[^0-9]*(\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}})",
        rf"{label}\s*[\r\n]+\s*(\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}})",
    ]
    for p in patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if not m:
            continue
        normalized = _normalize_date_day_first(m.group(1))
        if normalized:
            return normalized

    m_any = re.search(r"(?<!\d)(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})(?!\d)", text)
    if m_any:
        normalized = _normalize_date_day_first(m_any.group(1))
        if normalized:
            return normalized

    return _extract_invoice_date(text)


def _extract_sarr_currency(text: str, doc_type: str) -> str:
    label_map = {
        "DUTY_VAT_INVOICE": "duty/vat invoice currency",
        "CREDIT_NOTE": "credit note currency",
        "INVOICE": "invoice currency",
    }
    label = label_map.get(doc_type, "invoice currency")
    patterns = [
        rf"{label}\s*[:：]?\s*([A-Za-z]{{3}})",
        rf"{label}\s*[\r\n]+\s*([A-Za-z]{{3}})",
    ]
    for p in patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if not m:
            continue
        return m.group(1).upper()
    return ""


def _normalize_sarr_charge_name(raw: str) -> str:
    low = re.sub(r"\s+", " ", str(raw or "").strip()).lower()
    if "container devan" in low or "devan" in low:
        return "CONTAINER DEVAN"
    if "warehouse storage" in low:
        return "WAREHOUSE STORAGE"
    if "labelling" in low:
        return "LABELLING"
    if "haulage" in low:
        return "HAULAGE"
    if "pallet and wrap" in low:
        return "PALLET AND WRAP"
    if "customs entry" in low or "clearance" in low:
        return "CUSTOMS CLEARANCE"
    if "documentation" in low:
        return "DOCUMENTATION"
    if "isps" in low:
        return "ISPS"
    if "handling charge" in low:
        return "HANDLING CHARGE"
    if "vbs booking" in low:
        return "VBS BOOKING"
    if "use of deferment" in low:
        return "USE OF DEFERMENT"
    if "southampton port charges" in low:
        return "SOUTHAMPTON PORT CHARGES"
    if "container shunt" in low:
        return "CONTAINER SHUNT"
    return re.sub(r"\s+", " ", str(raw or "").strip()).upper()


def _map_sarr_charge_subject(description: str, doc_type: str) -> str:
    low = str(description or "").lower()

    if "container devan" in low or "devan" in low:
        return SUBJECT_UNSTUFF
    if "all in freight" in low or "ocean freight" in low:
        return SUBJECT_FIRST_LEG_OCEAN
    if "warehouse storage" in low:
        return SUBJECT_STORAGE
    if "labelling" in low:
        return SUBJECT_LABEL
    if doc_type == "DUTY_VAT_INVOICE" and "duty" in low:
        return SUBJECT_DUTY
    if any(
        k in low
        for k in (
            "customs entry",
            "clearance",
            "documentation",
            "isps",
            "handling charge",
            "vbs booking",
            "use of deferment",
            "hs code",
        )
    ):
        return SUBJECT_CUSTOMS_CLEARANCE
    if "haulage" in low:
        return SUBJECT_LAST_MILE_DELIVERY
    if any(k in low for k in ("southampton port charges", "port entry", "destination charges", "container shunt", "lolo")):
        return SUBJECT_DRAYAGE
    if "pallet and wrap" in low:
        return SUBJECT_OPERATION

    return ""


def _normalize_dit_charge_name(raw: str) -> str:
    low = re.sub(r"\s+", " ", str(raw or "").strip()).lower()
    if "customs clearance fee(after 5 items free" in low:
        return "CUSTOMS CLEARANCE FEE (AFTER 5 ITEMS FREE)"
    if "customs clearance fee" in low:
        return "CUSTOMS CLEARANCE FEE"
    if "handling charge for coloader" in low:
        return "HANDLING CHARGE FOR COLOADER"
    if "coloader handling charge + messenger fee" in low:
        return "COLOADER HANDLING + MESSENGER"
    if "handling charge" in low:
        return "HANDLING CHARGE"
    if "coloader fee" in low:
        return "COLOADER FEE"
    if "messenger fee" in low:
        return "MESSENGER FEE"
    if "isf filing fee" in low:
        return "ISF FILING FEE"
    if "isf charge" in low:
        return "ISF CHARGE"
    if "fda filing fee" in low:
        return "FDA FILING FEE"
    if "lacey act filing fee" in low:
        return "LACEY ACT FILING FEE"
    if "duty" in low:
        return "DUTY"
    return re.sub(r"\s+", " ", str(raw or "").strip()).upper()


def _map_dit_charge_subject(raw: str) -> str:
    low = str(raw or "").lower()
    if "duty" in low or "关税" in low or "税金" in low or "税费" in low:
        return SUBJECT_DUTY
    if "customs clearance fee" in low:
        return SUBJECT_CUSTOMS_CLEARANCE
    if "port charges" in low or "港杂费" in low or "码头费" in low or "thc" in low:
        return SUBJECT_DRAYAGE
    if "isf" in low:
        return SUBJECT_ISF
    if "fda filing fee" in low:
        return SUBJECT_FDA
    if "lacey act filing fee" in low:
        return SUBJECT_LACEY
    if "handling" in low or "coloader" in low or "messenger" in low:
        return SUBJECT_LAST_MILE_OP
    return SUBJECT_DIT_SUMMARY


def _extract_doc_total_amount(text: str) -> Optional[Decimal]:
    patterns = [
        r"total\s*amount[^0-9-]*(\(?-?\$?\d[\d,]*\.\d{2}\)?)",
        r"grand\s+total\s+balance\s+due[^0-9-]*(\(?-?\$?\d[\d,]*\.\d{2}\)?)",
        r"balance\s+due[^0-9-]*(\(?-?\$?\d[\d,]*\.\d{2}\)?)",
        r"价税合计[^0-9-]*(?:¥|￥)?\s*(\d[\d,]*\.\d{2})",
        r"合\s*计[^0-9-]*(?:¥|￥)?\s*(\d[\d,]*\.\d{2})",
    ]
    for p in patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if m:
            val = _to_decimal(m.group(1))
            if val is not None and val != 0:
                return val

    # 回退：抓取文档中的 Total 金额（尽量避开 Sub Total）
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    candidates: List[Decimal] = []
    for ln in lines:
        l = ln.lower()
        if "total" not in l and "合计" not in ln:
            continue
        if "sub total" in l:
            continue
        m = re.search(r"(?:\$|¥|￥)?\s*(\d[\d,]*\.\d{2})", ln)
        if not m:
            continue
        val = _to_decimal(m.group(1))
        if val is not None and val != 0:
            candidates.append(val)
    if candidates:
        return candidates[-1]
    return None


def _extract_debit_dc_no(text: str) -> str:
    m = re.search(r"debit\s+note\s+d/c\s+no\.?\s*([A-Za-z0-9\-_/]+)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _infer_qty_from_prefix(prefix: str) -> Optional[Decimal]:
    s = str(prefix or "").strip()
    if not s:
        return None

    m = re.match(r"^(\d+)(?=[A-Za-z])", s)
    if m:
        return _to_decimal(m.group(1))

    m = re.match(r"^(\d+)\b", s)
    if m:
        return _to_decimal(m.group(1))

    return None


def _find_excel_header_row(df: pd.DataFrame) -> Optional[int]:
    max_rows = min(len(df), 40)
    for i in range(max_rows):
        vals = [_normalize_header_value(x) for x in df.iloc[i].tolist()]
        vals = [v for v in vals if v]
        if len(vals) < 3:
            continue

        score = 0
        if any("activity" in v or "项目" in v for v in vals):
            score += 1
        if any("description" in v or "描述" in v or "说明" in v for v in vals):
            score += 1
        if any("qty" in v or "quantity" in v or "数量" in v for v in vals):
            score += 1
        if any("rate" in v or "单价" in v for v in vals):
            score += 1
        if any("amount" in v or "金额" in v or "fee" in v for v in vals):
            score += 1
        if score >= 3:
            return i
    return None


def _find_col_index(headers: List[str], keys: Tuple[str, ...]) -> Optional[int]:
    for idx, h in enumerate(headers):
        if not h:
            continue
        for k in keys:
            if k in h:
                return idx
    return None


def _normalize_header_value(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip().lower().replace("\u3000", " ")


def _pick_cell(row: pd.Series, idx: Optional[int]):
    if idx is None or idx >= len(row):
        return None
    return row.iloc[idx]


def _pick_cell_str(row: pd.Series, idx: Optional[int]) -> str:
    val = _pick_cell(row, idx)
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def _map_subject(text: str) -> str:
    s = str(text or "")
    low = s.lower()
    for pattern, subject in SUBJECT_RULES:
        if pattern.search(s):
            return subject

    if "duty" in low or "税金" in low or "关税" in low or "税费" in low:
        return SUBJECT_DUTY
    if "customs clearance" in low:
        return SUBJECT_CUSTOMS_CLEARANCE
    if "customs clearance fee" in low:
        return SUBJECT_CUSTOMS_CLEARANCE
    if "换单费" in low:
        return SUBJECT_CUSTOMS_CLEARANCE
    if "seafreight" in low or "sea freight" in low:
        return SUBJECT_FIRST_LEG_OCEAN
    if "handling in" in low:
        return SUBJECT_UNLOAD
    if "handling out" in low or "handling vas" in low or "vas" in low:
        return SUBJECT_OPERATION
    if "local charges" in low:
        return SUBJECT_DRAYAGE
    if "port charges" in low or "港杂费" in low or "码头费" in low or "thc" in low:
        return SUBJECT_DRAYAGE
    if "isf filing fee" in low or "isf charge" in low:
        return SUBJECT_ISF
    if "fda filing fee" in low:
        return SUBJECT_FDA
    if "lacey act filing fee" in low:
        return SUBJECT_LACEY
    if "handling charge" in low or "coloader fee" in low or "messenger fee" in low:
        return SUBJECT_LAST_MILE_OP

    # OCR/版式异常下的补充规则
    if "isa" in low:
        return SUBJECT_DRAYAGE
    if "storage fee" in low:
        return SUBJECT_STORAGE
    if ("sku" in low or "fba" in low) and DECIMAL_TOKEN_PATTERN.search(low):
        return SUBJECT_LABEL

    return ""


def _split_activity_description(prefix: str) -> Tuple[str, str]:
    text = re.sub(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\s+", "", prefix.strip())
    low = text.lower()
    for activity in ACTIVITY_PATTERNS:
        pos = low.find(activity)
        if pos < 0:
            continue
        if pos == 0:
            act = activity.title()
            desc = text[len(activity) :].strip(" -")
            return act, desc
        act = activity.title()
        desc = (text[:pos].strip() + " " + text[pos + len(activity) :].strip()).strip()
        return act, desc

    tokens = text.split(" ", 1)
    if len(tokens) == 1:
        return tokens[0], ""
    return tokens[0], tokens[1]


def _extract_invoice_no(text: str, file_name: str) -> str:
    # 同行抓取
    inline_patterns = [
        r"invoice\s*#\s*([^\n\r]+)",
        r"invoice\s*no\.?\s*[:#]?\s*([^\n\r]+)",
        r"bill\s*to\s*invoice\s*#\s*([^\n\r]+)",
    ]
    for p in inline_patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if not m:
            continue
        picked = _select_invoice_token(m.group(1))
        if picked:
            return picked

    # 跨行抓取（例如：Date Invoice # 换行后才出现编号）
    multiline_patterns = [
        r"invoice\s*#\s*[\r\n]+\s*([^\n\r]+)",
        r"invoice\s*no\.?\s*[:#]?\s*[\r\n]+\s*([^\n\r]+)",
    ]
    for p in multiline_patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if not m:
            continue
        picked = _select_invoice_token(m.group(1))
        if picked:
            return picked

    m = re.search(r"invoice[\s_-]*([A-Za-z0-9\-]+)", file_name, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _select_invoice_token(candidate: str) -> str:
    s = str(candidate or "").strip()
    if not s:
        return ""

    tokens = [re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9\-_/]+$", "", t) for t in s.split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return ""

    date_like = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
    for tok in reversed(tokens):
        low = tok.lower()
        if low in {"invoice", "no", "date"}:
            continue
        if date_like.fullmatch(tok):
            continue
        return tok

    return tokens[0]


def _extract_invoice_date(text: str) -> str:
    # 优先匹配非 DUE DATE 的 DATE 行
    for line in text.splitlines():
        low = line.lower()
        if "due date" in low:
            continue

        m_num = re.search(r"\bdate\b[^0-9]*(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", line, flags=re.IGNORECASE)
        if m_num:
            for fn in (_normalize_date, _normalize_date_day_first):
                normalized = fn(m_num.group(1))
                if normalized:
                    return normalized

        m_mon = re.search(r"\bdate\b[^A-Za-z0-9]*(\d{1,2}[./-][A-Za-z]{3,9}[./-]\d{2,4})", line, flags=re.IGNORECASE)
        if m_mon:
            normalized = _normalize_date_with_month_name(m_mon.group(1))
            if normalized:
                return normalized

    # 回退：全文第一个数值日期
    m = re.search(r"(?<!\d)(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})(?!\d)", text)
    if m:
        for fn in (_normalize_date, _normalize_date_day_first):
            normalized = fn(m.group(1))
            if normalized:
                return normalized

    # 回退：全文月份英文日期（例如 16.Jul.2025）
    m_name = re.search(r"(?<!\d)(\d{1,2}[./-][A-Za-z]{3,9}[./-]\d{2,4})(?!\d)", text)
    if m_name:
        normalized = _normalize_date_with_month_name(m_name.group(1))
        if normalized:
            return normalized

    # 再回退：YYYY-MM-DD / YYYY/MM/DD
    m = re.search(r"(?<!\d)(\d{4}[/-]\d{1,2}[/-]\d{1,2})(?!\d)", text)
    if m:
        normalized = _normalize_date(m.group(1))
        if normalized:
            return normalized
    return ""


def _extract_balance_due(text: str) -> Optional[Decimal]:
    m = re.search(r"balance\s*due[^-\d]*(\(?-?\$?\d[\d,]*\.\d{2}\)?)", text, flags=re.IGNORECASE)
    if not m:
        return None
    return _to_decimal(m.group(1))


def _extract_container_numbers(text: str) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in CONTAINER_PATTERN.findall(str(text or "").upper()):
        if raw in seen:
            continue
        seen.add(raw)
        out.append(raw)
    return out


def _extract_first_container(text: str) -> str:
    arr = _extract_container_numbers(text)
    return arr[0] if arr else ""


def _extract_year_month_from_path(path_obj: Path) -> str:
    parts = [str(x).replace("\xa0", " ") for x in path_obj.parts]

    # 1) 精确月目录：如 9月
    for i, seg in enumerate(parts):
        mm = MONTH_DIR_PATTERN.fullmatch(seg)
        if not mm:
            continue
        month = int(mm.group(1))
        for j in range(i - 1, -1, -1):
            ym = re.fullmatch(r"(20\d{2})", parts[j])
            if ym:
                return f"{int(ym.group(1)):04d}-{month:02d}"
        # 叶水福目录在 2025 常按“X月”直接建目录，缺少年份层级时默认按 2025 归档。
        if "叶水福" in parts:
            return f"2025-{month:02d}"

    # 2) 段内显式年月（跳过年份范围段如 2024-2025.4账单其他账单）
    range_year_pattern = re.compile(r"20\d{2}\s*[-~至_/]\s*20\d{2}")
    for seg in reversed(parts):
        if range_year_pattern.search(seg):
            continue
        m = re.search(r"(?<!\d)(20\d{2})[.\-_/年](1[0-2]|0?[1-9])(?:月)?(?!\d)", seg)
        if m:
            return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"

    # 不再对整条路径做宽松匹配，避免误命中 2024-2025.4。
    return ""


def _infer_logistics_company(file_path: str, text: str) -> str:
    src = f"{file_path} {text}".lower().replace("\\", "/").replace("\xa0", " ")

    for pattern, name in COMPANY_ALIAS_PATTERNS:
        if pattern.search(src):
            return name

    for company, keywords in COMPANY_KEYWORDS.items():
        for kw in keywords:
            if kw and kw in src:
                return company

    # 业务规则：2024 目录默认归为 GAO
    if "/2024/" in src:
        return "GAO"

    return "未知物流商"


def _is_accounting_statement_document(file_name: str, text: str) -> bool:
    name = (file_name or "").lower().replace("\xa0", " ")
    txt = (text or "").lower().replace("\xa0", " ")
    merged = f"{name} {txt}"
    return "accounting statement" in merged


def _is_non_cost_document(file_name: str, text: str) -> bool:
    name = (file_name or "").lower().replace("\xa0", " ")
    txt = (text or "").lower().replace("\xa0", " ")
    merged = f"{name} {txt}"

    if "bank information" in merged:
        return True
    if "payment instructions" in merged:
        return True

    # 带“已分配”的文件通常是重复拷贝，优先跳过。
    if "已分配" in (file_name or ""):
        return True

    # 明确的非账单类文件（发货/备货/产品/标签清单）。
    non_bill_name_keywords = ("发货清单", "备货清单", "产品表", "产品标签", "箱唛", "分仓单")
    if any(k in (file_name or "") for k in non_bill_name_keywords):
        if not any(k in name for k in ("账单", "statement", "invoice", "对账")):
            return True

    return False


def _normalize_date(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = s.replace(".", "/").replace("-", "/")
    parts = s.split("/")
    if len(parts) != 3:
        return ""

    try:
        # 支持 MM/DD/YYYY 与 YYYY/MM/DD
        if len(parts[0]) == 4:
            yy = int(parts[0])
            mm = int(parts[1])
            dd = int(parts[2])
        else:
            mm = int(parts[0])
            dd = int(parts[1])
            yy = int(parts[2])
    except Exception:
        return ""

    if yy < 100:
        yy += 2000
    if not (1 <= mm <= 12 and 1 <= dd <= 31 and 2000 <= yy <= 2099):
        return ""
    return f"{yy:04d}-{mm:02d}-{dd:02d}"


def _normalize_date_day_first(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = s.replace(".", "/").replace("-", "/")
    parts = s.split("/")
    if len(parts) != 3:
        return ""

    try:
        if len(parts[0]) == 4:
            yy = int(parts[0])
            mm = int(parts[1])
            dd = int(parts[2])
        else:
            dd = int(parts[0])
            mm = int(parts[1])
            yy = int(parts[2])
    except Exception:
        return ""

    if yy < 100:
        yy += 2000
    if not (1 <= mm <= 12 and 1 <= dd <= 31 and 2000 <= yy <= 2099):
        return ""
    return f"{yy:04d}-{mm:02d}-{dd:02d}"


def _normalize_date_with_month_name(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""

    s = re.sub(r"[,]+", " ", s)
    s = s.replace(".", " ").replace("-", " ").replace("/", " ")
    parts = [x for x in s.split() if x]
    if len(parts) != 3:
        return ""

    month_map = {
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
    }

    try:
        if len(parts[0]) == 4:
            yy = int(parts[0])
            mm_key = parts[1].lower()[:3]
            dd = int(parts[2])
        else:
            dd = int(parts[0])
            mm_key = parts[1].lower()[:3]
            yy = int(parts[2])
    except Exception:
        return ""

    mm = month_map.get(mm_key)
    if mm is None:
        return ""
    if yy < 100:
        yy += 2000
    if not (1 <= mm <= 12 and 1 <= dd <= 31 and 2000 <= yy <= 2099):
        return ""
    return f"{yy:04d}-{mm:02d}-{dd:02d}"


def _is_quote_document(file_name: str, text: str) -> bool:
    fn = str(file_name or "").lower().replace("\xa0", " ")
    tx = str(text or "").lower().replace("\xa0", " ")
    quote_tokens = ("quote", "quotation", "报价", "报价单")
    spend_tokens = ("invoice", "debit note", "accounting statement", "statement", "发票", "账单", "费用结算单", "回单")

    if any(token in fn for token in quote_tokens):
        if not any(token in fn for token in spend_tokens):
            return True

    if any(token in tx for token in quote_tokens):
        if any(token in tx for token in spend_tokens):
            return False
        top_lines = [re.sub(r"\s+", " ", x).strip().lower() for x in tx.splitlines()[:25]]
        top_text = "\n".join([x for x in top_lines if x])
        return any(token in top_text for token in quote_tokens)
    return False


def _frame_to_text(df: pd.DataFrame, max_rows: int = 100) -> str:
    if df is None or df.empty:
        return ""
    vals = []
    for _, row in df.head(max_rows).iterrows():
        for v in row.tolist():
            if pd.isna(v):
                continue
            sv = str(v).strip()
            if sv:
                vals.append(sv)
    return " ".join(vals)


def _to_decimal(value) -> Optional[Decimal]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None

    if isinstance(value, Decimal):
        return value

    s = str(value).strip()
    if not s:
        return None

    negative_by_paren = s.startswith("(") and s.endswith(")")
    if negative_by_paren:
        s = s[1:-1]

    s = (
        s.replace("$", "")
        .replace(",", "")
        .replace("，", "")
        .replace(" ", "")
        .replace("USD", "")
        .replace("usd", "")
    )
    if not re.fullmatch(r"[-+]?\d*\.?\d+", s):
        return None

    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        return None

    if negative_by_paren and d > 0:
        d = -d
    return d


def _infer_line_currency_from_text(text: str) -> str:
    src = str(text or "").upper().replace("\xa0", " ")
    if "CNY" in src or "RMB" in src or "人民币" in src or "￥" in src or "¥" in src:
        return "CNY"
    if "USD" in src or "US$" in src or "美元" in src:
        return "USD"
    if re.search(r"\bGBP\b", src):
        return "GBP"
    if re.search(r"\bEUR\b", src):
        return "EUR"
    if re.search(r"\bAUD\b", src):
        return "AUD"
    return ""


def _infer_document_currency(text: str, fallback_currency: str = "USD") -> str:
    src = str(text or "").upper().replace("\xa0", " ")
    has_cny = "CNY" in src or "RMB" in src or "人民币" in src or "￥" in src or "¥" in src
    has_usd = "USD" in src or "US$" in src or "美元" in src

    if "电子发票" in src and has_cny:
        return "CNY"
    if has_cny and not has_usd:
        return "CNY"
    if has_usd and not has_cny:
        return "USD"
    if has_cny and has_usd and ("价税合计" in src or "合计" in src):
        return "CNY"
    if re.search(r"\bGBP\b", src) or "£" in src:
        return "GBP"
    if re.search(r"\bEUR\b", src) or "€" in src:
        return "EUR"
    if re.search(r"\bAUD\b", src):
        return "AUD"
    # 含 "$" 且出现澳洲识别信息时，按 AUD 处理。
    if "$" in src and any(h in src for h in ("ABN", "NSW", "AUSTRALIA", "PTY LTD")):
        return "AUD"
    if fallback_currency:
        return fallback_currency.upper()
    return "USD"


def _extract_numeric_tokens(text: str) -> set:
    src = str(text or "")
    return {m.group(0) for m in re.finditer(r"(?<!\d)\d{6,20}(?!\d)", src)}


def _mark_yeeshifu_image_duplicates(details: List[ParsedDetail]) -> None:
    # 规则：若图片凭证的提单/账单号等数字标识已出现在同月主账单中，则判定为附件凭证，跳过入账。
    non_image_tokens_by_month: Dict[str, set] = {}
    non_image_keys_by_month: Dict[str, set] = {}

    for d in details:
        if d.status != "parsed" or d.amount is None:
            continue
        if not _is_yeeshifu_path(d.file_path):
            continue
        if d.parse_mode == "yeeshifu_image_ocr":
            continue

        ym = d.year_month or ""
        tokens = set()
        tokens.update(_extract_numeric_tokens(d.invoice_no))
        tokens.update(_extract_numeric_tokens(d.file_name))
        tokens.update(_extract_numeric_tokens(d.description))
        tokens.update(_extract_numeric_tokens(d.raw_line))
        tokens.update(_extract_numeric_tokens(d.container_no))
        if ym not in non_image_tokens_by_month:
            non_image_tokens_by_month[ym] = set()
        non_image_tokens_by_month[ym].update(tokens)

        k = (d.subject, str(d.amount), (d.currency or "").upper())
        if ym not in non_image_keys_by_month:
            non_image_keys_by_month[ym] = set()
        non_image_keys_by_month[ym].add(k)

    for d in details:
        if not _is_yeeshifu_path(d.file_path):
            continue
        if d.parse_mode != "yeeshifu_image_ocr":
            continue
        if d.status not in {"parsed", "skipped_no_line_item"}:
            continue

        ym = d.year_month or ""
        tokens = set()
        tokens.update(_extract_numeric_tokens(d.invoice_no))
        tokens.update(_extract_numeric_tokens(d.file_name))
        tokens.update(_extract_numeric_tokens(d.description))
        tokens.update(_extract_numeric_tokens(d.raw_line))
        tokens.update(_extract_numeric_tokens(d.container_no))

        month_tokens = non_image_tokens_by_month.get(ym, set())
        duplicated = bool(tokens and month_tokens and (tokens & month_tokens))

        key = None
        month_keys = non_image_keys_by_month.get(ym, set())
        if d.amount is not None:
            key = (d.subject, str(d.amount), (d.currency or "").upper())
            if key in month_keys:
                duplicated = True

        if duplicated:
            d.status = "skipped_non_bill"
            if d.amount is None:
                d.note = "图片为主账单附件凭证（OCR未提取金额），已由对账单/发票主单覆盖"
            else:
                d.note = "图片为主账单附件凭证，已由对账单/发票主单覆盖，避免重复入账"
            continue

        if d.status != "parsed" or d.amount is None:
            continue

        if ym not in non_image_tokens_by_month:
            non_image_tokens_by_month[ym] = set()
        non_image_tokens_by_month[ym].update(tokens)
        if ym not in non_image_keys_by_month:
            non_image_keys_by_month[ym] = set()
        non_image_keys_by_month[ym].add((d.subject, str(d.amount), (d.currency or "").upper()))


def _aggregate_monthly_costs(
    details: List[ParsedDetail],
    warehouse_name: str,
    currency: str,
) -> List[WarehouseMonthlyCost]:
    details = _deduplicate_summary_details(details)

    monthly: Dict[Tuple[str, str, str], Dict[str, object]] = {}

    for d in details:
        if d.status != "parsed" or d.amount is None:
            continue
        if not d.year_month or not d.subject:
            continue

        company = (d.logistics_company or "").strip() or "未知物流商"
        row_currency = (d.currency or currency or "USD").upper()
        key = (d.year_month, company, row_currency)
        if key not in monthly:
            monthly[key] = {
                "total": Decimal("0"),
                "breakdown": {k: Decimal("0") for k in SUBJECTS},
                "count": 0,
                "files": set(),
            }

        bucket = monthly[key]
        bucket["total"] += d.amount  # type: ignore[index]
        bucket["count"] += 1  # type: ignore[index]
        bucket["files"].add(d.file_name)  # type: ignore[index]
        if d.subject in bucket["breakdown"]:  # type: ignore[index,operator]
            bucket["breakdown"][d.subject] += d.amount  # type: ignore[index]
        else:
            bucket["breakdown"][d.subject] = d.amount  # type: ignore[index]

    results: List[WarehouseMonthlyCost] = []
    for ym, company, row_currency in sorted(monthly.keys()):
        row = monthly[(ym, company, row_currency)]
        results.append(
            WarehouseMonthlyCost(
                warehouse_name=f"{warehouse_name}|{company}",
                year_month=ym,
                total_cost=row["total"],  # type: ignore[arg-type]
                currency=row_currency,
                cost_breakdown=row["breakdown"],  # type: ignore[arg-type]
                record_count=row["count"],  # type: ignore[arg-type]
                source_files=sorted(list(row["files"])),  # type: ignore[arg-type]
            )
        )
    return results


def _summary_dedup_key(d: ParsedDetail) -> Optional[Tuple[str, str, str, str, str, str, str, str]]:
    if d.status != "parsed" or d.amount is None:
        return None
    if d.parse_mode not in {"pdf_doc_total", "pdf_dit_charge_line", "pdf_sarr_charge_line"}:
        return None

    company = (d.logistics_company or "").strip().lower()
    if d.parse_mode == "pdf_sarr_charge_line":
        marker = (d.invoice_no or "").strip().lower()
        if not marker:
            m = re.search(r"\b(sarr\d+)\b", d.file_name, flags=re.IGNORECASE)
            marker = m.group(1).lower() if m else ""
        line_marker = re.sub(r"\s+", " ", (d.raw_line or "").strip().lower())
        return (
            d.parse_mode,
            d.year_month,
            company,
            marker,
            line_marker,
            d.subject,
            str(d.amount),
            (d.currency or "").upper(),
        )

    inv = (d.invoice_no or "").strip().lower()
    desc = (d.description or "").lower()
    m_dc = re.search(r"dc_no=([a-z0-9\-_/.]+)", desc)
    m_inv = re.search(r"invoice_no=([a-z0-9\-_/.]+)", desc)
    marker = (m_dc.group(1) if m_dc else "").strip() or (m_inv.group(1) if m_inv else "").strip() or inv
    charge_name = (d.activity or "").strip().lower()
    return (
        d.parse_mode,
        d.year_month,
        company,
        marker,
        charge_name,
        d.subject,
        str(d.amount),
        (d.currency or "").upper(),
    )


def _deduplicate_summary_details(details: List[ParsedDetail]) -> List[ParsedDetail]:
    preferred: Dict[Tuple[str, str, str, str, str, str, str, str], ParsedDetail] = {}

    for d in details:
        key = _summary_dedup_key(d)
        if key is None:
            continue

        current = preferred.get(key)
        if current is None:
            preferred[key] = d
            continue

        # Prefer standalone debit/invoice documents over accounting statements.
        current_is_statement = _is_accounting_statement_document(current.file_name, "")
        d_is_statement = _is_accounting_statement_document(d.file_name, "")
        if current_is_statement and not d_is_statement:
            preferred[key] = d

    out: List[ParsedDetail] = []
    emitted = set()
    for d in details:
        key = _summary_dedup_key(d)
        if key is None:
            out.append(d)
            continue

        if key in emitted:
            continue

        chosen = preferred.get(key)
        if chosen is not d:
            continue

        emitted.add(key)
        out.append(d)

    # 二次去重：相同账单在不同目录的副本（常见于“美国尾程派送”和“头程海运费”重复存放）
    # 以“文件名+行内容+金额+币种”等指纹去重，优先保留头程目录记录。
    copied_preferred: Dict[Tuple[str, str, str, str, str, str, str, str, str], ParsedDetail] = {}
    for d in out:
        key2 = _copied_bill_dedup_key(d)
        if key2 is None:
            continue
        current = copied_preferred.get(key2)
        if current is None:
            copied_preferred[key2] = d
            continue
        current_is_head = _is_head_sea_path(current.file_path)
        d_is_head = _is_head_sea_path(d.file_path)
        if d_is_head and not current_is_head:
            copied_preferred[key2] = d

    final_rows: List[ParsedDetail] = []
    emitted2 = set()
    for d in out:
        key2 = _copied_bill_dedup_key(d)
        if key2 is None:
            final_rows.append(d)
            continue
        if key2 in emitted2:
            continue
        chosen = copied_preferred.get(key2)
        if chosen is not d:
            continue
        emitted2.add(key2)
        final_rows.append(d)

    return final_rows


def _copied_bill_dedup_key(d: ParsedDetail) -> Optional[Tuple[str, str, str, str, str, str, str, str, str]]:
    if d.status != "parsed" or d.amount is None:
        return None
    desc = re.sub(r"\s+", " ", (d.description or "").strip().lower())
    act = re.sub(r"\s+", " ", (d.activity or "").strip().lower())
    container = re.sub(r"\s+", "", (d.container_no or "").strip().upper())
    inv_date = (d.invoice_date or "").strip()
    return (
        d.year_month,
        (d.logistics_company or "").strip().lower(),
        d.subject,
        (d.currency or "").upper(),
        str(d.amount),
        desc,
        act,
        container,
        inv_date,
    )


def _detail_to_row(d: ParsedDetail) -> Dict[str, object]:
    return {
        "月份": d.year_month,
        "仓库": d.warehouse,
        "物流公司": d.logistics_company,
        "文件名": d.file_name,
        "文件路径": d.file_path,
        "工作表": d.sheet_name,
        "账单号": d.invoice_no,
        "账单日期": d.invoice_date,
        "柜号": d.container_no,
        "Activity": d.activity,
        "Description": d.description,
        "Qty": float(d.qty) if d.qty is not None else None,
        "Rate": float(d.rate) if d.rate is not None else None,
        "Amount": float(d.amount) if d.amount is not None else None,
        "BALANCE DUE": float(d.balance_due) if d.balance_due is not None else None,
        "费用科目": d.subject,
        "币种": d.currency,
        "汇率": float(d.fx_rate) if d.fx_rate is not None else None,
        "国家": d.country,
        "收支方向": d.sign,
        "单据类型": d.doc_type,
        "解析方式": d.parse_mode,
        "状态": d.status,
        "备注": d.note,
        "原始行": d.raw_line,
    }
