from flask import session, Blueprint, render_template, request, redirect, url_for, flash, make_response, jsonify, current_app, abort
from flask_login import login_required, current_user
from app.models import db, Invoice, InvoiceItem, Product, Customer, StockLog, Organization, Branch
from app.utils.usage_guard import get_usage_stats
from datetime import datetime, timezone, time, timedelta
from sqlalchemy import or_
from sqlalchemy.orm import joinedload
import uuid, csv, io, json, os, qrcode, base64, requests
import cloudinary.uploader

invoices_bp = Blueprint("invoices_bp", __name__, url_prefix="/invoices")

# --- HELPERS ---
def is_htmx():
    return request.headers.get('HX-Request') == 'true'

def get_receipt_context(invoice_id, is_public=False):
    """Generates QR and Logo as Base64 for offline/PDF consistency with Eager Loading."""
    try:
        # Optimized Query: One trip to fetch everything
        query = Invoice.query.options(
            joinedload(Invoice.items).joinedload(InvoiceItem.product),
            joinedload(Invoice.customer),
            joinedload(Invoice.organization)
        )
        
        if is_public:
            invoice = query.get_or_404(invoice_id)
        else:
            invoice = query.filter(Invoice.id == invoice_id, Invoice.org_id == current_user.org_id).first_or_404()
        
        org = invoice.organization
    except Exception as e:
        current_app.logger.error(f"Receipt Context Error: {e}")
        return {
            "invoice": None,
            "organization": None,
            "qr_base64": None,
            "logo_base64": None,
            "qr_url": "",
            "total_savings": 0,
            "db_error": True
        }

    total_savings = 0
    for item in invoice.items:
        if item.product and float(item.product.price) > float(item.unit_price):
            savings_per_unit = float(item.product.price) - float(item.unit_price)
            total_savings += (savings_per_unit * item.quantity)

    verify_url = url_for('invoices_bp.public_receipt', id=invoice.id, _external=True)
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=1)
    qr.add_data(verify_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    qr_base64 = base64.b64encode(buf.getvalue()).decode('utf-8')

    logo_base64 = None
    l_path = getattr(org, 'logo_path', None)
    if l_path:
        if l_path.startswith('http'):
            try:
                resp = requests.get(l_path, timeout=5)
                if resp.status_code == 200:
                    logo_base64 = base64.b64encode(resp.content).decode('utf-8')
            except Exception as e:
                current_app.logger.error(f"External Logo Fetch Error: {e}")
        else:
            local_logo_path = os.path.join(current_app.root_path, 'static', 'logos', l_path)
            if os.path.exists(local_logo_path):
                try:
                    with open(local_logo_path, "rb") as image_file:
                        logo_base64 = base64.b64encode(image_file.read()).decode('utf-8')
                except Exception as e:
                    current_app.logger.error(f"Logo Base64 Error: {e}")

    qr_url = getattr(invoice, 'qr_code_url', None) or ""
    return {
        "invoice": invoice,
        "organization": org,
        "qr_base64": qr_base64,
        "logo_base64": logo_base64,
        "qr_url": qr_url,
        "total_savings": total_savings
    }

# --- MAIN DASHBOARD & EXPORT ---
@invoices_bp.route("/")
@login_required
def invoices():
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').strip()
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id

    # Optimized Query: Eager load Customer for the list view
    query = Invoice.query.options(joinedload(Invoice.customer)).filter(Invoice.org_id == current_user.org_id)

    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))
    
    if search_query:
        query = query.outerjoin(Customer).filter(
            or_(Invoice.invoice_number.ilike(f"%{search_query}%"), Customer.name.ilike(f"%{search_query}%"))
        )

    pagination = query.order_by(Invoice.date.desc()).paginate(page=page, per_page=15, error_out=False)
    usage = get_usage_stats(current_user.org_id, "invoices_per_month")
    customers = Customer.query.filter_by(org_id=current_user.org_id).order_by(Customer.name).all()
    products = Product.query.filter_by(org_id=current_user.org_id).all()
    available_branches = Branch.query.filter_by(org_id=current_user.org_id).all() if current_user.role == 'admin' else []

    render_params = {
        "invoices": pagination.items,
        "pagination": pagination,
        "customers": customers,
        "products": products,
        "usage_data": usage,
        "available_branches": available_branches,
        "active_branch_id": branch_id or 0,
        "now": datetime.now(timezone.utc),
        "search_query": search_query
    }
    return render_template("pages/invoices.html", **render_params)

@invoices_bp.route("/export_csv/<int:branch_id>")
@login_required
def export_csv(branch_id):
    query = Invoice.query.options(joinedload(Invoice.customer)).filter_by(org_id=current_user.org_id)
    if branch_id and branch_id != 0:
        query = query.filter(Invoice.branch_id == branch_id)
    
    invoices_list = query.order_by(Invoice.date.desc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date', 'Invoice Number', 'Customer', 'Total (NGN)', 'Status', 'Payment Method'])
    
    for inv in invoices_list:
        writer.writerow([
            inv.date.strftime('%Y-%m-%d %H:%M'),
            inv.invoice_number,
            inv.customer.name if inv.customer else 'Guest',
            f"{inv.total:,.2f}",
            inv.status,
            inv.payment_method
        ])

    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = f"attachment; filename=invoices_{datetime.now().strftime('%Y%m%d')}.csv"
    response.headers["Content-type"] = "text/csv"
    return response

# --- ADD INVOICE ---
@invoices_bp.route("/add", methods=["GET", "POST"])
@login_required
def add_invoice():
    org = Organization.query.get(current_user.org_id)
    if request.method == "POST":
        try:
            if request.is_json:
                data = request.get_json()
                invoice_num = data.get('invoice_number')
                customer_id = data.get('customer_id')
                is_paid = data.get('is_paid')
                pay_method = data.get('payment_method', 'Transfer')
                notes = data.get('notes', '')
                items = data.get('items', [])
                product_ids = [item.get('product_id') for item in items]
                qtys = [item.get('qty') for item in items]
                prices = [item.get('price') for item in items]
            else:
                invoice_num = request.form.get('invoice_num')
                customer_id = request.form.get('customer_id')
                is_paid = request.form.get('is_paid') == 'true'
                pay_method = request.form.get('payment_method') or "Transfer"
                notes = request.form.get('notes', '')
                product_ids = request.form.getlist('product_id[]')
                qtys = request.form.getlist('qty[]')
                prices = request.form.getlist('price[]')

            existing = Invoice.query.filter_by(invoice_number=invoice_num, org_id=org.id).first()
            if existing:
                if request.is_json:
                    return jsonify({"status": "success", "message": "Already synced", "id": existing.id}), 200
                return redirect(url_for('invoices_bp.view_invoice', id=existing.id))

            target_branch_id = current_user.branch_id
            tax_rate = float(org.tax_rate if org.tax_rate is not None else 0)

            new_invoice = Invoice(
                invoice_number=invoice_num,
                total=0,
                status="Paid" if is_paid else "Unpaid",
                payment_method=pay_method if is_paid else "Debt",
                notes=notes,
                date=datetime.now(timezone.utc),
                org_id=org.id,
                branch_id=target_branch_id,
                user_id=current_user.id,
                customer_id=customer_id or None
            )
            db.session.add(new_invoice)
            db.session.flush()

            subtotal_sum = 0
            for i in range(len(product_ids)):
                if not product_ids[i]: continue
                p_id = int(product_ids[i])
                qty = float(qtys[i] or 0)
                price = float(prices[i] or 0)

                product = Product.query.with_for_update().filter_by(id=p_id, org_id=org.id).first()
                if product and qty > 0:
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

            tax_amount = round(subtotal_sum * (tax_rate / 100), 2)
            new_invoice.total = subtotal_sum + tax_amount
            new_invoice.tax_amount = tax_amount
            new_invoice.tax_rate = tax_rate
            db.session.commit()

            if request.is_json:
                return jsonify({"status": "success", "id": new_invoice.id}), 201
            return redirect(url_for('invoices_bp.view_invoice', id=new_invoice.id))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Manual Invoice Error: {str(e)}")
            if request.is_json:
                return jsonify({"error": str(e)}), 500
            flash("Error creating invoice. Please check inputs.", "danger")
            return redirect(url_for('invoices_bp.add_invoice'))

    products = Product.query.filter_by(org_id=current_user.org_id).all()
    customers = Customer.query.filter_by(org_id=current_user.org_id).order_by(Customer.name).all()
    organization = Organization.query.get(current_user.org_id)
    return render_template("pages/add_invoice.html", products=products, customers=customers, organization=organization, now=datetime.now())

# --- API & CREATION (MODERN SYNC SUPPORT) ---
@invoices_bp.route("/create_api", methods=["POST"])
@login_required
def create_api():
    org = Organization.query.get(current_user.org_id)
    data = request.get_json()
    if not data or not data.get('items'):
        return jsonify({"error": "No items provided"}), 400

    client_invoice_num = data.get('invoice_number')
    if client_invoice_num:
        existing = Invoice.query.filter_by(invoice_number=client_invoice_num, org_id=org.id).first()
        if existing:
            return jsonify({
                "status": "success",
                "message": "Already synced",
                "invoice_number": existing.invoice_number,
                "id": existing.id
            }), 200

    target_branch_id = data.get('branch_id') or current_user.branch_id
    try:
        tax_rate = float(org.tax_rate if org.tax_rate is not None else 0)
        is_paid = data.get('is_paid') in [True, "true"]

        new_invoice = Invoice(
            invoice_number=client_invoice_num or f"SALE-{uuid.uuid4().hex[:6].upper()}",
            total=0,
            status="Paid" if is_paid else "Unpaid",
            payment_method=data.get('payment_method', 'Cash') if is_paid else "Debt",
            notes=data.get('notes', ''),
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
            try:
                qty = float(item.get('qty') or 0)
                price = float(item.get('price') or 0)
            except (ValueError, TypeError):
                continue

            product = Product.query.with_for_update().filter_by(id=item.get('product_id'), org_id=org.id).first()
            if product and qty > 0:
                if product.stock_quantity < qty:
                    db.session.rollback()
                    return jsonify({"error": f"Insufficient stock for {product.name}"}), 400

                line_total = round(qty * price, 2)
                subtotal_sum += line_total
                db.session.add(InvoiceItem(invoice_id=new_invoice.id, product_id=product.id, quantity=qty, unit_price=price, subtotal=line_total))
                product.stock_quantity -= qty
                db.session.add(StockLog(product_id=product.id, user_id=current_user.id, change_amount=-qty, reason=f"Sale: {new_invoice.invoice_number}"))

                if product.stock_quantity <= (product.min_stock_level or 0):
                    low_stock_alerts.append({"name": product.name, "remaining": product.stock_quantity})

        tax_amount = round(subtotal_sum * (tax_rate / 100), 2)
        new_invoice.total, new_invoice.tax_amount, new_invoice.tax_rate = subtotal_sum + tax_amount, tax_amount, tax_rate
        db.session.commit()
        return jsonify({"status": "success", "invoice_number": new_invoice.invoice_number, "id": new_invoice.id, "low_stock_alerts": low_stock_alerts}), 201
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Invoice API Error: {str(e)}")
        return jsonify({"error": str(e)}), 500

@invoices_bp.route("/daily-summary")
@login_required
def daily_summary():
    today = datetime.now(timezone.utc).date()
    start, end = datetime.combine(today, time.min, tzinfo=timezone.utc), datetime.combine(today, time.max, tzinfo=timezone.utc)
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id
    
    # Eager load items and products to avoid secondary queries in the loop
    query = Invoice.query.options(joinedload(Invoice.items).joinedload(InvoiceItem.product)).filter(
        Invoice.org_id == current_user.org_id, 
        Invoice.date >= start, 
        Invoice.date <= end
    )
    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))

    invoices_today = query.all()
    revenue = sum(float(inv.total or 0) for inv in invoices_today)
    total_cost, total_items = 0, 0
    for inv in invoices_today:
        for item in inv.items:
            if item.product:
                total_cost += float(item.product.cost_price or 0) * item.quantity
                total_items += item.quantity

    summary = {"date": today.strftime("%B %d, %Y"), "revenue": round(revenue, 2), "cost": round(total_cost, 2), "profit": round(revenue - total_cost, 2), "sales_count": len(invoices_today), "items_sold": total_items}
    return render_template("pages/daily_summary.html", summary=summary)

@invoices_bp.route("/debtors")
@login_required
def debtors():
    branch_id = request.args.get('branch_id', type=int) if current_user.role == 'admin' else current_user.branch_id
    # Eager load Customer
    query = Invoice.query.options(joinedload(Invoice.customer)).filter_by(org_id=current_user.org_id, status="Unpaid")
    if branch_id:
        query = query.filter(or_(Invoice.branch_id == branch_id, Invoice.branch_id == None))
    invoices_list = query.all()
    total_debt = sum(inv.total for inv in invoices_list)
    return render_template("pages/debtors.html", invoices=invoices_list, total_debt=total_debt)

@invoices_bp.route("/receipt/<id>")
@login_required
def view_invoice(id):
    if id == "offline":
        org = Organization.query.get(current_user.org_id)
        return render_template("pages/receipt.html",
                               invoice=None,
                               organization=org,
                               qr_base64=None,
                               logo_base64=None,
                               is_public=False,
                               is_offline_shell=True)
    try:
        id_int = int(id)
    except (ValueError, TypeError):
        return redirect(url_for('invoices_bp.invoices'))

    if id_int == 0:
        last_invoice = Invoice.query.filter_by(org_id=current_user.org_id, user_id=current_user.id).order_by(Invoice.id.desc()).first()
        if last_invoice:
            return redirect(url_for('invoices_bp.view_invoice', id=last_invoice.id, **request.args))
        flash("No recent invoice found.", "warning")
        return redirect(url_for('invoices_bp.invoices'))

    context = get_receipt_context(id_int, is_public=False)
    return render_template("pages/receipt.html", **context, is_public=False)

@invoices_bp.route("/public/receipt/<int:id>")
def public_receipt(id):
    context = get_receipt_context(id, is_public=True)
    return render_template("pages/receipt.html", **context, is_public=True)

@invoices_bp.route("/receipt/offline")
def offline_receipt_shell():
    org = None
    try:
        if current_user.is_authenticated:
            org = Organization.query.get(current_user.org_id)
    except Exception:
        pass
    return render_template("pages/receipt.html",
                           invoice=None,
                           organization=org,
                           qr_base64=None,
                           logo_base64=None,
                           is_public=False,
                           is_offline_shell=True)

@invoices_bp.route("/save_signature/<int:id>", methods=["POST"])
@login_required
def save_signature(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    data = request.get_json()
    if not data or 'signature' not in data:
        return jsonify({"error": "No signature data"}), 400
    try:
        upload_result = cloudinary.uploader.upload(
            data['signature'],
            folder=f"quikflo/signatures/org_{current_user.org_id}",
            public_id=f"sig_{invoice.invoice_number}",
            overwrite=True
        )
        invoice.signature = upload_result['secure_url']
        db.session.commit()
        return jsonify({"status": "success", "url": invoice.signature})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500

@invoices_bp.route("/mark_paid/<int:id>", methods=["POST"])
@login_required
def mark_paid(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    invoice.status = "Paid"
    invoice.payment_method = request.form.get('payment_method', 'Transfer')
    db.session.commit()
    return redirect(url_for('invoices_bp.debtors'))

@invoices_bp.route("/delete/<int:id>", methods=["POST"])
@login_required
def delete_invoice(id):
    invoice = Invoice.query.filter_by(id=id, org_id=current_user.org_id).first_or_404()
    db.session.delete(invoice)
    db.session.commit()
    return redirect(url_for('invoices_bp.invoices'))

@invoices_bp.route("/products_json")
@login_required
def get_products_json():
    try:
        products = Product.query.filter_by(org_id=current_user.org_id).all()
        return jsonify([{"id": p.id, "name": p.name, "price": float(p.price)} for p in products])
    except Exception:
        return jsonify([])
