import os
import uuid
import cloudinary
import cloudinary.uploader
from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from app.models import db, Product, StockLog, Branch, ProductImage
from datetime import datetime, timezone

# SaaS guards and utilities
from app.utils.usage_guard import guard_access, check_permission
from app.decorators import subscription_required
from app.utils.sms_service import send_quikflo_sms
from app.utils.email_service import send_quikflo_email

inventory_bp = Blueprint("inventory_bp", __name__, url_prefix="/inventory")

# Cloudinary Configuration
cloudinary.config(
    cloud_name=os.environ.get('CLOUDINARY_CLOUD_NAME'),
    api_key=os.environ.get('CLOUDINARY_API_KEY'),
    api_secret=os.environ.get('CLOUDINARY_API_SECRET'),
    secure=True
)

# --- HELPERS ---
def is_htmx():
    return request.headers.get('HX-Request') == 'true'

@inventory_bp.route("/")
@login_required
@subscription_required
def list_inventory():
    """Main inventory view with multi-tenant and branch isolation."""
    query = Product.query.filter_by(org_id=current_user.org_id, is_deleted=False)
    selected_branch_id = request.args.get('branch_id')

    # Branch Isolation Logic
    if current_user.role not in ['founder', 'admin']:
        if current_user.branch_id:
            query = query.filter_by(branch_id=current_user.branch_id)
    elif selected_branch_id and selected_branch_id not in [None, '', 'None', '0']:
        query = query.filter_by(branch_id=selected_branch_id)

    # Search Logic
    search = request.args.get('search', '').strip()
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%") | Product.sku.ilike(f"%{search}%"))

    all_products = query.order_by(Product.name).all()

    # Low Stock Calculation
    low_stock_items = [p for p in all_products if p.stock_quantity <= (p.min_stock_level or 0)]

    filter_type = request.args.get('filter')
    products = low_stock_items if filter_type == 'low_stock' else all_products

    # Analytics Logic (Preserved exactly)
    total_cost_value = sum((p.stock_quantity * (p.cost_price or 0.0)) for p in all_products)
    total_retail_value = sum((p.stock_quantity * (p.price or 0.0)) for p in all_products)
    potential_profit = total_retail_value - total_cost_value

    has_premium_analytics = check_permission('branding') or current_user.role == 'founder'
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()

    context = {
        "products": products,
        "branches": branches,
        "low_stock_count": len(low_stock_items),
        "total_inventory_value": total_cost_value,
        "potential_profit": potential_profit,
        "total_items": len(all_products),
        "has_premium_analytics": has_premium_analytics,
        "is_filtered": (filter_type == 'low_stock'),
        "current_branch_id": selected_branch_id,
        "search_query": search,
        "cloudinary_name": os.environ.get('CLOUDINARY_CLOUD_NAME')
    }

    # FIX: Re-use pages/inventory.html for HTMX requests to avoid TemplateNotFound.
    # The template's extension logic handles the slim response via blank_layout.html.
    return render_template("pages/inventory.html", **context)

@inventory_bp.route("/api/list")
@login_required
def api_list_inventory():
    """Returns JSON list for frontend components, filtering out archived items."""
    products = Product.query.filter_by(org_id=current_user.org_id, is_deleted=False).all()
    return jsonify([{
        "id": p.id,
        "name": p.name,
        "sku": p.sku,
        "stock_quantity": p.stock_quantity,
        "price": p.price,
        "branch": p.branch.name if p.branch else "Global"
    } for p in products])

@inventory_bp.route("/add", methods=["GET", "POST"])
@login_required
@subscription_required
def add_product():
    edit_id = request.args.get('edit_id')
    product = None
    if edit_id:
        product = Product.query.filter_by(id=edit_id, org_id=current_user.org_id).first_or_404()

    if request.method == "GET":
        branches = Branch.query.filter_by(org_id=current_user.org_id).all()
        return render_template("pages/add_product.html", branches=branches, product=product)

    target_branch_id = request.form.get("branch_id") or current_user.branch_id
    try:
        data = request.form
        sku = data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}"

        if product:
            product.name = data.get("name")
            product.sku = sku
            product.price = float(data.get("price", 0.0))
            product.cost_price = float(data.get("cost_price", 0.0))
            product.branch_id = target_branch_id
            log_reason = "Metadata Update"
        else:
            # SaaS Usage Guard check for new products
            limit_check = guard_access("inventory_products", redirect_to="inventory_bp.list_inventory")
            if limit_check:
                return limit_check

            product = Product(
                org_id=current_user.org_id,
                branch_id=target_branch_id,
                name=data.get("name"),
                sku=sku,
                price=float(data.get("price", 0.0)),
                cost_price=float(data.get("cost_price", 0.0)),
                stock_quantity=int(data.get("stock_quantity", 0)),
                is_deleted=False
            )
            db.session.add(product)
            db.session.flush() # Get ID for image association
            log_reason = "Initial Setup Entry"

        # Image Upload to Cloudinary
        org_slug = current_user.organization.slug if current_user.organization else f"org_{current_user.org_id}"
        if 'product_images' in request.files:
            for file in request.files.getlist('product_images'):
                if file and file.filename != '':
                    upload_result = cloudinary.uploader.upload(file, folder=f"quikflo/{org_slug}/products")
                    db.session.add(ProductImage(image_path=upload_result['secure_url'], product_id=product.id))

        # Stock Logging
        db.session.add(StockLog(
            product_id=product.id,
            user_id=current_user.id,
            change_amount=0 if edit_id else product.stock_quantity,
            reason=log_reason,
            timestamp=datetime.now(timezone.utc)
        ))

        db.session.commit()
        flash(f"Product '{product.name}' saved.", "success")
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Product Save Error: {e}")
        flash(f"Error: {str(e)}", "danger")

    return redirect(url_for("inventory_bp.list_inventory", branch_id=target_branch_id))

@inventory_bp.route("/delete/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def delete_product(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    try:
        product.is_deleted = True # Soft delete for audit integrity
        db.session.commit()
        flash(f"Product '{product.name}' archived.", "success")
    except Exception as e:
        db.session.rollback()
        flash("Failed to archive product.", "danger")
    return redirect(url_for('inventory_bp.list_inventory'))

@inventory_bp.route("/restock/<int:product_id>", methods=["GET", "POST"])
@login_required
@subscription_required
def restock_product(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()

    if request.method == "POST":
        try:
            adj = int(request.form.get("adjustment", 0))
            product.stock_quantity += adj

            db.session.add(StockLog(
                product_id=product.id,
                user_id=current_user.id,
                change_amount=adj,
                reason=request.form.get("reason", "Manual Adjustment"),
                timestamp=datetime.now(timezone.utc)
            ))
            db.session.commit()
            flash("Stock updated successfully.", "success")
            return redirect(url_for('inventory_bp.list_inventory'))
        except Exception as e:
            db.session.rollback()
            flash(f"Update failed: {e}", "danger")

    logs = StockLog.query.filter_by(product_id=product_id).order_by(StockLog.timestamp.desc()).limit(10).all()
    return render_template("pages/restock.html", product=product, logs=logs)
