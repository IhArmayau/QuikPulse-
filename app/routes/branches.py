from flask import session, Blueprint, render_template, request, redirect, url_for, flash, Response, jsonify, current_app
from flask_login import login_required, current_user
from app.models import db, Branch, Invoice, User, Product, StockLog
from sqlalchemy import func
from datetime import datetime, timezone, timedelta
import csv
import io

# Import SaaS guards and subscription decorator
from app.utils.usage_guard import guard_access, check_permission
from app.decorators import subscription_required

branches_bp = Blueprint('branches_bp', __name__, url_prefix='/branches')

@branches_bp.route("/")
@login_required
@subscription_required
def list_branches():
    """Display all store outlets and performance telemetry for the organization."""
    if current_user.role != 'admin':
        flash("Unauthorized: Admin credentials required.", "danger")
        return redirect(url_for('main_bp.dashboard'))

    # Multi-tenant Isolation: Only fetch branches for this business
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()
    branch_stats = []

    for b in branches:
        # Optimization: Aggregate sales data in a single query
        sales_data = db.session.query(
            func.count(Invoice.id),
            func.sum(Invoice.total)
        ).filter(Invoice.branch_id == b.id, Invoice.org_id == current_user.org_id).first()

        staff_count = User.query.filter_by(branch_id=b.id, org_id=current_user.org_id).count()

        branch_stats.append({
            "obj": b,
            "sales_count": sales_data[0] or 0,
            "total_revenue": float(sales_data[1] or 0.0),
            "staff_count": staff_count
        })

    return render_template("pages/branches.html", branches=branch_stats)

@branches_bp.route("/api/list")
@login_required
@subscription_required
def api_list_branches():
    """API endpoint for offline Dexie.js cache refreshes and PWA sync."""
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()
    return jsonify({
        "branches": [{"id": b.id, "name": b.name, "location": b.location} for b in branches]
    })

@branches_bp.route("/<int:branch_id>")
@login_required
@subscription_required
def branch_detail(branch_id):
    """Deep-dive into a specific shop's inventory, staff, and sales performance."""
    branch = Branch.query.filter_by(id=branch_id, org_id=current_user.org_id).first_or_404()

    # Get sister branches for stock transfer dropdowns
    other_branches = Branch.query.filter(
        Branch.org_id == current_user.org_id,
        Branch.id != branch_id
    ).all()

    staff = User.query.filter_by(branch_id=branch_id, org_id=current_user.org_id).all()
    inventory = Product.query.filter_by(branch_id=branch_id, org_id=current_user.org_id).order_by(Product.name.asc()).all()

    total_sales = db.session.query(func.sum(Invoice.total)).filter(
        Invoice.branch_id == branch_id,
        Invoice.org_id == current_user.org_id
    ).scalar() or 0.0

    invoice_count = Invoice.query.filter_by(branch_id=branch_id, org_id=current_user.org_id).count()

    return render_template(
        "pages/branch_detail.html",
        branch=branch,
        other_branches=other_branches,
        staff=staff,
        inventory=inventory,
        total_sales=total_sales,
        invoice_count=invoice_count
    )

@branches_bp.route("/transfer_stock_api", methods=['POST'])
@login_required
@subscription_required
def transfer_stock_api():
    """Atomic Stock Transfer between branches (supports Offline Sync)."""
    data = request.get_json()
    product_id = data.get('product_id')
    to_branch_id = data.get('to_branch_id')
    amount = int(data.get('amount', 0))

    if amount <= 0:
        return jsonify({"error": "Invalid amount"}), 400

    # Source Validation
    source_product = Product.query.filter_by(id=product_id, org_id=current_user.org_id).first_or_404()

    if source_product.stock_quantity < amount:
        return jsonify({"error": "Insufficient stock in source branch"}), 400

    # Target Logic: Upsert product into target branch if SKU doesn't exist there
    target_product = Product.query.filter_by(
        sku=source_product.sku,
        branch_id=to_branch_id,
        org_id=current_user.org_id
    ).first()

    try:
        if not target_product:
            target_product = Product(
                name=source_product.name,
                sku=source_product.sku,
                price=source_product.price,
                stock_quantity=0,
                branch_id=to_branch_id,
                org_id=current_user.org_id,
                category=source_product.category
            )
            db.session.add(target_product)
            db.session.flush() # Secure ID for logging

        # Atomic adjustment to prevent race conditions
        source_product.stock_quantity -= amount
        target_product.stock_quantity += amount

        # Multi-sided Audit Trail
        log_out = StockLog(
            product_id=source_product.id,
            change_amount=-amount,
            reason=f"Transfer to {target_product.branch.name}",
            user_id=current_user.id,
            timestamp=datetime.now(timezone.utc)
        )
        log_in = StockLog(
            product_id=target_product.id,
            change_amount=amount,
            reason=f"Transfer from {source_product.branch.name}",
            user_id=current_user.id,
            timestamp=datetime.now(timezone.utc)
        )

        db.session.add_all([log_out, log_in])
        db.session.commit()
        return jsonify({"success": True, "message": "Stock movement recorded successfully"})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Transfer Error: {e}")
        return jsonify({"error": "Database error during transfer"}), 500

@branches_bp.route("/reports")
@login_required
@subscription_required
def branch_reports():
    """Predictive analytics and performance reporting."""
    if current_user.role != 'admin':
        flash("Access Denied: Admin level required.", "danger")
        return redirect(url_for('main_bp.dashboard'))

    has_premium_reports = check_permission('branding') # Linked to Professional Plan

    # Date Range Selection Logic
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    search_query = request.args.get('search', '')

    if start_date_str:
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    else:
        start_date = datetime.now(timezone.utc) - timedelta(days=30)

    if end_date_str:
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    else:
        end_date = datetime.now(timezone.utc)

    # 1. Performance Query
    performance_data = db.session.query(
        Branch.name,
        func.count(Invoice.id).label('total_sales'),
        func.sum(Invoice.total).label('revenue')
    ).join(Invoice, Invoice.branch_id == Branch.id)\
     .filter(Branch.org_id == current_user.org_id)\
     .filter(Invoice.date.between(start_date, end_date))\
     .group_by(Branch.id).all()

    # 2. Revenue Drivers (Top 10 Products)
    top_products_query = db.session.query(
        Product.name, Product.sku,
        func.abs(func.sum(StockLog.change_amount)).label('units_sold'),
        (func.abs(func.sum(StockLog.change_amount)) * Product.price).label('generated_revenue')
    ).join(StockLog, StockLog.product_id == Product.id)\
     .filter(Product.org_id == current_user.org_id)\
     .filter(StockLog.change_amount < 0)\
     .filter(StockLog.timestamp.between(start_date, end_date))\
     .filter(StockLog.reason.like('%Sale%') | StockLog.reason.like('%Invoice%'))

    if search_query:
        top_products_query = top_products_query.filter(Product.name.ilike(f'%{search_query}%'))

    top_products = top_products_query.group_by(Product.id).order_by(
        (func.abs(func.sum(StockLog.change_amount)) * Product.price).desc()
    ).limit(10).all()

    # 3. Stock Velocity & Low Stock Prediction (Professional Plan Feature)
    predictions = []
    if has_premium_reports:
        velocity_cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        velocity_data = db.session.query(
            Product.id, Product.name, Product.stock_quantity,
            Branch.name.label('branch_name'),
            (func.abs(func.sum(StockLog.change_amount)) / 30.0).label('daily_velocity')
        ).join(StockLog, StockLog.product_id == Product.id)\
         .join(Branch, Branch.id == Product.branch_id)\
         .filter(Product.org_id == current_user.org_id)\
         .filter(StockLog.change_amount < 0)\
         .filter(StockLog.timestamp >= velocity_cutoff)\
         .group_by(Product.id, Branch.id).all()

        for item in velocity_data:
            velocity = float(item.daily_velocity or 0)
            if velocity > 0:
                runway = int(item.stock_quantity / velocity)
                if runway <= 14: # Flag if stock runs out in 2 weeks
                    predictions.append({"name": item.name, "branch": item.branch_name, "stock": item.stock_quantity, "runway": runway})
        predictions = sorted(predictions, key=lambda x: x['runway'])[:10]

    # 4. Stock Transfer Audit Trail
    transfers_query = StockLog.query.join(Product)\
        .filter(Product.org_id == current_user.org_id)\
        .filter(StockLog.reason.like('%Transfer%'))\
        .filter(StockLog.timestamp.between(start_date, end_date))

    if search_query:
        transfers_query = transfers_query.filter(Product.name.ilike(f'%{search_query}%') | Product.sku.ilike(f'%{search_query}%'))

    transfer_history = transfers_query.order_by(StockLog.timestamp.desc()).limit(50).all()

    return render_template(
        "pages/reports.html",
        performance=performance_data,
        top_products=top_products,
        predictions=predictions,
        transfers=transfer_history,
        start_date=start_date.strftime('%Y-%m-%d'),
        end_date=end_date.strftime('%Y-%m-%d'),
        search_query=search_query,
        datetime=datetime,
        has_premium_reports=has_premium_reports
    )

@branches_bp.route("/reports/export/transfers")
@login_required
@subscription_required
def export_transfer_history():
    """Export the stock movement audit trail to CSV for local bookkeeping."""
    if current_user.role != 'admin': return "Unauthorized", 403
    if not check_permission('branding'):
        flash("Upgrade to the Professional plan to export reports.", "info")
        return redirect(url_for('branches_bp.branch_reports'))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Timestamp', 'Product', 'SKU', 'Qty Change', 'Reason', 'User'])

    logs = StockLog.query.join(Product).filter(Product.org_id == current_user.org_id)\
        .filter(StockLog.reason.like('%Transfer%')).order_by(StockLog.timestamp.desc()).all()

    for log in logs:
        writer.writerow([log.timestamp, log.product.name, log.product.sku, log.change_amount, log.reason, log.user.username])

    output.seek(0)
    return Response(output, mimetype="text/csv", headers={"Content-Disposition": "attachment;filename=transfers.csv"})

@branches_bp.route("/reports/export/revenue")
@login_required
@subscription_required
def export_revenue_report():
    """Export detailed daily revenue breakdown per branch to CSV."""
    if current_user.role != 'admin': return "Unauthorized", 403
    if not check_permission('branding'):
        flash("Upgrade to the Professional plan to export reports.", "info")
        return redirect(url_for('branches_bp.branch_reports'))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Branch', 'Date', 'Invoices', 'Revenue'])

    revenue_logs = db.session.query(
        Branch.name,
        func.date(Invoice.date).label('sale_date'),
        func.count(Invoice.id),
        func.sum(Invoice.total)
    ).join(Invoice, Invoice.branch_id == Branch.id)\
     .filter(Branch.org_id == current_user.org_id)\
     .group_by(Branch.name, 'sale_date').all()

    for row in revenue_logs:
        writer.writerow([row[0], row[1], row[2], f"{row[3]:.2f}"])

    output.seek(0)
    return Response(output, mimetype="text/csv", headers={"Content-Disposition": "attachment;filename=revenue.csv"})

@branches_bp.route("/add", methods=['POST'])
@login_required
@subscription_required
def add_branch():
    """Initialize a new shop outlet with SaaS limit check."""
    if current_user.role != 'admin': 
        return redirect(url_for('main_bp.dashboard'))

    limit_check = guard_access("branches", redirect_to="branches_bp.list_branches")
    if limit_check:
        return limit_check

    name = request.form.get('name')
    location = request.form.get('location')

    if name and location:
        try:
            new_branch = Branch(name=name, location=location, org_id=current_user.org_id)
            db.session.add(new_branch)
            db.session.commit()
            flash(f"Branch '{name}' registered successfully.", "success")
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Branch Creation Error: {e}")
            flash("Error creating branch. Check for duplicate names.", "danger")
    
    # HTMX/SPA Redirect handling
    if request.headers.get('HX-Request'):
        return Response(headers={"HX-Redirect": url_for('branches_bp.list_branches')})
    return redirect(url_for('branches_bp.list_branches'))

@branches_bp.route("/delete/<int:branch_id>", methods=['POST'])
@login_required
@subscription_required
def delete_branch(branch_id):
    """Decommission branch only if it contains no historical records."""
    branch = Branch.query.filter_by(id=branch_id, org_id=current_user.org_id).first_or_404()

    # Safety: Block deletion if branch has any historical footprint
    has_invoices = Invoice.query.filter_by(branch_id=branch_id).first()
    has_products = Product.query.filter_by(branch_id=branch_id).first()

    if has_invoices or has_products:
        flash("Safety Block: Cannot delete branch with active inventory or history. Archive it instead.", "danger")
    else:
        try:
            db.session.delete(branch)
            db.session.commit()
            flash("Branch decommissioned successfully.", "info")
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Branch Deletion Error: {e}")
            flash("System error during deletion.", "danger")
            
    return redirect(url_for('branches_bp.list_branches'))
