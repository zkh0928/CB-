# -*- coding: utf-8 -*-
"""
利润汇总模型
"""
from datetime import datetime
from decimal import Decimal
from ..extensions import db


class ProfitSummary(db.Model):
    """利润汇总表"""
    __tablename__ = 'profit_summary'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # 时间和币种
    year_month = db.Column(db.String(7), nullable=False, index=True)
    currency = db.Column(db.String(10), nullable=False)
    
    # 收入
    total_revenue = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    
    # 成本
    total_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    
    # 利润
    profit = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    profit_margin = db.Column(db.Numeric(5, 2))  # 利润率百分比
    
    # 统计
    store_count = db.Column(db.Integer, default=0)  # 店铺数量
    platform_count = db.Column(db.Integer, default=0)  # 平台数量
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # 索引
    __table_args__ = (
        db.UniqueConstraint('year_month', 'currency', name='uk_month_currency'),
    )
    
    def calculate_profit_margin(self):
        """计算利润率"""
        if self.total_revenue and self.total_revenue > 0:
            self.profit_margin = (self.profit / self.total_revenue) * 100
        else:
            self.profit_margin = Decimal('0')
    
    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'year_month': self.year_month,
            'currency': self.currency,
            'total_revenue': float(self.total_revenue) if self.total_revenue is not None else 0,
            'total_cost': float(self.total_cost) if self.total_cost is not None else 0,
            'profit': float(self.profit) if self.profit is not None else 0,
            'profit_margin': float(self.profit_margin) if self.profit_margin is not None else 0,
            'store_count': self.store_count,
            'platform_count': self.platform_count,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def __repr__(self):
        return f'<ProfitSummary {self.year_month} {self.currency}>'
