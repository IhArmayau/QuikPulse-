from flask import has_request_context, flash, redirect, url_for
from app.models import Invoice, Delivery, Product, Customer, Branch, User, Organization
from datetime import datetime, timezone

def check_subscription():
    """Checks if the user's organization has an active (unexpired) subscription."""
    from flask_login import current_user
    
    if not current_user.is_authenticated:
        return False

    # 1. Bypass check for Founders - be very explicit here
    role = str(getattr(current_user, 'role', '')).upper()
    is_founder_attr = getattr(current_user, 'is_founder', False)
    
    if role == 'FOUNDER' or is_founder_attr is True:
        return True

    # 2. Check Expiration
    now = datetime.now(timezone.utc)
    sub_end = getattr(current_user, 'subscription_end', None)
    
    # If no date exists or date is in the past, they are EXPIRED
    if sub_end and sub_end.tzinfo is not None: sub_end = sub_end.replace(tzinfo=None)
    if sub_end and sub_end.tzinfo is not None: sub_end = sub_end.replace(tzinfo=None)
    if sub_end and sub_end.tzinfo is not None:
        sub_end = sub_end.replace(tzinfo=None)
    if now and now.tzinfo is not None:
        now = now.replace(tzinfo=None)
    if not sub_end or sub_end < now:
        return False

    return True

def get_usage_stats(org_id, feature_name):
    """Returns usage data for UI progress bars."""
    org = Organization.query.get(org_id)
    if not org:
        return {"current": 0, "limit": 0, "percent": 0}

    reached, current_count, limit = check_usage(org, feature_name)
    percent = (current_count / limit * 100) if limit > 0 and limit < 999999 else 0

    return {
        "current": current_count,
        "limit": limit if limit < 999999 else "∞",
        "percent": min(100, round(percent, 1))
    }

def check_usage(org, feature_name):
    """Unified checker for all SaaS quantity limits."""
    plan = getattr(org, "plan", None)

    config = {
        "invoice_limit": (Invoice, getattr(plan, 'invoice_limit', 100)),
        "invoices_per_month": (Invoice, getattr(plan, 'invoice_limit', 100)),
        "deliveries_per_month": (Delivery, getattr(plan, 'deliveries_per_month', 50)),
        "inventory_products": (Product, getattr(plan, 'inventory_products', 100)),
        "customers": (Customer, getattr(plan, 'customers', 100)),
        "branches": (Branch, getattr(plan, 'max_branches', 1)),
        "users": (User, getattr(plan, 'staff_limit', 2))
    }

    if feature_name not in config:
        return False, 0, 0

    model, limit = config[feature_name]
    if limit >= 999999: return False, 0, 999999

    if feature_name in ["invoice_limit", "invoices_per_month", "deliveries_per_month"]:
        now = datetime.now(timezone.utc)
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        date_col = Invoice.date if "invoice" in feature_name else Delivery.created_at
        current_count = model.query.filter(model.org_id == org.id, date_col >= start_of_month).count()
    elif feature_name == "users":
        current_count = model.query.filter_by(org_id=org.id, is_active=True).count()
    else:
        current_count = model.query.filter_by(org_id=org.id).count()

    return current_count >= limit, current_count, limit

def check_permission(feature_name):
    from flask_login import current_user
    org = getattr(current_user, "organization", None)
    if not org or not org.plan: return False
    allowed = getattr(org.plan, feature_name, False)
    if not allowed and has_request_context():
        display_name = feature_name.replace('_', ' ').title()
        flash(f"✨ {display_name} is a Premium feature.", "info")
    return allowed

def guard_access(feature_name, redirect_to="main_bp.billing"):
    """The master guard that blocks based on BOTH time and quantity."""
    # --- 1. THE TIME GATE (New) ---
    if not check_subscription():
        if has_request_context():
            flash("💳 Subscription Expired. Please renew access.", "danger")
        return redirect(url_for('main_bp.trial_expired')) 

    # --- 2. THE QUANTITY GATE ---
    from flask_login import current_user
    org = getattr(current_user, "organization", None)
    if not org: return False

    if feature_name in ['branding', 'pdf_export']:
        if not check_permission(feature_name): return redirect(url_for(redirect_to))
        return False

    reached, count, limit = check_usage(org, feature_name)
    if reached:
        if has_request_context():
            display_name = feature_name.replace('_', ' ').replace('limit', '').strip().title()
            flash(f"🚀 {display_name} Limit Reached ({limit}). Upgrade to continue!", "warning")
            return redirect(url_for(redirect_to))
        return True
    return False

# Legacy helpers
def check_invoice_limit(org):
    r, _, _ = check_usage(org, "invoice_limit")
    return r
