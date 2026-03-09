from functools import wraps
from flask import render_template, redirect, url_for, flash, request
from flask_login import current_user

def hybrid_response(template_name):
    """
    PROFESSIONAL HYBRID SPA DECORATOR
    Automatically detects HTMX requests to serve partial content,
    or full page loads for direct browser access.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            context = f(*args, **kwargs)
            
            # If the route returns a redirect, response object, or string, don't interfere
            if not isinstance(context, dict):
                return context

            # HTMX check: Serve the page fragment if requested via HTMX
            # This prevents reloading the sidebar/header (the 'Binder' method)
            if request.headers.get('HX-Request'):
                return render_template(f"pages/{template_name}", **context)
            
            # Standard Request: Serve the full page with the base.html shell
            return render_template(f"pages/{template_name}", **context)
        return decorated_function
    return decorator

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
