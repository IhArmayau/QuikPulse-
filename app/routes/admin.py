import csv
import os
import requests
import cloudinary.uploader
from io import StringIO
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import (session,
    Blueprint, render_template, redirect, url_for, flash,
    abort, request, send_file, make_response, jsonify, current_app
)
from flask_login import login_required, current_user, login_user
from sqlalchemy import func
from app.models import (
    db, User, Milestone, Invoice, Plan, Organization,
    DeviceSyncLog, Transaction, SystemConfig, SubscriptionRequest, Broadcast
)

admin_bp = Blueprint('admin_bp', __name__)

# --- ACCESS CONTROL ---
def founder_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        is_founder = getattr(current_user, 'is_founder', False)
        is_impersonating = session.get('impersonator_id') is not None
        if not current_user.is_authenticated or not (is_founder or is_impersonating):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

def get_sys_config():
    try:
        config = SystemConfig.query.first()
        if not config:
            config = SystemConfig(maintenance_mode=False)
            db.session.add(config)
            db.session.commit()
        return config
    except Exception:
        # Fallback for offline/DB connection issues
        return SystemConfig(maintenance_mode=False)

# --- DASHBOARD & ANALYTICS ---
@admin_bp.route('/founder/dashboard')
@login_required
@founder_required
def founder_dashboard():
    now = datetime.now(timezone.utc)
    search_query = request.args.get('q', '')

    try:
        # --- 1. PLAN AUTO-REPAIR & PRICING SYNC ---
        required_plans = {
            'Starter': {'price': 2500, 'inv': 100, 'staff': 2, 'prod': 100},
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

        legacy_mapping = {'Trial': 'Starter', 'Professional': 'Premium'}
        for old, new in legacy_mapping.items():
            old_p = Plan.query.filter_by(name=old).first()
            if old_p:
                User.query.filter_by(plan_name=old).update({User.plan_name: new})
                db.session.delete(old_p)
        db.session.commit()

        # --- 2. FINANCIAL & GROWTH ENGINE ---
        total_mrr = db.session.query(func.sum(Plan.price))\
            .select_from(User).join(Plan, User.plan_name == Plan.name)\
            .filter(User.is_active == True, User.is_founder == False)\
            .scalar() or 0
        
        active_count = User.query.filter_by(is_active=True, is_founder=False).count()
        total_users = User.query.filter_by(is_founder=False).count()
        new_users_24h = User.query.filter(User.is_founder == False, User.id > (total_users - 10)).count()
        net_revenue = total_mrr - ((total_mrr * 0.015) + (active_count * 100))

        # --- 3. BUSINESS SEARCH & LIST ---
        query = User.query.filter(User.is_founder == False)
        if search_query:
            query = query.outerjoin(Organization).filter(
                (User.name.ilike(f'%{search_query}%')) |
                (User.email.ilike(f'%{search_query}%')) |
                (Organization.name.ilike(f'%{search_query}%'))
            )
        businesses = query.order_by(User.id.desc()).all()
        total_biz = len(businesses) or 1

        # --- 4. STATS & GRAPHS ---
        plan_stats = []
        counts = db.session.query(User.plan_name, func.count(User.id))\
            .filter(User.is_founder == False).group_by(User.plan_name).all()

        for name, count in counts:
            plan_stats.append({
                'plan_name': name or "Starter",
                'count': count,
                'percentage': (count / total_biz) * 100
            })

        hourly_activity = []
        for h in range(24):
            # Optimized for SQLite and Postgres compatibility
            hour_str = f"{h:02d}"
            count = Invoice.query.filter(func.strftime('%H', Invoice.date) == hour_str).count()
            color = "bg-indigo-600" if count > 50 else "bg-indigo-400" if count > 20 else "bg-indigo-200" if count > 0 else "bg-slate-50"
            hourly_activity.append({"time": f"{h}:00", "count": count, "color_class": color})

        # Fetch extra metrics
        requests_pending = SubscriptionRequest.query.filter_by(status='Pending').all()
        plans_list = Plan.query.order_by(Plan.price.asc()).all()
        trial_warnings = User.query.filter(User.subscription_end <= now + timedelta(hours=72), User.subscription_end > now).count()
        sync_issues = DeviceSyncLog.query.filter(DeviceSyncLog.timestamp < now - timedelta(days=2)).all()
        milestones = Milestone.query.order_by(Milestone.timestamp.desc()).limit(15).all()
        recent_tx = Transaction.query.order_by(Transaction.created_at.desc()).limit(10).all()
        maint_mode = get_sys_config().maintenance_mode

    except Exception as e:
        # Fallback values if the database connection fails (Offline Mode)
        print(f"Production Sync Warning: {e}")
        total_mrr = net_revenue = total_users = new_users_24h = active_count = trial_warnings = 0
        businesses = []
        plan_stats = []
        hourly_activity = []
        requests_pending = []
        plans_list = []
        sync_issues = []
        milestones = []
        recent_tx = []
        maint_mode = False

    return render_template(
        'admin/founder_dashboard.html',
        businesses=businesses,
        total_users=total_users,
        new_users_24h=new_users_24h,
        requests=requests_pending,
        plans=plans_list,
        total_mrr=total_mrr,
        net_revenue=net_revenue,
        plan_stats=plan_stats,
        hourly_activity=hourly_activity,
        search_query=search_query,
        trial_warnings_count=trial_warnings,
        sync_issues=sync_issues,
        milestones=milestones,
        recent_transactions=recent_tx,
        maintenance_on=maint_mode
    )

# --- MANUAL SUBSCRIPTION APPROVAL ---
@admin_bp.route("/founder/approve/<int:request_id>", methods=['POST'])
@login_required
@founder_required
def approve_subscription(request_id):
    sub_request = SubscriptionRequest.query.get_or_404(request_id)
    org = Organization.query.get(sub_request.org_id)
    plan = Plan.query.get(sub_request.plan_id)
    
    if org and plan:
        org.plan_id = plan.id
        org.plan_type = plan.name
        now = datetime.now(timezone.utc)
        expiry = now + timedelta(days=31)
        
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
        flash(f"Success! {org.name} is now on the {plan.name} plan.", "success")
    else:
        flash("Could not find organization or plan.", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route("/founder/reject/<int:request_id>", methods=['POST'])
@login_required
@founder_required
def reject_subscription(request_id):
    sub_request = SubscriptionRequest.query.get_or_404(request_id)
    try:
        sub_request.status = 'Rejected'
        db.session.commit()
        flash("Subscription request rejected.", "warning")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

# --- SAAS PLAN UPDATES ---
@admin_bp.route('/founder/update-plan', methods=['POST'])
@login_required
@founder_required
def update_plan():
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
        flash(f"Logic updated for {plan.name}.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "error")
    return redirect(url_for('admin_bp.founder_dashboard'))

# --- PRODUCTION BROADCAST ENGINE ---
@admin_bp.route('/founder/broadcast', methods=['POST'])
@login_required
@founder_required
def send_broadcast():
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
        flash(f"Broadcast ({category}) pushed to all users.", "success")
    else:
        flash("Cannot send an empty message.", "warning")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/impersonate/<int:id>')
@login_required
@founder_required
def impersonate(id):
    user = User.query.get_or_404(id)
    session['impersonator_id'] = current_user.id
    login_user(user)
    flash(f"Now viewing {user.username}'s workspace.", "info")
    return redirect(url_for('main_bp.dashboard'))

@admin_bp.route('/founder/stop-impersonating')
@login_required
def stop_impersonating():
    original_id = session.pop('impersonator_id', None)
    if original_id:
        login_user(User.query.get(original_id))
        flash("Returned to Founder Dashboard.", "success")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/toggle-status/<int:id>', methods=['POST'])
@login_required
@founder_required
def toggle_status(id):
    user = User.query.get_or_404(id)
    user.is_active = not user.is_active
    db.session.commit()
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/gift-subscription', methods=['POST'])
@login_required
@founder_required
def gift_subscription():
    user = User.query.get_or_404(request.form.get('user_id'))
    days = int(request.form.get('days', 30))
    user.subscription_end = (user.subscription_end or datetime.now(timezone.utc)) + timedelta(days=days)
    user.is_active = True
    db.session.commit()
    flash(f"Gifted {days} days to {user.name}.", "success")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/toggle-maintenance', methods=['POST'])
@login_required
@founder_required
def toggle_maintenance():
    config = get_sys_config()
    config.maintenance_mode = not config.maintenance_mode
    db.session.commit()
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/export-businesses')
@login_required
@founder_required
def export_businesses():
    businesses = User.query.filter_by(is_founder=False).all()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Name', 'Email', 'Plan', 'Active', 'Expiry'])
    for b in businesses:
        cw.writerow([b.name, b.email, b.plan_name, b.is_active, str(b.subscription_end)])
    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = "attachment; filename=quikflo_businesses.csv"
    output.headers["Content-type"] = "text/csv"
    return output

@admin_bp.route('/founder/backup-db')
@login_required
@founder_required
def backup_db():
    try:
        # Detect if we are on Termux or Production (Render)
        if os.path.exists('/data/data/com.termux'):
            db_file = os.path.join(os.path.dirname(current_app.root_path), 'quikflo.db')
            if os.path.exists(db_file):
                return send_file(db_file, as_attachment=True)
            flash("Local database file not found.", "warning")
        else:
            flash("Production backups are managed via Aiven Cloud Console.", "info")
    except Exception as e:
        flash(f"Backup failed: {str(e)}", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/cleanup', methods=['POST'])
@login_required
@founder_required
def system_cleanup():
    try:
        DeviceSyncLog.query.filter(DeviceSyncLog.timestamp < datetime.now(timezone.utc) - timedelta(days=30)).delete()
        db.session.commit()
        flash("System hygiene: Stale logs purged.", "success")
    except Exception as e:
        db.session.rollback()
        flash("Cleanup failed due to connection issues.", "danger")
    return redirect(url_for('admin_bp.founder_dashboard'))

@admin_bp.route('/founder/refund', methods=['POST'])
@login_required
@founder_required
def process_refund():
    ref = request.form.get('transaction_reference')
    tx = Transaction.query.filter_by(reference=ref).first_or_404()
    tx.status = 'refunded'
    user = User.query.get(tx.user_id)
    if user:
        user.subscription_end = datetime.now(timezone.utc)
    db.session.commit()
    flash("Refunded and access revoked.", "warning")
    return redirect(url_for('admin_bp.founder_dashboard'))
