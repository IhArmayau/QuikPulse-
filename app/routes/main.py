import os
import uuid
import requests
import json
import hashlib
import hmac
import math
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from flask import (
    session, Blueprint, render_template, request, redirect, url_for,
    flash, current_app, jsonify, make_response, send_from_directory
)
from flask_login import login_required, current_user, login_user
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
from app.utils.sms_service import send_quikflo_sms
from app.utils import upload_to_cloudinary
from app.utils.usage_guard import get_usage_stats

main_bp = Blueprint("main_bp", __name__)

# --- HELPERS ---

def is_htmx():
    return request.headers.get('HX-Request') == 'true'

def has_admin_privileges():
    if not current_user.is_authenticated:
        return False
    role = str(current_user.role).lower()
    return (
        role in ['admin', 'founder'] or
        getattr(current_user, 'is_founder', False) or
        current_user.email.lower() == 'admin@kano.com'
    )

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

def calculate_subscription_extension(user, new_plan):
    now = datetime.now(timezone.utc)
    base_extension = timedelta(days=30)
    current_end = user.subscription_end
    if current_end and current_end.tzinfo is None:
        current_end = current_end.replace(tzinfo=timezone.utc)
    
    if not current_end or current_end < now:
        return now + base_extension
        
    current_plan = Plan.query.get(user.plan_id)
    if not current_plan or current_plan.price == 0:
        return now + base_extension
        
    time_left = current_end - now
    days_left = time_left.total_seconds() / 86400
    daily_value = current_plan.price / 30
    remaining_value = days_left * daily_value
    new_daily_cost = new_plan.price / 30
    extra_days = remaining_value / new_daily_cost if new_daily_cost > 0 else 0
    return now + base_extension + timedelta(days=extra_days)

# --- CORE NAVIGATION ---

@main_bp.route("/")
def index():
    if current_user.is_authenticated and request.endpoint == "main_bp.index":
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
    if str(current_user.role).lower() == 'founder' or getattr(current_user, 'is_founder', False):
        return redirect(url_for('admin_bp.founder_dashboard'))
    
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

    # --- Database Queries (Standard Filter) ---
    customers = Customer.query.filter_by(org_id=org_id).all()
    invoices = Invoice.query.filter_by(org_id=org_id).all()

    # Core Metrics
    total_sales = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice)).scalar()
    collected_cash = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), Invoice.status == 'Paid').scalar()
    outstanding_debt = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), Invoice.status == 'Unpaid').scalar()
    total_exp = db.session.query(coalesce(func.sum(Expense.amount), 0)).filter(*get_filters(Expense)).scalar()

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
            "current": float(m_sales),
            "target": float(active_goal.target_amount),
            "percent": min(round(percent, 1), 100),
            "remaining": max(float(active_goal.target_amount - m_sales), 0)
        }

    org = Organization.query.get(org_id)
    total_credits = getattr(org, 'growth_credits', 0) or 0
    total_clicks = db.session.query(func.coalesce(func.sum(Product.clicks), 0)).filter(Product.org_id == org_id).scalar()

    # Chart Data
    chart_labels, chart_data = [], []
    for i in range(6, -1, -1):
        day = (now - timedelta(days=i)).date()
        chart_labels.append(day.strftime('%a'))
        rev = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(*get_filters(Invoice), func.date(Invoice.date) == day).scalar()
        chart_data.append(float(rev or 0))

    # Inventory Forecasting with velocity
    thirty_days_ago = now - timedelta(days=30)
    sales_velocity = db.session.query(InvoiceItem.product_id, func.sum(InvoiceItem.quantity).label('total_sold')).join(Invoice).filter(
        *get_filters(Invoice), Invoice.date >= thirty_days_ago
    ).group_by(InvoiceItem.product_id).all()
    
    velocity_map = {item.product_id: (item.total_sold / 30) for item in sales_velocity}
    all_products = Product.query.filter(*get_filters(Product)).limit(100).all()
    forecast_data = []
    
    for prod in all_products:
        daily_rate = velocity_map.get(prod.id, 0)
        predicted_7d = round(daily_rate * 7 * 1.15)
        status = 'Critical' if prod.stock_quantity <= predicted_7d else ('Warning' if prod.stock_quantity <= (predicted_7d * 2) else 'Healthy')
        if daily_rate > 0 or prod.stock_quantity <= (prod.min_stock_level or 0):
            forecast_data.append({'product': prod, 'predicted_need': max(predicted_7d, 1), 'status': status})

    hot_products = db.session.query(Product, func.sum(InvoiceItem.quantity).label('total_sold')).join(InvoiceItem).join(Invoice).filter(
        *get_filters(Product), Invoice.date >= thirty_days_ago
    ).group_by(Product.id).order_by(desc('total_sold')).limit(5).all()

    # Growth Hub Logic (Manual Filter to avoid model relationship dependency)
    growth_leads = []
    seen_customers = set()
    for customer in customers:
        if customer.id in seen_customers: continue
        # Manually filter invoices for this specific customer
        customer_invoices = [inv for inv in invoices if inv.customer_id == customer.id]
        lead_found = False
        
        if not customer_invoices:
            growth_leads.append({
                "name": customer.name, "phone": customer.phone or "", "reason": "New Prospect", "color": "indigo",
                "message": f"Sannu {customer.name}, muna da sabbin kaya a shagonmu! Duba nan: {org.slug}.quikflo.io"
            })
            lead_found = True
        else:
            last_p = max(inv.date for inv in customer_invoices)
            if last_p.tzinfo is None: last_p = last_p.replace(tzinfo=timezone.utc)
            days_since = (now - last_p).days
            if days_since > 21:
                growth_leads.append({
                    "name": customer.name, "phone": customer.phone or "", "reason": "Dormant", "color": "rose",
                    "message": f"Barka da yau {customer.name}, kwana biyu! Mun yi kewar ka a {org.name}."
                })
                lead_found = True
            elif len(customer_invoices) >= 3:
                growth_leads.append({
                    "name": customer.name, "phone": customer.phone or "", "reason": "VIP", "color": "emerald",
                    "message": f"Madalla {customer.name}! Nagode da kasancewa babban abokin cinikinmu a {org.name}."
                })
                lead_found = True
        
        if lead_found: seen_customers.add(customer.id)
        if len(growth_leads) >= 5: break

    delivery_stats = db.session.query(func.count(Delivery.id), Delivery.status).filter(*get_filters(Delivery)).group_by(Delivery.status).all()
    debtor_list = Invoice.query.filter(*get_filters(Invoice), Invoice.status == 'Unpaid').order_by(Invoice.date.desc()).limit(8).all()
    available_branches = Branch.query.filter_by(org_id=org_id).all() if user_is_admin else []
    branch_obj = Branch.query.get(branch_id) if branch_id else None
    active_branch_name = branch_obj.name if branch_obj else "Consolidated"
    
    broadcast = Broadcast.query.filter(
        Broadcast.is_active == True, 
        ~Broadcast.id.in_(db.session.query(BroadcastRead.broadcast_id).filter_by(user_id=current_user.id))
    ).order_by(Broadcast.created_at.desc()).first()
    
    pending_store_orders = Invoice.query.filter_by(org_id=org_id, status='pending').count()

    render_params = dict(
        total_revenue=float(total_sales or 0), collected_cash=float(collected_cash or 0),
        outstanding_debt=float(outstanding_debt or 0), net_profit=float(collected_cash or 0) - float(total_exp or 0),
        total_expenses=float(total_exp or 0), hot_products=hot_products, products=all_products,
        customers=customers, debtor_list=debtor_list, chart_labels=chart_labels, chart_data=chart_data,
        delivery_stats=delivery_stats, forecast_data=forecast_data, available_branches=available_branches,
        active_branch_id=branch_id, active_branch_name=active_branch_name, progress=progress_data,
        now=now, broadcast=broadcast, pending_store_orders=pending_store_orders,
        stats={'total_credits': total_credits}, total_clicks=total_clicks, growth_leads=growth_leads
    )
    return render_template("pages/dashboard.html", **render_params)

# --- ANALYTICS API ---

@main_bp.route("/api/analytics/revenue-pulse")
@login_required
def api_revenue_pulse():
    org_id = current_user.org_id
    user_is_admin = has_admin_privileges()
    requested_branch = request.args.get('branch_id', type=int)
    branch_id = requested_branch if user_is_admin else current_user.branch_id
    
    def get_filters(model):
        f = [model.org_id == org_id]
        if branch_id:
            f.append(model.branch_id == branch_id)
        return f
        
    now = datetime.now(timezone.utc)
    chart_labels, chart_data = [], []
    for i in range(6, -1, -1):
        day = (now - timedelta(days=i)).date()
        chart_labels.append(day.strftime('%a'))
        rev = db.session.query(coalesce(func.sum(Invoice.total), 0)).filter(
            *get_filters(Invoice),
            func.date(Invoice.date) == day
        ).scalar()
        chart_data.append(float(rev or 0))
    
    delivery_raw = db.session.query(func.count(Delivery.id), Delivery.status).filter(
        *get_filters(Delivery)
    ).group_by(Delivery.status).all()

    return jsonify({
        "revenue": {"labels": chart_labels, "data": chart_data},
        "delivery": {"labels": [s[1] for s in delivery_raw], "data": [s[0] for s in delivery_raw]}
    })

# --- BILLING, PAYSTACK & WEBHOOKS ---

@main_bp.route("/billing")
@login_required
def billing():
    all_plans = Plan.query.order_by(Plan.price.asc()).all()
    is_expired = not check_subscription()
    pending_request = SubscriptionRequest.query.filter_by(org_id=current_user.org_id, status='Pending').first()
    usage_stats = get_usage_stats(current_user.org_id)
    invoice_count = usage_stats.get('invoices', 0)
    delivery_count = usage_stats.get('deliveries_per_month', 0)
    paystack_pk = current_app.config.get('PAYSTACK_PUBLIC_KEY')

    return render_template("pages/billing.html",
                           all_plans=all_plans,
                           is_expired=is_expired,
                           pending_request=pending_request,
                           invoice_count=invoice_count,
                           delivery_count=delivery_count,
                           paystack_public_key=paystack_pk)

@main_bp.route("/verify-payment")
@login_required
def verify_subscription():
    reference = request.args.get('reference')
    if not reference:
        flash("No reference provided.", "error")
        return redirect(url_for('main_bp.billing'))
    
    time.sleep(1.5) 
    db.session.refresh(current_user)

    if check_subscription():
        flash("Subscription Verified! Welcome to your plan.", "success")
        return redirect(url_for('main_bp.dashboard'))

    url = f"https://api.paystack.co/transaction/verify/{reference}"
    headers = {"Authorization": f"Bearer {current_app.config['PAYSTACK_SECRET_KEY']}"}
    try:
        response = requests.get(url, headers=headers).json()
        if response.get('status') and response['data']['status'] == 'success':
            data = response['data']
            metadata = data.get('metadata', {})
            plan_id = metadata.get('plan_id')
            plan = Plan.query.get(plan_id)
            
            if plan:
                new_expiry = calculate_subscription_extension(current_user, plan)
                org = Organization.query.get(current_user.org_id)
                if org:
                    org.plan_id = plan.id
                    org.subscription_end = new_expiry
                current_user.plan_id = plan.id
                current_user.subscription_end = new_expiry
                db.session.commit()
                login_user(current_user, force=True)
                flash(f"Payment Verified! {plan.name} plan is now active.", "success")
                return redirect(url_for('main_bp.dashboard'))
        flash("Verification failed. If you were debited, please wait and refresh.", "error")
    except Exception as e:
        current_app.logger.error(f"Manual verify error: {e}")
        flash("A server error occurred. Please refresh in a moment.", "error")
    return redirect(url_for('main_bp.billing'))

@main_bp.route("/verify-credits", methods=['POST'])
@login_required
def verify_credits():
    data = request.get_json()
    reference = data.get('reference')
    credits = data.get('credits')
    if not reference:
        return jsonify({"success": False, "message": "Missing reference"}), 400
    
    url = f"https://api.paystack.co/transaction/verify/{reference}"
    headers = {"Authorization": f"Bearer {current_app.config['PAYSTACK_SECRET_KEY']}"}
    try:
        response = requests.get(url, headers=headers).json()
        if response.get('status') and response['data']['status'] == 'success':
            org = Organization.query.get(current_user.org_id)
            org.growth_credits = (org.growth_credits or 0) + int(credits)
            db.session.commit()
            return jsonify({"success": True, "new_balance": org.growth_credits})
    except Exception as e:
        current_app.logger.error(f"PAYMENT VERIFICATION ERROR: {e}")
        return jsonify({"success": False, "message": "Verification failed"}), 400

@main_bp.route("/paystack/webhook", methods=['POST'])
def paystack_webhook():
    payload = request.data
    sig_header = request.headers.get('x-paystack-signature')
    if not sig_header: return "No signature", 400
    
    hash_object = hmac.new(current_app.config['PAYSTACK_SECRET_KEY'].encode('utf-8'), payload, hashlib.sha512)
    expected_signature = hash_object.hexdigest()
    if sig_header != expected_signature: return "Invalid signature", 400

    event = request.get_json()
    if event['event'] == 'charge.success':
        data = event['data']
        raw_amount = data.get('amount', 0) / 100
        metadata = data.get('metadata', {})
        user_id = metadata.get('user_id')
        plan_id = metadata.get('plan_id')
        
        user = User.query.get(user_id)
        plan = Plan.query.get(plan_id)
        if user and plan:
            new_expiry = calculate_subscription_extension(user, plan)
            org = Organization.query.get(user.org_id)
            if org:
                org.plan_id = plan.id
                org.subscription_end = new_expiry
            user.plan_id = plan.id
            user.subscription_end = new_expiry
            db.session.commit()
            try:
                admin_phone = "+2348065395103"
                notification_msg = f"Alert! {org.name if org else 'An org'} just paid ₦{raw_amount:,.2f} for {plan.name}. 🚀"
                send_quikflo_sms(admin_phone, notification_msg)
            except: pass
            return "Success", 200
    return "Event not handled", 200

# --- THE GROWTH HUB ---

@main_bp.route("/growth-hub")
@login_required
def growth_hub():
    if not check_subscription():
        return redirect(url_for('main_bp.trial_expired'))
    org = Organization.query.get(current_user.org_id)
    total_customers = Customer.query.filter_by(org_id=org.id).count()
    debtor_count = db.session.query(Customer).join(Invoice).filter(
        Customer.org_id == org.id, Invoice.status == 'Unpaid'
    ).distinct().count()
    vip_count = int(total_customers * 0.2)
    return render_template("pages/growth_hub.html", org=org, total_customers=total_customers,
                           debtor_count=debtor_count, vip_count=vip_count,
                           stats={'total_credits': getattr(org, 'growth_credits', 0) or 0})

@main_bp.route("/process-bulk-sms", methods=['POST'])
@login_required
def process_bulk_sms():
    data = request.get_json()
    target, content = data.get('target'), data.get('content')
    org = Organization.query.get(current_user.org_id)
    customers = []
    
    if target == 'all': 
        customers = Customer.query.filter_by(org_id=org.id).all()
    elif target == 'debtors':
        customers = db.session.query(Customer).join(Invoice).filter(
            Customer.org_id == org.id, Invoice.status == 'Unpaid'
        ).distinct().all()
    elif target == 'vips':
        customers = Customer.query.filter_by(org_id=org.id).order_by(Customer.id.desc()).limit(int(Customer.query.filter_by(org_id=org.id).count() * 0.2)).all()
    elif target in ['weekend', 'holiday']: 
        customers = Customer.query.filter_by(org_id=org.id).all()

    cost = len(customers)
    if not customers: return jsonify({'error': 'No customers found in this segment.'}), 400
    if (org.growth_credits or 0) < cost:
        return jsonify({'error': f'Insufficient credits. Need {cost}, have {org.growth_credits}'}), 400

    try:
        sent_count = 0
        for customer in customers:
            if customer.phone:
                personalized_msg = content.replace('{name}', customer.name)
                if '{balance}' in personalized_msg:
                    debt = db.session.query(func.sum(Invoice.total)).filter(
                        Invoice.customer_id == customer.id, Invoice.status == 'Unpaid'
                    ).scalar() or 0
                    personalized_msg = personalized_msg.replace('{balance}', "{:,.2f}".format(float(debt)))
                if send_quikflo_sms(customer.phone, personalized_msg):
                    sent_count += 1
        org.growth_credits = (org.growth_credits or 0) - sent_count
        db.session.commit()
        return jsonify({'success': True, 'cost': sent_count})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@main_bp.route("/store/orders")
@login_required
def store_orders():
    if not check_subscription(): return redirect(url_for('main_bp.trial_expired'))
    org_id = current_user.org_id
    org = Organization.query.get(org_id)
    orders = Invoice.query.filter_by(org_id=org_id).order_by(Invoice.date.desc()).all()
    
    referral_query = db.session.query(
        Invoice.referred_by.label('phone'), func.count(Invoice.id).label('count'),
        func.sum(Invoice.total).label('revenue')
    ).filter(Invoice.org_id == org_id, Invoice.referred_by != None, Invoice.referred_by != '').group_by(Invoice.referred_by).order_by(desc('revenue')).all()
    
    referral_stats = []
    for stat in referral_query:
        msg = f"Sannu! You have referred {stat.count} successful orders to {org.name}. Total value: ₦{stat.revenue:,.2f}. Keep it up!"
        referral_stats.append({
            'phone': stat.phone, 'count': stat.count, 'revenue': float(stat.revenue or 0),
            'wa_url': f"https://wa.me/{stat.phone}?text={quote(msg)}", 'sms_body': msg
        })
    return render_template("pages/store_orders.html", orders=orders, referral_stats=referral_stats, org=org)

@main_bp.route("/store/orders/<int:id>/update-status", methods=['POST'])
@login_required
def update_order_status(id):
    data = request.get_json()
    order = Invoice.query.get_or_404(id)
    if order.org_id != current_user.org_id: return jsonify({"success": False, "message": "Unauthorized"}), 403
    order.status = data.get('status', 'processed')
    db.session.commit()
    return jsonify({"success": True})

@main_bp.route("/marketing/send-sms", methods=['POST'])
@login_required
def send_marketing_sms():
    data = request.get_json()
    phone, message = data.get('to'), data.get('message')
    org = Organization.query.get(current_user.org_id)
    if not phone or not message: return jsonify({'success': False, 'message': 'Invalid data'}), 400
    if (org.growth_credits or 0) < 1: return jsonify({'success': False, 'message': 'Insufficient credits'}), 402
    
    if send_quikflo_sms(phone, message):
        org.growth_credits -= 1
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'SMS gateway error'}), 500

@main_bp.route("/api/sync", methods=['POST'])
@login_required
def sync_data():
    if not check_subscription(): return jsonify({"status": "error", "message": "Subscription required"}), 403
    payload = request.get_json()
    if not payload: return jsonify({"status": "error", "message": "No data received"}), 400
    
    invoices_to_process = payload.get('invoices') if isinstance(payload, dict) and 'invoices' in payload else [payload]
    org = Organization.query.get(current_user.org_id)
    tax_rate, count = float(org.tax_rate or 0), 0
    
    try:
        for inv in invoices_to_process:
            if not inv or not isinstance(inv, dict): continue
            inv_no = str(inv.get('invoice_number') or f"QS-{uuid.uuid4().hex[:6].upper()}")
            if Invoice.query.filter_by(org_id=org.id, invoice_number=inv_no).first(): continue
            
            raw_c_id = inv.get('customer_id')
            customer_id = int(raw_c_id) if (raw_c_id and str(raw_c_id).isdigit()) else None
            target_branch_id = inv.get('branch_id') or current_user.branch_id
            referred_by = inv.get('referred_by')
            
            if customer_id and referred_by:
                customer_obj = Customer.query.get(customer_id)
                if customer_obj and customer_obj.phone == referred_by: referred_by = None

            new_inv = Invoice(
                invoice_number=inv_no, status=inv.get('status', 'Paid'), payment_method=inv.get('payment_method', 'Cash'),
                org_id=org.id, user_id=current_user.id, customer_id=customer_id, branch_id=target_branch_id,
                synced=True, date=datetime.now(timezone.utc), referred_by=referred_by
            )
            db.session.add(new_inv)
            db.session.flush()
            
            subtotal = 0
            for item in inv.get('items', []):
                p_id = item.get('product_id')
                if not p_id: continue
                qty = int(item.get('qty') or item.get('quantity') or 0)
                price = float(item.get('price') or item.get('unit_price') or 0)
                if qty <= 0: continue
                
                product = Product.query.get(int(p_id))
                if product and product.org_id == org.id:
                    line_total = round(qty * price, 2)
                    subtotal += line_total
                    db.session.add(InvoiceItem(invoice_id=new_inv.id, product_id=product.id, quantity=qty, unit_price=price, subtotal=line_total))
                    product.stock_quantity -= qty
                    db.session.add(StockLog(product_id=product.id, user_id=current_user.id, change_amount=-qty, reason=f"Sale: {inv_no}"))
            
            tax_val = round(subtotal * (tax_rate / 100), 2)
            new_inv.total, new_inv.tax_amount, new_inv.tax_rate = subtotal + tax_val, tax_val, tax_rate
            
            try:
                admin_msg = f"Sannu! Sabon oda {inv_no} ya shigo na ₦{new_inv.total:,.2f}. Duba dashboard dinka don sarrafa shi."
                if org.phone and send_quikflo_sms(org.phone, admin_msg):
                    org.growth_credits = (org.growth_credits or 0) - 1
                if referred_by:
                    ref_msg = f"Madalla! An yi amfani da link dinka wajen sayayya a {org.name}. Ka samu sabon maki!"
                    if send_quikflo_sms(referred_by, ref_msg):
                        org.growth_credits = (org.growth_credits or 0) - 1
            except Exception as sms_err: 
                print(f"Auto-SMS delivery failed: {sms_err}")
            count += 1
            
        db.session.commit()
        return jsonify({"status": "success", "processed": count}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

@main_bp.route("/settings", methods=['GET', 'POST'])
@login_required
def settings():
    if not has_admin_privileges(): return redirect(url_for('main_bp.dashboard'))
    org = Organization.query.get(current_user.org_id)
    if request.method == 'POST':
        org.name = request.form.get('business_name')
        org.address = request.form.get('address')
        org.phone = request.form.get('phone')
        org.city = request.form.get('city')
        org.tax_rate = float(request.form.get('tax_rate') or 0.0)
        org.whatsapp_number = request.form.get('whatsapp_number')
        org.welcome_text = request.form.get('welcome_message') or request.form.get('welcome_text')
        org.store_description = request.form.get('description') or request.form.get('store_description')
        org.primary_color = request.form.get('primary_color', '#4f46e5')
        org.store_enabled = 'store_enabled' in request.form
        org.referral_enabled = 'referral_enabled' in request.form
        org.bank_name = request.form.get('bank_name')
        org.account_number = request.form.get('account_number')
        org.account_name = request.form.get('account_name')
        org.sender_id = request.form.get('sender_id')
        org.rc_number = request.form.get('rc_number')
        
        new_slug = request.form.get('slug', '').lower().strip().replace(' ', '-')
        if new_slug and new_slug != org.slug:
            existing_slug = Organization.query.filter(Organization.slug == new_slug, Organization.id != org.id).first()
            if not existing_slug: org.slug = new_slug
            else: flash("The network slug is already in use.", "error")
            
        if request.form.get('remove_logo') == 'true': org.logo_path = None
        if 'logo' in request.files:
            file = request.files['logo']
            if file and file.filename != '':
                secure_url = upload_to_cloudinary(file, folder=f"quikflo/{org.slug}/branding")
                if secure_url: org.logo_path = secure_url
                
        if 'cac_document' in request.files:
            cac_file = request.files['cac_document']
            if cac_file and cac_file.filename != '':
                secure_url = upload_to_cloudinary(cac_file, folder=f"quikflo/{org.slug}/legal")
                if secure_url: org.cac_path = secure_url
        
        org.is_verified = False
        db.session.commit()
        flash("Configuration deployed successfully.", "success")

        if is_htmx():
            response = make_response(redirect(url_for('main_bp.settings')))
            response.headers['HX-Refresh'] = 'true'
            return response
        return redirect(url_for('main_bp.settings'))
        
    return render_template("pages/settings.html", org=org)

@main_bp.route("/profile", methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.name = request.form.get('name')
        if request.form.get('password'):
            current_user.password = generate_password_hash(request.form.get('password'))
        db.session.commit()
        flash("Profile updated.", "success")
        if is_htmx():
             response = make_response(redirect(url_for('main_bp.profile')))
             response.headers['HX-Refresh'] = 'true'
             return response
    return render_template("pages/profile.html")

@main_bp.route("/add-sales-goal", methods=['POST'])
@login_required
def add_sales_goal():
    if not has_admin_privileges(): flash("Unauthorized access.", "error"); return redirect(url_for('main_bp.dashboard'))
    target, end_date_str = request.form.get('target_amount', type=float), request.form.get('end_date')
    if target and end_date_str:
        SalesGoal.query.filter_by(org_id=current_user.org_id, is_active=True).update({"is_active": False})
        new_goal = SalesGoal(org_id=current_user.org_id, target_amount=target, end_date=datetime.strptime(end_date_str, '%Y-%m-%d'), is_active=True)
        db.session.add(new_goal)
        db.session.commit()
        flash(f"Monthly goal of ₦{target:,.2f} activated!", "success")
    return redirect(url_for('main_bp.dashboard'))

@main_bp.route("/broadcast/dismiss/<int:id>", methods=['POST'])
@login_required
def dismiss_broadcast(id):
    if not BroadcastRead.query.filter_by(user_id=current_user.id, broadcast_id=id).first():
        db.session.add(BroadcastRead(user_id=current_user.id, broadcast_id=id))
        db.session.commit()
    return jsonify({"status": "success"})

@main_bp.route("/settings/refresh-balance")
@login_required
def refresh_balance():
    org = Organization.query.get(current_user.org_id)
    credits = getattr(org, 'growth_credits', 0) or 0
    return f'<span id="credit-value">{credits}</span> <span class="text-sm text-indigo-400">Credits</span>'

@main_bp.route("/settings/update-termii", methods=['POST'])
@login_required
def update_termii():
    if not has_admin_privileges():
        return '<span class="text-red-500 text-[10px] font-black uppercase tracking-widest">Unauthorized</span>', 403
    org = Organization.query.get(current_user.org_id)
    data = request.get_json() if request.is_json else request.form
    org.sender_id = data.get('sender_id')
    db.session.commit()
    return '<button type="button" class="w-full bg-emerald-500 text-white py-4 rounded-2xl font-black text-[10px] uppercase tracking-widest transition-all"><i class="fas fa-check mr-2"></i> Configuration Saved</button>'

@main_bp.route("/settings/toggle-shop", methods=['POST'])
@login_required
def toggle_shop():
    if not has_admin_privileges(): return "", 403
    org = Organization.query.get(current_user.org_id)
    org.store_enabled = not org.store_enabled
    db.session.commit()
    return ("", 204)

@main_bp.route("/settings/reset-traffic", methods=['POST'])
@login_required
def reset_traffic():
    if not has_admin_privileges(): flash("Unauthorized access.", "error"); return redirect(url_for('main_bp.dashboard'))
    try:
        Product.query.filter_by(org_id=current_user.org_id).update({Product.clicks: 0})
        db.session.commit()
        flash("Storefront traffic statistics have been reset.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error resetting traffic: {str(e)}", "error")
    return redirect(url_for('main_bp.dashboard'))

@main_bp.route("/api/deduct-credit", methods=['POST'])
@login_required
def deduct_credit():
    org = Organization.query.get(current_user.org_id)
    if (org.growth_credits or 0) >= 1:
        org.growth_credits -= 1
        db.session.commit()
        return jsonify({"success": True, "remaining_credits": org.growth_credits})
    return jsonify({"success": False, "message": "Insufficient credits"}), 402

@main_bp.route('/sw.js')
def serve_sw():
    response = make_response(send_from_directory(current_app.static_folder, 'sw.js'))
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate, max-age=0'
    return response
