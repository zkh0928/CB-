# -*- coding: utf-8 -*-
"""
报表API
"""
from flask import Blueprint, request, jsonify, send_file, current_app
from flask_login import login_required
from ..models.platform_revenue import PlatformRevenue
from ..models.warehouse_cost import WarehouseCost
from ..models.profit_summary import ProfitSummary
from ..extensions import db
from sqlalchemy import func
from datetime import datetime
import pandas as pd
import os
from pathlib import Path

report_bp = Blueprint('report', __name__)


@report_bp.route('/monthly', methods=['GET'])
@login_required
def get_monthly_report():
    """获取月度报表"""
    try:
        # 获取查询参数
        year_month = request.args.get('month')
        platform = request.args.get('platform')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        # 查询利润汇总
        query = ProfitSummary.query
        
        if year_month:
            query = query.filter(ProfitSummary.year_month == year_month)
        
        # 分页
        pagination = query.order_by(ProfitSummary.year_month.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'success': True,
            'items': [item.to_dict() for item in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'查询失败: {str(e)}'
        }), 500


@report_bp.route('/revenue', methods=['GET'])
@login_required
def get_revenue_report():
    """获取收入报表"""
    try:
        year_month = request.args.get('month')
        platform = request.args.get('platform')
        store_name = request.args.get('store_name')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        query = PlatformRevenue.query
        
        if year_month:
            query = query.filter(PlatformRevenue.year_month == year_month)
        if platform:
            query = query.filter(PlatformRevenue.platform == platform)
        if store_name:
            query = query.filter(PlatformRevenue.store_name.contains(store_name))
        
        pagination = query.order_by(PlatformRevenue.year_month.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'success': True,
            'items': [item.to_dict() for item in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'查询失败: {str(e)}'
        }), 500


@report_bp.route('/cost', methods=['GET'])
@login_required
def get_cost_report():
    """获取成本报表"""
    try:
        year_month = request.args.get('month')
        warehouse_name = request.args.get('warehouse')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        query = WarehouseCost.query
        
        if year_month:
            query = query.filter(WarehouseCost.year_month == year_month)
        if warehouse_name:
            query = query.filter(WarehouseCost.warehouse_name.contains(warehouse_name))
        
        pagination = query.order_by(WarehouseCost.year_month.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'success': True,
            'items': [item.to_dict() for item in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'查询失败: {str(e)}'
        }), 500


@report_bp.route('/export/excel', methods=['POST'])
@login_required
def export_excel():
    """导出Excel报表"""
    try:
        data = request.json
        year_month = data.get('year_month')
        
        # 查询数据
        revenue_data = PlatformRevenue.query
        cost_data = WarehouseCost.query
        profit_data = ProfitSummary.query
        
        if year_month:
            revenue_data = revenue_data.filter(PlatformRevenue.year_month == year_month)
            cost_data = cost_data.filter(WarehouseCost.year_month == year_month)
            profit_data = profit_data.filter(ProfitSummary.year_month == year_month)
        
        revenue_data = revenue_data.all()
        cost_data = cost_data.all()
        profit_data = profit_data.all()
        
        # 生成Excel
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'财务报表_{timestamp}.xlsx'
        output_dir = Path(current_app.root_path) / 'output'
        output_dir.mkdir(parents=True, exist_ok=True)
        filepath = output_dir / filename
        
        with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
            # 收入数据
            if revenue_data:
                df_revenue = pd.DataFrame([r.to_dict() for r in revenue_data])
                df_revenue.to_excel(writer, sheet_name='收入明细', index=False)
            
            # 成本数据
            if cost_data:
                df_cost = pd.DataFrame([c.to_dict() for c in cost_data])
                df_cost.to_excel(writer, sheet_name='成本明细', index=False)
            
            # 利润汇总
            if profit_data:
                df_profit = pd.DataFrame([p.to_dict() for p in profit_data])
                df_profit.to_excel(writer, sheet_name='利润汇总', index=False)
        
        return send_file(
            str(filepath),
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'导出失败: {str(e)}'
        }), 500


@report_bp.route('/statistics', methods=['GET'])
@login_required
def get_statistics():
    """获取统计数据"""
    try:
        # 按平台统计
        platform_stats = db.session.query(
            PlatformRevenue.platform,
            func.sum(PlatformRevenue.net_settlement).label('total_revenue'),
            func.count(PlatformRevenue.id).label('store_count')
        ).group_by(PlatformRevenue.platform).all()
        
        # 按仓库统计
        warehouse_stats = db.session.query(
            WarehouseCost.warehouse_name,
            func.sum(WarehouseCost.total_cost).label('total_cost'),
            func.count(WarehouseCost.id).label('record_count')
        ).group_by(WarehouseCost.warehouse_name).all()
        
        # 按月份统计
        monthly_stats = db.session.query(
            ProfitSummary.year_month,
            func.sum(ProfitSummary.total_revenue).label('revenue'),
            func.sum(ProfitSummary.total_cost).label('cost'),
            func.sum(ProfitSummary.profit).label('profit')
        ).group_by(ProfitSummary.year_month).order_by(ProfitSummary.year_month).all()
        
        return jsonify({
            'success': True,
            'platform_stats': [{
                'platform': s.platform,
                'total_revenue': float(s.total_revenue) if s.total_revenue else 0,
                'store_count': s.store_count
            } for s in platform_stats],
            'warehouse_stats': [{
                'warehouse_name': s.warehouse_name,
                'total_cost': float(s.total_cost) if s.total_cost else 0,
                'record_count': s.record_count
            } for s in warehouse_stats],
            'monthly_stats': [{
                'month': s.year_month,
                'revenue': float(s.revenue) if s.revenue else 0,
                'cost': float(s.cost) if s.cost else 0,
                'profit': float(s.profit) if s.profit else 0
            } for s in monthly_stats]
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'查询失败: {str(e)}'
        }), 500
