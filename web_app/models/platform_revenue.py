# -*- coding: utf-8 -*-
"""
平台收入模型
"""
from datetime import datetime
from decimal import Decimal
from ..extensions import db


class PlatformRevenue(db.Model):
    """平台收入表"""
    __tablename__ = 'platform_revenue'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # 平台信息
    platform = db.Column(db.String(50), nullable=False, index=True)  # Amazon/Temu/SHEIN/速卖通
    store_id = db.Column(db.String(100), index=True)
    store_name = db.Column(db.String(200), index=True)
    
    # 时间和币种
    year_month = db.Column(db.String(7), nullable=False, index=True)  # 2025-11
    currency = db.Column(db.String(10), nullable=False)  # USD/GBP/EUR
    
    # 收入数据
    gross_sales = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    platform_fees = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    other_fees = db.Column(db.Numeric(15, 2), default=Decimal('0'))
    net_settlement = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 平台净结算
    
    # 交易统计
    transaction_count = db.Column(db.Integer, default=0)
    order_count = db.Column(db.Integer, default=0)
    refund_count = db.Column(db.Integer, default=0)
    
    # 来源文件
    source_file = db.Column(db.String(500))
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # 索引
    __table_args__ = (
        db.Index('idx_platform_month', 'platform', 'year_month'),
        db.Index('idx_store_month', 'store_id', 'year_month'),
    )
    
    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'platform': self.platform,
            'store_id': self.store_id,
            'store_name': self.store_name,
            'year_month': self.year_month,
            'currency': self.currency,
            'gross_sales': float(self.gross_sales) if self.gross_sales is not None else 0,
            'platform_fees': float(self.platform_fees) if self.platform_fees is not None else 0,
            'other_fees': float(self.other_fees) if self.other_fees is not None else 0,
            'net_settlement': float(self.net_settlement) if self.net_settlement is not None else 0,
            'transaction_count': self.transaction_count,
            'order_count': self.order_count,
            'refund_count': self.refund_count,
            'source_file': self.source_file,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def __repr__(self):
        return f'<PlatformRevenue {self.platform} {self.store_name} {self.year_month}>'
