from flask import (
    Blueprint, render_template, request, flash,
    redirect, url_for, abort, jsonify, current_app, make_response
)
from app.models import (
    Organization, Product, Invoice, InvoiceItem, Delivery, Customer, db, Review
)
from flask_login import login_required, current_user
import uuid
from datetime import datetime, timezone
from urllib.parse import quote
from sqlalchemy import func
from app.utils.sms_service import send_quikflo_sms

storefront_bp = Blueprint('storefront', __name__)

# ==========================
# HELPERS
# ==========================
def db_safe(func_to_execute, fallback=None):
    """Safely executes database queries to prevent 500 errors on non-critical paths."""
    try:
        return func_to_execute()
    except Exception as e:
        current_app.logger.error(f"DATABASE ERROR: {e}")
        db.session.rollback()
        return fallback

# ==========================
# PUBLIC ROUTES (CUSTOMER FACING)
# ==========================
@storefront_bp.route('/s/<slug>')
def public_shop(slug):
    org = db_safe(lambda: Organization.query.filter_by(slug=slug, is_active=True).first())
    if not org:
        abort(404)

    products = db_safe(lambda: Product.query.filter_by(
        org_id=org.id, is_visible_on_store=True
    ).filter(Product.stock_quantity > 0).all(), fallback=[])

    if products:
        try:
            for p in products:
                p.clicks = (p.clicks or 0) + 1
            db.session.commit()
        except Exception:
            db.session.rollback()

    new_arrivals = db_safe(lambda: Product.query.filter_by(org_id=org.id)
                          .order_by(Product.id.desc()).limit(10).all(), fallback=[])
    new_ids = [p.id for p in new_arrivals]

    top_seller_query = db_safe(lambda: db.session.query(
        InvoiceItem.product_id, func.sum(InvoiceItem.quantity).label('total')
    ).join(Invoice).filter(Invoice.org_id == org.id)
    .group_by(InvoiceItem.product_id).order_by(func.sum(InvoiceItem.quantity).desc())
    .limit(10).all(), fallback=[])
    top_ids = [item[0] for item in top_seller_query]

    def get_network_ads():
        """Shows ads from other shops if this shop has growth credits."""
        main_cat = products[0].category if products and products[0].category else "General"
        return Product.query.join(Organization).filter(
            Product.org_id != org.id,
            Product.category == main_cat,
            Product.is_visible_on_store == True,
            Product.network_visibility == True,
            Organization.growth_credits > 0,
            Organization.city == org.city,
            Organization.is_active == True
        ).order_by(func.random()).limit(4).all()

    network_ads = db_safe(get_network_ads, fallback=[])

    return render_template('pages/public_store.html',
                           org=org, products=products,
                           new_ids=new_ids, top_ids=top_ids,
                           network_ads=network_ads)

@storefront_bp.route('/s/<slug>/track/<order_no>')
def track_order(slug, order_no):
    org = Organization.query.filter_by(slug=slug).first_or_404()
    order = Invoice.query.filter_by(invoice_number=order_no, org_id=org.id).first_or_404()
    
    msg = f"Hello {org.name}, I am submitting proof of payment for Order #{order.invoice_number}."
    wa_phone = org.whatsapp_number or org.phone or ""
    clean_phone = wa_phone.replace('+', '').replace(' ', '')
    whatsapp_url = f"https://wa.me/{clean_phone}?text={quote(msg)}"

    return render_template('pages/tracking_success.html', order=order, org=org, whatsapp_url=whatsapp_url)

# ==========================
# PARTNER & REVIEWS API
# ==========================
@storefront_bp.route('/s/<slug>/partner-stats')
def get_partner_stats(slug):
    org = Organization.query.filter_by(slug=slug).first_or_404()
    phone = request.args.get('phone', '').strip()
    if not phone:
        return jsonify({"success": False, "message": "Phone number required"}), 400
        
    stats = db.session.query(
        func.count(Invoice.id), func.sum(Invoice.total)
    ).filter(
        Invoice.org_id == org.id,
        Invoice.referred_by == phone,
        Invoice.status.in_(['paid', 'processed', 'delivered'])
    ).first()

    return jsonify({
        "success": True,
        "count": stats[0] or 0,
        "revenue": float(stats[1] or 0)
    })

@storefront_bp.route('/s/<slug>/reviews/<int:product_id>')
def get_reviews(slug, product_id):
    org = Organization.query.filter_by(slug=slug).first_or_404()
    # Get only approved reviews for the UI
    reviews = Review.query.filter_by(product_id=product_id, is_approved=True).order_by(Review.id.desc()).all()
    
    # Calculate average for the frontend star headers
    avg_rating = db.session.query(func.avg(Review.rating)).filter_by(product_id=product_id, is_approved=True).scalar() or 0
    
    return jsonify({
        "success": True,
        "average": float(avg_rating),
        "reviews": [{
            "customer": r.customer_name, 
            "rating": r.rating, 
            "comment": r.comment,
            "date": r.created_at.strftime('%d %b %Y') if hasattr(r, 'created_at') else "Recently"
        } for r in reviews]
    })

@storefront_bp.route('/s/<slug>/reviews/submit', methods=['POST'])
def submit_review(slug):
    org = Organization.query.filter_by(slug=slug).first_or_404()
    data = request.get_json()
    
    # CHECK: Has this phone number actually bought this product and paid?
    verified_purchase = db.session.query(Invoice).join(Customer).join(InvoiceItem).filter(
        Customer.phone == data.get('phone'),
        InvoiceItem.product_id == data.get('product_id'),
        Invoice.status.in_(['paid', 'delivered', 'processed']),
        Invoice.org_id == org.id
    ).first()

    if not verified_purchase:
        return jsonify({"success": False, "message": "Only verified buyers can leave reviews."}), 403

    try:
        new_review = Review(
            product_id=data.get('product_id'),
            customer_name=data.get('name'),
            rating=int(data.get('rating')),
            comment=data.get('comment'),
            is_approved=True # Auto-approve verified buyers
        )
        db.session.add(new_review)
        db.session.commit()
        return jsonify({"success": True, "message": "Review posted successfully!"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": "Could not save review."}), 500

# ==========================
# ORDERING LOGIC
# ==========================
@storefront_bp.route('/s/<slug>/order', methods=['POST'])
def place_order(slug):
    org = Organization.query.filter_by(slug=slug).first_or_404()
    data = request.get_json()
    if not data:
        return jsonify({"success": False, "message": "No data"}), 400

    def commit_full_checkout():
        customer_phone = str(data.get('phone', '')).strip()
        referral_phone = str(data.get('referral_id', '')).strip()
        lat, lng = data.get('lat'), data.get('lng')
        customer_address = data.get('address', 'Online Store Order')

        # Logic: Referral is only valid if it's not the customer themselves
        final_referral = referral_phone if referral_phone and referral_phone != customer_phone else None
        primary_user_id = org.users[0].id if org.users else 1                 
        
        customer = Customer.query.filter_by(phone=customer_phone, org_id=org.id).first()
        if not customer:
            customer = Customer(name=data.get('name'), phone=customer_phone, org_id=org.id, user_id=primary_user_id)
            db.session.add(customer)
            db.session.flush()

        order_no = f"WEB-{uuid.uuid4().hex[:8].upper()}"
        new_invoice = Invoice(
            invoice_number=order_no, total=0, status='pending', source='storefront',
            org_id=org.id, user_id=primary_user_id, customer_id=customer.id,
            date=datetime.now(timezone.utc), referred_by=final_referral
        )
        db.session.add(new_invoice)
        db.session.flush()

        running_total, items_added = 0, False
        for item in data.get('cart', []):
            product = Product.query.with_for_update().get(item['id'])
            if not product or product.org_id != org.id: continue

            qty = min(int(item['qty']), product.stock_quantity)
            if qty <= 0: continue

            subtotal = product.price * qty
            running_total += subtotal
            db.session.add(InvoiceItem(
                invoice_id=new_invoice.id, product_id=product.id,
                quantity=qty, unit_price=product.price, subtotal=subtotal
            ))
            product.stock_quantity -= qty
            items_added = True
                                                
        if not items_added:
            db.session.rollback()
            return None

        new_invoice.total = running_total                                     
        
        db.session.add(Delivery(
            order_number=order_no, org_id=org.id, customer_id=customer.id,
            user_id=primary_user_id, status="Pending", invoice_id=new_invoice.id,
            latitude=lat, longitude=lng, pickup_location=customer_address
        ))
        db.session.commit()
        return new_invoice

    invoice = db_safe(commit_full_checkout)
    if invoice:
        return jsonify({"success": True, "order_id": invoice.invoice_number}), 201
    return jsonify({"success": False, "message": "Checkout failed."}), 500

# ==========================
# ADMIN MANAGEMENT
# ==========================
@storefront_bp.route('/manage-orders')
@login_required
def manage_orders():
    """Renders the orders dashboard for the merchant."""
    web_orders = Invoice.query.filter_by(
        org_id=current_user.org_id, source='storefront'
    ).order_by(Invoice.date.desc()).all()

    raw_stats = db.session.query(
        Invoice.referred_by, func.count(Invoice.id), func.sum(Invoice.total)
    ).filter(
        Invoice.org_id == current_user.org_id,
        Invoice.referred_by.isnot(None),
        Invoice.status.in_(['paid', 'processed', 'delivered'])
    ).group_by(Invoice.referred_by).order_by(func.sum(Invoice.total).desc()).limit(5).all()

    processed_stats = [{
        'phone': r[0],
        'count': r[1],
        'revenue': r[2],
        'wa_url': f"https://wa.me/{r[0].replace('+', '').replace(' ', '')}"
    } for r in raw_stats]

    return render_template('pages/store_orders.html',
                           orders=web_orders,
                           referral_stats=processed_stats)

@storefront_bp.route('/store/orders/<int:invoice_id>/update-status', methods=['POST'])
@login_required
def update_order_status(invoice_id):
    invoice = Invoice.query.filter_by(id=invoice_id, org_id=current_user.org_id).first_or_404()
    org = Organization.query.get(current_user.org_id)
    new_status = (request.get_json() or {}).get('status')
    if not new_status:
        return jsonify({"success": False, "error": "No status"}), 400

    try:
        invoice.status = new_status
        if new_status == 'processed':
            delivery = Delivery.query.filter_by(invoice_id=invoice.id).first()
            if delivery: delivery.status = 'Ready for Dispatch'               
            
            if invoice.customer and invoice.customer.phone and (org.growth_credits or 0) > 0:
                tracking_url = f"https://{org.slug}.quikflo.io/s/{org.slug}/track/{invoice.invoice_number}"
                msg = f"Sannu {invoice.customer.name}, oda #{invoice.invoice_number} ya shirya! {tracking_url}"
                if send_quikflo_sms(org, invoice.customer.phone, msg):
                    org.growth_credits -= 1                                   
        db.session.commit()
        return jsonify({"success": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500

@storefront_bp.route('/invoices/api/delete/<int:invoice_id>', methods=['POST', 'DELETE'])
@login_required
def delete_order(invoice_id):
    invoice = Invoice.query.filter_by(id=invoice_id, org_id=current_user.org_id).first_or_404()
    try:
        for item in invoice.items:
            product = Product.query.get(item.product_id)
            if product: product.stock_quantity += item.quantity

        Delivery.query.filter_by(invoice_id=invoice.id).delete()
        InvoiceItem.query.filter_by(invoice_id=invoice.id).delete()
        db.session.delete(invoice)
        db.session.commit()
        return jsonify({"success": True})
    except Exception:
        db.session.rollback()
        return jsonify({"success": False}), 500
