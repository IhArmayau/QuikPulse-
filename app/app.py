import os
from datetime import datetime, timezone
from dotenv import load_dotenv

from flask import (
    Flask, redirect, url_for, session, render_template,
    request, make_response, flash, jsonify, send_from_directory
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
    """
    Enables the app to function visually even when the DB is unreachable.
    Prevents total UI failure during offline/DB outage scenarios.
    """

    def __init__(self, user_id):
        self.id = int(user_id)
        self.username = session.get("username", f"user_{user_id}")
        self.name = session.get("user_name", self.username)
        self.email = session.get("user_email", "offline@quikflo.app")
        self.is_founder = session.get("is_founder", False)
        self.role = session.get("role", "staff")
        self.org_id = session.get("org_id")

        org_name = session.get("org_name")
        if org_name:
            class StubOrg:
                pass

            self.organization = StubOrg()
            self.organization.name = org_name
        else:
            self.organization = None

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    @property
    def subscription_active(self):
        return True

    @property
    def has_active_subscription(self):
        return True


# ==========================
# APP FACTORY
# ==========================
def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # ==========================
    # 1. ROOT SERVICE WORKER ROUTE
    # ==========================
    @app.route("/sw.js")
    def serve_sw():
        """
        Serves the Service Worker from the root with broad permissions.
        Required for Android + full-domain scope interception.
        """
        response = make_response(send_from_directory(app.root_path, "sw.js"))
        response.headers["Content-Type"] = "application/javascript"

        # Allows SW to intercept requests for the entire domain
        response.headers["Service-Worker-Allowed"] = "/"

        # Prevent caching outdated SW versions
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

    # ==========================
    # 2. OFFLINE SHELL ROUTE
    # ==========================
    @app.route("/offline-shell")
    def offline_shell():
        """
        Minimal UI shown when the user is completely offline.
        Used by the Service Worker fallback.
        """
        return render_template("offline.html")

    # ==========================
    # 3. DATABASE PROTOCOL REPAIR
    # ==========================
    db_url = os.getenv("DATABASE_URL")
    if db_url:
        # Render sometimes provides postgres:// instead of postgresql://
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql://", 1)

        app.config["SQLALCHEMY_DATABASE_URI"] = db_url

    # Safe engine reconnect handling
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_timeout": 30,
    }

    # ==========================
    # 4. SESSION MANAGEMENT
    # ==========================
    session_dir = app.config.get("SESSION_FILE_DIR") or os.path.join(
        app.root_path, "flask_session"
    )
    os.makedirs(session_dir, exist_ok=True)

    app.config["SESSION_TYPE"] = "filesystem"
    app.config["SESSION_FILE_DIR"] = session_dir

    Session(app)

    # ==========================
    # 5. ASSET PATHS
    # ==========================
    for folder in ["UPLOAD_FOLDER", "LOGO_FOLDER", "INVOICE_FOLDER"]:
        path = os.path.join(
            app.root_path,
            f"static/uploads/{folder.split('_')[0].lower()}s"
        )
        app.config[folder] = path
        os.makedirs(path, exist_ok=True)

    # ==========================
    # 6. INITIALIZE EXTENSIONS
    # ==========================
    db.init_app(app)
    Migrate(app, db)

    login_manager.init_app(app)
    login_manager.login_view = "auth_bp.login"
    login_manager.login_message_category = "info"

    mail.init_app(app)
    csrf.init_app(app)

    # ==========================
    # 7. USER LOADER (OFFLINE AWARE)
    # ==========================
    @login_manager.user_loader
    def load_user(user_id):
        """
        Loads user normally when DB is reachable.
        Falls back to OfflineUser stub when DB is down.
        """
        from .models import User

        try:
            return db.session.get(User, int(user_id))

        except (InterfaceError, OperationalError, Exception):
            # If DB is unreachable, use session fallback
            if session.get("_user_id") == str(user_id):
                return OfflineUser(user_id)

            return None

    # ==========================
    # 8. ERROR HANDLERS
    # ==========================
    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        """
        Prevents CSRF expiry from breaking HTMX/AJAX actions.
        """
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
            return make_response(
                jsonify({
                    "error": "Security token expired",
                    "next": url_for("auth_bp.login")
                }),
                400
            )

        flash("Security token refreshed. Please try again.", "warning")
        return redirect(request.referrer or url_for("auth_bp.login"))

    # ==========================
    # 9. BLUEPRINTS
    # ==========================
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

    # ==========================
    # 10. ROOT INDEX ROUTE
    # ==========================
    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("main_bp.dashboard"))
        return redirect(url_for("auth_bp.login"))

    # ==========================
    # 11. CONTEXT PROCESSOR
    # ==========================
    @app.context_processor
    def inject_global_vars():
        return {
            "now": datetime.now(timezone.utc),
            "app_name": "QuikFlo"
        }

    # ==========================
    # 12. SAFE DATABASE INIT (FIXED)
    # ==========================
    """
    🚨 IMPORTANT FIX:

    db.create_all() must NOT run automatically on Render production,
    because PostgreSQL may not be ready during startup, causing:

    - ERR_FAILED
    - Render crash/restart loops
    - Dashboard unreachable

    Use migrations instead (flask db upgrade).
    """

    if app.config.get("ENV") == "development":
        try:
            with app.app_context():
                db.create_all()
        except Exception as e:
            print("⚠️ Development DB init failed:", e)

    return app
