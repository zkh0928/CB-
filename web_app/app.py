# -*- coding: utf-8 -*-
"""
Flask主应用
"""
import os
from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge
from .config import config


def create_app(config_name='default'):
    """应用工厂函数"""
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    # 确保上传目录存在
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])
    
    # 初始化扩展
    from .extensions import db, login_manager, cache
    db.init_app(app)
    login_manager.init_app(app)
    cache.init_app(app)
    
    # 注册蓝图
    from .routes.main import main_bp
    from .routes.upload import upload_bp
    from .routes.report import report_bp
    from .routes.analysis import analysis_bp
    from .routes.auth import auth_bp
    
    app.register_blueprint(main_bp)
    app.register_blueprint(upload_bp, url_prefix='/api/upload')
    app.register_blueprint(report_bp, url_prefix='/api/report')
    app.register_blueprint(analysis_bp, url_prefix='/api/analysis')
    app.register_blueprint(auth_bp, url_prefix='/auth')

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(_error):
        total_mb = app.config.get('UPLOAD_MAX_CONTENT_MB', 128)
        single_mb = app.config.get('UPLOAD_SINGLE_FILE_MB', 32)
        batch_max_files = app.config.get('UPLOAD_BATCH_MAX_FILES', 50)
        message = (
            f'上传失败：请求大小超过限制。当前限制：'
            f'单文件<={single_mb}MB，单次最多{batch_max_files}个文件，总大小<={total_mb}MB。'
        )
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'error': message}), 413
        return message, 413
    
    # 创建数据库表
    with app.app_context():
        db.create_all()
        
        # 创建默认管理员用户
        from .models.user import User
        if User.query.filter_by(username='admin').first() is None:
            admin = User(username='admin', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
    
    return app


# 创建应用实例
if __name__ == '__main__':
    app = create_app(os.getenv('FLASK_ENV', 'development'))
    app.run(debug=True, host='0.0.0.0', port=5000)
