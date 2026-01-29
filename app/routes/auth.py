from flask import session, Blueprint, render_template, redirect, url_for, request, flash, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from flask_mail import Message
from itsdangerous import URLSafeTimedSerializer
# Relative imports to stay inside the package
from ..models import User, Organization, Plan, db
from ..extensions import mail
from ..utils.logger import log_activity
from datetime import datetime, timedelta, timezone
import re

auth_bp = Blueprint('auth_bp', __name__)

def generate_slug(text):
    if not text: return ""
    # Ensure URL friendly slug
    slug = re.sub(r'[\W_]+', '-', text.lower()).strip('-')
    return slug

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password')
        business_name = request.form.get('business_name') or f"{username} Logistics"

        # Production-grade check: Case-insensitive username and email check
        if User.query.filter(db.func.lower(User.username) == username.lower()).first():
            flash('This identity node already exists in the grid.', 'danger')
            return redirect(url_for('auth_bp.register'))

        if User.query.filter(db.func.lower(User.email) == email).first():
            flash('This email is already associated with an account.', 'danger')
            return redirect(url_for('auth_bp.register'))

        try:
            # Ensure the Starter plan exists before proceeding
            starter_plan = Plan.query.filter_by(name="Starter").first()
            
            new_org = Organization(
                name=business_name,
                slug=generate_slug(business_name),
                is_active=True,
                plan_id=starter_plan.id if starter_plan else None,
                plan_type="Starter"
            )
            db.session.add(new_org)
            db.session.flush() # Secure the organization ID for the user

            trial_expiry = datetime.now(timezone.utc) + timedelta(days=15)

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                org_id=new_org.id,
                role="admin",
                is_founder=False, # Standard users are not founders by default
                subscription_end=trial_expiry,
                is_verified=False
            )
            db.session.add(new_user)
            db.session.commit()

            # --- ACTIVATION PROTOCOL ---
            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = s.dumps(new_user.email, salt='email-confirm-salt')
            verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

            msg = Message('QuikFlo: Account Activation Required', recipients=[new_user.email])
            msg.html = render_template('emails/verify_email.html', verify_url=verify_url, username=username)

            try:
                mail.send(msg)
                flash(f'Protocol initiated. Activation link sent to {email}.', 'info')
            except Exception as e:
                current_app.logger.error(f"MAIL ERROR: {e}")
                # Log the link so the founder can provide it manually if mail server is down
                print(f"\n[BACKUP VERIFY LINK]: {verify_url}\n")
                flash('Account created, but activation email failed. Contact support.', 'warning')

            return redirect(url_for('auth_bp.login'))

        except Exception as e:
            db.session.rollback() # CRITICAL: Prevents "Identity Exists" on retry after failure
            current_app.logger.error(f"CRITICAL AUTH ERROR: {e}")
            flash('Initialization failed. Database synchronization error.', 'danger')

    return render_template('pages/register.html')

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    try:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        email = s.loads(token, salt='email-confirm-salt', max_age=3600)
    except:
        flash('The activation link is invalid or has expired.', 'danger')
        return redirect(url_for('auth_bp.login'))

    user = User.query.filter(db.func.lower(User.email) == email.lower()).first_or_404()
    
    if user.is_verified:
        flash('Account already activated. Please login.', 'info')
    else:
        user.is_verified = True
        db.session.commit()
        log_activity("Identity Verified", target=f"User: {user.username}")
        flash('Identity verified. Access to the grid granted.', 'success')

    return redirect(url_for('auth_bp.login'))

@auth_bp.route('/resend-activation', methods=['GET', 'POST'])
def resend_activation():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        user = User.query.filter(db.func.lower(User.email) == email).first()

        if user:
            if user.is_verified:
                flash('Identity already verified. Please login.', 'info')
                return redirect(url_for('auth_bp.login'))

            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = s.dumps(user.email, salt='email-confirm-salt')
            verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

            msg = Message('QuikFlo: New Activation Protocol', recipients=[user.email])
            msg.html = render_template('emails/verify_email.html', verify_url=verify_url, username=user.username)

            try:
                mail.send(msg)
                log_activity("Activation Resent", target=f"User: {user.username}")
                flash('A new activation link has been dispatched.', 'success')
            except Exception as e:
                current_app.logger.error(f"MAIL ERROR: {e}")
                print(f"\n[BACKUP VERIFY LINK]: {verify_url}\n")
                flash('Dispatch failed. Check system logs.', 'danger')
        else:
            flash('If an unverified account exists, a new link has been sent.', 'info')

        return redirect(url_for('auth_bp.login'))
    
    return render_template('pages/resend_activation.html')

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))

    if request.method == 'POST':
        identity = request.form.get('username', '').strip()
        password = request.form.get('password')

        user = User.query.filter(
            (db.func.lower(User.username) == identity.lower()) |
            (db.func.lower(User.email) == identity.lower())
        ).first()

        if user and check_password_hash(user.password, password):
            if user.organization and not user.organization.is_active:
                flash('Your organization access has been suspended.', 'danger')
                return redirect(url_for('auth_bp.login'))

            if not user.is_verified:
                flash('Account activation required. Please check your email.', 'warning')
                return redirect(url_for('auth_bp.login'))

            login_user(user)
            log_activity("Authentication Success", target="Terminal Login")

            next_page = request.args.get('next')
            flash(f'Welcome back, Operator {user.username}.', 'success')
            return redirect(next_page) if next_page and next_page.startswith('/') else redirect(url_for('main_bp.dashboard'))

        log_activity("Authentication Failed", target=f"Attempt: {identity}")
        flash('Invalid Identity or Access Key.', 'danger')

    return render_template('pages/login.html')

@auth_bp.route('/logout')
@login_required
def logout():
    log_activity("Session Terminated", target="Logout")
    logout_user()
    flash('Session terminated.', 'info')
    return redirect(url_for('auth_bp.login'))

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
                flash('Recovery instructions dispatched to your email.', 'success')
            except Exception as e:
                current_app.logger.error(f"MAIL ERROR: {e}")
                print(f"\n[BACKUP RESET LINK]: {reset_url}\n")
                flash('Mail delivery failed. Link printed to terminal.', 'warning')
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
        user = User.query.filter(db.func.lower(User.email) == email.lower()).first()
        if user:
            user.password = generate_password_hash(request.form.get('password'))
            db.session.commit()
            log_activity("Security Key Reset", target=f"User: {user.username}")
            flash('Access Key updated successfully.', 'success')
            return redirect(url_for('auth_bp.login'))
            
    return render_template('pages/reset_token.html')
