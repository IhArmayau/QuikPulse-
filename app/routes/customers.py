from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from sqlalchemy import func
from app.models import Customer, db, Organization, Invoice, Delivery, SubscriptionRequest, MessageLog
from datetime import datetime, timezone
import os
import requests
from werkzeug.utils import secure_filename
# Import SaaS guards and the new subscription decorator
from app.utils.usage_guard import guard_access, check_usage
from app.decorators import subscription_required

customers_bp = Blueprint('customers_bp', __name__, url_prefix='/customers')

# --- Helper: SMS Engine ---
def send_quikflo_sms(org, recipient_phone, message_text):
    """Internal helper to hit BulkSMSNigeria API"""
    api_token = os.getenv('BULKSMS_TOKEN')
    
    # If token is missing, we return a tuple to indicate why it failed
    if not api_token:
        return False, "API Token not configured in system environment."

    payload = {
        'api_token': api_token,
        'from': org.sender_id or 'QUIKFLO',
        'to': recipient_phone,
        'body': message_text,
        'dnd': 2 # Bypass DND for transactional messages
    }
    try:
        response = requests.post('https://www.bulksmsnigeria.com/api/v2/sms/send', data=payload, timeout=10)
        if response.status_code == 200:
            return True, "Success"
        return False, f"Gateway returned status: {response.status_code}"
    except Exception as e:
        return False, str(e)

# --- Subscription Receipt Upload ---
@customers_bp.route("/upload-receipt", methods=['POST'])
@login_required
def upload_receipt():
    plan_id = request.form.get('plan_id')
    file = request.files.get('proof_img')
    if not file or file.filename == '':
        flash("Please select a valid payment receipt image.", "danger")
        return redirect(url_for('main_bp.billing'))

    allowed_exts = {'.png', '.jpg', '.jpeg', '.pdf'}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed_exts:
        flash("Invalid file type. Please upload an image or PDF.", "danger")
        return redirect(url_for('main_bp.billing'))

    try:
        timestamp = int(datetime.now().timestamp())
        filename = secure_filename(f"receipt_u{current_user.id}_p{plan_id}_{timestamp}{ext}")
        upload_path = os.path.join(current_app.root_path, 'static/uploads/receipts')
        if not os.path.exists(upload_path):
            os.makedirs(upload_path, exist_ok=True)

        file.save(os.path.join(upload_path, filename))
        new_request = SubscriptionRequest(
            org_id=current_user.org_id,
            user_id=current_user.id,
            plan_id=int(plan_id),
            proof_img=filename,
            status='Pending',
            request_date=datetime.now(timezone.utc)
        )
        db.session.add(new_request)
        db.session.commit()
        flash("Receipt submitted! Verification in progress.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Upload failed: {str(e)}", "danger")
    return redirect(url_for('main_bp.billing'))

# --- List Customers ---
@customers_bp.route("/", methods=['GET'])
@login_required
@subscription_required
def customers():
    search_query = request.args.get('search', '').strip()
    query = Customer.query.filter_by(org_id=current_user.org_id)

    if search_query:
        query = query.filter(
            (Customer.name.ilike(f"%{search_query}%")) |
            (Customer.email.ilike(f"%{search_query}%")) |
            (Customer.phone.ilike(f"%{search_query}%"))
        )
    customers_results = query.order_by(Customer.name.asc()).all()
    for customer in customers_results:
        customer.total_spent = db.session.query(func.sum(Invoice.total))\
            .filter(Invoice.customer_id == customer.id, Invoice.status == 'Paid').scalar() or 0
        customer.balance = db.session.query(func.sum(Invoice.total))\
            .filter(Invoice.customer_id == customer.id, Invoice.status == 'Unpaid').scalar() or 0
        customer.active_orders = Delivery.query.filter(
            Delivery.customer_id == customer.id,
            Delivery.status != 'Completed'
        ).count()
    return render_template("pages/customers.html", customers=customers_results, search_query=search_query)

# --- ONE-CLICK CUSTOMER SMS ---
@customers_bp.route("/send-sms/<int:id>", methods=['POST'])
@login_required
@subscription_required
def send_customer_sms(id):
    """Specific route for profile buttons (Receipts/Reminders)"""
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    org = current_user.organization
    
    if org.growth_credits < 1:
        return jsonify({"success": False, "error": "Insufficient SMS credits."}), 402

    data = request.get_json()
    message_content = data.get('message')
    
    if not message_content:
        return jsonify({"success": False, "error": "No message content provided."}), 400

    # Call helper and unpack the success status and error message
    success, error_msg = send_quikflo_sms(org, customer.phone, message_content)
    
    if success:
        org.growth_credits -= 1
        new_log = MessageLog(
            org_id=org.id,
            customer_id=customer.id,
            content=message_content,
            status='Sent',
            created_at=datetime.now(timezone.utc)
        )
        db.session.add(new_log)
        db.session.commit()
        return jsonify({"success": True})
    
    # Return 400 instead of 500 for missing tokens/gateway errors so JS can catch it
    return jsonify({"success": False, "error": error_msg}), 400

# --- DIRECT MESSAGING & LOGGING (Manual Form) ---
@customers_bp.route("/message/<int:id>", methods=['POST'])
@login_required
@subscription_required
def message_customer(id):
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    org = current_user.organization
    
    if org.growth_credits < 1:
        return jsonify({"error": "Insufficient SMS credits."}), 402

    message_body = request.form.get('message')
    if not message_body:
        return jsonify({"error": "Message content is required."}), 400

    personalized_text = message_body.replace("{name}", customer.name or "Customer")
    
    success, error_msg = send_quikflo_sms(org, customer.phone, personalized_text)
    
    if success:
        org.growth_credits -= 1
        new_log = MessageLog(
            org_id=org.id,
            customer_id=customer.id,
            content=personalized_text,
            status='Sent',
            created_at=datetime.now(timezone.utc)
        )
        db.session.add(new_log)
        db.session.commit()
        return jsonify({"status": "success", "message": f"Message delivered to {customer.name}"})

    return jsonify({"error": error_msg}), 400

# --- Add Customer (Form) ---
@customers_bp.route("/add", methods=['GET', 'POST'])
@login_required
@subscription_required
def add_customer():
    if request.method == 'POST':
        limit_check = guard_access("customers", redirect_to="customers_bp.customers")
        if limit_check: return limit_check

        try:
            mode = request.form.get('mode', 'retail')
            new_customer = Customer(
                name=request.form.get('name'),
                email=request.form.get('email'),
                phone=request.form.get('phone'),
                mode=mode,
                credit_limit=float(request.form.get('credit_limit', 0)) if mode == 'corporate' else 0.0,
                latitude=float(request.form.get('latitude', 12.0022)),
                longitude=float(request.form.get('longitude', 8.5920)),
                org_id=current_user.org_id,
                user_id=current_user.id
            )
            db.session.add(new_customer)
            db.session.commit()
            flash(f"Customer {new_customer.name} added.", "success")
            return redirect(url_for('customers_bp.customers'))
        except Exception:
            db.session.rollback()
            flash("Error: Ensure data is valid and email/phone is unique.", "danger")
    return render_template("pages/add_customer.html")

# --- API Add Customer ---
@customers_bp.route("/add_api", methods=['POST'])
@login_required
@subscription_required
def add_api():
    reached, count, limit = check_usage(current_user.organization, "customers")
    if reached:
        return jsonify({"error": f"Limit reached ({limit})."}), 403

    data = request.get_json() or {}
    try:
        new_customer = Customer(
            name=data.get('name'),
            phone=data.get('phone'),
            email=data.get('email'),
            org_id=current_user.org_id,
            user_id=current_user.id
        )
        db.session.add(new_customer)
        db.session.commit()
        return jsonify({"status": "success", "id": new_customer.id, "name": new_customer.name}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400

# --- EDIT CUSTOMER ---
@customers_bp.route("/edit/<int:id>", methods=['GET', 'POST'])
@login_required
@subscription_required
def edit_customer(id):
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    if request.method == 'POST':
        try:
            customer.name = request.form.get('name')
            customer.email = request.form.get('email')
            customer.phone = request.form.get('phone')
            customer.mode = request.form.get('mode', 'retail')
            customer.credit_limit = float(request.form.get('credit_limit', 0)) if customer.mode == 'corporate' else 0.0
            db.session.commit()
            flash(f"Details for {customer.name} updated.", "success")
            return redirect(url_for('customers_bp.customers'))
        except Exception:
            db.session.rollback()
            flash("Update failed. Check if email/phone is already taken.", "danger")
    return render_template("pages/edit_customer.html", customer=customer)

# --- Delete Customer ---
@customers_bp.route("/delete/<int:id>", methods=['POST'])
@login_required
@subscription_required
def delete_customer(id):
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    unpaid = db.session.query(func.sum(Invoice.total)).filter_by(customer_id=id, status='Unpaid').scalar() or 0
    if unpaid > 0:
        flash(f"Cannot delete client with outstanding balance: ₦{unpaid:,.2f}", "danger")
        return redirect(url_for('customers_bp.customers'))
    try:
        db.session.delete(customer)
        db.session.commit()
        flash("Customer deleted.", "info")
    except Exception:
        db.session.rollback()
        flash("Error: Customer has transaction history.", "danger")
    return redirect(url_for('customers_bp.customers'))

# --- Customer Profile ---
@customers_bp.route("/profile/<int:id>")
@login_required
@subscription_required
def customer_profile(id):
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    invoices = Invoice.query.filter_by(customer_id=id).order_by(Invoice.date.desc()).all()
    deliveries = Delivery.query.filter_by(customer_id=id).order_by(Delivery.id.desc()).all()

    # Fetch Communication History
    message_history = MessageLog.query.filter_by(customer_id=id).order_by(MessageLog.created_at.desc()).all()

    total_revenue = sum(inv.total for inv in invoices if inv.status == 'Paid')
    outstanding_debt = sum(inv.total for inv in invoices if inv.status == 'Unpaid')

    return render_template("pages/customer_profile.html",
                           customer=customer,
                           invoices=invoices,
                           total_revenue=total_revenue,
                           outstanding_debt=outstanding_debt,
                           deliveries=deliveries,
                           message_history=message_history)
