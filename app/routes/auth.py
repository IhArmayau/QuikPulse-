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
    # Add a short random suffix to ensure slug uniqueness in SaaS context
    return f"{slug}-{secrets.token_hex(3)}"

# ==========================
# AUTHENTICATION CORE
# ==========================

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET' and current_user.is_authenticated:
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

            login_user(user, remember=True)
            session.permanent = True

            log_activity("Authentication Success", target="Terminal Login")
            flash(f'Welcome back, Operator {user.username}.', 'success')

            target_url = next_page if next_page and next_page.startswith('/') else url_for('main_bp.dashboard')
            response = make_response(redirect(target_url))
            response.headers['HX-Redirect'] = target_url
            return response

        flash('Invalid Identity or Access Key.', 'danger')

    return render_template('pages/login.html', next=next_page)

@auth_bp.route('/logout')
@login_required
def logout():
    log_activity("Session Offline", target="Logout")
    flash('Operator session offline. Command Center locked.', 'success')

    logout_user()
    session.clear()

    response = make_response(redirect(url_for('auth_bp.login')))
    response.set_cookie('session', '', expires=0)
    response.set_cookie('remember_token', '', expires=0)

    response.headers['HX-Redirect'] = url_for('auth_bp.login')
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'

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
        city = request.form.get('city', 'Kano').strip()

        # 1. Check if Username exists (Case-insensitive)
        if User.query.filter(func.lower(User.username) == username.lower()).first():
            flash('This identity node already exists in the grid.', 'danger')
            return redirect(url_for('auth_bp.register'))

        # 2. Check if Email exists (Case-insensitive)
        if User.query.filter(func.lower(User.email) == email.lower()).first():
            flash('This email is already associated with an account.', 'danger')
            return redirect(url_for('auth_bp.register'))

        # 3. Check if Organization Name exists (THE FIX)
        existing_org = Organization.query.filter(func.lower(Organization.name) == business_name.lower()).first()
        if existing_org:
            flash(f'The business name "{business_name}" is already registered. Please choose another.', 'danger')
            return redirect(url_for('auth_bp.register'))

        try:
            starter_plan = Plan.query.filter_by(name="Starter").first()
            
            # Create Organization
            new_org = Organization(
                name=business_name,
                slug=generate_slug(business_name),
                is_active=True,
                plan_id=starter_plan.id if starter_plan else None,
                plan_type="Starter",
                city=city
            )
            db.session.add(new_org)
            db.session.flush() # Secure org.id for the user object

            # Create User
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

            send_verification_email(new_user)
            flash(f'Protocol initiated. Activation link sent to {email}.', 'info')

            return redirect(url_for('auth_bp.login'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"CRITICAL AUTH ERROR: {e}")
            flash('Initialization failed. Database integrity error.', 'danger')

    return render_template('pages/register.html')

def send_verification_email(user):
    """Helper to dispatch verification emails."""
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    token = s.dumps(user.email, salt='email-confirm-salt')
    verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

    msg = Message('QuikFlo: Account Activation Required', recipients=[user.email])
    msg.html = render_template('emails/verify_email.html', verify_url=verify_url, username=user.username)

    try:
        mail.send(msg)
        return True
    except Exception as e:
        current_app.logger.error(f"MAIL ERROR: {e}")
        return False

@auth_bp.route('/resend-activation', methods=['GET', 'POST'])
def resend_activation():
    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        user = User.query.filter(db.func.lower(User.email) == email).first()

        if user and not user.is_verified:
            send_verification_email(user)
            flash(f'A new activation link has been dispatched to {email}.', 'success')
        elif user and user.is_verified:
            flash('This account is already active. Please login.', 'info')
        else:
            flash('If that account exists and is unverified, a link has been sent.', 'info')

        return redirect(url_for('auth_bp.login'))

    return render_template('pages/resend_activation.html')

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='email-confirm-salt', max_age=3600)
    except:
        flash('The activation link is invalid or has expired.', 'danger')
        return redirect(url_for('auth_bp.login'))

    user = User.query.filter(func.lower(User.email) == email.lower()).first_or_404()

    if user.is_verified:
        flash('Account already activated. Please login.', 'info')
    else:
        user.is_verified = True
        db.session.commit()
        log_activity("Identity Verified", target=f"User: {user.username}")
        flash('Identity verified. Access to the grid granted.', 'success')

    return redirect(url_for('auth_bp.login'))

# ==========================
# PASSWORD RECOVERY
# ==========================

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_request():
    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        user = User.query.filter(db.func.lower(User.email) == email).first()
        if user:
            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = s.dumps(user.email, salt='password-reset-salt')
            reset_url = url_for('auth_bp.reset_token', token=token, _external=True)

            msg = Message('QuikFlo: Security Override Protocol', recipients=[user.email])
            msg.body = f'To reset your QuikFlo access key, visit: {reset_url}'
            try:
                mail.send(msg)
                flash('Recovery instructions dispatched.', 'success')
            except Exception as e:
                current_app.logger.error(f"MAIL ERROR: {e}")
                flash('Mail delivery failed.', 'warning')
        else:
            flash('No account found with that email address.', 'danger')
        return redirect(url_for('auth_bp.login'))

    return render_template('pages/reset_request.html')

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_token(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='password-reset-salt', max_age=3600)
    except:
        flash('Security token expired or invalid.', 'danger')
        return redirect(url_for('auth_bp.reset_request'))

    if request.method == 'POST':
        user = User.query.filter(func.lower(User.email) == email.lower()).first()
        if user:
            user.password = generate_password_hash(request.form.get('password'))
            db.session.commit()
            log_activity("Security Key Reset", target=f"User: {user.username}")
            flash('Access Key updated successfully.', 'success')
            return redirect(url_for('auth_bp.login'))

    return render_template('pages/reset_token.html')
