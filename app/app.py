import os
import redis
from dotenv import load_dotenv
from flask import Flask, redirect, url_for, session, render_template, request, make_response
from flask_login import current_user, login_user
from flask_session import Session
from flask_migrate import Migrate
from rq import Queue
from .extensions import db, login_manager, mail
from .config import Config

load_dotenv()

def create_app():
    app = Flask(__name__)

    # 1. LOAD CONFIGURATION
    app.config.from_object(Config)

    # 2. REDIS & SESSION MANAGEMENT
    try:
        # Use the REDIS_URL from Config (handles Render's secure rediss:// automatically)
        redis_conn = redis.from_url(app.config['REDIS_URL'], ssl_cert_reqs=None)
        app.task_queue = Queue('quikflo-tasks', connection=redis_conn)
        app.config['SESSION_TYPE'] = 'redis'
        app.config['SESSION_REDIS'] = redis_conn
    except Exception as e:
        print(f"📡 Redis not available, using local filesystem for sessions. Error: {e}")
        app.task_queue = None
        app.config['SESSION_TYPE'] = 'filesystem'

    Session(app)

    # SaaS Asset Paths
    app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static/uploads/signatures')
    app.config['LOGO_FOLDER'] = os.path.join(app.root_path, 'static/uploads/logos')
    app.config['INVOICE_FOLDER'] = os.path.join(app.root_path, 'static/uploads/invoices')

    # 3. Initialize Extensions
    db.init_app(app)
    Migrate(app, db)
    login_manager.init_app(app)
    mail.init_app(app)
    login_manager.login_view = 'auth_bp.login'

    @login_manager.user_loader
    def load_user(user_id):
        from .models import User
        return User.query.get(int(user_id))

    # ===================== ERROR HANDLERS =====================
    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(410)
    def gone_error(error):
        return make_response("Access Expired: This session has ended.", 410)

    # 4. Global Middleware (Maintenance & Impersonation)
    @app.before_request
    def handle_global_access():
        if session.get('impersonator_id') and current_user.is_authenticated:
            # Ensure impersonated user is treated as active
            current_user.is_active = True
            current_user.is_verified = True
            if current_user.organization:
                current_user.organization.is_active = True

        # Maintenance Mode Check
        from .models import SystemConfig
        # Wrap in try-except to prevent crash if tables aren't created yet
        try:
            config = SystemConfig.query.first()
            if config and config.maintenance_mode:
                if request.endpoint and 'static' not in request.endpoint and 'auth_bp' not in request.endpoint:
                    is_founder = current_user.is_authenticated and (
                        getattr(current_user, 'is_founder', False) or session.get('impersonator_id')
                    )
                    if not is_founder:
                        return render_template('errors/maintenance.html'), 503
        except Exception:
            pass 

    # 5. Register Blueprints
    from .routes.auth import auth_bp
    from .routes.main import main_bp
    from .routes.admin import admin_bp
    from .routes.customers import customers_bp
    from .routes.invoices import invoices_bp
    from .routes.deliveries import deliveries_bp
    from .routes.tracking import tracking_bp
    from .routes.inventory import inventory_bp
    from .routes.analytics import analytics_bp
    from .routes.branches import branches_bp
    from .routes.users import users_bp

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

    # 6. Global Context Processor
    @app.context_processor
    def inject_global_vars():
        from datetime import datetime, timezone
        from .models import SystemConfig
        
        display_name = "QuikFlo"
        org = None
        
        try:
            sys_config = SystemConfig.query.first()
        except Exception:
            sys_config = None

        if current_user.is_authenticated:
            if getattr(current_user, 'is_founder', False):
                display_name = "Founder Ops"
            else:
                org = getattr(current_user, 'organization', None)
                if org:
                    display_name = org.name

        return {
            'now': datetime.now(timezone.utc),
            'app_name': display_name,
            'current_org': org,
            'sys_config': sys_config,
            'is_impersonating': 'impersonator_id' in session,
            'maintenance_mode': sys_config.maintenance_mode if sys_config else False
        }

    # 7. Infrastructure Check (Directories Only)
    # db.create_all() removed; handled by seed.py during deployment
    for folder_key in ['UPLOAD_FOLDER', 'LOGO_FOLDER', 'INVOICE_FOLDER']:
        os.makedirs(app.config[folder_key], exist_ok=True)

    return app
