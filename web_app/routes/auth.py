# -*- coding: utf-8 -*-
"""
认证路由
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from ..models.user import User
from ..extensions import db
from urllib.parse import urlparse

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """登录"""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            if not user.is_active:
                flash('账户已被禁用，请联系管理员')
                return redirect(url_for('auth.login'))
            
            login_user(user)
            flash('登录成功')
            
            next_page = request.args.get('next')
            if next_page:
                # 仅允许站内跳转，防止开放重定向
                parsed = urlparse(next_page)
                if parsed.netloc or not next_page.startswith('/'):
                    next_page = None
            return redirect(next_page or url_for('main.index'))
        else:
            flash('用户名或密码错误')
    
    return render_template('login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    """登出"""
    logout_user()
    flash('已退出登录')
    return redirect(url_for('auth.login'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """注册（仅管理员可用）"""
    if not current_user.is_authenticated or not current_user.is_admin():
        flash('没有权限')
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        email = request.form.get('email')
        role = request.form.get('role', 'viewer')
        
        # 检查用户名是否已存在
        if User.query.filter_by(username=username).first():
            flash('用户名已存在')
            return redirect(url_for('auth.register'))
        
        # 检查邮箱是否已存在
        if email and User.query.filter_by(email=email).first():
            flash('邮箱已存在')
            return redirect(url_for('auth.register'))
        
        # 创建用户
        user = User(username=username, email=email, role=role)
        user.set_password(password)
        
        db.session.add(user)
        db.session.commit()
        
        flash('用户创建成功')
        return redirect(url_for('auth.manage_users'))
    
    return render_template('register.html')


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """个人资料"""
    if request.method == 'POST':
        email = request.form.get('email')
        new_password = request.form.get('new_password')
        
        if email:
            # 检查邮箱是否已被其他用户使用
            existing = User.query.filter(
                User.email == email,
                User.id != current_user.id
            ).first()
            if existing:
                flash('邮箱已被使用')
            else:
                current_user.email = email
        
        if new_password:
            current_user.set_password(new_password)
        
        db.session.commit()
        flash('资料更新成功')
    
    return render_template('profile.html')


@auth_bp.route('/users')
@login_required
def manage_users():
    """用户管理（仅管理员）"""
    if not current_user.is_admin():
        flash('没有权限')
        return redirect(url_for('main.index'))
    
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('users.html', users=users)


@auth_bp.route('/users/<int:user_id>/toggle', methods=['POST'])
@login_required
def toggle_user(user_id):
    """启用/禁用用户（仅管理员）"""
    if not current_user.is_admin():
        flash('没有权限')
        return redirect(url_for('main.index'))
    
    user = User.query.get_or_404(user_id)
    
    # 不能禁用自己
    if user.id == current_user.id:
        flash('不能禁用自己的账户')
        return redirect(url_for('auth.manage_users'))
    
    user.is_active = not user.is_active
    db.session.commit()
    
    status = '启用' if user.is_active else '禁用'
    flash(f'用户已{status}')
    
    return redirect(url_for('auth.manage_users'))
