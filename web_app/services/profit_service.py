# -*- coding: utf-8 -*-
"""
利润计算服务
"""
from decimal import Decimal
from datetime import datetime
from ..models.platform_revenue import PlatformRevenue
from ..models.warehouse_cost import WarehouseCost
from ..models.profit_summary import ProfitSummary
from ..extensions import db
from sqlalchemy import func


class ProfitService:
    """利润计算服务"""
    
    def calculate_monthly_profit(self, year_month: str) -> dict:
        """
        计算月度利润
        
        Args:
            year_month: 月份，格式：2025-11
        
        Returns:
            计算结果字典
        """
        # 查询收入
        revenues = PlatformRevenue.query.filter_by(year_month=year_month).all()
        
        # 查询成本
        costs = WarehouseCost.query.filter_by(year_month=year_month).all()
        
        # 按币种分组计算
        currency_groups = {}
        
        # 汇总收入
        for rev in revenues:
            curr = rev.currency
            if curr not in currency_groups:
                currency_groups[curr] = {
                    'revenue': Decimal('0'),
                    'cost': Decimal('0'),
                    'store_count': set(),
                    'platform_count': set()
                }
            
            currency_groups[curr]['revenue'] += rev.net_settlement or Decimal('0')
            currency_groups[curr]['store_count'].add(rev.store_id)
            currency_groups[curr]['platform_count'].add(rev.platform)
        
        # 汇总成本
        for cost in costs:
            curr = cost.currency
            if curr not in currency_groups:
                currency_groups[curr] = {
                    'revenue': Decimal('0'),
                    'cost': Decimal('0'),
                    'store_count': set(),
                    'platform_count': set()
                }
            
            currency_groups[curr]['cost'] += cost.total_cost or Decimal('0')
        
        # 保存利润汇总
        results = []
        active_currencies = set(currency_groups.keys())

        # 删除该月份中不再存在的币种汇总，避免脏数据残留
        stale_query = ProfitSummary.query.filter(ProfitSummary.year_month == year_month)
        if active_currencies:
            stale_query = stale_query.filter(~ProfitSummary.currency.in_(active_currencies))
        stale_rows = stale_query.all()
        for row in stale_rows:
            db.session.delete(row)

        for currency, data in currency_groups.items():
            profit = data['revenue'] - data['cost']
            
            # 检查是否已存在
            existing = ProfitSummary.query.filter_by(
                year_month=year_month,
                currency=currency
            ).first()
            
            if existing:
                existing.total_revenue = data['revenue']
                existing.total_cost = data['cost']
                existing.profit = profit
                existing.store_count = len(data['store_count'])
                existing.platform_count = len(data['platform_count'])
                existing.calculate_profit_margin()
                summary = existing
            else:
                summary = ProfitSummary(
                    year_month=year_month,
                    currency=currency,
                    total_revenue=data['revenue'],
                    total_cost=data['cost'],
                    profit=profit,
                    store_count=len(data['store_count']),
                    platform_count=len(data['platform_count'])
                )
                summary.calculate_profit_margin()
                db.session.add(summary)
            
            results.append(summary)
        
        db.session.commit()
        
        return {
            'year_month': year_month,
            'currencies': len(results),
            'results': [r.to_dict() for r in results]
        }
    
    def recalculate_all_profits(self) -> dict:
        """重新计算所有利润"""
        # 获取所有月份
        months = db.session.query(
            PlatformRevenue.year_month
        ).distinct().union(
            db.session.query(WarehouseCost.year_month).distinct()
        ).all()
        
        results = []
        for (month,) in months:
            if month:
                result = self.calculate_monthly_profit(month)
                results.append(result)
        
        return {
            'total_months': len(results),
            'months': results
        }
    
    def get_profit_trend(self, months: int = 6) -> list:
        """
        获取利润趋势
        
        Args:
            months: 月份数量
        
        Returns:
            利润趋势列表
        """
        summaries = ProfitSummary.query.order_by(
            ProfitSummary.year_month.desc()
        ).limit(months).all()
        
        return [s.to_dict() for s in reversed(summaries)]
    
    def get_top_stores(self, year_month: str, top_n: int = 10) -> list:
        """
        获取利润最高的店铺
        
        Args:
            year_month: 月份
            top_n: 返回数量
        
        Returns:
            店铺列表
        """
        stores = db.session.query(
            PlatformRevenue.store_name,
            PlatformRevenue.currency,
            func.sum(PlatformRevenue.net_settlement).label('total_revenue')
        ).filter(
            PlatformRevenue.year_month == year_month
        ).group_by(
            PlatformRevenue.store_name,
            PlatformRevenue.currency
        ).order_by(
            func.sum(PlatformRevenue.net_settlement).desc()
        ).limit(top_n).all()
        
        return [{
            'store_name': s.store_name,
            'currency': s.currency,
            'total_revenue': float(s.total_revenue) if s.total_revenue else 0
        } for s in stores]
    
    def get_cost_breakdown(self, year_month: str) -> dict:
        """
        获取成本分解
        
        Args:
            year_month: 月份
        
        Returns:
            成本分解字典
        """
        costs = WarehouseCost.query.filter_by(year_month=year_month).all()
        
        breakdown = {
            'by_warehouse': {},
            'by_type': {
                'shipping': Decimal('0'),
                'storage': Decimal('0'),
                'handling': Decimal('0'),
                'other': Decimal('0')
            },
            'total': Decimal('0')
        }
        
        for cost in costs:
            # 按仓库汇总
            warehouse = cost.warehouse_name
            if warehouse not in breakdown['by_warehouse']:
                breakdown['by_warehouse'][warehouse] = Decimal('0')
            
            breakdown['by_warehouse'][warehouse] += cost.total_cost or Decimal('0')
            
            # 按类型汇总
            breakdown['by_type']['shipping'] += cost.shipping_cost or Decimal('0')
            breakdown['by_type']['storage'] += cost.storage_cost or Decimal('0')
            breakdown['by_type']['handling'] += cost.handling_cost or Decimal('0')
            breakdown['by_type']['other'] += cost.other_cost or Decimal('0')
            
            # 总计
            breakdown['total'] += cost.total_cost or Decimal('0')
        
        # 转换为float
        breakdown['by_warehouse'] = {
            k: float(v) for k, v in breakdown['by_warehouse'].items()
        }
        breakdown['by_type'] = {
            k: float(v) for k, v in breakdown['by_type'].items()
        }
        breakdown['total'] = float(breakdown['total'])
        
        return breakdown
