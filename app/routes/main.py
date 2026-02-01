import os
import uuid
import cloudinary.uploader
from datetime import datetime, timedelta, timezone
from flask import (
    session, Blueprint, render_template, request, redirect,
    url_for, flash, current_app, jsonify, make_response, send_from_directory
)
from flask_login import login_required, current_user
from sqlalchemy import func, desc, or_
from sqlalchemy.sql.functions import coalesce
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash

from app.models import (
    db, Delivery, Invoice, Customer, Product, User, Expense, StockLog,
    Branch, InvoiceItem, Organization, SalesGoal, Plan, SubscriptionRequest,
    Broadcast, BroadcastRead, DeviceSyncLog
)
from app.decorators import subscription_required

main_bp = Blueprint("main_bp", __name__)

# --- PWA CORE FILES ---
@main_bp.route('/sw.js')
def service_worker():
    response = make_response(send_from_directory('static', 'sw.js'))
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    return response

@main_bp.route('/manifest.json')
def manifest():
    return send_from_directory('static', 'manifest.json')

# --- SYSTEM HEALTH ---
@main_bp.route('/health')
def health_check():
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}, 200

# --- OFFLINE FALLBACK ---
@main_bp.route("/offline-shell")
def offline_shell():
    """Serves the offline fallback page cached by the Service Worker."""
    return render_template("errors/offline.html")

# --- ACCESS CONTROL HELPERS ---
def has_admin_privileges():
    if not current_user.is_authenticated:
        return False
    role = str(current_user.role).lower()
    return role in ['admin', 'founder'] or getattr(current_user, 'is_founder', False) or current_user.email.lower() == 'admin@kano.com'

def check_subscription():
    if not current_user.is_authenticated:
        return False
    if getattr(current_user, 'is_founder', False) or str(current_user.role).lower() == 'founder':
        return True
    if current_user.subscription_end:
        sub_end = current_user.subscription_end
        if sub_end.tzinfo is None:
            sub_end = sub_end.replace(tzinfo=timezone.utc)
        return sub_end > datetime.now(timezone.utc)
    return False

# --- CORE NAVIGATION ---
@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main_bp.dashboard'))
    plans = Plan.query.order_by(Plan.price.asc()).all()
    return render_template("pages/landing.html", plans=plans)

@main_bp.route("/trial-expired")
@login_required
def trial_expired():
    if check_subscription():
        return redirect(url_for('main_bp.dashboard'))
    return render_template("pages/expired.html")

@main_bp.route("/dashboard")
@login_required
def dashboard():
    if not check_subscription() and not session.get("impersonator_id"):
        return redirect(url_for('main_bp.trial_expired'))
    
    org_id = current_user.org_id
    user_is_admin = has_admin_privileges()
    requested_branch = request.args.get('branch_id', type=int)
    branch_id = requested_branch if user_is_admin else current_user.branch_id

    def get_filters(model):
        f = [model.org_id == org_id]
        if branch_id:
            f.append(model.branch_id == branch_id)
        return f

    # Financial Stats
    total_sales = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice)).scalar()
    collected_cash = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), Invoice.status == 'Paid').scalar()
    outstanding_debt = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), Invoice.status == 'Unpaid').scalar()
    total_exp = db.session.query(coalesce(func.sum(Expense.amount), 0)).filter(*get_filters(Expense)).scalar()

    # Goal Progress
    now = datetime.now(timezone.utc)
    progress_data = None
    active_goal = SalesGoal.query.filter(SalesGoal.org_id == org_id, SalesGoal.is_active == True, SalesGoal.end_date >= now).first()
    if active_goal:
        m_sales = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(
            *get_filters(Invoice), Invoice.status == 'Paid',
            func.extract('month', Invoice.date) == now.month,
            func.extract('year', Invoice.date) == now.year
        ).scalar()
        percent = (m_sales / active_goal.target_amount) * 100 if active_goal.target_amount > 0 else 0
        progress_data = {
            "current": m_sales, "target": active_goal.target_amount,
            "percent": min(round(percent, 1), 100),
            "remaining": max(active_goal.target_amount - m_sales, 0)
        }

    # Chart Data
    chart_labels, chart_data = [], []
    for i in range(6, -1, -1):
        day = (now - timedelta(days=i)).date()
        chart_labels.append(day.strftime('%a'))
        rev = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), func.date(Invoice.date) == day).scalar()
        chart_data.append(float(rev))

    # Inventory Forecasting
    thirty_days_ago = now - timedelta(days=30)
    sales_velocity = db.session.query(InvoiceItem.product_id, func.sum(InvoiceItem.quantity).label('total_sold'))\
        .join(Invoice).filter(*get_filters(Invoice), Invoice.date >= thirty_days_ago)\
        .group_by(InvoiceItem.product_id).all()

    velocity_map = {item.product_id: (item.total_sold / 30) for item in sales_velocity}
    all_products = Product.query.filter(*get_filters(Product)).all()
    forecast_data = []
    for prod in all_products:
        daily_rate = velocity_map.get(prod.id, 0)
        predicted_7d = round(daily_rate * 7 * 1.15)
        status = 'Critical' if prod.stock_quantity <= predicted_7d else ('Warning' if prod.stock_quantity <= (predicted_7d * 2) else 'Healthy')
        if daily_rate > 0 or prod.stock_quantity <= (prod.min_stock_level or 0):
            forecast_data.append({'product': prod, 'predicted_need': max(predicted_7d, 1), 'status': status})

    hot_products = db.session.query(Product, func.sum(InvoiceItem.quantity).label('total_sold'))\
        .join(InvoiceItem).join(Invoice).filter(*get_filters(Product), Invoice.date >= thirty_days_ago)\
        .group_by(Product.id).order_by(desc('total_sold')).limit(5).all()

    delivery_stats = db.session.query(func.count(Delivery.id), Delivery.status).filter(*get_filters(Delivery)).group_by(Delivery.status).all()
    debtor_list = Invoice.query.filter(*get_filters(Invoice), Invoice.status == 'Unpaid').order_by(Invoice.date.desc()).limit(8).all()
    available_branches = Branch.query.filter_by(org_id=org_id).all() if user_is_admin else []
    active_branch_name = Branch.query.get(branch_id).name if branch_id and Branch.query.get(branch_id) else "Consolidated"

    broadcast = Broadcast.query.filter(Broadcast.is_active == True, ~Broadcast.id.in_(
        db.session.query(BroadcastRead.broadcast_id).filter_by(user_id=current_user.id)
    )).order_by(Broadcast.created_at.desc()).first()

    # HTMX Check: If request is from HTMX, Flask serves the partial. 
    # The 'active_page' helps your sidebar identify where you are.
    return render_template("pages/dashboard.html",
        active_page="dashboard",
        total_revenue=float(total_sales or 0), collected_cash=float(collected_cash or 0),
        outstanding_debt=float(outstanding_debt or 0), net_profit=float(collected_cash or 0) - float(total_exp or 0),
        total_expenses=float(total_exp or 0), hot_products=hot_products,
        products=all_products, customers=Customer.query.filter_by(org_id=org_id).all(),
        debtor_list=debtor_list, chart_labels=chart_labels,
        chart_data=chart_data, delivery_stats=delivery_stats,
        forecast_data=forecast_data, available_branches=available_branches,
        active_branch_id=branch_id, active_branch_name=active_branch_name,
        progress=progress_data, now=now, broadcast=broadcast)

# --- THE SYNC SYSTEM ---
@main_bp.route("/api/sync", methods=['POST'])
@login_required
def sync_data():
    if not check_subscription():
        return jsonify({"status": "error", "message": "Subscription required"}), 403
    
    payload = request.get_json()
    if not payload:
        return jsonify({"status": "error", "message": "No data received"}), 400
    
    invoices_to_process = payload.get('invoices') if isinstance(payload, dict) else (payload if isinstance(payload, list) else [payload])
    org = Organization.query.get(current_user.org_id)
    tax_rate = float(org.tax_rate or 0)
    count = 0
    try:
        for inv in invoices_to_process:
            if not inv or not isinstance(inv, dict): continue
            inv_no = str(inv.get('invoice_number') or f"QS-{uuid.uuid4().hex[:6].upper()}")
            
            if Invoice.query.filter_by(org_id=org.id, invoice_number=inv_no).first():
                continue
            
            raw_c_id = inv.get('customer_id')
            customer_id = int(raw_c_id) if (raw_c_id and str(raw_c_id).isdigit()) else None
            target_branch_id = inv.get('branch_id') or current_user.branch_id

            new_inv = Invoice(
                invoice_number=inv_no,
                status=inv.get('status', 'Paid'),
                payment_method=inv.get('payment_method', 'Cash'),
                org_id=org.id,
                user_id=current_user.id,
                customer_id=customer_id,
                branch_id=target_branch_id,
                synced=True,
                date=datetime.now(timezone.utc)
            )
            db.session.add(new_inv)
            db.session.flush()

            subtotal = 0
            items_list = inv.get('items', [])
            for item in items_list:
                p_id = item.get('product_id')
                if not p_id: continue
                qty = int(item.get('qty') or item.get('quantity') or 0)
                price = float(item.get('price') or item.get('unit_price') or 0)
                if qty <= 0: continue
                
                product = Product.query.get(int(p_id))
                if product and product.org_id == org.id:
                    line_total = round(qty * price, 2)
                    subtotal += line_total
                    db.session.add(InvoiceItem(
                        invoice_id=new_inv.id,
                        product_id=product.id,
                        quantity=qty,
                        unit_price=price,
                        subtotal=line_total
                    ))
                    product.stock_quantity -= qty
                    db.session.add(StockLog(
                        product_id=product.id,
                        user_id=current_user.id,
                        change_amount=-qty,
                        reason=f"Sale: {inv_no}"
                    ))
            
            tax_val = round(subtotal * (tax_rate / 100), 2)
            new_inv.total = subtotal + tax_val
            new_inv.tax_amount = tax_val
            new_inv.tax_rate = tax_rate
            count += 1
            
        db.session.commit()
        return jsonify({"status": "success", "processed": count}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"SYNC ERROR: {str(e)}")
        return jsonify({"status": "error", "message": "Database sync conflict"}), 500

@main_bp.route("/settings", methods=['GET', 'POST'])
@login_required
def settings():
    if not has_admin_privileges(): return redirect(url_for('main_bp.dashboard'))
    org = Organization.query.get(current_user.org_id)
    if request.method == 'POST':
        org.name, org.address, org.phone = request.form.get('business_name'), request.form.get('address'), request.form.get('phone')
        org.slug, org.sender_id = request.form.get('slug'), request.form.get('sender_id')
        org.tax_rate = float(request.form.get('tax_rate') or 0.0)
        if 'logo' in request.files:
            file = request.files['logo']
            if file and file.filename != '':
                upload_result = cloudinary.uploader.upload(file, folder=f"quikflo/logos/{org.id}")
                org.logo_path = upload_result.get('secure_url')
        db.session.commit()
        flash("Settings saved.", "success")
    return render_template("pages/settings.html", org=org, active_page="settings")

@main_bp.route("/profile", methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.name = request.form.get('name')
        if request.form.get('password'):
            current_user.password = generate_password_hash(request.form.get('password'))
        db.session.commit()
        flash("Profile updated.", "success")
    return render_template("pages/profile.html", active_page="profile")

@main_bp.route("/billing")
@login_required
def billing():
    all_plans = Plan.query.order_by(Plan.price.asc()).all()
    is_expired = not check_subscription()
    pending_request = SubscriptionRequest.query.filter_by(org_id=current_user.org_id, status='Pending').first()
    return render_template("pages/billing.html", all_plans=all_plans, is_expired=is_expired, pending_request=pending_request, active_page="billing")

@main_bp.route("/submit-transfer", methods=['POST'])
@login_required
def submit_transfer():
    p_id = request.form.get('plan_id')
    file = request.files.get('proof_img')
    if file and p_id:
        try:
            upload_result = cloudinary.uploader.upload(
                file,
                folder=f"quikflo/subscriptions/{current_user.org_id}",
                public_id=f"receipt_{current_user.id}_{p_id}_{int(datetime.now().timestamp())}"
            )
            secure_url = upload_result.get('secure_url')
            new_req = SubscriptionRequest(
                org_id=current_user.org_id,
                plan_id=int(p_id),
                proof_img=secure_url,
                user_id=current_user.id,
                status='Pending',
                request_date=datetime.now(timezone.utc)
            )
            db.session.add(new_req)
            db.session.commit()
            flash("Payment proof submitted. Awaiting founder verification.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Upload failed: {str(e)}", "danger")
    else:
        flash("Missing plan selection or receipt file.", "warning")
    return redirect(url_for('main_bp.billing'))

@main_bp.route("/broadcast/dismiss/<int:broadcast_id>", methods=['POST'])
@login_required
def dismiss_broadcast(broadcast_id):
    if not BroadcastRead.query.filter_by(user_id=current_user.id, broadcast_id=broadcast_id).first():
        db.session.add(BroadcastRead(user_id=current_user.id, broadcast_id=broadcast_id))
        db.session.commit()
    return jsonify({"status": "success"}), 200

@main_bp.route("/add-sales-goal", methods=['POST'])
@login_required
def add_sales_goal():
    if not has_admin_privileges(): return redirect(url_for('main_bp.dashboard'))
    amount, end_date = request.form.get('target_amount'), request.form.get('end_date')
    if amount and end_date:
        SalesGoal.query.filter_by(org_id=current_user.org_id).update({"is_active": False})
        db.session.add(SalesGoal(org_id=current_user.org_id, target_amount=float(amount),
                                 end_date=datetime.strptime(end_date, '%Y-%m-%d'), is_active=True))
        db.session.commit()
        flash("Goal set!", "success")
    return redirect(url_for('main_bp.dashboard'))

@main_bp.route("/sync-log")
@login_required
def sync_log():
    return render_template("dashboard/sync_log.html", active_page="sync")
