# -*- coding: utf-8 -*-
"""
Flask扩展初始化
"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_caching import Cache

# 数据库
db = SQLAlchemy()

# 用户认证
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message = '请先登录'
login_manager.session_protection = 'strong'

@login_manager.user_loader
def load_user(user_id):
    """加载用户"""
    from .models.user import User
    return User.query.get(int(user_id))

# 缓存
cache = Cache()
