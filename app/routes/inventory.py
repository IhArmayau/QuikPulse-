import os
import uuid
import cloudinary
import cloudinary.uploader
from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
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

@inventory_bp.route("/")
@login_required
@subscription_required
def list_inventory():
    """Main inventory view with multi-tenant and branch isolation."""
    query = Product.query.filter_by(org_id=current_user.org_id)
    selected_branch_id = request.args.get('branch_id')

    # Logic: If user is staff, force their branch. If admin selects a branch, filter by it.
    if current_user.role not in ['founder', 'admin']:
        if current_user.branch_id:
            query = query.filter_by(branch_id=current_user.branch_id)
    elif selected_branch_id and selected_branch_id not in [None, '', 'None']:
        query = query.filter_by(branch_id=selected_branch_id)

    search = request.args.get('search', '').strip()
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%") | Product.sku.ilike(f"%{search}%"))

    all_products = query.order_by(Product.name).all()
    
    # Filter for low stock alert items
    low_stock_items = [p for p in all_products if p.stock_quantity <= (p.min_stock_level or 0)]

    filter_type = request.args.get('filter')
    products = low_stock_items if filter_type == 'low_stock' else all_products

    # Metrics calculation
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
        current_branch_id=selected_branch_id,
        cloudinary_name=os.environ.get('CLOUDINARY_CLOUD_NAME')
    )

@inventory_bp.route("/api/list")
@login_required
@subscription_required
def get_inventory_api():
    """Returns JSON product list for POS/Invoicing autocomplete."""
    query = Product.query.filter_by(org_id=current_user.org_id)
    if current_user.role not in ['founder', 'admin'] and current_user.branch_id:
        query = query.filter_by(branch_id=current_user.branch_id)
    
    products = query.order_by(Product.name).all()
    return jsonify([
        {
            "id": p.id,
            "name": p.name,
            "price": float(p.price or 0),
            "stock_quantity": p.stock_quantity,
            "sku": p.sku
        } for p in products
    ])

@inventory_bp.route("/add", methods=["POST"])
@login_required
@subscription_required
def add_product():
    limit_check = guard_access("inventory_products", redirect_to="inventory_bp.list_inventory")
    if limit_check:
        return limit_check

    target_branch_id = None
    try:
        data = request.get_json() if request.is_json else request.form
        form_branch_id = data.get("branch_id")
        
        # Security Guard: Verify branch belongs to the user's organization
        if form_branch_id and form_branch_id != 'None' and form_branch_id != '':
            branch = Branch.query.filter_by(id=form_branch_id, org_id=current_user.org_id).first()
            if not branch:
                if request.is_json: return jsonify({"status": "error", "message": "Unauthorized branch selection."}), 403
                flash("Unauthorized branch selection.", "danger")
                return redirect(url_for("inventory_bp.list_inventory"))
            target_branch_id = branch.id
        else:
            target_branch_id = current_user.branch_id

        sku = data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}"
        existing = Product.query.filter_by(org_id=current_user.org_id, sku=sku, branch_id=target_branch_id).first()
        
        if existing:
            if request.is_json:
                return jsonify({"status": "error", "message": f"SKU {sku} already exists."}), 400
            flash(f"SKU {sku} already exists in this location.", "danger")
            # Redirect back to the branch where the user tried to add it
            return redirect(url_for("inventory_bp.list_inventory", branch_id=target_branch_id))

        new_p = Product(
            org_id=current_user.org_id,
            branch_id=target_branch_id,
            name=data.get("name"),
            description=data.get("description"),
            sku=sku,
            category=data.get("category", "General"),
            price=float(data.get("price", 0.0)),
            cost_price=float(data.get("cost_price", 0.0)),
            stock_quantity=int(data.get("stock_quantity", 0)),
            min_stock_level=int(data.get("min_stock_level", 5)),
            is_visible_on_store=data.get('is_visible_on_store') in ['on', 'true', True, '1']
        )
        db.session.add(new_p)
        db.session.flush()

        org_identifier = f"org_{current_user.org_id}"
        if hasattr(current_user, 'organization') and current_user.organization:
            org_identifier = current_user.organization.slug

        if 'product_images' in request.files:
            for file in request.files.getlist('product_images'):
                if file and file.filename != '':
                    try:
                        upload_result = cloudinary.uploader.upload(
                            file,
                            folder=f"quikflo/{org_identifier}/products",
                            transformation=[{"quality": "auto", "fetch_format": "auto"}]
                        )
                        db.session.add(ProductImage(image_path=upload_result['secure_url'], product_id=new_p.id))
                    except Exception as img_err:
                        current_app.logger.error(f"Cloudinary Upload Failed: {str(img_err)}")

        db.session.add(StockLog(
            product_id=new_p.id, user_id=current_user.id,
            change_amount=new_p.stock_quantity, reason="Initial Setup Entry",
            timestamp=datetime.now(timezone.utc)
        ))

        db.session.commit()
        if request.is_json:
            return jsonify({"status": "success", "message": f"{new_p.name} added."}), 201
        flash(f"'{new_p.name}' added successfully.", "success")
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Inventory Add Error: {str(e)}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 500
        flash(f"Error: {str(e)}", "danger")

    # FIX: Redirect to the specific branch view where product was added to ensure visibility
    return redirect(url_for("inventory_bp.list_inventory", branch_id=target_branch_id))

@inventory_bp.route("/adjust/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def adjust_stock(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    try:
        data = request.get_json() if request.is_json else request.form
        adj = int(data.get("adjustment", 0))
        product.stock_quantity += adj

        db.session.add(StockLog(
            product_id=product.id, user_id=current_user.id,
            change_amount=adj, reason=data.get("reason", "Manual Audit"),
            timestamp=datetime.now(timezone.utc)
        ))

        if product.stock_quantity <= (product.min_stock_level or 0) and adj < 0:
            msg = f"QUICKFLO: {product.name} is Low! {product.stock_quantity} left."
            if hasattr(current_user, 'organization') and current_user.organization.phone:
                send_quikflo_sms(current_user.organization.phone, msg)
            email_html = f"<h2>Low Stock Alert</h2><p>{product.name} is running out.</p>"
            send_quikflo_email(current_user.email, f"⚠️ Low Stock: {product.name}", email_html)

        db.session.commit()
        if request.is_json:
            return jsonify({"status": "success", "new_quantity": product.stock_quantity}), 200
        flash(f"Stock for {product.name} adjusted.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Adjustment failed: {str(e)}", "danger")
    
    return redirect(url_for('inventory_bp.list_inventory', branch_id=product.branch_id))

@inventory_bp.route("/delete/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def delete_product(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    name = product.name
    branch_id = product.branch_id
    try:
        org_slug = current_user.organization.slug if current_user.organization else f"org_{current_user.org_id}"
        for img in product.gallery:
            try:
                filename = img.image_path.split('/')[-1].split('.')[0]
                public_id = f"quikflo/{org_slug}/products/{filename}"
                cloudinary.uploader.destroy(public_id)
            except Exception as e:
                current_app.logger.error(f"Failed to delete Cloudinary asset: {str(e)}")

        db.session.delete(product)
        db.session.commit()
        flash(f"Product '{name}' and its assets purged.", "success")
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Delete Error: {str(e)}")
        flash("Failed to purge product.", "danger")
    return redirect(url_for('inventory_bp.list_inventory', branch_id=branch_id))

@inventory_bp.route("/api/logs/<int:product_id>")
@login_required
def get_logs(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    logs = StockLog.query.filter_by(product_id=product_id).order_by(StockLog.timestamp.desc()).limit(15).all()
    return jsonify({
        "product": product.name,
        "logs": [{"timestamp": l.timestamp.strftime("%d %b, %H:%M"), "reason": l.reason, "change": l.change_amount, "user": l.user.username if l.user else "System"} for l in logs]
    })
