from sqlalchemy import extract, func
import csv
import os
from io import StringIO
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import (
    session, Blueprint, render_template, redirect, url_for, flash,
    abort, request, send_file, make_response, jsonify, current_app
)
from flask_login import login_required, current_user, login_user
from app.models import (
    db, User, Milestone, Invoice, Plan, Organization,
    DeviceSyncLog, Transaction, SystemConfig, SubscriptionRequest, Broadcast
)

admin_bp = Blueprint('admin_bp', __name__)

# --- UTILITY FOR AJAX/HTMX DETECTION ---
def is_ajax():
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest' or \
           request.headers.get('HX-Request') == 'true'

# --- ACCESS CONTROL ---
def founder_required(f):
    """Ensures only the platform founder or an active impersonator can access admin routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        is_founder = getattr(current_user, 'is_founder', False)
        is_impersonating = session.get('impersonator_id') is not None
        if not current_user.is_authenticated or not (is_founder or is_impersonating):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

def get_sys_config():
    """Retrieves or initializes global system configuration."""
    config = SystemConfig.query.first()
    if not config:
        config = SystemConfig(maintenance_mode=False)
        db.session.add(config)
        db.session.commit()
    return config

# --- DASHBOARD & ANALYTICS ---
@admin_bp.route('/founder/dashboard')
@login_required
@founder_required
def founder_dashboard():
    """Quikflo Command Center: High-level SaaS telemetry and business management."""
    now = datetime.now(timezone.utc)
    search_query = request.args.get('q', '')

    # Ensure Core SaaS Plans Exist in Database
    required_plans = {
        'Starter': {'price': 100, 'inv': 100, 'staff': 2, 'prod': 100},
        'Business': {'price': 6500, 'inv': 1000, 'staff': 10, 'prod': 1000},
        'Premium': {'price': 12000, 'inv': 99999, 'staff': 50, 'prod': 99999}
    }
    for name, data in required_plans.items():
        p = Plan.query.filter_by(name=name).first()
        if not p:
            new_p = Plan(
                name=name,
                price=data['price'],
                invoice_limit=data['inv'],
                staff_limit=data['staff'],
                inventory_products=data['prod']
            )
            db.session.add(new_p)
    db.session.commit()

    # --- REVENUE ANALYTICS ---
    last_30_days = now - timedelta(days=30)
    total_mrr = db.session.query(func.sum(Transaction.amount))\
        .filter(Transaction.status == 'success', Transaction.created_at >= last_30_days).scalar() or 0

    all_success_txs = Transaction.query.filter_by(status='success').all()
    total_gross = 0
    total_fees = 0

    for tx in all_success_txs:
        total_gross += tx.amount
        # Nigerian Gateway Fee Logic: 1.5% + N100 for transactions over N2500
        fee = tx.amount * 0.015
        if tx.amount >= 2500:
            fee += 100
        total_fees += fee

    net_revenue = total_gross - total_fees

    # --- USER & BUSINESS SEGMENTATION ---
    total_users = User.query.filter_by(is_founder=False).count()
    new_users_24h = User.query.filter(User.is_founder == False, User.created_at >= (now - timedelta(hours=24))).count()

    query = User.query.filter(User.is_founder == False)
    if search_query:
        query = query.outerjoin(Organization).filter(
            (User.name.ilike(f'%{search_query}%')) |
            (User.email.ilike(f'%{search_query}%')) |
            (Organization.name.ilike(f'%{search_query}%'))
        )
    businesses = query.order_by(User.id.desc()).all()

    plan_stats = []
    counts = db.session.query(User.plan_name, func.count(User.id))\
        .filter(User.is_founder == False).group_by(User.plan_name).all()

    for name, count in counts:
        plan_stats.append({
            'plan_name': name or "Starter",
            'count': count,
            'percentage': (count / total_users * 100) if total_users > 0 else 0
        })

    # --- ACTIVITY HEATMAP ---
    hourly_activity = []
    for h in range(24):
        count = Invoice.query.filter(extract('hour', Invoice.date) == h).count()
        color = "bg-indigo-600" if count > 50 else "bg-indigo-400" if count > 20 else "bg-indigo-200" if count > 0 else "bg-slate-50"
        hourly_activity.append({"time": f"{h}:00", "count": count, "color_class": color})

    # --- COMPLIANCE QUEUE ---
    pending_compliance = Organization.query.filter(
        Organization.rc_number != None,
        Organization.is_verified == False
    ).all()

    return render_template(
        'admin/founder_dashboard.html',
        businesses=businesses,
        total_users=total_users,
        new_users_24h=new_users_24h,
        requests=SubscriptionRequest.query.filter_by(status='Pending').all(),
        plans=Plan.query.order_by(Plan.price.asc()).all(),
        total_mrr=total_mrr,
        net_revenue=net_revenue,
        plan_stats=plan_stats,
        hourly_activity=hourly_activity,
        search_query=search_query,
        trial_warnings_count=User.query.filter(User.subscription_end <= now + timedelta(hours=72), User.subscription_end > now).count(),
        sync_issues=DeviceSyncLog.query.filter(DeviceSyncLog.timestamp < now - timedelta(days=2)).all(),
        milestones=Milestone.query.order_by(Milestone.timestamp.desc()).limit(15).all(),
        recent_transactions=Transaction.query.order_by(Transaction.created_at.desc()).limit(10).all(),
        maintenance_on=get_sys_config().maintenance_mode,
        pending_compliance=pending_compliance,
        pending_compliance_count=len(pending_compliance)
    )

@admin_bp.route('/founder/verify-org/<int:org_id>', methods=['POST'])
@login_required
@founder_required
def verify_org_compliance(org_id):
    """Approves or Rejects business verification (CAC/RC) for Professional branding."""
    org = Organization.query.get_or_404(org_id)
    action = request.form.get('action')
    if action == 'approve':
        org.is_verified = True
        if org.sender_id_status == 'Pending':
            org.sender_id_status = 'Approved'
        db.session.add(Milestone(
            event_title=f"COMPLIANCE: {org.name} verified (RC: {org.rc_number})",
            user_id=current_user.id,
            timestamp=datetime.now(timezone.utc)
        ))
        msg, cat = f"Business {org.name} verified.", "success"
    else:
        org.is_verified = False
        msg, cat = f"Verification for {org.name} rejected.", "warning"
    
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success", "message": msg}), 200
    flash(msg, cat)
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route("/founder/approve/<int:request_id>", methods=['POST'])
@login_required
@founder_required
def approve_subscription(request_id):
    """Manually approves a subscription request (Bank Transfer/Offline Payment)."""
    sub_request = SubscriptionRequest.query.get_or_404(request_id)
    org = Organization.query.get(sub_request.org_id)
    plan = Plan.query.get(sub_request.plan_id)

    if org and plan:
        org.plan_id = plan.id
        org.plan_type = plan.name
        now = datetime.now(timezone.utc)
        expiry = now + timedelta(days=31)
        
        # Cascade update to all users in the organization
        User.query.filter_by(org_id=org.id).update({
            'plan_id': plan.id,
            'plan_name': plan.name,
            'subscription_end': expiry,
            'is_active': True
        })
        
        sub_request.status = 'Approved'
        db.session.add(Milestone(
            event_title=f"MANUAL PAYMENT: {plan.name} for {org.name}",
            user_id=current_user.id,
            timestamp=now
        ))
        db.session.commit()
        if is_ajax():
            return jsonify({"status": "success", "message": f"{org.name} upgraded."}), 200
        flash(f"Success! {org.name} is now on the {plan.name} plan.", "success")
    else:
        if is_ajax():
            return jsonify({"status": "error"}), 400
        flash("Could not find organization or plan.", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route("/founder/reject/<int:request_id>", methods=['POST'])
@login_required
@founder_required
def reject_subscription(request_id):
    """Rejects payment proof and removes uploaded evidence."""
    sub_request = SubscriptionRequest.query.get_or_404(request_id)
    try:
        sub_request.status = 'Rejected'
        if sub_request.proof_img:
            img_path = os.path.join(current_app.root_path, 'static', 'uploads', 'receipts', sub_request.proof_img)
            if os.path.exists(img_path):
                os.remove(img_path)
        db.session.commit()
        if is_ajax():
            return jsonify({"status": "success"}), 200
        flash("Subscription request rejected.", "warning")
    except Exception as e:
        db.session.rollback()
        if is_ajax():
            return jsonify({"status": "error", "message": str(e)}), 500
        flash(f"Error: {str(e)}", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/update-plan', methods=['POST'])
@login_required
@founder_required
def update_plan():
    """Dynamically updates SaaS plan limits and features."""
    plan = Plan.query.get_or_404(request.form.get('plan_id'))
    try:
        plan.price = float(request.form.get('price', 0))
        plan.invoice_limit = int(request.form.get('invoice_limit', 0))
        plan.max_branches = int(request.form.get('max_branches') or 0)
        plan.deliveries_per_month = int(request.form.get('deliveries_per_month') or 0)
        plan.staff_limit = int(request.form.get('staff_limit') or 0)
        plan.inventory_products = int(request.form.get('inventory_products') or 0)
        plan.pdf_export = 'pdf_export' in request.form
        plan.branding = 'branding' in request.form
        db.session.commit()
        if is_ajax():
            return jsonify({"status": "success"}), 200
        flash(f"Limits updated for {plan.name}.", "success")
    except Exception as e:
        db.session.rollback()
        if is_ajax():
            return jsonify({"status": "error"}), 500
        flash(f"Error: {str(e)}", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/broadcast', methods=['POST'])
@login_required
@founder_required
def send_broadcast():
    """Pushes system-wide notifications to all merchant terminals."""
    msg_content = request.form.get('message')
    category = request.form.get('category', 'update')
    if msg_content:
        new_broadcast = Broadcast(
            content=msg_content,
            category=category,
            is_active=True,
            created_at=datetime.now(timezone.utc)
        )
        db.session.add(new_broadcast)
        db.session.add(Milestone(
            event_title=f"BROADCAST ({category.upper()}): {msg_content[:50]}...",
            user_id=current_user.id,
            timestamp=datetime.now(timezone.utc)
        ))
        db.session.commit()
        if is_ajax():
            return jsonify({"status": "success"}), 200
        flash(f"Broadcast pushed to all active nodes.", "success")
    else:
        if is_ajax():
            return jsonify({"status": "error"}), 400
        flash("Cannot send an empty broadcast.", "warning")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/impersonate/<int:id>')
@login_required
@founder_required
def impersonate(id):
    """View the dashboard exactly as a specific merchant sees it for debugging."""
    user = User.query.get_or_404(id)
    session['impersonator_id'] = current_user.id
    login_user(user)
    flash(f"Impersonating {user.name}. All actions reflect their account.", "info")
    return redirect(url_for('main_bp.dashboard'))

@admin_bp.route('/founder/stop-impersonating')
@login_required
def stop_impersonating():
    """Ends impersonation and returns to the founder account."""
    original_id = session.pop('impersonator_id', None)
    if original_id:
        login_user(User.query.get(original_id))
        flash("Impersonation terminated. Returned to Founder Dashboard.", "success")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/toggle-status/<int:id>', methods=['POST'])
@login_required
@founder_required
def toggle_status(id):
    """Suspends or Re-activates a merchant account."""
    user = User.query.get_or_404(id)
    user.is_active = not user.is_active
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success", "new_status": user.is_active}), 200
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/gift-subscription', methods=['POST'])
@login_required
@founder_required
def gift_subscription():
    """Adds free subscription days to a merchant (e.g., for support/rewards)."""
    user = User.query.get_or_404(request.form.get('user_id'))
    days = int(request.form.get('days', 30))
    user.subscription_end = (user.subscription_end or datetime.now(timezone.utc)) + timedelta(days=days)
    user.is_active = True
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success"}), 200
    flash(f"Gifted {days} days to {user.name}.", "success")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/toggle-maintenance', methods=['POST'])
@login_required
@founder_required
def toggle_maintenance():
    """Toggles global Maintenance Mode to lock non-admin access."""
    config = get_sys_config()
    config.maintenance_mode = not config.maintenance_mode
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success", "maintenance": config.maintenance_mode}), 200
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/export-businesses')
@login_required
@founder_required
def export_businesses():
    """Exports all registered merchants to CSV for CRM processing."""
    businesses = User.query.filter_by(is_founder=False).all()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Name', 'Email', 'Plan', 'Active', 'Expiry'])
    for b in businesses:
        cw.writerow([b.name, b.email, b.plan_name, b.is_active, str(b.subscription_end)])
    
    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = "attachment; filename=quikflo_merchants.csv"
    output.headers["Content-type"] = "text/csv"
    return output

@admin_bp.route('/founder/cleanup', methods=['POST'])
@login_required
@founder_required
def system_cleanup():
    """Purges device sync logs older than 30 days to optimize DB performance."""
    DeviceSyncLog.query.filter(DeviceSyncLog.timestamp < datetime.now(timezone.utc) - timedelta(days=30)).delete()
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success"}), 200
    flash("Database hygiene complete: Stale sync logs purged.", "success")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/refund', methods=['POST'])
@login_required
@founder_required
def process_refund():
    """Refunds a transaction and immediately revokes SaaS access."""
    ref = request.form.get('transaction_reference')
    tx = Transaction.query.filter_by(reference=ref).first_or_404()
    tx.status = 'refunded'
    user = User.query.get(tx.user_id)
    if user:
        user.subscription_end = datetime.now(timezone.utc)
    db.session.commit()
    if is_ajax():
        return jsonify({"status": "success"}), 200
    flash("Refund processed. Access keys revoked.", "warning")
    return redirect(url_for('admin_bp.founder_dashboard'))
