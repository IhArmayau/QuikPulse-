from flask import has_request_context, flash, redirect, url_for, request, make_response
from app.models import Invoice, Delivery, Product, Customer, Branch, User, Organization
from datetime import datetime, timezone

def get_usage_stats(org_id, metric_name=None):
    """Returns usage stats for dashboard or specific metrics."""
    org = Organization.query.get(org_id)
    if not org:
        return {"invoices": 0, "invoice_limit": 0, "branches": 0, "branch_limit": 0}

    if metric_name:
        reached, count, limit = check_usage(org, metric_name)
        return {
            "current": count,
            "limit": limit,
            "reached": reached,
            "percent": min(100, round((count / limit * 100), 1)) if limit > 0 else 0
        }

    inv_reached, inv_count, inv_limit = check_usage(org, "invoice_limit")
    br_reached, br_count, br_limit = check_usage(org, "branches")

    return {
        "invoices": inv_count,
        "invoice_limit": inv_limit,
        "branches": br_count,
        "branch_limit": br_limit,
        "inv_percent": min(100, round((inv_count / inv_limit * 100), 1)) if inv_limit > 0 else 0
    }

def check_usage(org, feature_name):
    """Unified checker for all SaaS quantity limits."""
    # Check if org has a plan object or uses direct columns
    plan = getattr(org, "plan", None)
    
    # Configuration Mapping - Falls back to org columns if plan object is missing
    config = {
        "invoice_limit": (Invoice, getattr(plan, 'invoice_limit', getattr(org, 'max_invoices', 100))),
        "invoices_per_month": (Invoice, getattr(plan, 'invoice_limit', getattr(org, 'max_invoices', 100))),
        "deliveries_per_month": (Delivery, getattr(plan, 'deliveries_per_month', 50)),
        "inventory_products": (Product, getattr(plan, 'inventory_products', getattr(org, 'max_products', 100))),
        "customers": (Customer, getattr(plan, 'customers', 100)),
        "branches": (Branch, getattr(plan, 'max_branches', getattr(org, 'max_branches', 1))),
        "users": (User, getattr(plan, 'staff_limit', getattr(org, 'max_staff', 2)))
    }

    if feature_name not in config:
        return False, 0, 0

    model, limit = config[feature_name]

    if limit >= 999999: # Premium/Unlimited
        return False, 0, 999999

    if feature_name in ["invoice_limit", "invoices_per_month", "deliveries_per_month"]:
        now = datetime.now(timezone.utc)
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        date_col = Invoice.date if "invoice" in feature_name else Delivery.created_at
        current_count = model.query.filter(model.org_id == org.id, date_col >= start_of_month).count()
    elif feature_name == "users":
        current_count = model.query.filter_by(org_id=org.id, is_active=True).count()
    else:
        current_count = model.query.filter_by(org_id=org.id).count()

    reached = current_count >= limit
    return reached, current_count, limit

def check_permission(feature_name):
    """Checks for boolean permissions like 'branding'."""
    from flask_login import current_user
    org = getattr(current_user, "organization", None)
    if not org:
        return False
    
    # Check plan object first, then direct org column
    allowed = False
    if org.plan:
        allowed = getattr(org.plan, feature_name, False)
    else:
        # Fallback for direct org column (e.g., has_branding_access)
        col_name = f"has_{feature_name}_access" if not feature_name.startswith('has') else feature_name
        allowed = getattr(org, col_name, False)

    if not allowed and has_request_context():
        display_name = feature_name.replace('_', ' ').title()
        flash(f"✨ {display_name} is a Business/Premium feature. Please upgrade to unlock.", "info")

    return allowed

def guard_access(feature_name, redirect_to="main_bp.dashboard"):
    """
    SaaS Guard: Works as a decorator (@guard_access) 
    OR as a direct function call inside a route.
    """
    from flask_login import current_user

    def perform_check():
        org = getattr(current_user, "organization", None)
        if not org:
            return None
            
        reached, count, limit = check_usage(org, feature_name)
        if reached:
            display_name = feature_name.replace('_', ' ').replace('limit', '').strip().title()
            plan_name = getattr(org.plan, 'name', 'current') 
            flash(f"🚀 Limit Reached: Your {plan_name} plan allows {limit} {display_name}.", "warning")
            target_url = url_for(redirect_to)
            return _handle_redirect(target_url)
        return None

    # This is the "Magic" part:
    # If we are inside a request and calling this manually, check and return the redirect immediately.
    if has_request_context() and not request.endpoint.endswith(feature_name):
        # We check if we're being called inside a function (manual call)
        # by checking if the feature_name is NOT the name of the route.
        # But a safer way is to just let it return the decorator if used with @
        pass 

    def decorator(f):
        from flask import wraps
        @wraps(f)
        def decorated_function(*args, **kwargs):
            result = perform_check()
            if result: # If limit reached, return the redirect
                return result
            return f(*args, **kwargs)
        return decorated_function

    # LOGIC: If called manually like `limit_check = guard_access("...")`, 
    # we return the redirect object immediately.
    if has_request_context():
        # If the first argument is not a function (it's a string), 
        # it means it's being called manually inside the route body.
        return perform_check()

    return decorator

def _handle_redirect(target_url):
    """Internal helper to ensure HTMX performs a full-page redirect."""
    if request.headers.get('HX-Request'):
        response = make_response("", 200)
        response.headers['HX-Redirect'] = target_url
        return response
    return redirect(target_url)

# --- LEGACY COMPATIBILITY HELPERS ---
def check_invoice_limit(org):
    if not org: return False
    reached, _, _ = check_usage(org, "invoice_limit")
    return not reached

def has_feature(feature_name):
    return check_permission(feature_name)
