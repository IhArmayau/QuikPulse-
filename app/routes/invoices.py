from flask import (
    session, Blueprint, render_template, request, redirect,
    url_for, flash, make_response, jsonify, current_app
)
from flask_login import login_required, current_user
from app.models import (
    db, Invoice, InvoiceItem, Product, Customer, StockLog,
    Organization, Branch, db_safe, DBGuard
)
from app.utils.usage_guard import check_invoice_limit, get_usage_stats
from app.decorators import subscription_required
from datetime import datetime, timezone, time
from sqlalchemy import or_
import uuid, csv, io

invoices_bp = Blueprint("invoices_bp", __name__, url_prefix="/invoices")

# ---------------------------------------------------
# ✅ CSRF & Helper Logic
# ---------------------------------------------------
@invoices_bp.record_once
def on_load(state):
    csrf = state.app.extensions.get('csrf')
    if csrf:
        csrf.exempt(create_api)

def safe_commit():
    try:
        db.session.commit()
        return True
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"DB commit failed: {e}")
        return False

# ---------------------------------------------------
# ✅ Inventory API (Dexie Sync)
# ---------------------------------------------------
@invoices_bp.route("/api/products")
@login_required
def get_products_json():
    """Returns products for local Dexie.js storage (Offline-First searching)"""
    products = db_safe(
        lambda: Product.query.filter_by(org_id=current_user.org_id).all(),
        fallback=[]
    )
    return jsonify([{
        "id": p.id,
        "name": p.name,
        "price": float(p.price or 0),
        "stock_quantity": p.stock_quantity,
        "code": p.barcode or str(p.id)
    } for p in products])

# ---------------------------------------------------
# ✅ Invoice Dashboard (Fixed for Offline)
# ---------------------------------------------------
@invoices_bp.route("/")
@login_required
@subscription_required
def invoices():
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').strip()
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    # ✅ Safety Valve: Prevents InterfaceError if Aiven is down
    if not DBGuard.is_live():
        return render_template(
            "pages/invoices.html",
            invoices=[],
            pagination=None,
            db_offline=True,
            usage_data={"reached": False, "count": 0, "limit": 0},
            now=datetime.now(timezone.utc)
        )

    try:
        query = Invoice.query.filter(Invoice.org_id == current_user.org_id)
        if branch_id:
            query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))
            
        if search_query:
            query = query.outerjoin(Customer).filter(
                or_(Invoice.invoice_number.ilike(f"%{search_query}%"), Customer.name.ilike(f"%{search_query}%"))
            )

        pagination = query.order_by(Invoice.date.desc()).paginate(page=page, per_page=15, error_out=False)
        usage = get_usage_stats(current_user.org_id, "invoices_per_month")

        return render_template(
            "pages/invoices.html",
            invoices=pagination.items,
            pagination=pagination,
            usage_data=usage,
            active_branch_id=branch_id,
            db_offline=False,
            now=datetime.now(timezone.utc)
        )
    except Exception:
        # Fallback if query fails unexpectedly
        return render_template("pages/invoices.html", invoices=[], pagination=None, db_offline=True, now=datetime.now(timezone.utc))

# ---------------------------------------------------
# ✅ Provisioning Service (The "Add" Page)
# ---------------------------------------------------
@invoices_bp.route("/add", methods=["GET", "POST"])
@login_required
@subscription_required
def add_invoice():
    # Use db_safe to fetch lists so the page loads even if connection is spotty
    customers = db_safe(
        lambda: Customer.query.filter_by(org_id=current_user.org_id).order_by(Customer.name).all(),
        fallback=[]
    )
    products = db_safe(
        lambda: Product.query.filter_by(org_id=current_user.org_id).all(),
        fallback=[]
    )
    
    return render_template(
        "pages/add_invoice.html",
        customers=customers,
        products=products,
        now=datetime.now(timezone.utc),
        db_offline=not DBGuard.is_live()
    )

# ---------------------------------------------------
# ✅ Sync Engine: Create API
# ---------------------------------------------------
@invoices_bp.route("/create_api", methods=["POST"])
def create_api():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication required"}), 401

    if not DBGuard.is_live():
        return jsonify({"error": "Database is currently offline. Your data is saved locally and will sync later."}), 503

    org = Organization.query.get(current_user.org_id)
    if org is None:
        return jsonify({"error": "Organization not found"}), 404

    if check_invoice_limit(org):
        return jsonify({"error": "Limit reached. Upgrade required."}), 403

    data = request.get_json()
    if not data or not data.get('items'):
        return jsonify({"error": "No items provided"}), 400

    try:
        tax_rate = float(org.tax_rate or 0)
        inv_num = data.get('invoice_number') or f"SALE-{uuid.uuid4().hex[:6].upper()}"

        new_invoice = Invoice(
            invoice_number=inv_num,
            total=0,
            status="Paid" if data.get('is_paid') else "Unpaid",
            payment_method=data.get('payment_method', 'Transfer'),
            date=datetime.now(timezone.utc),
            org_id=org.id,
            branch_id=current_user.branch_id,
            user_id=current_user.id,
            customer_id=data.get('customer_id')
        )
        db.session.add(new_invoice)
        db.session.flush()

        subtotal_sum = 0
        for item in data.get('items', []):
            product = Product.query.with_for_update().get(item.get('product_id'))
            qty = int(item.get('qty', 0))
            price = float(item.get('price', 0))

            if not product or qty <= 0: continue

            if product.stock_quantity < qty:
                db.session.rollback()
                return jsonify({"error": f"Insufficient stock for {product.name}"}), 400

            line_total = round(qty * price, 2)
            subtotal_sum += line_total

            db.session.add(InvoiceItem(
                invoice_id=new_invoice.id,
                product_id=product.id,
                quantity=qty,
                unit_price=price,
                subtotal=line_total
            ))
            product.stock_quantity -= qty

        tax_amount = round(subtotal_sum * (tax_rate / 100), 2)
        new_invoice.total = subtotal_sum + tax_amount
        new_invoice.tax_amount = tax_amount

        if safe_commit():
            return jsonify({"status": "success", "invoice_number": inv_num}), 201
        return jsonify({"error": "Commit failed"}), 500
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500

# ---------------------------------------------------
# ✅ CSV Export, Summary & Management (Existing Logic)
# ---------------------------------------------------
@invoices_bp.route("/export/csv")
@login_required
def export_csv():
    if not DBGuard.is_live():
        flash("Cannot export CSV while offline.", "danger")
        return redirect(url_for('invoices_bp.invoices'))
        
    branch_id = request.args.get('branch_id', type=int)
    query = Invoice.query.filter_by(org_id=current_user.org_id)
    if branch_id:
        query = query.filter_by(branch_id=branch_id)
    invoices = query.order_by(Invoice.date.desc()).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date', 'Invoice #', 'Customer', 'Total', 'Status'])
    for inv in invoices:
        writer.writerow([
            inv.date.strftime('%Y-%m-%d'),
            inv.invoice_number,
            inv.customer.name if inv.customer else 'N/A',
            inv.total,
            inv.status
        ])
    output.seek(0)
    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = f"attachment; filename=invoices_{datetime.now().strftime('%Y%m%d')}.csv"
    response.headers["Content-type"] = "text/csv"
    return response

@invoices_bp.route("/daily-summary")
@login_required
@subscription_required
def daily_summary():
    if not DBGuard.is_live():
        flash("Daily summary requires a live connection.", "info")
        return redirect(url_for('invoices_bp.invoices'))

    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today, time.min, tzinfo=timezone.utc)
    end = datetime.combine(today, time.max, tzinfo=timezone.utc)
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    query = Invoice.query.filter(Invoice.org_id == current_user.org_id, Invoice.date >= start, Invoice.date <= end)
    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))
    
    invoices_today = query.all()
    revenue = sum(float(inv.total or 0) for inv in invoices_today)
    summary = {"date": today.strftime("%B %d, %Y"), "revenue": round(revenue, 2), "sales_count": len(invoices_today)}
    return render_template("pages/daily_summary.html", summary=summary)

@invoices_bp.route("/receipt/<int:id>")
@login_required
@subscription_required
def view_invoice(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    org = Organization.query.get(current_user.org_id)
    return render_template("pages/receipt.html", invoice=invoice, organization=org, is_public=False)

@invoices_bp.route("/mark_paid/<int:id>", methods=["POST"])
@login_required
@subscription_required
def mark_paid(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    if invoice.status == "Unpaid":
        invoice.status = "Paid"
        invoice.payment_method = request.form.get('payment_method', 'Transfer')
        if safe_commit():
            flash(f"Invoice {invoice.invoice_number} cleared.", "success")
    return redirect(url_for('invoices_bp.invoices'))

@invoices_bp.route("/save_signature/<int:id>", methods=["POST"])
@login_required
@subscription_required
def save_signature(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    data = request.get_json()
    if data and 'signature' in data:
        invoice.signature = data['signature']
        if safe_commit():
            return jsonify({"status": "success"})
    return jsonify({"error": "Save failed"}), 500
