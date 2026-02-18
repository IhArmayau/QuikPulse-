from flask import session, Blueprint, render_template, request, redirect, url_for, flash, make_response, jsonify, current_app
from flask_login import login_required, current_user
from app.models import db, Invoice, InvoiceItem, Product, Customer, StockLog, Organization, Branch
from app.utils.usage_guard import check_invoice_limit, get_usage_stats
from datetime import datetime, timezone, time
from sqlalchemy import or_
import uuid, csv, io, json, os
import cloudinary.uploader  # Added for Cloudinary support

# Import the subscription decorator
from app.decorators import subscription_required

invoices_bp = Blueprint("invoices_bp", __name__, url_prefix="/invoices")

@invoices_bp.route("/")
@login_required
@subscription_required
def invoices():
    """Invoice dashboard with optimized multi-tenant and branch filtering."""
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').strip()
    
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    query = Invoice.query.filter(Invoice.org_id == current_user.org_id)
    
    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))

    if search_query:
        query = query.outerjoin(Customer).filter(
            or_(
                Invoice.invoice_number.ilike(f"%{search_query}%"),
                Customer.name.ilike(f"%{search_query}%")
            )
        )

    pagination = query.order_by(Invoice.date.desc()).paginate(page=page, per_page=15, error_out=False)

    usage = get_usage_stats(current_user.org_id, "invoices_per_month")
    customers = Customer.query.filter_by(org_id=current_user.org_id).order_by(Customer.name).all()
    products = Product.query.filter_by(org_id=current_user.org_id).all()

    available_branches = []
    if current_user.role == 'admin':
        available_branches = Branch.query.filter_by(org_id=current_user.org_id).all()

    return render_template(
        "pages/invoices.html",
        invoices=pagination.items,
        pagination=pagination,
        customers=customers,
        products=products,
        usage_data=usage,
        available_branches=available_branches,
        active_branch_id=branch_id,
        now=datetime.now(timezone.utc)
    )

@invoices_bp.route("/export/csv")
@login_required
@subscription_required
def export_csv():
    """Exports branch-filtered sales data to CSV."""
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['Invoice #', 'Date', 'Customer', 'Total', 'Status', 'Payment', 'Branch'])

    query = Invoice.query.filter_by(org_id=current_user.org_id)
    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))
    
    invoices_list = query.order_by(Invoice.date.desc()).all()

    for inv in invoices_list:
        cust_name = inv.customer.name if inv.customer else 'Walk-in'
        b_name = inv.branch.name if inv.branch else 'Global'
        cw.writerow([
            inv.invoice_number,
            inv.date.strftime('%Y-%m-%d'),
            cust_name,
            inv.total,
            inv.status,
            inv.payment_method,
            b_name
        ])

    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = f"attachment; filename=sales_export_{datetime.now().strftime('%Y%m%d')}.csv"
    output.headers["Content-type"] = "text/csv"
    return output

@invoices_bp.route("/create_api", methods=["POST"])
@login_required
@subscription_required
def create_api():
    """Atomic AJAX POS creation with inventory locking and dynamic branch assignment."""
    org = Organization.query.get(current_user.org_id)

    # PERMANENT FIX: Allow 'pro' and 'unlimited' plans to bypass the usage check
    # To disable limits for EVERYONE, comment out the entire 'if' block below.
    if org.plan_type not in ['pro', 'unlimited']:
        if check_invoice_limit(org):
            return jsonify({"error": "Invoice limit reached. Please upgrade your plan."}), 403

    data = request.get_json()
    if not data or not data.get('items'):
        return jsonify({"error": "No items provided"}), 400

    target_branch_id = data.get('branch_id') or current_user.branch_id

    try:
        tax_rate = float(org.tax_rate if org.tax_rate is not None else 0)
        is_paid = data.get('is_paid') in [True, "true"]

        new_invoice = Invoice(
            invoice_number=f"SALE-{uuid.uuid4().hex[:6].upper()}",
            total=0,
            status="Paid" if is_paid else "Unpaid",
            payment_method=data.get('payment_method', 'Cash') if is_paid else "N/A",
            date=datetime.now(timezone.utc),
            org_id=org.id,
            branch_id=target_branch_id,
            user_id=current_user.id,
            customer_id=data.get('customer_id') or None
        )

        db.session.add(new_invoice)
        db.session.flush()

        subtotal_sum = 0
        low_stock_alerts = []

        for item in data.get('items', []):
            product = Product.query.with_for_update().filter_by(
                id=item.get('product_id'),
                org_id=org.id
            ).first()

            qty = int(item.get('qty', 0))
            price = float(item.get('price', 0))

            if product and qty > 0:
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
                db.session.add(StockLog(
                    product_id=product.id,
                    user_id=current_user.id,
                    change_amount=-qty,
                    reason=f"Sale: {new_invoice.invoice_number}"
                ))

                if product.stock_quantity <= (product.min_stock_level or 0):
                    low_stock_alerts.append({"name": product.name, "remaining": product.stock_quantity})

        tax_amount = round(subtotal_sum * (tax_rate / 100), 2)
        new_invoice.total = subtotal_sum + tax_amount
        new_invoice.tax_amount = tax_amount
        new_invoice.tax_rate = tax_rate

        db.session.commit()

        return jsonify({
            "status": "success",
            "invoice_number": new_invoice.invoice_number,
            "id": new_invoice.id,
            "low_stock_alerts": low_stock_alerts
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500

@invoices_bp.route("/daily-summary")
@login_required
@subscription_required
def daily_summary():
    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today, time.min, tzinfo=timezone.utc)
    end = datetime.combine(today, time.max, tzinfo=timezone.utc)

    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    query = Invoice.query.filter(
        Invoice.org_id == current_user.org_id,
        Invoice.date >= start,
        Invoice.date <= end
    )

    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))

    invoices_today = query.all()
    revenue = sum(float(inv.total or 0) for inv in invoices_today)
    total_cost = 0
    total_items = 0

    for inv in invoices_today:
        for item in inv.items:
            if item.product:
                total_cost += float(item.product.cost_price or 0) * item.quantity
                total_items += item.quantity

    summary = {
        "date": today.strftime("%B %d, %Y"),
        "revenue": round(revenue, 2),
        "cost": round(total_cost, 2),
        "profit": round(revenue - total_cost, 2),
        "sales_count": len(invoices_today),
        "items_sold": total_items
    }
    return render_template("pages/daily_summary.html", summary=summary)

@invoices_bp.route("/debtors")
@login_required
@subscription_required
def debtors():
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id
    query = Invoice.query.filter_by(org_id=current_user.org_id, status="Unpaid")

    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))

    invoices_list = query.all()
    total_debt = sum(inv.total for inv in invoices_list)
    return render_template("pages/debtors.html", invoices=invoices_list, total_debt=total_debt)

@invoices_bp.route("/receipt/<int:id>")
@login_required
@subscription_required
def view_invoice(id):
    """Internal receipt view with full organization branding and QR link."""
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    org = Organization.query.get(current_user.org_id)
    # Generate the absolute URL for the QR code
    qr_url = url_for('invoices_bp.public_receipt', id=invoice.id, _external=True)
    return render_template("pages/receipt.html", invoice=invoice, organization=org, is_public=False, qr_url=qr_url)

@invoices_bp.route("/public/receipt/<int:id>")
def public_receipt(id):
    """External receipt view for customers - Always accessible with QR link."""
    invoice = Invoice.query.get_or_404(id)
    org = Organization.query.get(invoice.org_id)
    # Generate the absolute URL for the QR code
    qr_url = url_for('invoices_bp.public_receipt', id=invoice.id, _external=True)
    return render_template("pages/receipt.html", invoice=invoice, organization=org, is_public=True, qr_url=qr_url)

@invoices_bp.route("/delete/<int:id>", methods=["POST"])
@login_required
@subscription_required
def delete_invoice(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    try:
        for item in invoice.items:
            product = Product.query.with_for_update().get(item.product_id)
            if product:
                product.stock_quantity += item.quantity
                db.session.add(StockLog(
                    product_id=product.id,
                    user_id=current_user.id,
                    change_amount=item.quantity,
                    reason=f"Restored: Deletion of {invoice.invoice_number}"
                ))
        db.session.delete(invoice)
        db.session.commit()
        flash("Invoice deleted and stock restored.", "success")
    except Exception:
        db.session.rollback()
        flash("Delete failed.", "danger")
    return redirect(url_for('invoices_bp.invoices'))

@invoices_bp.route("/mark_paid/<int:id>", methods=["POST"])
@login_required
@subscription_required
def mark_paid(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    if invoice.status == "Unpaid":
        invoice.status = "Paid"
        invoice.payment_method = request.form.get('payment_method', 'Transfer')
        db.session.commit()
        flash(f"Invoice {invoice.invoice_number} cleared.", "success")
    else:
        flash("Invoice already paid.", "info")
    return redirect(url_for('invoices_bp.debtors'))

@invoices_bp.route("/save_signature/<int:id>", methods=["POST"])
@login_required
@subscription_required
def save_signature(id):
    """Saves a signature by uploading to Cloudinary and storing the URL."""
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    data = request.get_json()

    if not data or 'signature' not in data:
        return jsonify({"error": "No signature data"}), 400

    try:
        # Upload Base64 signature to Cloudinary
        upload_result = cloudinary.uploader.upload(
            data['signature'],
            folder=f"quikflo/signatures/org_{current_user.org_id}",
            public_id=f"sig_{invoice.invoice_number}",
            overwrite=True
        )

        # Save the Cloudinary secure URL to the database
        invoice.signature = upload_result['secure_url']
        db.session.commit()
        return jsonify({"status": "success", "url": invoice.signature})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500

@invoices_bp.route("/products_json")
@login_required
@subscription_required
def get_products_json():
    """Returns a JSON list of products for the POS to save in the browser (SaaS Sync)."""
    products = Product.query.filter_by(org_id=current_user.org_id).all()
    return jsonify([
        {
            "id": p.id,
            "name": p.name,
            "price": float(p.price),
            "stock_quantity": p.stock_quantity
        } for p in products
    ])
