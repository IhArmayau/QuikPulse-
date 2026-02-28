import os
from flask import Flask, redirect, url_for, session, render_template, request, make_response
from flask_login import current_user, login_user
from flask_session import Session
from flask_migrate import Migrate
from rq import Queue
import redis
import cloudinary
from app.extensions import db, login_manager, mail
from app.config import Config

migrate = Migrate()

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # --- CLOUDINARY CONFIGURATION ---
    cloudinary.config(
        cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME'),
        api_key=os.getenv('CLOUDINARY_API_KEY'),
        api_secret=os.getenv('CLOUDINARY_API_SECRET'),
        secure=True
    )

    # 1. SESSION MANAGEMENT
    if app.config.get('SESSION_TYPE') == 'redis':
        print("✅ Redis session storage active.")
        app.task_queue = Queue('quikflo-tasks', connection=app.config['SESSION_REDIS'])
    else:
        print("📡 Redis unavailable: Using local filesystem for sessions.")
        app.task_queue = None
        os.makedirs(app.config.get('SESSION_FILE_DIR', os.path.join(app.root_path, 'flask_session')), exist_ok=True)

    Session(app)

    # 2. Paths & Folders
    app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static/uploads/signatures')
    app.config['LOGO_FOLDER'] = os.path.join(app.root_path, 'static/uploads/logos')
    app.config['INVOICE_FOLDER'] = os.path.join(app.root_path, 'static/uploads/invoices')
    app.config['PRODUCT_FOLDER'] = os.path.join(app.root_path, 'static/uploads/products')

    # 3. Initialize Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    mail.init_app(app)

    login_manager.login_view = 'auth_bp.login'
    login_manager.login_message_category = 'info'

    @login_manager.user_loader
    def load_user(user_id):
        from app.models import User
        # Wrapping user load in try/except for offline stability
        try:
            return User.query.get(int(user_id))
        except:
            return None

    # ===================== ERROR HANDLERS =====================
    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(410)
    def gone_error(error):
        return make_response("Access Expired: This session has ended.", 410)

    # 4. Global Middleware
    @app.before_request
    def handle_global_access():
        if session.get('impersonator_id') and current_user.is_authenticated:
            current_user.is_active = True
            current_user.is_verified = True
            if current_user.organization:
                current_user.organization.is_active = True

        # Maintenance Mode Check with Offline Resilience
        try:
            from app.models import SystemConfig
            config = SystemConfig.query.first()
            if config and config.maintenance_mode:
                if request.endpoint and 'static' not in request.endpoint and 'auth_bp' not in request.endpoint:
                    is_founder = current_user.is_authenticated and (
                        getattr(current_user, 'is_founder', False) or session.get('impersonator_id')
                    )
                    if not is_founder:
                        return render_template('errors/maintenance.html'), 503
        except Exception:
            # If DB is unreachable (Offline), we bypass the maintenance check
            pass

    # 5. Register Blueprints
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
    from app.routes.storefront import storefront_bp
    from app.routes.webhooks import webhook_bp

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
    app.register_blueprint(storefront_bp)
    app.register_blueprint(webhook_bp, url_prefix='/webhooks')

    # --- INFRASTRUCTURE ROUTES ---
    @app.route('/health')
    def health_check():
        """Lightweight endpoint for Render keep-alive pinger"""
        return {"status": "online", "service": "quikflo-saas"}, 200

    @app.route('/')
    def index():
        if current_user.is_authenticated:
            return redirect(url_for('main_bp.dashboard'))
        return redirect(url_for('auth_bp.login'))

    # 6. Global Context Processor
    @app.context_processor
    def inject_global_vars():
        from datetime import datetime, timezone
        from app.models import SystemConfig, Invoice
        display_name = "QuikFlo"
        org = None
        pending_store_orders = 0
        sys_config = None

        try:
            sys_config = SystemConfig.query.first()
            if current_user.is_authenticated:
                if getattr(current_user, 'is_founder', False):
                    display_name = "Founder Ops"
                else:
                    org = getattr(current_user, 'organization', None)
                    if org:
                        display_name = org.name
                        pending_store_orders = Invoice.query.filter_by(
                            org_id=org.id,
                            source='storefront',
                            status='pending'
                        ).count()
        except Exception:
            # Silently handle offline state in UI
            pass

        return {
            'now': datetime.now(timezone.utc),
            'app_name': display_name,
            'current_org': org,
            'sys_config': sys_config,
            'is_impersonating': 'impersonator_id' in session,
            'maintenance_mode': sys_config.maintenance_mode if sys_config else False,
            'pending_store_orders': pending_store_orders,
            # Production: Inject Paystack Public Key for frontend use
            'paystack_public_key': app.config.get('PAYSTACK_PUBLIC_KEY')
        }

    # 7. Infrastructure Auto-Check
    with app.app_context():
        try:
            db.create_all()
        except:
            print("⚠️ Database connection failed. Running in offline-friendly mode.")

        for folder_key in ['UPLOAD_FOLDER', 'LOGO_FOLDER', 'INVOICE_FOLDER', 'PRODUCT_FOLDER']:
            os.makedirs(app.config[folder_key], exist_ok=True)

    return app
