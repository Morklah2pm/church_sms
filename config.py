import os
from datetime import timedelta

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'church-sms-secret-key-2024'
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(basedir, 'instance', 'church_sms.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # SMS API Configuration (Using Africa's Talking as example - can be changed)
    SMS_API_KEY = os.environ.get('SMS_API_KEY') or 'your-sms-api-key'
    SMS_API_USERNAME = os.environ.get('SMS_API_USERNAME') or 'sandbox'
    SMS_SENDER_ID = os.environ.get('SMS_SENDER_ID') or 'CHURCH'
    
    # Alternative: Twilio Configuration
    TWILIO_ACCOUNT_SID = os.environ.get('TWILIO_ACCOUNT_SID') or 'your-twilio-sid'
    TWILIO_AUTH_TOKEN = os.environ.get('TWILIO_AUTH_TOKEN') or 'your-twilio-token'
    TWILIO_PHONE_NUMBER = os.environ.get('TWILIO_PHONE_NUMBER') or '+1234567890'
    
    # Velstack SMS Configuration
    VELSTACK_API_KEY = os.environ.get('VELSTACK_API_KEY') or ''
    VELSTACK_SENDER_ID = os.environ.get('VELSTACK_SENDER_ID') or 'Velstack'
    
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
