# -*- coding: utf-8 -*-
"""
主路由
"""
import os

from flask import Blueprint, render_template, request, current_app
from flask_login import login_required
from ..models.platform_revenue import PlatformRevenue
from ..models.warehouse_cost import WarehouseCost
from ..models.profit_summary import ProfitSummary
from ..extensions import db

main_bp = Blueprint('main', __name__)


def _load_upload_history(limit: int = 100):
    """Build upload history from already imported finance records."""
    from sqlalchemy import func

    def is_phase2_source(source_file: str) -> bool:
        text = str(source_file or '').strip().lower()
        return text.startswith('phase2::') or ('phase2' in text)

    def display_filename(source_file: str) -> str:
        text = str(source_file or '').strip()
        if text.lower().startswith('phase2::'):
            return text.split('::', 1)[1]
        return os.path.basename(text)

    platform_rows = (
        db.session.query(
            PlatformRevenue.source_file.label('source_file'),
            func.max(PlatformRevenue.created_at).label('created_at'),
            func.count(PlatformRevenue.id).label('record_count'),
        )
        .filter(PlatformRevenue.source_file.isnot(None))
        .group_by(PlatformRevenue.source_file)
        .all()
    )
    warehouse_rows = (
        db.session.query(
            WarehouseCost.source_file.label('source_file'),
            func.max(WarehouseCost.created_at).label('created_at'),
            func.count(WarehouseCost.id).label('record_count'),
        )
        .filter(WarehouseCost.source_file.isnot(None))
        .group_by(WarehouseCost.source_file)
        .all()
    )

    merged = {}

    def upsert_row(source_file: str, created_at, record_count: int, type_label: str):
        key = source_file or ''
        if not key:
            return
        item = merged.get(key)
        row_type = 'Phase2汇总' if is_phase2_source(key) else type_label
        if item is None:
            merged[key] = {
                'source_file': key,
                'filename': display_filename(key),
                'created_at': created_at,
                'record_count': int(record_count or 0),
                'types': {row_type},
            }
            return

        item['record_count'] += int(record_count or 0)
        item['types'].add(row_type)
        if created_at and (item['created_at'] is None or created_at > item['created_at']):
            item['created_at'] = created_at

    for row in platform_rows:
        upsert_row(row.source_file, row.created_at, row.record_count, '平台账单')
    for row in warehouse_rows:
        upsert_row(row.source_file, row.created_at, row.record_count, '仓库账单')

    history = []
    for item in merged.values():
        history.append(
            {
                'created_at': item['created_at'],
                'filename': item['filename'],
                'type': ' + '.join(sorted(item['types'])),
                'status': '已入库',
                'record_count': item['record_count'],
            }
        )

    history.sort(key=lambda x: x['created_at'] or '', reverse=True)
    return history[:limit]


def _load_available_months():
    month_rows = db.session.query(PlatformRevenue.year_month).distinct().union(
        db.session.query(WarehouseCost.year_month).distinct()
    ).all()
    months = sorted({m for (m,) in month_rows if m}, reverse=True)
    return months


def _ensure_profit_summary(month: str = ""):
    """确保利润汇总与收入/成本可用（收入-支出=利润）。"""
    from ..services.profit_service import ProfitService

    service = ProfitService()
    if month:
        service.calculate_monthly_profit(month)
        return

    has_profit = ProfitSummary.query.first() is not None
    has_base_data = PlatformRevenue.query.first() is not None or WarehouseCost.query.first() is not None
    if has_base_data and not has_profit:
        service.recalculate_all_profits()


@main_bp.route('/')
@login_required
def index():
    """首页仪表盘"""
    from sqlalchemy import func

    # 收入/成本按币种汇总，避免跨币种直接相加
    revenue_rows = db.session.query(
        PlatformRevenue.currency,
        func.sum(PlatformRevenue.net_settlement).label('total_revenue')
    ).group_by(PlatformRevenue.currency).all()
    cost_rows = db.session.query(
        WarehouseCost.currency,
        func.sum(WarehouseCost.total_cost).label('total_cost')
    ).group_by(WarehouseCost.currency).all()

    currency_overview = {}
    for row in revenue_rows:
        currency = row.currency or 'UNKNOWN'
        currency_overview.setdefault(currency, {'currency': currency, 'revenue': 0.0, 'cost': 0.0, 'profit': 0.0})
        currency_overview[currency]['revenue'] = float(row.total_revenue or 0)
    for row in cost_rows:
        currency = row.currency or 'UNKNOWN'
        currency_overview.setdefault(currency, {'currency': currency, 'revenue': 0.0, 'cost': 0.0, 'profit': 0.0})
        currency_overview[currency]['cost'] = float(row.total_cost or 0)
    for item in currency_overview.values():
        item['profit'] = item['revenue'] - item['cost']

    currency_overview_list = sorted(currency_overview.values(), key=lambda x: x['currency'])

    # 若仅单币种可展示总额，否则在卡片中提示多币种
    single_currency = currency_overview_list[0]['currency'] if len(currency_overview_list) == 1 else ''
    if single_currency:
        total_revenue = currency_overview_list[0]['revenue']
        total_cost = currency_overview_list[0]['cost']
        total_profit = currency_overview_list[0]['profit']
    else:
        total_revenue = 0.0
        total_cost = 0.0
        total_profit = 0.0

    # 最近6个月利润趋势：先按月份取最近6个月，再拉取这些月份下的全部币种数据
    recent_months = [
        m for (m,) in db.session.query(ProfitSummary.year_month)
        .distinct()
        .order_by(ProfitSummary.year_month.desc())
        .limit(6)
        .all()
        if m
    ]
    if recent_months:
        recent_profits = ProfitSummary.query.filter(
            ProfitSummary.year_month.in_(recent_months)
        ).order_by(
            ProfitSummary.year_month.asc(),
            ProfitSummary.currency.asc(),
        ).all()
    else:
        recent_profits = []

    # 按平台+币种统计收入（避免混币种）
    platform_rows = db.session.query(
        PlatformRevenue.platform,
        PlatformRevenue.currency,
        func.sum(PlatformRevenue.net_settlement).label('total_revenue')
    ).group_by(PlatformRevenue.platform, PlatformRevenue.currency).all()
    platform_stats = [
        {
            'label': f"{row.platform} ({row.currency})",
            'platform': row.platform,
            'currency': row.currency,
            'total_revenue': float(row.total_revenue or 0),
        }
        for row in platform_rows
    ]

    # 按仓库+币种统计成本（避免混币种）
    warehouse_rows = db.session.query(
        WarehouseCost.warehouse_name,
        WarehouseCost.currency,
        func.sum(WarehouseCost.total_cost).label('total')
    ).group_by(WarehouseCost.warehouse_name, WarehouseCost.currency).all()
    warehouse_stats = [
        {
            'warehouse_name': row.warehouse_name,
            'currency': row.currency,
            'label': f"{row.warehouse_name} ({row.currency})",
            'total': float(row.total or 0),
        }
        for row in warehouse_rows
    ]

    return render_template('index.html',
                         total_revenue=total_revenue,
                         total_cost=total_cost,
                         total_profit=total_profit,
                         single_currency=single_currency,
                         multi_currency=not bool(single_currency),
                         currency_overview=currency_overview_list,
                         recent_profits=recent_profits,
                         platform_stats=platform_stats,
                         warehouse_stats=warehouse_stats)


@main_bp.route('/upload')
@login_required
def upload_page():
    """文件上传页面"""
    from ..services.file_service import FileService

    warehouse_options = FileService().get_supported_warehouse_types()
    upload_history = _load_upload_history(limit=100)
    return render_template(
        'upload.html',
        max_total_mb=current_app.config.get('UPLOAD_MAX_CONTENT_MB', 128),
        max_single_mb=current_app.config.get('UPLOAD_SINGLE_FILE_MB', 32),
        max_batch_files=current_app.config.get('UPLOAD_BATCH_MAX_FILES', 50),
        warehouse_options=warehouse_options,
        upload_history=upload_history,
    )


@main_bp.route('/report')
@login_required
def report_page():
    """报表查看页面"""
    month = request.args.get('month', '').strip()
    platform = request.args.get('platform', '').strip()
    warehouse = request.args.get('warehouse', '').strip()

    _ensure_profit_summary(month)

    months = _load_available_months()
    platforms = [
        p for (p,) in db.session.query(PlatformRevenue.platform).distinct().order_by(PlatformRevenue.platform).all() if p
    ]
    warehouses = [
        w for (w,) in db.session.query(WarehouseCost.warehouse_name).distinct().order_by(WarehouseCost.warehouse_name).all() if w
    ]

    profit_query = ProfitSummary.query
    if month:
        profit_query = profit_query.filter(ProfitSummary.year_month == month)
    profit_summaries = profit_query.order_by(ProfitSummary.year_month.desc(), ProfitSummary.currency).limit(200).all()

    revenue_query = PlatformRevenue.query
    if month:
        revenue_query = revenue_query.filter(PlatformRevenue.year_month == month)
    if platform:
        revenue_query = revenue_query.filter(PlatformRevenue.platform == platform)
    revenue_data = revenue_query.order_by(
        PlatformRevenue.year_month.desc(),
        PlatformRevenue.platform.asc(),
        PlatformRevenue.store_name.asc(),
    ).limit(500).all()

    cost_query = WarehouseCost.query
    if month:
        cost_query = cost_query.filter(WarehouseCost.year_month == month)
    if warehouse:
        cost_query = cost_query.filter(WarehouseCost.warehouse_name == warehouse)
    cost_data = cost_query.order_by(
        WarehouseCost.year_month.desc(),
        WarehouseCost.warehouse_name.asc(),
    ).limit(500).all()

    return render_template(
        'report.html',
        months=months,
        platforms=platforms,
        warehouses=warehouses,
        selected_month=month,
        selected_platform=platform,
        selected_warehouse=warehouse,
        profit_summaries=profit_summaries,
        revenue_data=revenue_data,
        cost_data=cost_data,
    )


@main_bp.route('/analysis')
@login_required
def analysis_page():
    """分析页面"""
    months = _load_available_months()
    selected_month = request.args.get('month', '').strip()
    if not selected_month and months:
        selected_month = months[0]
    if selected_month:
        _ensure_profit_summary(selected_month)
    return render_template('analysis.html', months=months, selected_month=selected_month)
