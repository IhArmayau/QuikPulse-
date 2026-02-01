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
                if not user.is_verified:
                    flash('Account activation required.', 'warning')
                    return redirect(url_for('auth_bp.login'))
                
                session.permanent = True
                login_user(user, remember=True)
                
                # Payload for Offline Support
                session["_user_id"] = str(user.id)
                session["org_id"] = user.org_id
                session["username"] = user.username
                session["org_name"] = user.organization.name if user.organization else "QuikFlo"
                
                flash("Logged in successfully", "success")
                return redirect(url_for('main_bp.dashboard'))
            
            flash('Invalid Identity or Access Key.', 'danger')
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
        # ... (Your existing registration logic)
        flash('Registration protocol initiated.', 'info')
        return redirect(url_for('auth_bp.login'))
    return render_template('pages/register.html')

# --- MISSING ROUTES (Added to fix 500 error) ---

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_request():
    flash("Password reset protocol is currently offline.", "info")
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/resend-activation', methods=['GET', 'POST'])
def resend_activation():
    flash("Activation resend protocol is currently offline.", "info")
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    # ... (Your existing verification logic)
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/logout')
@login_required
def logout():
    session.clear()
    logout_user()
    flash("Logged out successfully", "info")
    return redirect(url_for('auth_bp.login'))
