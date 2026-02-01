from functools import wraps
from flask import render_template, redirect, url_for, flash, session
from flask_login import current_user

def subscription_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # 1. HARDCODED SUPERUSER BYPASS
            username = getattr(current_user, 'username', '').lower()
            if username == 'founder' or session.get('is_founder'):
                return f(*args, **kwargs)

            # 2. SUBSCRIPTION CHECK (With Offline Fallback)
            # Tries object attribute first, then session
            is_active = getattr(current_user, 'subscription_active', None)
            if is_active is None:
                is_active = session.get('subscription_active', False)

            if not is_active:
                flash("Subscription required to access this feature.", "warning")
                # Redirect to billing if online, or dashboard if offline
                return redirect(url_for('main_bp.billing'))
        
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # 1. HARDCODED SUPERUSER BYPASS
            username = getattr(current_user, 'username', '').lower()
            if username == 'founder' or session.get('is_founder'):
                return f(*args, **kwargs)

            # 2. ROLE CHECK
            role = getattr(current_user, 'role', None)
            if role is None:
                role = session.get('role', 'staff')

            if role not in ['admin', 'founder']:
                return render_template('errors/access_revoked.html'), 403
        
        return f(*args, **kwargs)
    return decorated_function

def founder_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            # 1. HARDCODED SUPERUSER BYPASS
            username = getattr(current_user, 'username', '').lower()
            if username == 'founder' or session.get('is_founder'):
                return f(*args, **kwargs)

            # 2. STRICT FOUNDER CHECK
            role = getattr(current_user, 'role', None)
            if role is None:
                role = session.get('role', 'staff')

            if role != 'founder':
                return render_template('errors/access_revoked.html'), 403
                
        return f(*args, **kwargs)
    return decorated_function
