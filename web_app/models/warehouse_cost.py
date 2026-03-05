# -*- coding: utf-8 -*-
"""
仓库成本模型
"""
from datetime import datetime
from decimal import Decimal
from ..extensions import db


class WarehouseCost(db.Model):
    """仓库成本表"""
    __tablename__ = 'warehouse_cost'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # 仓库信息
    warehouse_name = db.Column(db.String(100), nullable=False, index=True)
    warehouse_region = db.Column(db.String(20))  # UK/US/DE/AU/CN
    
    # 时间和币种
    year_month = db.Column(db.String(7), nullable=False, index=True)
    currency = db.Column(db.String(10), nullable=False)
    
    # 成本数据
    shipping_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 发货费
    storage_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 仓储费
    handling_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 操作费
    other_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 其他费用
    total_cost = db.Column(db.Numeric(15, 2), default=Decimal('0'))  # 总成本
    
    # 统计信息
    record_count = db.Column(db.Integer, default=0)
    
    # 来源文件
    source_file = db.Column(db.String(500))
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # 索引
    __table_args__ = (
        db.Index('idx_warehouse_month', 'warehouse_name', 'year_month'),
    )
    
    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'warehouse_name': self.warehouse_name,
            'warehouse_region': self.warehouse_region,
            'year_month': self.year_month,
            'currency': self.currency,
            'shipping_cost': float(self.shipping_cost) if self.shipping_cost is not None else 0,
            'storage_cost': float(self.storage_cost) if self.storage_cost is not None else 0,
            'handling_cost': float(self.handling_cost) if self.handling_cost is not None else 0,
            'other_cost': float(self.other_cost) if self.other_cost is not None else 0,
            'total_cost': float(self.total_cost) if self.total_cost is not None else 0,
            'record_count': self.record_count,
            'source_file': self.source_file,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def __repr__(self):
        return f'<WarehouseCost {self.warehouse_name} {self.year_month}>'
