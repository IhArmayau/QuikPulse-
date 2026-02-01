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

# --- LOGIN ---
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
                # VERIFICATION CHECK REMOVED FOR IMMEDIATE ACCESS
                session.permanent = True
                login_user(user, remember=True)
                
                # Payload for Offline Support
                session["_user_id"] = str(user.id)
                session["org_id"] = user.org_id
                session["username"] = user.username
                session["user_name"] = getattr(user, "name", user.username)
                session["is_founder"] = getattr(user, "is_founder", False)
                session["role"] = getattr(user, "role", "user")
                
                org = getattr(user, "organization", None)
                if org:
                    session["org_name"] = org.name
                
                flash("Logged in successfully", "success")
                return redirect(url_for('main_bp.dashboard'))
            
            flash('Invalid Identity or Access Key.', 'danger')
        except (InterfaceError, OperationalError):
            if session.get("_user_id"):
                flash("System Offline: Session resumed.", "info")
                return redirect(url_for('main_bp.dashboard'))
            flash("System Offline: Database unreachable.", "warning")
        except Exception as e:
            current_app.logger.error(f"Login Error: {e}")
            flash('System Error. Please try again.', 'danger')

    return render_template('pages/login.html')

# --- REGISTER ---
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password')
        business_name = request.form.get('business_name') or f"{username} HQ"
        
        try:
            # Check if exists
            if User.query.filter(db.func.lower(User.username) == username.lower()).first():
                flash('Username already taken.', 'danger')
                return redirect(url_for('auth_bp.register'))

            # Create Org & User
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

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                org_id=new_org.id,
                role="admin",
                is_founder=True,
                is_verified=True, # AUTO-VERIFIED FOR INSTANT ACCESS
                subscription_end=datetime.now(timezone.utc) + timedelta(days=15)
            )
            db.session.add(new_user)
            db.session.commit()
            
            flash('Account created! You can now login.', 'success')
            return redirect(url_for('auth_bp.login'))
            
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Registration Error: {e}")
            flash('Error creating account. Database might be syncing.', 'danger')

    return render_template('pages/register.html')

# --- SUPPORTING ROUTES ---

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_request():
    flash("Reset protocol currently offline.", "info")
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/resend-activation', methods=['GET', 'POST'])
def resend_activation():
    flash("Activation protocol bypassed.", "info")
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    flash('Identity verified.', 'success')
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/logout')
@login_required
def logout():
    session.clear()
    logout_user()
    flash("Logged out successfully", "info")
    return redirect(url_for('auth_bp.login'))
