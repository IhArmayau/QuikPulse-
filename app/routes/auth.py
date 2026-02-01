from flask import (
    session, Blueprint, render_template, redirect, url_for,
    request, flash, current_app
)
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from datetime import datetime, timedelta, timezone
import re
from ..models import User, Organization, Plan, db
from sqlalchemy.exc import InterfaceError, OperationalError

auth_bp = Blueprint('auth_bp', __name__)

def generate_slug(text):
    if not text: return ""
    return re.sub(r'[\W_]+', '-', text.lower()).strip('-')

# --- LOGIN (Fixed for Access Key) ---
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))
    
    if request.method == 'POST':
        identity = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        
        try:
            user = User.query.filter(
                (db.func.lower(User.username) == identity.lower()) |
                (db.func.lower(User.email) == identity.lower())
            ).first()

            # Fix: Ensure password check is robust
            if user and check_password_hash(user.password, password):
                session.permanent = True
                login_user(user, remember=True)
                
                # Payload for Offline Support
                session["_user_id"] = str(user.id)
                session["org_id"] = user.org_id
                session["username"] = user.username
                session["org_name"] = user.organization.name if user.organization else "QuikFlo"
                
                flash("Access Granted", "success")
                return redirect(url_for('main_bp.dashboard'))
            
            # If we reach here, password failed
            flash('Invalid Access Key. Check your password.', 'danger')

        except (InterfaceError, OperationalError):
            if session.get("_user_id"):
                return redirect(url_for('main_bp.dashboard'))
            flash("Database Syncing... try again in 10 seconds.", "warning")
        except Exception as e:
            current_app.logger.error(f"Login Error: {e}")
            flash('System Error.', 'danger')

    return render_template('pages/login.html')

# --- REGISTER (Auto-Verify) ---
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password', '').strip()
        
        try:
            # Check if exists
            if User.query.filter(db.func.lower(User.username) == username.lower()).first():
                flash('Identity already exists. Try logging in.', 'warning')
                return redirect(url_for('auth_bp.login'))

            new_org = Organization(name=f"{username} HQ", slug=generate_slug(username))
            db.session.add(new_org)
            db.session.flush()

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                org_id=new_org.id,
                is_founder=True,
                is_verified=True # Bypasses email check
            )
            db.session.add(new_user)
            db.session.commit()
            
            flash('Identity Created. You can now login.', 'success')
            return redirect(url_for('auth_bp.login'))
            
        except Exception as e:
            db.session.rollback()
            flash('Sync Error. Try a different username.', 'danger')

    return render_template('pages/register.html')

# --- PLACEHOLDERS TO PREVENT 500 ERRORS ---
@auth_bp.route('/reset-password')
def reset_request(): return redirect(url_for('auth_bp.login'))
@auth_bp.route('/resend-activation')
def resend_activation(): return redirect(url_for('auth_bp.login'))
@auth_bp.route('/verify-email/<token>')
def verify_email(token): return redirect(url_for('auth_bp.login'))
@auth_bp.route('/logout')
def logout():
    session.clear()
    logout_user()
    return redirect(url_for('auth_bp.login'))
