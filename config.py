import os
from datetime import timedelta

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'church-sms-secret-key-2024'
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(basedir, 'instance', 'church_sms.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Velstack SMS Configuration (ONLY PROVIDER)
    VELSTACK_API_KEY = os.environ.get('VELSTACK_API_KEY') or 'sk_live_NLivjrgZNpuo1gjySSaPAXrEBhzeDzB9BycFSQVv'
    VELSTACK_SENDER_ID = os.environ.get('VELSTACK_SENDER_ID') or 'RRC'
    
    # Stripe Configuration
    STRIPE_SECRET_KEY = os.environ.get('STRIPE_SECRET_KEY') or ''
    STRIPE_PUBLISHABLE_KEY = os.environ.get('STRIPE_PUBLISHABLE_KEY') or ''
    STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET') or ''
    
    # Base URL for Stripe redirects
    BASE_URL = os.environ.get('BASE_URL') or 'http://127.0.0.1:5000'
    
    # Scheduler Configuration
    SCHEDULER_API_ENABLED = True
    
    # Upload Configuration
    UPLOAD_FOLDER = os.path.join(basedir, 'static', 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
