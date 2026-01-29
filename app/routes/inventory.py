from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app.models import db, Product, StockLog, Branch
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

    # Professional Fix: Grant analytics access if user has permission OR is founder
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
    """Register new inventory with SaaS limit protection and JSON/Sync support."""
    limit_check = guard_access("inventory_products", redirect_to="inventory_bp.list_inventory")
    if limit_check:
        return limit_check

    try:
        data = request.get_json() if request.is_json else request.form
        sku = data.get("sku")
        form_branch_id = data.get("branch_id")
        
        # Determine branch: User-specified OR user's own branch
        branch_id = form_branch_id if (form_branch_id and form_branch_id != 'None') else current_user.branch_id

        existing = Product.query.filter_by(org_id=current_user.org_id, sku=sku, branch_id=branch_id).first()
        if existing:
            if request.is_json:
                return jsonify({"status": "error", "message": f"SKU {sku} already exists here."}), 400
            flash(f"SKU {sku} already exists in this location.", "danger")
            return redirect(url_for("inventory_bp.list_inventory"))

        new_p = Product(
            org_id=current_user.org_id,
            branch_id=branch_id,
            name=data.get("name"),
            sku=sku,
            category=data.get("category", "General"),
            price=float(data.get("price", 0.0)),
            cost_price=float(data.get("cost_price", 0.0)),
            stock_quantity=int(data.get("initial_stock", 0)),
            min_stock_level=int(data.get("min_level", 5))
        )
        db.session.add(new_p)
        db.session.flush()

        db.session.add(StockLog(
            product_id=new_p.id,
            user_id=current_user.id,
            change_amount=new_p.stock_quantity,
            reason="Initial Setup Entry (Synced)" if request.is_json else "Initial Setup Entry",
            timestamp=datetime.now(timezone.utc)
        ))
        db.session.commit()

        if request.is_json:
            return jsonify({"status": "success", "message": f"{new_p.name} registered."}), 201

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
    """Update stock levels with audit trail supporting both Form and JSON Sync."""
    product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()
    try:
        data = request.get_json() if request.is_json else request.form
        adj = int(data.get("adjustment", 0))
        reason = data.get("reason", "Manual Audit")

        if request.is_json:
            reason += " (Synced)"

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
            return jsonify({
                "status": "success",
                "new_quantity": product.stock_quantity,
                "message": f"Stock for {product.name} adjusted."
            }), 200

        flash(f"Stock for {product.name} adjusted.", "success")
    except Exception as e:
        db.session.rollback()
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 500
        flash(f"Adjustment failed: {str(e)}", "danger")

    return redirect(url_for('inventory_bp.list_inventory'))

@inventory_bp.route("/transfer", methods=["POST"])
@login_required
@subscription_required
def transfer_stock():
    """Atomic transfer between branches for the Standard Form (Non-JSON) path."""
    data = request.form
    p_id = data.get("product_id")
    target_b_id = data.get("target_branch_id")
    qty = int(data.get("amount") or data.get("quantity") or 0)

    source = Product.query.filter_by(id=p_id, org_id=current_user.org_id).first_or_404()
    target_branch = Branch.query.filter_by(id=target_b_id, org_id=current_user.org_id).first_or_404()

    if source.stock_quantity < qty:
        flash("Insufficient stock for transfer.", "danger")
        return redirect(url_for('inventory_bp.list_inventory'))

    try:
        # Check if product exists in target branch by SKU
        target = Product.query.filter_by(sku=source.sku, branch_id=target_b_id, org_id=current_user.org_id).first()
        
        source.stock_quantity -= qty
        
        if not target:
            target = Product(
                org_id=current_user.org_id,
                branch_id=target_b_id,
                name=source.name,
                sku=source.sku,
                category=source.category,
                price=source.price,
                cost_price=source.cost_price,
                stock_quantity=qty,
                min_stock_level=source.min_stock_level
            )
            db.session.add(target)
            db.session.flush()
        else:
            target.stock_quantity += qty

        # Dual Audit Trail
        db.session.add(StockLog(
            product_id=source.id,
            user_id=current_user.id,
            change_amount=-qty,
            reason=f"Transfer to {target_branch.name}",
            timestamp=datetime.now(timezone.utc)
        ))
        db.session.add(StockLog(
            product_id=target.id,
            user_id=current_user.id,
            change_amount=qty,
            reason=f"Transfer from {source.branch.name}",
            timestamp=datetime.now(timezone.utc)
        ))

        db.session.commit()
        flash(f"Transferred {qty} units to {target_branch.name}.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Transfer error: {str(e)}", "danger")

    return redirect(request.referrer or url_for('inventory_bp.list_inventory'))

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
