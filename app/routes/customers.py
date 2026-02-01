import os
from datetime import datetime, timezone
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    current_app
)
from flask_login import login_required, current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.models import (
    Customer,
    db,
    Invoice,
    Delivery,
    SubscriptionRequest,
    db_safe,
    DBGuard
)
from app.utils.usage_guard import guard_access, check_usage
from app.decorators import subscription_required

customers_bp = Blueprint(
    "customers_bp",
    __name__,
    url_prefix="/customers"
)

# ---------------------------------------------------
# ✅ CSRF Production Fix (Exempt API route)
# ---------------------------------------------------
@customers_bp.record_once
def on_load(state):
    """Exempts API routes from CSRF once the blueprint is registered."""
    csrf = state.app.extensions.get("csrf")
    if csrf:
        csrf.exempt(add_api)

# ---------------------------------------------------
# ✅ Subscription Receipt Upload
# ---------------------------------------------------
@customers_bp.route("/upload-receipt", methods=["POST"])
@login_required
def upload_receipt():
    if not DBGuard.is_live():
        flash("Cannot upload receipts while offline.", "danger")
        return redirect(url_for("main_bp.billing"))
    
    plan_id = request.form.get("plan_id")
    file = request.files.get("proof_img")
    
    if not file or file.filename == "":
        flash("Please select a valid payment receipt image.", "danger")
        return redirect(url_for("main_bp.billing"))
        
    allowed_exts = {".png", ".jpg", ".jpeg", ".pdf"}
    ext = os.path.splitext(file.filename)[1].lower()

    if ext not in allowed_exts:
        flash("Invalid file type. Please upload an image or PDF.", "danger")
        return redirect(url_for("main_bp.billing"))

    try:
        timestamp = int(datetime.now().timestamp())
        filename = secure_filename(
            f"receipt_u{current_user.id}_p{plan_id}_{timestamp}{ext}"
        )
        upload_path = os.path.join(current_app.root_path, "static/uploads/receipts")
        os.makedirs(upload_path, exist_ok=True)
        file.save(os.path.join(upload_path, filename))

        new_request = SubscriptionRequest(
            org_id=current_user.org_id,
            user_id=current_user.id,
            plan_id=int(plan_id),
            proof_img=filename,
            status="Pending",
            request_date=datetime.now(timezone.utc)
        )
        db.session.add(new_request)
        db.session.commit()
        flash("Receipt submitted! Verification in progress.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Upload failed: {str(e)}", "danger")

    return redirect(url_for("main_bp.billing"))

# ---------------------------------------------------
# ✅ List Customers (The Ledger)
# ---------------------------------------------------
@customers_bp.route("/", methods=["GET"])
@login_required
@subscription_required
def customers():
    # If the database engine is flagged as offline, serve the specialized offline template
    if not DBGuard.is_live():
        return render_template(
            "pages/customers.html",
            customers=[],
            search_query="",
            db_offline=True
        )

    search_query = request.args.get("search", "").strip()
    query = Customer.query.filter_by(org_id=current_user.org_id)

    if search_query:
        query = query.filter(
            (Customer.name.ilike(f"%{search_query}%")) |
            (Customer.email.ilike(f"%{search_query}%")) |
            (Customer.phone.ilike(f"%{search_query}%"))
        )

    customers_results = db_safe(
        lambda: query.order_by(Customer.name.asc()).all(),
        fallback=[]
    )

    # Calculate financial metrics for each customer in the list
    for customer in customers_results:
        customer.total_spent = db_safe(
            lambda: db.session.query(func.sum(Invoice.total))
            .filter(Invoice.customer_id == customer.id, Invoice.status == "Paid")
            .scalar(),
            fallback=0
        ) or 0
        
    return render_template(
        "pages/customers.html",
        customers=customers_results,
        search_query=search_query,
        db_offline=False
    )

# ---------------------------------------------------
# ✅ Add Customer (Web Form - Online Path)
# ---------------------------------------------------
@customers_bp.route("/add", methods=["GET", "POST"])
@login_required
@subscription_required
def add_customer():
    if request.method == "POST":
        # Enforce subscription tier limits
        limit_check = guard_access("customers", redirect_to="customers_bp.customers")
        if limit_check:
            return limit_check

        try:
            mode = request.form.get("mode", "retail")
            new_customer = Customer(
                name=request.form.get("name"),
                email=request.form.get("email"),
                phone=request.form.get("phone"),
                mode=mode,
                credit_limit=float(request.form.get("credit_limit", 0)) if mode == "corporate" else 0.0,
                latitude=float(request.form.get("latitude", 12.0022)),
                longitude=float(request.form.get("longitude", 8.5920)),
                org_id=current_user.org_id,
                user_id=current_user.id
            )
            db.session.add(new_customer)
            db.session.commit()
            flash(f"Customer {new_customer.name} provisioned successfully.", "success")
            return redirect(url_for("customers_bp.customers"))
        except IntegrityError:
            db.session.rollback()
            flash("Error: Email or Phone Number already registered in the ledger.", "danger")
        except Exception as e:
            db.session.rollback()
            flash(f"Provisioning failed: {str(e)}", "danger")

    return render_template("pages/add_customer.html")

# ---------------------------------------------------
# ✅ API Add Customer (Background Sync Endpoint)
# ---------------------------------------------------
@customers_bp.route("/add_api", methods=["POST"])
def add_api():
    """Background sync endpoint for Service Worker to push Dexie outbox items."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    # Re-verify usage limits upon sync arrival
    reached, count, limit = check_usage(current_user.organization, "customers")
    if reached:
        return jsonify({"status": "error", "message": f"Organization limit reached ({limit})."}), 403

    data = request.get_json() or {}
    try:
        mode = data.get("mode", "retail")
        new_customer = Customer(
            name=data.get("name"),
            phone=data.get("phone"),
            email=data.get("email"),
            mode=mode,
            credit_limit=float(data.get("credit_limit", 0)) if mode == "corporate" else 0.0,
            latitude=float(data.get("latitude", 12.0022)),
            longitude=float(data.get("longitude", 8.5920)),
            org_id=current_user.org_id,
            user_id=current_user.id
        )
        db.session.add(new_customer)
        db.session.commit()

        return jsonify({
            "status": "success",
            "id": new_customer.id,
            "name": new_customer.name
        }), 201

    except IntegrityError:
        db.session.rollback()
        return jsonify({"status": "error", "message": "Duplicate detected during sync (Email/Phone)."}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 400

# ---------------------------------------------------
# ✅ Edit Customer
# ---------------------------------------------------
@customers_bp.route("/edit/<int:id>", methods=["GET", "POST"])
@login_required
@subscription_required
def edit_customer(id):
    if not DBGuard.is_live():
        flash("Cannot edit customer nodes while offline.", "danger")
        return redirect(url_for("customers_bp.customers"))
        
    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    
    if request.method == "POST":
        try:
            customer.name = request.form.get("name")
            customer.email = request.form.get("email")
            customer.phone = request.form.get("phone")
            customer.mode = request.form.get("mode", "retail")
            customer.credit_limit = float(request.form.get("credit_limit", 0)) if customer.mode == "corporate" else 0.0
            
            db.session.commit()
            flash(f"Configuration for {customer.name} updated.", "success")
            return redirect(url_for("customers_bp.customers"))
        except IntegrityError:
            db.session.rollback()
            flash("Update failed: Identity conflict (Duplicate Email/Phone).", "danger")
        except Exception:
            db.session.rollback()
            flash("System error during record update.", "danger")

    return render_template("pages/edit_customer.html", customer=customer)

# ---------------------------------------------------
# ✅ Delete (Purge) Customer
# ---------------------------------------------------
@customers_bp.route("/delete/<int:id>", methods=["POST"])
@login_required
@subscription_required
def delete_customer(id):
    if not DBGuard.is_live():
        flash("Purge operation restricted during offline mode.", "danger")
        return redirect(url_for("customers_bp.customers"))

    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    try:
        db.session.delete(customer)
        db.session.commit()
        flash(f"Customer node {customer.name} purged from ledger.", "info")
    except Exception:
        db.session.rollback()
        flash("Integrity Error: Customer has active transaction history and cannot be deleted.", "danger")
        
    return redirect(url_for("customers_bp.customers"))

# ---------------------------------------------------
# ✅ Customer Profile View
# ---------------------------------------------------
@customers_bp.route("/profile/<int:id>")
@login_required
@subscription_required
def customer_profile(id):
    if not DBGuard.is_live():
        flash("Node profile unavailable in offline mode.", "danger")
        return redirect(url_for("customers_bp.customers"))

    customer = Customer.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    
    # Financial data retrieval
    invoices = Invoice.query.filter_by(customer_id=id).order_by(Invoice.date.desc()).all()
    deliveries = Delivery.query.filter_by(customer_id=id).order_by(Delivery.id.desc()).all()
    
    total_revenue = sum(inv.total for inv in invoices if inv.status == "Paid")
    outstanding_debt = sum(inv.total for inv in invoices if inv.status == "Unpaid")

    return render_template(
        "pages/customer_profile.html",
        customer=customer,
        invoices=invoices,
        total_revenue=total_revenue,
        outstanding_debt=outstanding_debt,
        deliveries=deliveries
    )
