from flask import session, Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify
from flask_login import login_required, current_user
from itsdangerous import URLSafeTimedSerializer
from flask_mail import Message
from app.models import db, User, Branch, ActivityLog
from app.extensions import mail
from werkzeug.security import generate_password_hash
from app.utils.usage_guard import guard_access
from app.utils.logger import log_activity
import uuid

# Blueprint definition
users_bp = Blueprint('users_bp', __name__, url_prefix='/users')

@users_bp.route("/")
@login_required
def list_users():
    """Renders the personnel management console with activity audit logs."""
    if current_user.role != 'admin':
        flash("Access Denied: Administrative privileges required.", "danger")
        return redirect(url_for('main_bp.dashboard'))

    # Fetch all active users for this organization (Multi-tenant isolation)
    staff = User.query.filter_by(org_id=current_user.org_id, is_active=True).all()
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()

    # Fetch latest 10 activities for this organization
    activity_logs = ActivityLog.query.filter_by(org_id=current_user.org_id)\
                                      .order_by(ActivityLog.created_at.desc())\
                                      .limit(10).all()

    return render_template("pages/users.html", 
                           staff=staff, 
                           branches=branches, 
                           activity_logs=activity_logs)

@users_bp.route("/add", methods=['POST'])
@login_required
def add_user():
    """Onboards new personnel and dispatches activation protocols."""
    # 1. Check SaaS plan limits (Users per Organization)
    limit_check = guard_access("users", redirect_to="users_bp.list_users")
    if limit_check:
        return limit_check

    # 2. Extract and Sanitize Data
    email = request.form.get('email', '').strip().lower()
    username = request.form.get('username', '').strip()
    name = request.form.get('name', '').strip()
    password = request.form.get('password')
    role = request.form.get('role', 'staff').lower()
    branch_val = request.form.get('branch_id')
    
    # Handle optional branch assignment
    branch_id = int(branch_val) if branch_val and branch_val not in ["None", ""] else None

    # 3. Validation: Prevent duplicate active accounts
    if User.query.filter_by(email=email, is_active=True).first():
        flash("Email already associated with an active account.", "warning")
        return redirect(url_for('users_bp.list_users'))

    try:
        # Create user inheriting organization's subscription status
        new_user = User(
            username=username,
            name=name,
            email=email,
            password=generate_password_hash(password),
            role=role,
            org_id=current_user.org_id,
            branch_id=branch_id,
            is_active=True,
            is_verified=False,
            # Link staff subscription to the founder's plan expiry
            subscription_end=current_user.subscription_end 
        )
        db.session.add(new_user)
        db.session.commit()

        # LOG AUDIT ACTIVITY
        log_activity("Personnel Onboarded", target=f"Staff: {username}")

        # 4. Generate confirmation token for email verification
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        token = s.dumps(new_user.email, salt='email-confirm-salt')
        verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

        # 5. Dispatch Activation Email
        msg = Message('QuikFlo: Staff Onboarding Protocol', 
                      recipients=[new_user.email],
                      sender=current_app.config.get('MAIL_DEFAULT_SENDER'))
        
        msg.html = render_template('emails/welcome_staff.html',
                                    name=name,
                                    org_name=current_user.organization.name,
                                    username=username,
                                    verify_url=verify_url)
        try:
            mail.send(msg)
            flash(f"Staff '{name}' onboarded successfully. Activation email dispatched.", "success")
        except Exception as mail_err:
            current_app.logger.error(f"MAIL DISPATCH ERROR for {email}: {mail_err}")
            # Fallback for local development or SMTP failure
            print(f"\n[BACKUP ACTIVATION LINK FOR {name}]: {verify_url}\n")
            flash(f"User created, but activation email failed. Manual verification required.", "warning")

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"CRITICAL ONBOARDING ERROR: {e}")
        flash(f"System Error: {str(e)}", "danger")

    # Handle both AJAX (Alpine.js) and Standard Form requests
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or \
       request.headers.get('HX-Request') == 'true':
        return jsonify({"status": "success", "message": "Staff authorized."})

    return redirect(url_for('users_bp.list_users'))

@users_bp.route("/delete/<int:id>", methods=['POST'])
@login_required
def delete_user(id):
    """Soft-deletes personnel to maintain referential integrity in POS logs."""
    user = User.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    
    if user.id == current_user.id:
        flash("You cannot revoke your own administrative access.", "danger")
        return redirect(url_for('users_bp.list_users'))

    old_username = user.username

    # Anonymize data to release the email/username for future use while keeping history
    suffix = uuid.uuid4().hex[:4]
    user.email = f"old_{suffix}_{user.email}"
    user.username = f"old_{suffix}_{user.username}"
    user.is_active = False

    try:
        db.session.commit()
        # LOG AUDIT ACTIVITY
        log_activity("Access Revoked", target=f"User: {old_username}")
        flash(f"Personnel access for {old_username} revoked.", "info")
    except Exception as e:
        db.session.rollback()
        flash("Error processing revocation.", "danger")

    return redirect(url_for('users_bp.list_users'))

@users_bp.route("/logs/clear", methods=['POST'])
@login_required
def clear_logs():
    """Wipe audit history for the organization's logs."""
    if current_user.role != 'admin':
        flash("Unauthorized action.", "danger")
        return redirect(url_for('users_bp.list_users'))

    try:
        ActivityLog.query.filter_by(org_id=current_user.org_id).delete()
        db.session.commit()

        # Log the purge itself as the first fresh entry in the new log
        log_activity("Audit Log Purged", target="System History")
        flash("Activity history cleared successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error clearing logs: {str(e)}", "danger")

    return redirect(url_for('users_bp.list_users'))
