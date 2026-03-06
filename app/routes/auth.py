from flask import session, Blueprint, render_template, redirect, url_for, request, flash, current_app, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer
from ..models import User, Organization, Plan, db
# Removed flask_mail as we use the Brevo API helper
from ..utils.logger import log_activity
from datetime import datetime, timedelta, timezone
from sqlalchemy import func
import re
import secrets

auth_bp = Blueprint('auth_bp', __name__)

def generate_slug(text):
    """Generate URL-friendly slug from text."""
    if not text:
        return ""
    slug = re.sub(r'[\W_]+', '-', text.lower()).strip('-')
    return f"{slug}-{secrets.token_hex(3)}"

# ==========================
# AUTHENTICATION CORE
# ==========================

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    next_page = request.args.get('next') or request.form.get('next')

    if request.method == 'POST':
        identity = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter(
            (db.func.lower(User.username) == db.func.lower(identity)) | 
            (db.func.lower(User.email) == db.func.lower(identity))
        ).first()

        if user and check_password_hash(user.password, password):
            # --- THE ACCESS GUARD ---
            if user.organization:
                # 1. Manual Suspension Check
                if not user.organization.is_active:
                    flash('Your organization access has been suspended.', 'danger')
                    return redirect(url_for('auth_bp.login'))

            # 2. Subscription & Trial Check
            # Founders are exempted from the automated trial lockout
            if not user.is_founder:
                now = datetime.now(timezone.utc)
                
                # We check the explicit subscription_end column
                if user.subscription_end:
                    sub_end = user.subscription_end
                    if sub_end.tzinfo is None:
                        sub_end = sub_end.replace(tzinfo=timezone.utc)
                    
                    if now > sub_end:
                        flash('Your 15-day trial or subscription has ended. Please contact support.', 'warning')
                        return redirect(url_for('auth_bp.login'))
                else:
                    # Fallback for old users without a subscription_end date
                    created_date = user.created_at or now
                    if created_date.tzinfo is None:
                        created_date = created_date.replace(tzinfo=timezone.utc)
                    
                    if now > (created_date + timedelta(days=15)):
                        flash('Your 15-day trial period has ended.', 'warning')
                        return redirect(url_for('auth_bp.login'))

            if not user.is_verified:
                flash('Account activation required.', 'warning')
                return redirect(url_for('auth_bp.login'))

            session.clear()
            login_user(user, remember=True)
            session.permanent = True
            log_activity("Authentication Success", target="Terminal Login")
            flash(f'Welcome back, Operator {user.username}.', 'success')

            target_url = next_page if next_page and next_page.startswith('/') else url_for('main_bp.dashboard')

            if request.headers.get('HX-Request'):
                response = make_response("", 204)
                response.headers['HX-Redirect'] = target_url
                return response

            return redirect(target_url)

        flash('Invalid Identity or Access Key.', 'danger')

    return render_template('pages/login.html', next=next_page)

@auth_bp.route('/logout')
@login_required
def logout():
    log_activity("Session Offline", target="Logout")
    logout_user()
    session.clear()
    login_url = url_for('auth_bp.login')
    response = make_response(redirect(login_url))
    response.set_cookie('session', '', expires=0)
    response.set_cookie('remember_token', '', expires=0)
    response.headers['HX-Redirect'] = login_url
    flash('Operator session offline. Command Center locked.', 'success')
    return response

# ==========================
# REGISTRATION & VERIFICATION
# ==========================

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password')
        business_name = request.form.get('business_name', '').strip() or f"{username} Logistics"

        if User.query.filter(func.lower(User.username) == username.lower()).first():
            flash('This identity node already exists.', 'danger')
            return redirect(url_for('auth_bp.register'))

        try:
            starter_plan = Plan.query.filter_by(name="Starter").first()
            now = datetime.now(timezone.utc)

            new_org = Organization(
                name=business_name,
                slug=generate_slug(business_name),
                is_active=True,
                plan_id=starter_plan.id if starter_plan else None,
                plan_type="Starter",
                created_at=now
            )
            db.session.add(new_org)
            db.session.flush()

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                org_id=new_org.id,
                role="admin",
                is_founder=False,
                is_verified=False,
                # STAMP THE 15-DAY TRIAL HERE
                subscription_end=now + timedelta(days=15),
                plan_name="Starter"
            )
            db.session.add(new_user)
            db.session.commit()

            send_verification_email(new_user)
            flash('Protocol initiated. Check terminal (email) for activation.', 'success')
            return redirect(url_for('auth_bp.login'))

        except Exception as e:
            db.session.rollback()
            flash(f'Initialization failed: {str(e)}', 'danger')

    return render_template('pages/register.html')

@auth_bp.route('/resend-activation', methods=['GET', 'POST'])
def resend_activation():
    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        user = User.query.filter(func.lower(User.email) == email).first()
        if user and not user.is_verified:
            send_verification_email(user)
            flash('New activation link dispatched.', 'success')
        else:
            flash('Account active or not found.', 'info')
        return redirect(url_for('auth_bp.login'))
    return render_template('pages/resend_activation.html')

def send_verification_email(user):
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    token = s.dumps(user.email, salt='email-confirm-salt')
    verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

    subject = "Verify Your Quikflo Identity"
    body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; padding: 20px; border: 1px solid #ddd; border-radius: 10px;">
            <h2 style="color: #e91e63;">Welcome to the Network</h2>
            <p>Your 15-day free trial has been initiated. Activate your account below:</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{verify_url}" style="background:#e91e63; color:white; padding:15px 25px; text-decoration:none; border-radius:5px; font-weight: bold;">ACTIVATE ACCESS KEY</a>
            </div>
        </div>
    """

    current_app.send_email(user.email, subject, body)
    print(f"\n[DEBUG] VERIFICATION LINK: {verify_url}\n")

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='email-confirm-salt', max_age=3600)
    except:
        flash('Link expired.', 'danger')
        return redirect(url_for('auth_bp.login'))

    user = User.query.filter(func.lower(User.email) == email.lower()).first_or_404()
    user.is_verified = True
    db.session.commit()
    flash('Identity verified. Grid access granted.', 'success')
    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_request():
    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        user = User.query.filter(func.lower(User.email) == email).first()
        if user:
            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = s.dumps(user.email, salt='password-reset-salt')
            reset_url = url_for('auth_bp.reset_token', token=token, _external=True)

            subject = "Quikflo Password Reset Request"
            body = f"To reset your access key, visit the following link: <a href='{reset_url}'>{reset_url}</a>"

            current_app.send_email(user.email, subject, body)
            flash('Recovery instructions sent.', 'success')
        else:
            flash('If that account exists, instructions have been sent.', 'info')
        return redirect(url_for('auth_bp.login'))
    return render_template('pages/reset_request.html')

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_token(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='password-reset-salt', max_age=3600)
    except:
        flash('Invalid token.', 'danger')
        return redirect(url_for('auth_bp.reset_request'))

    if request.method == 'POST':
        user = User.query.filter(func.lower(User.email) == email.lower()).first()
        if user:
            user.password = generate_password_hash(request.form.get('password'))
            db.session.commit()
            flash('Access Key updated.', 'success')
            return redirect(url_for('auth_bp.login'))
    return render_template('pages/reset_token.html')
