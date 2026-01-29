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
    if current_user.role != 'admin':
        flash("Access Denied.", "danger")
        return redirect(url_for('main_bp.dashboard'))
    
    # Fetch all active users for this organization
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
    # 1. Check plan limits
    limit_check = guard_access("users", redirect_to="users_bp.list_users")
    if limit_check: 
        return limit_check

    # 2. Extract data
    email = request.form.get('email').strip().lower()
    username = request.form.get('username').strip()
    name = request.form.get('name')
    password = request.form.get('password')
    role = request.form.get('role', 'staff').lower()
    branch_val = request.form.get('branch_id')
    branch_id = branch_val if branch_val not in ["None", ""] else None

    # 3. Validation
    if User.query.filter_by(email=email, is_active=True).first():
        flash("Email already in use.", "warning")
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
            subscription_end=current_user.subscription_end
        )
        db.session.add(new_user)
        db.session.commit()

        # LOG ACTIVITY
        log_activity("Personnel Onboarded", target=f"Staff: {username}")

        # 4. Generate confirmation token
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        token = s.dumps(new_user.email, salt='email-confirm-salt')
        verify_url = url_for('auth_bp.verify_email', token=token, _external=True)

        # 5. Dispatch Email
        msg = Message('QuikFlo: Staff Onboarding Protocol', recipients=[new_user.email])
        msg.html = render_template('emails/welcome_staff.html', 
                                   name=name, 
                                   org_name=current_user.organization.name, 
                                   username=username, 
                                   verify_url=verify_url)
        try:
            mail.send(msg)
            flash(f"Staff {name} onboarded. Activation email dispatched.", "success")
        except Exception as mail_err:
            current_app.logger.error(f"MAIL DISPATCH ERROR: {mail_err}")
            print(f"\n[BACKUP LINK FOR {name}]: {verify_url}\n")
            flash(f"User created, but activation email failed. Check terminal.", "warning")

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"CRITICAL ONBOARDING ERROR: {e}")
        flash(f"Error: {str(e)}", "danger")

    # Handle both AJAX and Standard Form requests
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({"status": "success", "message": "Staff authorized."})
        
    return redirect(url_for('users_bp.list_users'))

@users_bp.route("/delete/<int:id>", methods=['POST'])
@login_required
def delete_user(id):
    user = User.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    old_username = user.username

    # Soft delete strategy to maintain referential integrity in logs/sales
    suffix = uuid.uuid4().hex[:4]
    user.email = f"old_{suffix}_{user.email}"
    user.username = f"old_{suffix}_{user.username}"
    user.is_active = False

    db.session.commit()

    # LOG ACTIVITY
    log_activity("Access Revoked", target=f"User: {old_username}")
    flash(f"Personnel access revoked.", "info")
    return redirect(url_for('users_bp.list_users'))

@users_bp.route("/logs/clear", methods=['POST'])
@login_required
def clear_logs():
    """Wipe audit history for the organization"""
    if current_user.role != 'admin':
        flash("Unauthorized action.", "danger")
        return redirect(url_for('users_bp.list_users'))

    try:
        ActivityLog.query.filter_by(org_id=current_user.org_id).delete()
        db.session.commit()

        # Log the purge itself as the first fresh entry
        log_activity("Audit Log Purged", target="System History")
        flash("Activity history cleared successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error clearing logs: {str(e)}", "danger")

    return redirect(url_for('users_bp.list_users'))
