from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_apscheduler import APScheduler
from flask_wtf.csrf import CSRFProtect
from config import config
import os

# Initialize extensions at module level
db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
scheduler = APScheduler()
csrf = CSRFProtect()

login_manager.login_view = 'auth.login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'info'

def create_app(config_name='default'):
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    # Ensure instance folder exists
    instance_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'instance')
    if not os.path.exists(instance_path):
        os.makedirs(instance_path)
    
    # Ensure upload folder exists
    upload_path = app.config.get('UPLOAD_FOLDER')
    if upload_path and not os.path.exists(upload_path):
        os.makedirs(upload_path)
    
    # Bind extensions to app
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    
    # Initialize scheduler (only if not already running)
    if not scheduler.running:
        scheduler.init_app(app)
        scheduler.start()
    
    # ✅ FIX: Import & register blueprints INSIDE create_app() to prevent circular imports
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.members import members_bp
    from app.routes.events import events_bp
    from app.routes.attendance import attendance_bp
    from app.routes.sms import sms_bp
    from app.routes.birthday import birthday_bp
    from app.routes.finance import finance_bp
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(members_bp, url_prefix='/members')
    app.register_blueprint(events_bp, url_prefix='/events')
    app.register_blueprint(attendance_bp, url_prefix='/attendance')
    app.register_blueprint(sms_bp, url_prefix='/sms')
    app.register_blueprint(birthday_bp, url_prefix='/birthday')
    app.register_blueprint(finance_bp, url_prefix='/finance')
    
    # Create database tables & initialize app components
    with app.app_context():
        db.create_all()
        
        from app.tasks import register_scheduled_tasks
        register_scheduled_tasks(app)
        
        from app.stripe_utils import init_stripe
        init_stripe(app)
        
    return app