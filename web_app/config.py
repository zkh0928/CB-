# -*- coding: utf-8 -*-
"""
配置文件
"""
import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(__file__)
load_dotenv(os.path.join(BASE_DIR, '.env'))


class Config:
    """基础配置"""
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    # 数据库配置
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///finance.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = False  # 打印SQL语句，开发时可设为True
    
    # 文件上传配置
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    UPLOAD_MAX_CONTENT_MB = max(1, int(os.getenv('UPLOAD_MAX_CONTENT_MB', '128')))
    UPLOAD_SINGLE_FILE_MB = max(1, int(os.getenv('UPLOAD_SINGLE_FILE_MB', '32')))
    UPLOAD_BATCH_MAX_FILES = max(1, int(os.getenv('UPLOAD_BATCH_MAX_FILES', '50')))
    MAX_CONTENT_LENGTH = UPLOAD_MAX_CONTENT_MB * 1024 * 1024
    ALLOWED_EXTENSIONS = {'csv', 'xlsx', 'xls'}
    
    # LLM配置
    ZHIPU_API_KEY = os.getenv('ZHIPU_API_KEY')
    
    # 缓存配置
    CACHE_TYPE = 'simple'
    CACHE_DEFAULT_TIMEOUT = 300
    
    # 分页配置
    ITEMS_PER_PAGE = 20


class DevelopmentConfig(Config):
    """开发环境配置"""
    DEBUG = True
    SQLALCHEMY_ECHO = True


class ProductionConfig(Config):
    """生产环境配置"""
    DEBUG = False
    SQLALCHEMY_ECHO = False


class TestingConfig(Config):
    """测试环境配置"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///test_finance.db'


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}
