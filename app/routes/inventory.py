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

    if current_user.role not in ['founder', 'admin']:
        if current_user.branch_id:
            query = query.filter_by(branch_id=current_user.branch_id)
    elif selected_branch_id and selected_branch_id not in [None, '', 'None']:
        query = query.filter_by(branch_id=selected_branch_id)

    search = request.args.get('search', '').strip()
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%") | Product.sku.ilike(f"%{search}%"))

    all_products = query.order_by(Product.name).all()
    low_stock_items = [p for p in all_products if p.stock_quantity <= (p.min_stock_level or 0)]

    filter_type = request.args.get('filter')
    products = low_stock_items if filter_type == 'low_stock' else all_products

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

@inventory_bp.route("/add", methods=["GET", "POST"])
@login_required
@subscription_required
def add_product():
    """Unified route to handle both Product Creation and Product Updates."""
    edit_id = request.args.get('edit_id')
    product = None
    
    if edit_id:
        product = Product.query.filter_by(id=edit_id, org_id=current_user.org_id).first_or_404()

    if request.method == "GET":
        branches = Branch.query.filter_by(org_id=current_user.org_id).all()
        return render_template("pages/add_product.html", branches=branches, product=product)

    try:
        data = request.form
        target_branch_id = data.get("branch_id") or current_user.branch_id
        sku = data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}"

        if product:
            # --- UPDATE LOGIC ---
            if sku != product.sku:
                existing = Product.query.filter_by(org_id=current_user.org_id, sku=sku).first()
                if existing:
                    flash(f"SKU {sku} is already assigned to another product.", "danger")
                    return redirect(url_for("inventory_bp.add_product", edit_id=product.id))
            
            product.name = data.get("name")
            product.description = data.get("description")
            product.sku = sku
            product.category = data.get("category", "General")
            product.price = float(data.get("price", 0.0))
            product.cost_price = float(data.get("cost_price", 0.0))
            product.min_stock_level = int(data.get("min_stock_level", 5))
            product.branch_id = target_branch_id
            product.is_visible_on_store = data.get('is_visible_on_store') in ['on', 'true', True, '1']
            
            flash_msg = f"'{product.name}' updated successfully."
            log_reason = "Metadata Update"
        else:
            # --- CREATE LOGIC ---
            limit_check = guard_access("inventory_products", redirect_to="inventory_bp.list_inventory")
            if limit_check: return limit_check

            if Product.query.filter_by(org_id=current_user.org_id, sku=sku).first():
                flash(f"SKU {sku} already exists.", "danger")
                return redirect(url_for("inventory_bp.list_inventory"))

            product = Product(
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
            db.session.add(product)
            db.session.flush() 
            flash_msg = f"'{product.name}' provisioned successfully."
            log_reason = "Initial Setup Entry"

        # --- IMAGE UPLOAD ---
        org_slug = current_user.organization.slug if current_user.organization else f"org_{current_user.org_id}"
        if 'product_images' in request.files:
            for file in request.files.getlist('product_images'):
                if file and file.filename != '':
                    upload_result = cloudinary.uploader.upload(
                        file,
                        folder=f"quikflo/{org_slug}/products",
                        transformation=[{"quality": "auto", "fetch_format": "auto"}]
                    )
                    db.session.add(ProductImage(image_path=upload_result['secure_url'], product_id=product.id))

        # --- AUDIT LOG ---
        db.session.add(StockLog(
            product_id=product.id, user_id=current_user.id,
            change_amount=0 if edit_id else product.stock_quantity, 
            reason=log_reason, timestamp=datetime.now(timezone.utc)
        ))

        db.session.commit()
        flash(flash_msg, "success")
                         
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Inventory Error: {str(e)}")
        flash(f"Error: {str(e)}", "danger")

    return redirect(url_for("inventory_bp.list_inventory", branch_id=target_branch_id))

@inventory_bp.route("/api/delete-image/<int:image_id>", methods=["POST"])
@login_required
def delete_product_image(image_id):
    """Deletes a specific image from Cloudinary and the database."""
    img = ProductImage.query.get_or_404(image_id)
    product = Product.query.get(img.product_id)

    # Multi-tenant security check
    if not product or product.org_id != current_user.org_id:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403

    try:
        org_slug = current_user.organization.slug if current_user.organization else f"org_{current_user.org_id}"
        # Extract public_id for Cloudinary
        filename = img.image_path.split('/')[-1].split('.')[0]
        public_id = f"quikflo/{org_slug}/products/{filename}"
        cloudinary.uploader.destroy(public_id)

        db.session.delete(img)
        db.session.commit()
        return jsonify({"status": "success"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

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
            msg = f"QUIKFLO: {product.name} is Low! {product.stock_quantity} left."
            if current_user.organization and current_user.organization.phone:
                send_quikflo_sms(current_user.organization.phone, msg)
            email_html = f"<h2>Low Stock Alert</h2><p>{product.name} is running out.</p>"
            send_quikflo_email(current_user.email, f"⚠️ Low Stock: {product.name}", email_html)

        db.session.commit()
        
        if request.is_json:
            # RETURN min_stock_level so JS can update the UI colors
            return jsonify({
                "status": "success", 
                "new_quantity": product.stock_quantity,
                "min_stock_level": product.min_stock_level or 0
            }), 200
            
        flash(f"Stock for {product.name} adjusted.", "success")
    except Exception as e:
        db.session.rollback()
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 400
        flash(f"Adjustment failed: {str(e)}", "danger")

    return redirect(url_for('inventory_bp.list_inventory', branch_id=product.branch_id))

@inventory_bp.route("/delete/<int:product_id>", methods=["POST"])
@login_required
@subscription_required
def delete_product(product_id):
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    branch_id = product.branch_id
    try:
        org_slug = current_user.organization.slug if current_user.organization else f"org_{current_user.org_id}"
        for img in product.gallery:
            try:
                filename = img.image_path.split('/')[-1].split('.')[0]
                public_id = f"quikflo/{org_slug}/products/{filename}"
                cloudinary.uploader.destroy(public_id)
            except Exception:
                pass 

        db.session.delete(product)
        db.session.commit()
        flash(f"Product '{product.name}' purged.", "success")
    except Exception as e:
        db.session.rollback()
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
