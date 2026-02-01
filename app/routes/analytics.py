from flask import (
    session, Blueprint, render_template, jsonify, request, flash,
    redirect, url_for, Response
)
from flask_login import login_required, current_user
from sqlalchemy import func, case, extract, or_
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash
import csv
import io
import uuid

from app.models import db, User, Delivery, Invoice, Expense, Branch, InvoiceItem, Product, db_safe, DBGuard
from app.utils.usage_guard import guard_access, check_permission
from app.decorators import subscription_required

analytics_bp = Blueprint('analytics_bp', __name__, url_prefix='/analytics')

# -------------------------
# DASHBOARD
# -------------------------
@analytics_bp.route("/")
@login_required
@subscription_required
def dashboard():
    """Business Intelligence Hub: P&L, Category Insights, and Inventory Health."""
    
    # CIRCUIT BREAKER: If DB is known to be offline, don't even try.
    if not DBGuard.is_live():
        flash("System is currently in Offline Mode. Financial analytics are unavailable.", "info")
        return render_template(
            "pages/analytics.html",
            financial_summary={"annual_revenue": 0, "annual_expenses": 0, "net_margin": 0, "efficiency_avg": 0, "restock_estimate": 0},
            monthly_stats=[],
            category_stats=[],
            low_stock_items=[],
            staff=[],
            pagination={'page': 1, 'pages': 1, 'has_prev': False, 'has_next': False},
            db_offline=True
        )

    org_id = getattr(current_user, "org_id", None)
    year = request.args.get('year', default=datetime.now(timezone.utc).year, type=int)
    branch_id = request.args.get('branch_id', type=int)
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').lower()
    per_page = 8
    has_premium = check_permission('branding')

    # --- PART 1: FINANCIAL ANALYTICS ---
    monthly_stats = []
    total_annual_revenue = 0
    total_annual_expenses = 0

    for month in range(1, 13):
        # Revenue Query
        rev_query = db.session.query(func.sum(Invoice.total)).filter(
            Invoice.org_id == org_id,
            Invoice.status == 'Paid',
            extract('month', Invoice.date) == month,
            extract('year', Invoice.date) == year
        )
        if branch_id:
            rev_query = rev_query.filter(Invoice.branch_id == branch_id)
        
        rev = db_safe(lambda: rev_query.scalar(), fallback=0) or 0

        # Expense Query
        exp_query = db.session.query(func.sum(Expense.amount)).filter(
            Expense.org_id == org_id,
            extract('month', Expense.date) == month,
            extract('year', Expense.date) == year
        )
        if branch_id:
            exp_query = exp_query.filter(Expense.branch_id == branch_id)
            
        exp = db_safe(lambda: exp_query.scalar(), fallback=0) or 0

        profit = rev - exp
        total_annual_revenue += rev
        total_annual_expenses += exp

        monthly_stats.append({
            'month': datetime(year, month, 1).strftime('%b'),
            'revenue': float(rev),
            'expenses': float(exp),
            'profit': float(profit)
        })

    # --- PART 2: CATEGORY INTELLIGENCE ---
    category_query = db.session.query(
        Product.category,
        func.sum(InvoiceItem.subtotal).label('revenue')
    ).join(InvoiceItem).join(Invoice).filter(
        Invoice.org_id == org_id,
        Invoice.status == 'Paid',
        extract('year', Invoice.date) == year
    )
    if branch_id:
        category_query = category_query.filter(Invoice.branch_id == branch_id)
    
    category_performance = db_safe(lambda: category_query.group_by(Product.category).order_by(
        func.sum(InvoiceItem.subtotal).desc()
    ).all(), fallback=[])

    # --- PART 3: INVENTORY HEALTH ---
    low_stock_items = db_safe(lambda: Product.query.filter(
        Product.org_id == org_id,
        Product.stock_quantity <= 10
    ).order_by(Product.stock_quantity.asc()).all(), fallback=[])

    restock_capital_needed = 0
    if has_premium and low_stock_items:
        for item in low_stock_items:
            units_to_buy = max(0, 50 - item.stock_quantity)
            restock_capital_needed += units_to_buy * (item.cost_price or 0)

    # --- PART 4: TEAM PERFORMANCE ---
    staff_base_query = User.query.filter_by(org_id=org_id, is_active=True).filter(User.role != 'admin')
    if branch_id:
        staff_base_query = staff_base_query.filter(or_(User.branch_id == branch_id, User.branch_id == None))
    
    all_staff = db_safe(lambda: staff_base_query.all(), fallback=[])
    staff_performance = []

    for staff in all_staff:
        stats = db_safe(lambda: db.session.query(
            func.count(Delivery.id).label('total'),
            func.sum(case((Delivery.status == 'Completed', 1), else_=0)).label('completed')
        ).filter(Delivery.driver_id == staff.id).first(), fallback=None)

        total_tasks = stats.total if stats else 0
        completed = stats.completed if stats else 0
        efficiency = (completed / total_tasks * 100) if total_tasks > 0 else 0

        staff_info = {
            'id': staff.id,
            'name': staff.name or staff.username,
            'username': staff.username,
            'role': staff.role.capitalize(),
            'efficiency': round(efficiency, 1) if has_premium else "Locked",
            'completed': completed,
            'phone': getattr(staff, 'phone_number', "") or "",
            'branch': staff.branch
        }

        if not search_query or (search_query in staff_info['name'].lower() or search_query in staff_info['phone']):
            staff_performance.append(staff_info)

    staff_performance.sort(
        key=lambda x: (x['efficiency'] if isinstance(x['efficiency'], (int, float)) else 0),
        reverse=True
    )

    # Pagination logic
    total_results = len(staff_performance)
    start = (page - 1) * per_page
    paginated_staff = staff_performance[start:start + per_page]
    pagination = {
        'page': page,
        'pages': (total_results + per_page - 1) // per_page if total_results > 0 else 1,
        'has_prev': page > 1,
        'has_next': page * per_page < total_results
    }

    financial_summary = {
        "annual_revenue": total_annual_revenue,
        "annual_expenses": total_annual_expenses,
        "net_margin": total_annual_revenue - total_annual_expenses,
        "efficiency_avg": sum(s['efficiency'] for s in staff_performance if isinstance(s['efficiency'], (int, float))) / len(staff_performance) if staff_performance else 0,
        "restock_estimate": restock_capital_needed if has_premium else 0
    }

    branches = db_safe(lambda: Branch.query.filter_by(org_id=org_id).all(), fallback=[])

    return render_template(
        "pages/analytics.html",
        financial_summary=financial_summary,
        monthly_stats=monthly_stats,
        category_stats=category_performance,
        low_stock_items=low_stock_items,
        staff=paginated_staff,
        pagination=pagination,
        search_query=search_query,
        current_year=year,
        branches=branches,
        active_branch_id=branch_id,
        has_premium=has_premium,
        db_offline=False
    )

# -------------------------
# ADD STAFF
# -------------------------
@analytics_bp.route("/add-staff", methods=['POST'])
@login_required
@subscription_required
def add_staff():
    if not DBGuard.is_live():
        flash("Cannot add staff while offline.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))

    limit_check = guard_access("users", redirect_to="analytics_bp.dashboard")
    if limit_check:
        return limit_check

    name = request.form.get('name', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip().lower()
    password = request.form.get('password')
    role = request.form.get('role', 'staff').lower()
    branch_id = request.form.get('branch_id')

    if not username or not password or not email:
        flash("Required fields missing.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))

    exists = db_safe(lambda: User.query.filter((User.email == email) | (User.username == username)).filter_by(is_active=True).first())
    if exists:
        flash("Credentials already in use.", "warning")
        return redirect(url_for('analytics_bp.dashboard'))

    try:
        new_user = User(
            name=name,
            username=username,
            email=email,
            password=generate_password_hash(password),
            org_id=current_user.org_id,
            branch_id=int(branch_id) if branch_id and branch_id != "None" else None,
            role=role,
            is_active=True
        )
        db.session.add(new_user)
        db.session.commit()
        flash(f"Personnel '{name}' deployed.", "success")
    except Exception as e:
        db.session.rollback()
        flash("Database error occurred.", "danger")

    return redirect(url_for('analytics_bp.dashboard'))

# -------------------------
# DELETE DRIVER
# -------------------------
@analytics_bp.route("/delete-driver/<int:driver_id>", methods=['POST'])
@login_required
@subscription_required
def delete_driver(driver_id):
    driver = db_safe(lambda: User.query.filter_by(id=driver_id, org_id=current_user.org_id).first())
    if not driver:
        flash("User not found.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))

    if driver.id == current_user.id:
        flash("Cannot delete yourself.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))

    try:
        suffix = uuid.uuid4().hex[:6]
        driver.email = f"del_{suffix}_{driver.email}"
        driver.username = f"del_{suffix}_{driver.username}"
        driver.is_active = False
        db.session.commit()
        flash(f"Access revoked.", "info")
    except Exception:
        db.session.rollback()
        flash("System error.", "warning")

    return redirect(url_for('analytics_bp.dashboard'))

# -------------------------
# EXPORT FINANCIALS
# -------------------------
@analytics_bp.route("/export-financials")
@login_required
@subscription_required
def export_financials():
    if not check_permission('branding'):
        flash("Upgrade to Professional Plan for exports.", "info")
        return redirect(url_for('analytics_bp.dashboard'))

    invoices = db_safe(lambda: Invoice.query.filter_by(org_id=current_user.org_id).all(), fallback=[])
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['DATE', 'INVOICE_NO', 'CUSTOMER', 'PAYMENT', 'TOTAL', 'STATUS'])

    for inv in invoices:
        writer.writerow([
            inv.date.strftime('%Y-%m-%d'),
            inv.invoice_number,
            getattr(inv.customer, 'name', 'Walk-in') if inv.customer else "Walk-in",
            getattr(inv, 'payment_method', 'N/A'),
            inv.total,
            inv.status
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename=financials_{datetime.now().strftime('%Y%m%d')}.csv"}
    )
