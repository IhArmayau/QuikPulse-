from flask import has_request_context, flash, redirect, url_for, request, make_response
from app.models import Invoice, Delivery, Product, Customer, Branch, User, Organization
from datetime import datetime, timezone

def get_usage_stats(org_id, metric_name=None):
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
    plan = getattr(org, "plan", None)
    
    # Logic to fetch from Plan model first, then fallback to Org columns
    config = {
        "invoice_limit": (Invoice, getattr(plan, 'invoice_limit', getattr(org, 'max_invoices', 100))),
        "invoices_per_month": (Invoice, getattr(plan, 'invoice_limit', getattr(org, 'max_invoices', 100))),
        "deliveries_per_month": (Delivery, getattr(plan, 'deliveries_per_month', getattr(org, 'deliveries_per_month', 50))),
        "inventory_products": (Product, getattr(plan, 'inventory_products', getattr(org, 'max_products', 100))),
        "customers": (Customer, getattr(plan, 'customers', 100)),
        "branches": (Branch, getattr(plan, 'max_branches', getattr(org, 'max_branches', 1))),
        "users": (User, getattr(plan, 'staff_limit', getattr(org, 'max_staff', 2)))
    }
    
    if feature_name not in config:
        return False, 0, 0
        
    model, limit = config[feature_name]
    
    # FIX: Increased threshold to 10M so 99,999 doesn't show as Unlimited
    if limit >= 10000000: 
        return False, 0, 10000000

    # Monthly Reset Logic for Invoices and Deliveries
    if feature_name in ["invoice_limit", "invoices_per_month", "deliveries_per_month"]:
        now = datetime.now(timezone.utc)
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        # Determine the correct date column to filter by
        if "invoice" in feature_name:
            date_col = Invoice.date
        else:
            # Matches Delivery.created_at as per your model
            date_col = Delivery.created_at
            
        current_count = model.query.filter(model.org_id == org.id, date_col >= start_of_month).count()
        
    elif feature_name == "users":
        current_count = model.query.filter_by(org_id=org.id, is_active=True).count()
    else:
        current_count = model.query.filter_by(org_id=org.id).count()

    return current_count >= limit, current_count, limit

def check_permission(feature_name):
    """Checks for boolean permissions (like branding) SILENTLY."""
    from flask_login import current_user
    org = getattr(current_user, "organization", None)
    if not org:
        return False

    allowed = False
    if org.plan:
        allowed = getattr(org.plan, feature_name, False)
    else:
        col_name = f"has_{feature_name}_access" if not feature_name.startswith('has') else feature_name
        allowed = getattr(org, col_name, False)

    return allowed

def guard_access(feature_name, redirect_to="main_bp.dashboard"):
    from flask_login import current_user
    def perform_check():
        org = getattr(current_user, "organization", None)
        if not org: return None
        reached, count, limit = check_usage(org, feature_name)
        if reached:
            display_name = feature_name.replace('_', ' ').replace('limit', '').strip().title()
            flash(f"🚀 Limit Reached: Your plan allows {limit} {display_name}.", "warning")
            return _handle_redirect(url_for(redirect_to))
        return None

    if has_request_context(): return perform_check()
    
    def decorator(f):
        from flask import wraps
        @wraps(f)
        def decorated_function(*args, **kwargs):
            result = perform_check()
            return result if result else f(*args, **kwargs)
        return decorated_function
    return decorator

def _handle_redirect(target_url):
    if request.headers.get('HX-Request'):
        response = make_response("", 200)
        response.headers['HX-Redirect'] = target_url
        return response
    return redirect(target_url)

def check_invoice_limit(org):
    if not org: return False
    reached, _, _ = check_usage(org, "invoice_limit")
    return reached

def has_feature(feature_name):
    return check_permission(feature_name)
