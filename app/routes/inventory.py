import os
import uuid
from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app.models import db, Product, StockLog, Branch, ProductImage
from datetime import datetime, timezone

# Import SaaS guards and subscription decorator
from app.utils.usage_guard import guard_access, check_permission
from app.decorators import subscription_required

inventory_bp = Blueprint("inventory_bp", __name__, url_prefix="/inventory")

@inventory_bp.route("/")
@login_required
@subscription_required
def list_inventory():
    """Main inventory view with multi-tenant and branch isolation."""
    query = Product.query.filter_by(org_id=current_user.org_id)
    selected_branch_id = request.args.get('branch_id')

    # Access Control: Staff only see their branch. Admins/Founders can switch.
    if current_user.role not in ['founder', 'admin']:
        if current_user.branch_id:
            query = query.filter_by(branch_id=current_user.branch_id)
    elif selected_branch_id and selected_branch_id != 'None':
        query = query.filter_by(branch_id=selected_branch_id)

    # Search Logic
    search = request.args.get('search', '').strip()
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%") | Product.sku.ilike(f"%{search}%"))

    all_products = query.order_by(Product.name).all()
    low_stock_items = [p for p in all_products if p.stock_quantity <= (p.min_stock_level or 0)]

    # Filtering (Show all vs Low Stock only)
    filter_type = request.args.get('filter')
    products = low_stock_items if filter_type == 'low_stock' else all_products

    # Financial Stats (Aggregated for current view)
    total_cost_value = sum((p.stock_quantity * (p.cost_price or 0.0)) for p in all_products)
    total_retail_value = sum((p.stock_quantity * (p.price or 0.0)) for p in all_products)
    potential_profit = total_retail_value - total_cost_value

    has_premium_analytics = check_permission('branding') or current_user.role == 'founder'
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()

    return render_template(
        "pages/inventory.html",
        products=products,
        branches=branches,
        low_stock_count=len(low_stock_items),
        total_inventory_value=total_cost_value,
        potential_profit=potential_profit,
        total_items=len(all_products),
        has_premium_analytics=has_premium_analytics,
        is_filtered=(filter_type == 'low_stock'),
        current_branch_id=selected_branch_id
    )

@inventory_bp.route("/add", methods=["POST"])
@login_required
@subscription_required
def add_product():
    """Register new inventory with SaaS limit protection, Description, and Image Gallery."""
    limit_check = guard_access("inventory_products", redirect_to="inventory_bp.list_inventory")
    if limit_check:
        return limit_check

    try:
        # Support both JSON (Sync) and Form data
        data = request.get_json() if request.is_json else request.form

        # Ensure SKU exists (Model requires it)
        sku = data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}"
        form_branch_id = data.get("branch_id")
        branch_id = form_branch_id if (form_branch_id and form_branch_id != 'None') else current_user.branch_id

        # Check for duplicates
        existing = Product.query.filter_by(org_id=current_user.org_id, sku=sku, branch_id=branch_id).first()
        if existing:
            if request.is_json:
                return jsonify({"status": "error", "message": f"SKU {sku} already exists."}), 400
            flash(f"SKU {sku} already exists in this location.", "danger")
            return redirect(url_for("inventory_bp.list_inventory"))

        # Map HTML Form names to Database Model names
        is_visible = True if data.get('is_visible_on_store') in ['on', 'true', True, '1'] else False
        initial_stock = int(data.get("initial_stock", 0))

        new_p = Product(
            org_id=current_user.org_id,
            branch_id=branch_id,
            name=data.get("name"),
            description=data.get("description"), # Added description field
            sku=sku,
            category=data.get("category", "General"),
            price=float(data.get("price", 0.0)),
            cost_price=float(data.get("cost_price", 0.0)),
            stock_quantity=initial_stock,
            min_stock_level=int(data.get("min_level", 5)),
            is_visible_on_store=is_visible
        )
        db.session.add(new_p)
        db.session.flush() # Secure ID for images

        # HANDLE MULTIPLE IMAGES
        if 'product_images' in request.files:
            images = request.files.getlist('product_images')
            for file in images:
                if file and file.filename != '':
                    ext = os.path.splitext(file.filename)[1]
                    filename = f"{uuid.uuid4()}{ext}"
                    # Use PRODUCT_FOLDER from config
                    upload_path = os.path.join(current_app.config['PRODUCT_FOLDER'], filename)
                    file.save(upload_path)

                    new_img = ProductImage(
                        image_path=filename,
                        product_id=new_p.id
                    )
                    db.session.add(new_img)

        # Log the movement
        db.session.add(StockLog(
            product_id=new_p.id,
            user_id=current_user.id,
            change_amount=new_p.stock_quantity,
            reason="Initial Setup Entry",
            timestamp=datetime.now(timezone.utc)
        ))

        db.session.commit()

        if request.is_json:
            return jsonify({"status": "success", "message": f"{new_p.name} added."}), 201

        flash(f"'{new_p.name}' added successfully.", "success")
    except Exception as e:
        db.session.rollback()
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 500
        flash(f"Error: {str(e)}", "danger")

    return redirect(url_for("inventory_bp.list_inventory"))

@inventory_bp.route("/adjust/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def adjust_stock(product_id):
    """Update stock levels with audit trail."""
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    try:
        data = request.get_json() if request.is_json else request.form
        adj = int(data.get("adjustment", 0))
        reason = data.get("reason", "Manual Audit")

        product.stock_quantity += adj
        db.session.add(StockLog(
            product_id=product.id,
            user_id=current_user.id,
            change_amount=adj,
            reason=reason,
            timestamp=datetime.now(timezone.utc)
        ))
        db.session.commit()

        if request.is_json:
            return jsonify({"status": "success", "new_quantity": product.stock_quantity}), 200

        flash(f"Stock for {product.name} adjusted.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Adjustment failed: {str(e)}", "danger")

    return redirect(url_for('inventory_bp.list_inventory'))

@inventory_bp.route("/delete/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def delete_product(product_id):
    """Permanently purge a product and its history."""
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    try:
        name = product.name
        db.session.delete(product)
        db.session.commit()
        flash(f"Product '{name}' purged successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Delete failed: {str(e)}", "danger")

    return redirect(url_for('inventory_bp.list_inventory'))

@inventory_bp.route("/api/logs/<int:product_id>")
@login_required
@subscription_required
def get_logs(product_id):
    """Fetch history for the UI modal."""
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    logs = StockLog.query.filter_by(product_id=product_id).order_by(StockLog.timestamp.desc()).limit(15).all()

    return jsonify({
        "product": product.name,
        "logs": [
            {
                "timestamp": l.timestamp.strftime("%d %b, %H:%M"),
                "reason": l.reason,
                "change": l.change_amount,
                "user": l.user.username if l.user else "System"
            } for l in logs
        ]
    })
