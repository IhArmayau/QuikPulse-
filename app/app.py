import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from flask import (
    Flask,
    redirect,
    url_for,
    session,
    render_template,
    request,
    make_response,
    flash,
    jsonify
)
from flask_login import current_user
from flask_session import Session
from flask_migrate import Migrate
from sqlalchemy.exc import InterfaceError, OperationalError
from flask_wtf.csrf import CSRFError

# Extensions and Config
from .extensions import db, login_manager, mail, csrf
from .config import Config

load_dotenv()

# ==========================
# OFFLINE USER STUB
# ==========================
class OfflineUser:
    """Crash-proof offline user stub for Flask-Login."""
    def __init__(self, user_id):
        self.id = int(user_id)
        self.username = session.get("username", f"offline_user_{user_id}")
        self.name = session.get("user_name", self.username)
        self.email = session.get("user_email", "offline@quikflo.app")
        self.is_founder = session.get("is_founder", False)
        self.role = session.get("role", "staff")
        
        self.plan_name = session.get("plan_name", "Starter")
        self.plan_type = session.get("plan_type", "Starter")
        self._sub_active = session.get("subscription_active", False)

        sub_end = session.get("subscription_end")
        if sub_end and isinstance(sub_end, str):
            try:
                self.subscription_end = datetime.fromisoformat(sub_end)
            except (ValueError, TypeError):
                self.subscription_end = None
        else:
            self.subscription_end = None

        self.org_id = session.get("org_id")
        org_name = session.get("org_name")
        if org_name:
            class StubOrg: pass
            self.organization = StubOrg()
            self.organization.name = org_name
        else:
            self.organization = None

        self.branch = None
        self.branch_id = session.get("branch_id")
        self.phone_number = session.get("phone_number", "")

    @property
    def is_authenticated(self): return True
    @property
    def is_active(self): return True
    @property
    def is_anonymous(self): return False
    def get_id(self): return str(self.id)

    @property
    def subscription_active(self):
        # Prevent trial-expired redirect while offline
        return True 

    @property
    def has_active_subscription(self):
        return True

    def as_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "name": self.name,
            "is_founder": self.is_founder,
            "role": self.role,
            "plan_type": self.plan_type,
            "subscription_active": True,
            "org_id": self.org_id,
            "org_name": getattr(self.organization, "name", None) if self.organization else None,
        }

def create_app():
    app = Flask(__name__)

    # ======================================================
    # 1. LOAD CONFIGURATION & RENDER STABILITY
    # ======================================================
    app.config.from_object(Config)
    
    # Fix for pg8000 / Render Connection Drops
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        "pool_pre_ping": True,  # Verifies connection before use
        "pool_recycle": 280,    # Recycle before Render's 300s timeout
        "pool_timeout": 30,
    }

    # ======================================================
    # 2. SESSION MANAGEMENT (Offline-First)
    # ======================================================
    session_dir = app.config.get("SESSION_FILE_DIR") or os.path.join(app.root_path, "flask_session")
    os.makedirs(session_dir, exist_ok=True)
    app.config["SESSION_TYPE"] = "filesystem"
    app.config["SESSION_FILE_DIR"] = session_dir
    Session(app)

    # ======================================================
    # 3. SaaS Asset Paths
    # ======================================================
    app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "static/uploads/signatures")
    app.config["LOGO_FOLDER"] = os.path.join(app.root_path, "static/uploads/logos")
    app.config["INVOICE_FOLDER"] = os.path.join(app.root_path, "static/uploads/invoices")

    # ======================================================
    # 4. INITIALIZE EXTENSIONS
    # ======================================================
    db.init_app(app)
    Migrate(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth_bp.login"
    login_manager.login_message_category = "info"
    login_manager.session_protection = None 
    
    mail.init_app(app)
    csrf.init_app(app)

    # ======================================================
    # 5. USER LOADER (Offline-Safe)
    # ======================================================
    @login_manager.user_loader
    def load_user(user_id):
        from .models import User
        try:
            return db.session.get(User, int(user_id))
        except (InterfaceError, OperationalError, Exception):
            if session.get("_user_id") == str(user_id):
                return OfflineUser(user_id)
            return None

    # ======================================================
    # 6. ERROR HANDLERS & PING
    # ======================================================
    @app.route("/ping")
    def ping():
        """Lightweight endpoint for frontend connectivity checks."""
        return jsonify({"status": "online"}), 200

    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        app.logger.warning(f"CSRF Failure at {request.path}: {e.description}")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
            return make_response({"error": "Security token expired", "next": url_for("auth_bp.login")}, 400)
        flash("Security token refreshed. Please try again.", "warning")
        return redirect(request.referrer or url_for("auth_bp.login"))

    # ======================================================
    # 7. GLOBAL MIDDLEWARE
    # ======================================================
    @app.before_request
    def handle_global_access():
        if current_user.is_authenticated:
            session.permanent = True
            if request.endpoint and "static" in request.endpoint:
                return
            try:
                from .models import SystemConfig
                config = SystemConfig.query.first()
                if config and config.maintenance_mode:
                    if request.endpoint and "auth_bp" not in request.endpoint:
                        is_founder = getattr(current_user, "is_founder", False) or session.get("impersonator_id")
                        if not is_founder:
                            return render_template("errors/maintenance.html"), 503
            except Exception:
                db.session.rollback()

    # ======================================================
    # 8. BLUEPRINTS
    # ======================================================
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
    from .routes.api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(customers_bp, url_prefix="/customers")
    app.register_blueprint(invoices_bp, url_prefix="/invoices")
    app.register_blueprint(deliveries_bp, url_prefix="/deliveries")
    app.register_blueprint(tracking_bp, url_prefix="/tracking")
    app.register_blueprint(inventory_bp, url_prefix="/inventory")
    app.register_blueprint(analytics_bp, url_prefix="/analytics")
    app.register_blueprint(branches_bp, url_prefix="/branches")
    app.register_blueprint(users_bp, url_prefix="/users")
    app.register_blueprint(api_bp)
    csrf.exempt(api_bp)

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("main_bp.dashboard"))
        return redirect(url_for("auth_bp.login"))

    # ======================================================
    # 10. GLOBAL CONTEXT PROCESSOR
    # ======================================================
    @app.context_processor
    def inject_global_vars():
        from .models import SystemConfig
        display_name = "QuikFlo"
        org = None
        sys_config = None
        db_online = True
        try:
            sys_config = SystemConfig.query.first()
            if current_user.is_authenticated:
                if getattr(current_user, "is_founder", False):
                    display_name = "Founder Ops"
                else:
                    org = getattr(current_user, "organization", None)
                    if org:
                        display_name = getattr(org, "name", "QuikFlo")
        except Exception:
            db_online = False
            display_name = f"{session.get('org_name', 'QuikFlo')} (Offline)"
            
        return {
            "now": datetime.now(timezone.utc),
            "app_name": display_name,
            "current_org": org,
            "sys_config": sys_config,
            "is_impersonating": "impersonator_id" in session,
            "maintenance_mode": sys_config.maintenance_mode if sys_config else False,
            "db_online": db_online,
        }

    for folder_key in ["UPLOAD_FOLDER", "LOGO_FOLDER", "INVOICE_FOLDER"]:
        os.makedirs(app.config[folder_key], exist_ok=True)

    return app
