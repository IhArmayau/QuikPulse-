from flask import session, Blueprint, render_template, redirect, url_for, request, flash, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer
from ..models import User, Organization, Plan, db
from sqlalchemy import text
from datetime import datetime, timedelta, timezone
import re

auth_bp = Blueprint('auth_bp', __name__)

def generate_slug(text):
    if not text: return ""
    return re.sub(r'[\W_]+', '-', text.lower()).strip('-')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect('/dashboard')
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')
        business_name = request.form.get('business_name') or f"{username} Logistics"
        email = request.form.get('email', f"{username}@quikflo.io").lower().strip()
        if User.query.filter_by(username=username).first():
            flash('This identity node already exists in the grid.', 'danger')
            return redirect(url_for('auth_bp.register'))
        try:
            starter_plan = Plan.query.filter_by(name="Starter").first()
            new_org = Organization(name=business_name, slug=generate_slug(business_name), is_active=True, plan_id=starter_plan.id if starter_plan else None, plan_type="Starter")
            db.session.add(new_org)
            db.session.flush()
            trial_expiry = datetime.now(timezone.utc) + timedelta(days=15)
            new_user = User(username=username, email=email, password=generate_password_hash(password), org_id=new_org.id, role="admin", is_founder=True, subscription_end=trial_expiry, is_verified=True)
            db.session.add(new_user)
            db.session.commit()
            flash(f'Protocol established.', 'success')
            return redirect(url_for('auth_bp.login'))
        except Exception as e:
            db.session.rollback()
            flash('Initialization failed.', 'danger')
    return render_template('pages/register.html')

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect('/dashboard')
    if request.method == 'POST':
        identity = request.form.get('username').strip()
        password = request.form.get('password')
        user = User.query.filter((db.func.lower(User.username) == db.func.lower(identity)) | (db.func.lower(User.email) == db.func.lower(identity))).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            next_page = request.args.get('next')
            return redirect(next_page) if next_page and next_page.startswith('/') else redirect('/dashboard')
        flash('Invalid Credentials.', 'danger')
    return render_template('pages/login.html')

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_password_request():
    return "Offline. Contact HQ."

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_token(token):
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/debug-users')
def debug_users():
    try:
        db.create_all()
        db.session.execute(text("CREATE OR REPLACE FUNCTION strftime(format text, date_time timestamp) RETURNS text AS $$ BEGIN IF format = '%H' THEN RETURN TO_CHAR(date_time, 'HH24'); ELSIF format = '%d' THEN RETURN TO_CHAR(date_time, 'DD'); ELSIF format = '%m' THEN RETURN TO_CHAR(date_time, 'MM'); ELSIF format = '%Y' THEN RETURN TO_CHAR(date_time, 'YYYY'); ELSIF format = '%M' THEN RETURN TO_CHAR(date_time, 'MI'); ELSE RETURN TO_CHAR(date_time, format); END IF; END; $$ LANGUAGE plpgsql;"))
        users = User.query.all()
        for u in users: u.is_verified = True
        db.session.commit()
        return "🛠️ System Fixed! PostgreSQL patched and users activated."
    except Exception as e:
        return f"Error: {str(e)}"
