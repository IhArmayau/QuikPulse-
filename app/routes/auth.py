from flask import (
    session, Blueprint, render_template, redirect, url_for,
    request, flash, current_app
)
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from flask_mail import Message
from itsdangerous import URLSafeTimedSerializer
from datetime import datetime, timedelta, timezone
import re
from ..models import User, Organization, Plan, db
from ..extensions import mail
from ..utils.logger import log_activity
from sqlalchemy.exc import InterfaceError, OperationalError

auth_bp = Blueprint('auth_bp', __name__)

def generate_slug(text):
    if not text: return ""
    return re.sub(r'[\W_]+', '-', text.lower()).strip('-')

# ---------------------------------------
# OFFLINE USER STUB
# ---------------------------------------
class OfflineUser:
    """Robust user stub for offline session support."""
    def __init__(self, user_id):
        self.id = int(user_id)
        
        # Identity
        self.org_id = session.get("org_id")
        self.username = session.get("username", "offline_user")
        self.name = session.get("user_name", self.username)
        self.email = session.get("user_email", "offline@quikflo.app")
        
        # Permissions & Logic
        self.role = session.get("role", "staff")
        self.is_founder = session.get("is_founder", False)
        self.is_verified = session.get("is_verified", True)
        self.plan_type = session.get("plan_type", "Starter")
        self._sub_active = session.get("subscription_active", False)
        
        # Branch Info
        self.branch_id = session.get("branch_id")
        self.branch = None # Stays None offline
        
        # Subscription date handling
        sub_end = session.get("subscription_end")
        if sub_end and isinstance(sub_end, str):
            try:
                self.subscription_end = datetime.fromisoformat(sub_end)
            except (ValueError, TypeError):
                self.subscription_end = None
        else:
            self.subscription_end = None

        # Organization Stub
        org_name = session.get("org_name")
        if org_name:
            class StubOrg: pass
            self.organization = StubOrg()
            self.organization.name = org_name
        else:
            self.organization = None

    @property
    def is_authenticated(self): return True
    
    @property
    def is_active(self): return True
    
    @property
    def is_anonymous(self): return False
    
    @property
    def subscription_active(self):
        if self.is_founder or self.role == 'founder' or session.get("impersonator_id"):
            return True
        return self._sub_active

    @property
    def has_active_subscription(self):
        return self.subscription_active

    def get_id(self): return str(self.id)

# -------------------------------
# LOGIN
# -------------------------------
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        identity = request.form.get('username', '').strip()
        password = request.form.get('password')

        try:
            user = User.query.filter(
                (db.func.lower(User.username) == identity.lower()) |
                (db.func.lower(User.email) == identity.lower())
            ).first()

            if user and check_password_hash(user.password, password):
                if not user.is_verified:
                    flash('Account activation required. Please check your email.', 'warning')
                    return redirect(url_for('auth_bp.login'))

                session.permanent = True
                login_user(user, remember=True)

                # ---------------------------------------
                # ENHANCED OFFLINE SESSION PAYLOAD
                # ---------------------------------------
                session["_user_id"] = str(user.id)
                session["org_id"] = user.org_id
                session["branch_id"] = getattr(user, "branch_id", None)
                session["username"] = user.username
                session["user_name"] = getattr(user, "name", user.username)
                session["user_email"] = user.email
                session["is_founder"] = getattr(user, "is_founder", False)
                session["role"] = getattr(user, "role", "user")
                session["plan_type"] = getattr(user, "plan_name", "Starter")
                session["subscription_active"] = user.subscription_active
                
                # Date Handling
                sub_end = getattr(user, "subscription_end", None)
                session["subscription_end"] = sub_end.isoformat() if sub_end else None

                org = getattr(user, "organization", None)
                if org:
                    session["org_name"] = org.name
                else:
                    session.pop("org_name", None)

                flash("Logged in successfully", "success")
                return redirect(url_for('main_bp.dashboard'))

            flash('Invalid Identity or Access Key.', 'danger')

        except (InterfaceError, OperationalError):
            # Fallback logic if DB is offline during POST
            if session.get("_user_id"):
                flash("System Offline: session resumed.", "info")
                return redirect(url_for('main_bp.dashboard'))
            flash('System Offline: Unable to verify credentials.', 'warning')

        except Exception as e:
            current_app.logger.error(f"Login Error: {e}")
            flash('Unexpected login error.', 'danger')

    return render_template('pages/login.html')

# -------------------------------
# REGISTER
# -------------------------------
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password')
        business_name = request.form.get('business_name') or f"{username} Logistics"

        try:
            if User.query.filter(db.func.lower(User.username) == username.lower()).first():
                flash('This identity node already exists.', 'danger')
                return redirect(url_for('auth_bp.register'))

            if User.query.filter(db.func.lower(User.email) == email).first():
                flash('This email is already associated with an account.', 'danger')
                return redirect(url_for('auth_bp.register'))

            starter_plan = Plan.query.filter_by(name="Starter").first()
            new_org = Organization(
                name=business_name,
                slug=generate_slug(business_name),
                is_active=True,
                plan_id=starter_plan.id if starter_plan else None,
                plan_type="Starter"
            )
            db.session.add(new_org)
            db.session.flush()

            trial_expiry = datetime.now(timezone.utc) + timedelta(days=15)

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                org_id=new_org.id,
                role="admin",
                is_founder=True,
                subscription_end=trial_expiry,
                is_verified=False
            )
            db.session.add(new_user)
            db.session.commit()

            send_activation_email(new_user)
            flash(f'Protocol initiated. Activation link sent to {email}.', 'info')
            return redirect(url_for('auth_bp.login'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"CRITICAL AUTH ERROR (Register): {e}")
            flash('Database sync error. The grid might be offline.', 'danger')
            return redirect(url_for('auth_bp.register'))

    return render_template('pages/register.html')

# -------------------------------
# EMAIL ACTIVATION
# -------------------------------
def send_activation_email(user):
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    token = s.dumps(user.email, salt='email-confirm-salt')
    verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

    msg = Message('QuikFlo: Account Activation Required', recipients=[user.email])
    msg.html = render_template('emails/verify_email.html', verify_url=verify_url, username=user.username)

    try:
        mail.send(msg)
    except Exception:
        print(f"\n[BACKUP VERIFY LINK]: {verify_url}\n")

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='email-confirm-salt', max_age=3600)
        user = User.query.filter(db.func.lower(User.email) == email.lower()).first_or_404()

        if not user.is_verified:
            user.is_verified = True
            db.session.commit()
            log_activity("Identity Verified", target=f"User: {user.username}")

        flash('Identity verified. Access to the grid granted.', 'success')
        return redirect(url_for('auth_bp.login'))
    except Exception as e:
        current_app.logger.error(f"Verification Error: {e}")
        flash('Activation link invalid, expired, or DB unreachable.', 'danger')
        return redirect(url_for('auth_bp.login'))

# -------------------------------
# LOGOUT
# -------------------------------
@auth_bp.route('/logout')
@login_required
def logout():
    session.clear()
    logout_user()
    flash("Logged out successfully", "info")
    return redirect(url_for('auth_bp.login'))
