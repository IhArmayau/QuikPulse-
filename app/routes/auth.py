from flask import session, Blueprint, render_template, redirect, url_for, request, flash, current_app, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from flask_mail import Message
from itsdangerous import URLSafeTimedSerializer
from ..models import User, Organization, Plan, db
from ..extensions import mail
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
            if user.organization and not user.organization.is_active:
                flash('Your organization access has been suspended.', 'danger')
                return redirect(url_for('auth_bp.login'))

            if not user.is_verified:
                flash('Account activation required.', 'warning')
                return redirect(url_for('auth_bp.login'))

            # --- THE FIX FOR THE PERSISTENT MESSAGE ---
            # Clear the session BEFORE logging in to wipe old flash messages
            session.clear()

            login_user(user, remember=True)
            session.permanent = True
            log_activity("Authentication Success", target="Terminal Login")
            flash(f'Welcome back, Operator {user.username}.', 'success')

            target_url = next_page if next_page and next_page.startswith('/') else url_for('main_bp.dashboard')

            # Ensure HTMX handles the redirect properly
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

    # 1. Clear Flask-Login
    logout_user()

    # 2. Wipe the session and flash messages
    session.clear()

    # 3. Prepare Redirect
    login_url = url_for('auth_bp.login')
    response = make_response(redirect(login_url))

    # 4. Nuclear Cookie Wipe
    response.set_cookie('session', '', expires=0)
    response.set_cookie('remember_token', '', expires=0)

    # 5. HTMX Full Redirect Header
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
                is_verified=False
            )
            db.session.add(new_user)
            db.session.commit()

            send_verification_email(new_user)
            flash('Protocol initiated. Check terminal for activation.', 'success')
            return redirect(url_for('auth_bp.login'))

        except Exception as e:
            db.session.rollback()
            flash('Initialization failed.', 'danger')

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
    
    msg = Message(
        'Verify Your Quikflo Identity',
        sender=current_app.config['MAIL_DEFAULT_SENDER'],
        recipients=[user.email]
    )
    msg.body = f"Welcome to the network. Activate your access key here: {verify_url}"
    # Optional: msg.html = render_template('emails/verify.html', url=verify_url)
    
    try:
        mail.send(msg)
    except Exception as e:
        print(f"SMTP Error: {str(e)}")
    
    print(f"\nVERIFICATION LINK: {verify_url}\n")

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
            
            msg = Message(
                'Quikflo Password Reset Request',
                sender=current_app.config['MAIL_DEFAULT_SENDER'],
                recipients=[user.email]
            )
            msg.body = f"To reset your access key, visit the following link: {reset_url}"
            
            try:
                mail.send(msg)
            except Exception as e:
                print(f"SMTP Error: {str(e)}")
                
            print(f"RESET: {reset_url}")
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
