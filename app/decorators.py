from functools import wraps
from flask import render_template, redirect, url_for, flash
from flask_login import current_user

def subscription_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # PROFESSIONAL BYPASS: Hardcoded Superuser
            if current_user.username.lower() == 'founder':
                return f(*args, **kwargs)
            
            if not current_user.subscription_active:
                flash("Subscription required.", "error")
                return redirect(url_for('main_bp.billing'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # PROFESSIONAL BYPASS
            if current_user.username.lower() == 'founder':
                return f(*args, **kwargs)
            
            if current_user.role not in ['admin', 'founder']:
                return render_template('errors/access_revoked.html'), 403
        return f(*args, **kwargs)
    return decorated_function

def founder_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # PROFESSIONAL BYPASS
            if current_user.username.lower() == 'founder':
                return f(*args, **kwargs)
            
            if current_user.role != 'founder':
                return render_template('errors/access_revoked.html'), 403
        return f(*args, **kwargs)
    return decorated_function
