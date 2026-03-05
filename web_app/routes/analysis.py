# -*- coding: utf-8 -*-
"""
分析API（LLM集成）
"""
from flask import Blueprint, request, jsonify
from flask_login import login_required
from ..models.profit_summary import ProfitSummary
from ..models.platform_revenue import PlatformRevenue
from ..models.warehouse_cost import WarehouseCost
from ..extensions import db
import re

analysis_bp = Blueprint('analysis', __name__)


def _extract_year_month(text: str) -> str:
    """从问题文本中提取 YYYY-MM。"""
    raw = str(text or '').strip()
    if not raw:
        return ''

    match = re.search(r'(20\d{2})\s*[-/.年]\s*(\d{1,2})', raw)
    if not match:
        return ''

    year = int(match.group(1))
    month = int(match.group(2))
    if not (1 <= month <= 12):
        return ''
    return f'{year:04d}-{month:02d}'


def _list_profit_months_desc():
    rows = db.session.query(ProfitSummary.year_month).distinct().order_by(
        ProfitSummary.year_month.desc()
    ).all()
    return [m for (m,) in rows if m]


def _shift_year_month(year_month: str, delta: int) -> str:
    """对 YYYY-MM 做月偏移。"""
    try:
        year_str, month_str = year_month.split('-', 1)
        year = int(year_str)
        month = int(month_str)
    except Exception:
        return ''

    base = (year * 12 + (month - 1)) + delta
    if base < 0:
        return ''
    shifted_year = base // 12
    shifted_month = (base % 12) + 1
    return f'{shifted_year:04d}-{shifted_month:02d}'


def _resolve_target_month(question: str, question_lower: str):
    """解析问答目标月份，优先使用问题显式月份。"""
    explicit_month = _extract_year_month(question)
    if explicit_month:
        return explicit_month, 'explicit'

    months_desc = _list_profit_months_desc()
    if not months_desc:
        return '', 'none'

    if any(k in question_lower for k in ['上个月', '上月', 'last month']):
        if len(months_desc) >= 2:
            return months_desc[1], 'previous_available'
        return _shift_year_month(months_desc[0], -1), 'previous_calendar'

    if any(k in question_lower for k in ['本月', '当月', '这个月', '最近', 'latest', 'current month']):
        return months_desc[0], 'latest_available'

    # 只要是利润/收入/成本快速问答，默认回答最近有数据月份。
    return months_desc[0], 'latest_available'


def _is_simple_financial_question(question_lower: str) -> bool:
    """仅对简单“求数值”问题走确定性计算。"""
    metric_keywords = ['利润', '毛利', '净利润', '收入', '成本', 'profit', 'revenue', 'cost']
    if not any(k in question_lower for k in metric_keywords):
        return False

    # 复杂分析/归因类问题保留给 LLM。
    complex_keywords = [
        '店铺', '平台', '趋势', '异常', '为什么', '原因', '建议',
        '同比', '环比', '预测', 'top', '最高', '最低', '排行'
    ]
    return not any(k in question_lower for k in complex_keywords)


def _format_profit_quick_answer(question_lower: str, month: str, summaries):
    """把 profit_summary 数据格式化成可读文本。"""
    rows = [s.to_dict() for s in summaries]
    lines = [f'{month} 快速核算结果（按币种，不跨币种直接相加）：']

    for row in rows:
        currency = row.get('currency', 'UNKNOWN')
        revenue = float(row.get('total_revenue') or 0)
        cost = float(row.get('total_cost') or 0)
        profit = float(row.get('profit') or 0)
        margin = float(row.get('profit_margin') or 0)

        if '收入' in question_lower or 'revenue' in question_lower:
            lines.append(f'- {currency}: 收入 {revenue:,.2f}')
        elif '成本' in question_lower or 'cost' in question_lower:
            lines.append(f'- {currency}: 成本 {cost:,.2f}')
        else:
            lines.append(
                f'- {currency}: 收入 {revenue:,.2f} - 成本 {cost:,.2f} = 利润 {profit:,.2f}（利润率 {margin:.2f}%）'
            )

    if len(rows) > 1 and any(k in question_lower for k in ['总', '合计', '总计', 'overall', 'total']):
        lines.append('说明：存在多币种，系统不会将不同币种利润直接合并为单一总数。')

    return '\n'.join(lines)


def _build_trend_fallback_analysis(profit_data):
    """When LLM is unavailable, build deterministic trend summary by currency."""
    if not profit_data:
        return "暂无可分析的利润数据。"

    months = sorted({str(item.get('year_month') or '') for item in profit_data if item.get('year_month')})
    if not months:
        return "利润数据缺少有效月份，无法进行趋势分析。"

    by_currency = {}
    for item in profit_data:
        month = str(item.get('year_month') or '').strip()
        currency = str(item.get('currency') or 'UNKNOWN').strip().upper()
        if not month:
            continue
        by_currency.setdefault(currency, {})[month] = {
            'revenue': float(item.get('total_revenue') or 0),
            'cost': float(item.get('total_cost') or 0),
            'profit': float(item.get('profit') or 0),
            'margin': float(item.get('profit_margin') or 0),
        }

    lines = [
        "本地趋势摘要（LLM不可用时自动生成）：",
        f"覆盖月份：{', '.join(months)}",
    ]

    for currency in sorted(by_currency.keys()):
        currency_points = by_currency[currency]
        ordered = [(m, currency_points[m]) for m in months if m in currency_points]
        if not ordered:
            continue

        latest_month, latest = ordered[-1]
        if len(ordered) >= 2:
            prev_month, prev = ordered[-2]
            diff = latest['profit'] - prev['profit']
            if diff > 0:
                direction = "上升"
            elif diff < 0:
                direction = "下降"
            else:
                direction = "持平"
            lines.append(
                f"- {currency}: {latest_month} 利润 {latest['profit']:,.2f}，较 {prev_month} {direction} {abs(diff):,.2f}。"
            )
        else:
            lines.append(f"- {currency}: {latest_month} 利润 {latest['profit']:,.2f}（仅有1个月数据）。")

    lines.append("说明：多币种不做跨币种合并。")
    return "\n".join(lines)


@analysis_bp.route('/trend', methods=['POST'])
@login_required
def analyze_trend():
    """利润趋势分析"""
    try:
        data = request.json or {}
        year_month = str(data.get('year_month') or '').strip()
        try:
            months = int(data.get('months', 6))
        except Exception:
            months = 6
        months = max(1, min(months, 24))

        # 先按月份取最近N个月，再拉取这些月份下的全部币种行，避免被“行数limit”截断趋势
        month_query = db.session.query(ProfitSummary.year_month).distinct()
        if year_month:
            month_query = month_query.filter(ProfitSummary.year_month <= year_month)
        selected_months = [m for (m,) in month_query.order_by(ProfitSummary.year_month.desc()).limit(months).all() if m]

        if not selected_months:
            return jsonify({
                'success': False,
                'error': '没有找到数据'
            }), 404

        summaries = ProfitSummary.query.filter(
            ProfitSummary.year_month.in_(selected_months)
        ).order_by(
            ProfitSummary.year_month.asc(),
            ProfitSummary.currency.asc()
        ).all()

        # 转换数据格式
        profit_data = [s.to_dict() for s in summaries]

        # 调用LLM分析
        try:
            from ..services.llm_service import LLMAnalyzer
            llm = LLMAnalyzer()
            analysis = llm.analyze_profit_trend(profit_data)
            
            return jsonify({
                'success': True,
                'analysis': analysis,
                'data': profit_data,
                'mode': 'llm'
            })
        except Exception as e:
            # 如果LLM失败，返回明确失败码，并附带本地摘要供页面展示
            return jsonify({
                'success': False,
                'error': f'LLM服务不可用: {str(e)}',
                'fallback_analysis': _build_trend_fallback_analysis(profit_data),
                'data': profit_data,
                'mode': 'llm_error'
            }), 503
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'分析失败: {str(e)}'
        }), 500


@analysis_bp.route('/anomaly', methods=['POST'])
@login_required
def detect_anomalies():
    """异常检测"""
    try:
        data = request.json
        year_month = data.get('year_month')
        
        # 查询数据
        revenue_query = PlatformRevenue.query
        cost_query = WarehouseCost.query
        
        if year_month:
            revenue_query = revenue_query.filter(PlatformRevenue.year_month == year_month)
            cost_query = cost_query.filter(WarehouseCost.year_month == year_month)
        
        revenue_data = revenue_query.all()
        cost_data = cost_query.all()
        
        # 基础异常检测（不需要LLM）
        anomalies = []
        
        # 检测收入异常
        if revenue_data:
            revenues = [float(r.net_settlement) if r.net_settlement else 0 for r in revenue_data]
            if revenues:
                avg_revenue = sum(revenues) / len(revenues)
                for r in revenue_data:
                    net_settlement = float(r.net_settlement) if r.net_settlement else 0
                    if net_settlement < avg_revenue * 0.5:  # 低于平均值50%
                        anomalies.append({
                            'type': 'low_revenue',
                            'store': r.store_name,
                            'value': net_settlement,
                            'average': avg_revenue,
                            'message': f'{r.store_name} 收入异常低'
                        })
        
        # 检测成本异常
        if cost_data:
            costs = [float(c.total_cost) if c.total_cost else 0 for c in cost_data]
            if costs:
                avg_cost = sum(costs) / len(costs)
                for c in cost_data:
                    total_cost = float(c.total_cost) if c.total_cost else 0
                    if total_cost > avg_cost * 1.5:  # 高于平均值50%
                        anomalies.append({
                            'type': 'high_cost',
                            'warehouse': c.warehouse_name,
                            'value': total_cost,
                            'average': avg_cost,
                            'message': f'{c.warehouse_name} 成本异常高'
                        })
        
        return jsonify({
            'success': True,
            'anomalies': anomalies,
            'total_anomalies': len(anomalies)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'检测失败: {str(e)}'
        }), 500


@analysis_bp.route('/report', methods=['POST'])
@login_required
def generate_report():
    """生成月度分析报告"""
    try:
        data = request.json
        year_month = data.get('year_month')
        
        if not year_month:
            return jsonify({
                'success': False,
                'error': '请指定月份'
            }), 400
        
        # 查询数据
        profit_summary = ProfitSummary.query.filter_by(year_month=year_month).all()
        revenue_data = PlatformRevenue.query.filter_by(year_month=year_month).all()
        cost_data = WarehouseCost.query.filter_by(year_month=year_month).all()
        
        if not profit_summary and not revenue_data and not cost_data:
            return jsonify({
                'success': False,
                'error': '该月份没有数据'
            }), 404
        
        # 准备数据
        summary_data = {
            'profit_summary': [s.to_dict() for s in profit_summary],
            'revenue_by_platform': {},
            'cost_by_warehouse': {}
        }
        
        # 按平台汇总收入
        for r in revenue_data:
            platform = r.platform
            if platform not in summary_data['revenue_by_platform']:
                summary_data['revenue_by_platform'][platform] = 0
            summary_data['revenue_by_platform'][platform] += float(r.net_settlement or 0)
        
        # 按仓库汇总成本
        for c in cost_data:
            warehouse = c.warehouse_name
            if warehouse not in summary_data['cost_by_warehouse']:
                summary_data['cost_by_warehouse'][warehouse] = 0
            summary_data['cost_by_warehouse'][warehouse] += float(c.total_cost or 0)
        
        # 调用LLM生成报告
        try:
            from ..services.llm_service import LLMAnalyzer
            llm = LLMAnalyzer()
            report = llm.generate_monthly_report(summary_data)
            
            return jsonify({
                'success': True,
                'report': report,
                'data': summary_data
            })
        except Exception as e:
            # 如果LLM失败，返回基础报告
            return jsonify({
                'success': True,
                'report': f'# {year_month} 月度财务报告\n\nLLM服务暂时不可用，请稍后再试。',
                'data': summary_data,
                'error': str(e)
            })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'生成报告失败: {str(e)}'
        }), 500


@analysis_bp.route('/qa', methods=['POST'])
@login_required
def smart_qa():
    """智能问答"""
    try:
        data = request.json
        question = data.get('question')
        
        if not question:
            return jsonify({
                'success': False,
                'error': '请输入问题'
            }), 400
        
        # 根据问题关键词查询相关数据
        question_lower = question.lower()
        context_data = {}

        # 简单利润问答优先走确定性计算，避免依赖 LLM。
        if _is_simple_financial_question(question_lower):
            target_month, month_source = _resolve_target_month(question, question_lower)
            context_data['target_month'] = target_month
            context_data['month_source'] = month_source

            if not target_month:
                return jsonify({
                    'success': True,
                    'answer': '当前没有可用的利润汇总月份数据，请先上传账单或导入 Phase2 汇总。',
                    'context': context_data,
                    'mode': 'deterministic'
                })

            monthly_summaries = ProfitSummary.query.filter_by(
                year_month=target_month
            ).order_by(ProfitSummary.currency.asc()).all()
            context_data['profit_summary'] = [s.to_dict() for s in monthly_summaries]

            if not monthly_summaries:
                return jsonify({
                    'success': True,
                    'answer': f'未找到 {target_month} 的利润汇总数据，请先上传该月收入/成本数据或导入 Phase2 汇总。',
                    'context': context_data,
                    'mode': 'deterministic'
                })

            answer = _format_profit_quick_answer(question_lower, target_month, monthly_summaries)
            return jsonify({
                'success': True,
                'answer': answer,
                'context': context_data,
                'mode': 'deterministic'
            })
        
        # 简单的关键词匹配
        if '收入' in question or '利润' in question or 'revenue' in question_lower:
            # 查询最近的收入数据
            recent_revenue = PlatformRevenue.query.order_by(
                PlatformRevenue.year_month.desc()
            ).limit(10).all()
            context_data['recent_revenue'] = [r.to_dict() for r in recent_revenue]
        
        if '成本' in question or '仓库' in question or 'cost' in question_lower:
            # 查询最近的成本数据
            recent_cost = WarehouseCost.query.order_by(
                WarehouseCost.year_month.desc()
            ).limit(10).all()
            context_data['recent_cost'] = [c.to_dict() for c in recent_cost]
        
        # 调用LLM回答
        try:
            from ..services.llm_service import LLMAnalyzer
            llm = LLMAnalyzer()
            answer = llm.smart_qa(question, context_data)
            
            return jsonify({
                'success': True,
                'answer': answer,
                'context': context_data,
                'mode': 'llm'
            })
        except Exception as e:
            # 如果LLM失败，返回基础回答
            return jsonify({
                'success': True,
                'answer': 'LLM服务暂时不可用，请稍后再试。',
                'context': context_data,
                'error': str(e),
                'mode': 'llm_fallback'
            })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'问答失败: {str(e)}'
        }), 500
