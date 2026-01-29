import os
import redis
import cloudinary
import cloudinary.uploader
from dotenv import load_dotenv
from flask import Flask, redirect, url_for, session, render_template, request, make_response
from flask_login import current_user, login_user
from flask_session import Session
from flask_migrate import Migrate
from flask_compress import Compress
from rq import Queue
from sqlalchemy import exc
from app.extensions import db, login_manager, mail
from app.config import Config

# Force reload of .env and override any existing system variables
load_dotenv(override=True)

def create_app():
    app = Flask(__name__)

    # 1. LOAD CONFIGURATION
    app.config.from_object(Config)

    # --- DATABASE FALLBACK LOGIC ---
    # Detect if we can use PostgreSQL, otherwise switch to SQLite for local/Termux
    original_db_url = os.getenv('DATABASE_URL', '')
    
    # Handle the 'postgres://' vs 'postgresql://' fix for modern SQLAlchemy
    if original_db_url.startswith("postgres://"):
        original_db_url = original_db_url.replace("postgres://", "postgresql://", 1)

    try:
        import psycopg2
        if not original_db_url:
            raise ImportError("DATABASE_URL not set")
        app.config['SQLALCHEMY_DATABASE_URI'] = original_db_url
    except (ImportError, Exception):
        # Fallback to SQLite if psycopg2 is missing or no DB URL is provided
        sqlite_path = os.path.join(app.root_path, 'quikflo.db')
        app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{sqlite_path}'
        print(f"⚠️  PostgreSQL driver/URL not found. Using local SQLite: {sqlite_path}")

    # 2. SPEED OPTIMIZATION (CDN-LIKE COMPRESSION)
    Compress(app)

    # 3. CLOUDINARY INITIALIZATION
    cloudinary.config(
        cloudinary_url=os.getenv('CLOUDINARY_URL'),
        secure=True
    )

    # 4. REDIS & SESSION MANAGEMENT
    try:
        redis_conn = redis.from_url(
            app.config['REDIS_URL'],
            socket_timeout=5,
            retry_on_timeout=True
        )
        redis_conn.ping()
        app.task_queue = Queue('quikflo-tasks', connection=redis_conn)
        app.config['SESSION_TYPE'] = 'redis'
        app.config['SESSION_REDIS'] = redis_conn
    except Exception as e:
        print(f"📡 Redis connection failed: {e}. Falling back to filesystem sessions.")
        app.task_queue = None
        app.config['SESSION_TYPE'] = 'filesystem'

    Session(app)

    # SaaS Asset Paths
    app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static/uploads/signatures')
    app.config['LOGO_FOLDER'] = os.path.join(app.root_path, 'static/uploads/logos')
    app.config['INVOICE_FOLDER'] = os.path.join(app.root_path, 'static/uploads/invoices')

    # 5. Initialize Extensions
    db.init_app(app)
    Migrate(app, db)
    login_manager.init_app(app)
    mail.init_app(app)
    login_manager.login_view = 'auth_bp.login'

    @login_manager.user_loader
    def load_user(user_id):
        from app.models import User
        try:
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    # --- PRODUCTION DATABASE FIX ---
    @app.teardown_appcontext
    def shutdown_session(exception=None):
        db.session.remove()

    # ERROR HANDLERS
    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(410)
    def gone_error(error):
        return make_response("Access Expired: This session has ended.", 410)

    # 6. Global Middleware
    @app.before_request
    def handle_global_access():
        if session.get('impersonator_id') and current_user.is_authenticated:
            current_user.is_active = True
            current_user.is_verified = True
            if current_user.organization:
                current_user.organization.is_active = True

        from app.models import SystemConfig
        try:
            config = SystemConfig.query.first()
            if config and config.maintenance_mode:
                if request.endpoint and 'static' not in request.endpoint and 'auth_bp' not in request.endpoint:
                    is_founder = current_user.is_authenticated and (
                        getattr(current_user, 'is_founder', False) or session.get('impersonator_id')
                    )
                    if not is_founder:
                        return render_template('errors/maintenance.html'), 503
        except (exc.SQLAlchemyError, Exception):
            pass

    # 7. Register Blueprints
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.admin import admin_bp
    from app.routes.customers import customers_bp
    from app.routes.invoices import invoices_bp
    from app.routes.deliveries import deliveries_bp
    from app.routes.tracking import tracking_bp
    from app.routes.inventory import inventory_bp
    from app.routes.analytics import analytics_bp
    from app.routes.branches import branches_bp
    from app.routes.users import users_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(customers_bp, url_prefix='/customers')
    app.register_blueprint(invoices_bp, url_prefix='/invoices')
    app.register_blueprint(deliveries_bp, url_prefix='/deliveries')
    app.register_blueprint(tracking_bp)
    app.register_blueprint(inventory_bp, url_prefix='/inventory')
    app.register_blueprint(analytics_bp, url_prefix='/analytics')
    app.register_blueprint(branches_bp, url_prefix='/branches')
    app.register_blueprint(users_bp, url_prefix='/users')

    @app.route('/')
    def index():
        if current_user.is_authenticated:
            return redirect(url_for('main_bp.dashboard'))
        return redirect(url_for('auth_bp.login'))

    # 8. Global Context Processor
    @app.context_processor
    def inject_global_vars():
        from datetime import datetime, timezone
        from app.models import SystemConfig

        display_name = "QuikFlo Pulse"
        org = None
        sys_config = None

        try:
            sys_config = SystemConfig.query.first()
            if current_user.is_authenticated:
                if getattr(current_user, 'is_founder', False):
                    display_name = "QuikFlo Pulse Ops"
                else:
                    org = getattr(current_user, 'organization', None)
                    if org:
                        display_name = org.name
        except (exc.SQLAlchemyError, Exception):
            pass

        return {
            'now': datetime.now(timezone.utc),
            'app_name': display_name,
            'current_org': org,
            'sys_config': sys_config,
            'is_impersonating': 'impersonator_id' in session,
            'maintenance_mode': sys_config.maintenance_mode if sys_config else False
        }

    # 9. Infrastructure Auto-Check
    with app.app_context():
        db.create_all()
        for folder_key in ['UPLOAD_FOLDER', 'LOGO_FOLDER', 'INVOICE_FOLDER']:
            os.makedirs(app.config[folder_key], exist_ok=True)

    return app
