from flask import Blueprint, render_template, request, flash, redirect, url_for, abort, jsonify
from app.models import (
    Organization, Product, Invoice, InvoiceItem, 
    Delivery, Customer
)
from app.extensions import db
from flask_login import login_required, current_user
import uuid
import json
from datetime import datetime, timezone

# Helper to mimic the db_safe behavior for robustness in Termux/Mobile environments
def db_safe(func, fallback=None):
    try:
        return func()
    except Exception as e:
        print(f"Database Error: {e}")
        db.session.rollback()
        return fallback

storefront_bp = Blueprint('storefront', __name__)

# ==========================
# PUBLIC ROUTES (CUSTOMER FACING)
# ==========================

@storefront_bp.route('/s/<slug>')
def public_shop(slug):
    """The public-facing storefront for a specific organization."""
    org = db_safe(lambda: Organization.query.filter_by(slug=slug, is_active=True).first())

    if not org:
        abort(404)

    # Fetch products that are visible and in stock.
    products = db_safe(lambda: Product.query.filter_by(
        org_id=org.id,
        is_visible_on_store=True
    ).filter(Product.stock_quantity > 0).all(), fallback=[])

    return render_template('pages/public_store.html', org=org, products=products)


@storefront_bp.route('/s/<slug>/order', methods=['POST'])
def place_order(slug):
    """Handles multi-item checkout using Invoice and InvoiceItem models."""
    org = db_safe(lambda: Organization.query.filter_by(slug=slug).first_or_404())

    customer_name = request.form.get('name')
    customer_phone = request.form.get('phone')
    payment_method = request.form.get('payment_method', 'manual_transfer')
    customer_email = request.form.get('email', f"{customer_phone}@quikflo.com")

    cart_json = request.form.get('cart_data')

    if not cart_json:
        flash("Your bag is empty.", "warning")
        return redirect(url_for('storefront.public_shop', slug=slug))

    try:
        cart_items = json.loads(cart_json)
    except:
        flash("Invalid cart data.", "error")
        return redirect(url_for('storefront.public_shop', slug=slug))

    def commit_full_checkout():
        # 1. Handle Customer
        customer = Customer.query.filter_by(phone=customer_phone, org_id=org.id).first()
        if not customer:
            customer = Customer(
                name=customer_name,
                phone=customer_phone,
                email=customer_email,
                org_id=org.id,
                user_id=org.users[0].id if org.users else 1
            )
            db.session.add(customer)
            db.session.flush()

        # 2. Create Invoice (The "Invoice")
        order_no = f"WEB-{uuid.uuid4().hex[:8].upper()}"
        new_invoice = Invoice(
            invoice_number=order_no,
            total=0,
            status='pending',
            source='storefront',
            org_id=org.id,
            user_id=org.users[0].id if org.users else 1,
            customer_id=customer.id,
            date=datetime.now(timezone.utc)
        )
        db.session.add(new_invoice)
        db.session.flush()

        running_total = 0
        items_added = False

        # 3. Process Items
        for item in cart_items:
            product = Product.query.get(item['id'])
            if not product or product.org_id != org.id:
                continue

            qty = int(item['qty'])
            if product.stock_quantity < qty:
                qty = product.stock_quantity

            if qty <= 0:
                continue

            subtotal = product.price * qty
            running_total += subtotal

            inv_item = InvoiceItem(
                invoice_id=new_invoice.id,
                product_id=product.id,
                quantity=qty,
                unit_price=product.price,
                subtotal=subtotal
            )
            db.session.add(inv_item)

            # Deduct Stock
            product.stock_quantity -= qty
            items_added = True

        if not items_added:
            return None

        new_invoice.total = running_total

        # 4. Create Delivery entry
        new_del = Delivery(
            order_number=order_no,
            org_id=org.id,
            customer_id=customer.id,
            user_id=new_invoice.user_id,
            status="Pending",
            invoice_id=new_invoice.id,
            pickup_location="Online Store"
        )
        db.session.add(new_del)

        db.session.commit()
        return new_invoice

    final_order = db_safe(commit_full_checkout)

    if final_order:
        return render_template('pages/tracking_success.html', 
                             order=final_order, 
                             org=org, 
                             payment_method=payment_method)

    flash("Checkout failed. Please check stock levels.", "error")
    return redirect(url_for('storefront.public_shop', slug=slug))


# ==========================
# ADMIN MANAGEMENT ROUTES
# ==========================

@storefront_bp.route('/manage-orders')
@login_required
def manage_orders():
    """Dashboard for staff to see and confirm web-based orders."""
    web_orders = db_safe(lambda: Invoice.query.filter_by(
        org_id=current_user.org_id,
        source='storefront'
    ).order_by(Invoice.date.desc()).all(), fallback=[])

    return render_template('pages/store_orders.html', orders=web_orders)


@storefront_bp.route('/store/orders/<int:invoice_id>/update-status', methods=['POST'])
@login_required
def update_order_status(invoice_id):
    """AJAX-friendly endpoint to update order status (e.g., mark as processed)."""
    invoice = Invoice.query.filter_by(id=invoice_id, org_id=current_user.org_id).first_or_404()
    data = request.get_json()
    new_status = data.get('status')

    if not new_status:
        return jsonify({"error": "No status provided"}), 400

    try:
        invoice.status = new_status
        # If marked as processed, we can also update the delivery status to indicate prep
        if new_status == 'processed':
            delivery = Delivery.query.filter_by(invoice_id=invoice.id).first()
            if delivery and delivery.status == 'Pending':
                delivery.status = 'Processing'
        
        db.session.commit()
        return jsonify({"success": True, "new_status": new_status})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@storefront_bp.route('/confirm-payment/<int:invoice_id>', methods=['POST'])
@login_required
def confirm_payment(invoice_id):
    """Updates invoice status to paid and marks delivery as ready."""
    invoice = Invoice.query.filter_by(id=invoice_id, org_id=current_user.org_id).first_or_404()

    try:
        invoice.status = 'paid'
        # Also find associated delivery and update it
        delivery = Delivery.query.filter_by(invoice_id=invoice.id).first()
        if delivery:
            delivery.status = 'Ready for Dispatch'

        db.session.commit()
        flash(f"Invoice {invoice.invoice_number} confirmed as paid.", "success")
    except Exception as e:
        db.session.rollback()
        flash("Could not update order status.", "error")

    return redirect(url_for('storefront.manage_orders'))
