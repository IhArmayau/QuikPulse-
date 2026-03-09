from flask import Blueprint, render_template, jsonify, request, flash, redirect, url_for, Response, current_app
from flask_login import login_required, current_user
from app.models import db, User, Delivery, Invoice, Expense, Branch, InvoiceItem, Product
from sqlalchemy import func, case, extract, or_
from datetime import datetime, timezone, timedelta
from werkzeug.security import generate_password_hash
import csv
import io
import uuid

# Import SaaS guards and subscription decorator
from app.utils.usage_guard import guard_access, check_permission
from app.decorators import subscription_required

analytics_bp = Blueprint('analytics_bp', __name__, url_prefix='/analytics')

# --- HELPERS ---
def is_htmx():
    return request.headers.get('HX-Request') == 'true'

@analytics_bp.route("/")
@login_required
@subscription_required
def dashboard():
    """Business Intelligence Hub: P&L, Category Insights, and Inventory Health."""
    org_id = current_user.org_id
    year = request.args.get('year', default=datetime.now(timezone.utc).year, type=int)
    branch_id = request.args.get('branch_id', type=int)
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').lower()
    per_page = 8

    has_premium = check_permission('branding')

    # --- PART 1: OPTIMIZED FINANCIAL ANALYTICS ---
    rev_data_query = db.session.query(
        extract('month', Invoice.date).label('month'),
        func.sum(Invoice.total).label('total')
    ).filter(
        Invoice.org_id == org_id,
        Invoice.status == 'Paid',
        extract('year', Invoice.date) == year
    )

    exp_data_query = db.session.query(
        extract('month', Expense.date).label('month'),
        func.sum(Expense.amount).label('total')
    ).filter(
        Expense.org_id == org_id,
        extract('year', Expense.date) == year
    )

    if branch_id:
        rev_data_query = rev_data_query.filter(Invoice.branch_id == branch_id)
        exp_data_query = exp_data_query.filter(Expense.branch_id == branch_id)

    rev_map = {int(m): val for m, val in rev_data_query.group_by(extract('month', Invoice.date)).all()}
    exp_map = {int(m): val for m, val in exp_data_query.group_by(extract('month', Expense.date)).all()}

    monthly_stats = []
    total_annual_revenue = 0
    total_annual_expenses = 0

    for month in range(1, 13):
        rev = rev_map.get(month, 0) or 0
        exp = exp_map.get(month, 0) or 0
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
    category_data = db.session.query(
        Product.category,
        func.sum(InvoiceItem.subtotal).label('revenue')
    ).join(InvoiceItem).join(Invoice).filter(
        Invoice.org_id == org_id,
        Invoice.status == 'Paid',
        extract('year', Invoice.date) == year
    )
    if branch_id:
        category_data = category_data.filter(Invoice.branch_id == branch_id)

    category_performance = category_data.group_by(Product.category).order_by(func.sum(InvoiceItem.subtotal).desc()).all()

    # --- PART 3: INVENTORY HEALTH ---
    low_stock_items = Product.query.filter(
        Product.org_id == org_id,
        Product.stock_quantity <= 10,
        Product.is_deleted == False
    ).order_by(Product.stock_quantity.asc()).all()

    restock_capital_needed = 0
    if has_premium:
        for item in low_stock_items:
            units_to_buy = max(0, 50 - item.stock_quantity)
            restock_capital_needed += units_to_buy * (item.cost_price or 0)

    # --- PART 4: TEAM PERFORMANCE ---
    staff_base_query = User.query.filter_by(org_id=org_id, is_active=True).filter(User.role != 'admin')
    if branch_id:
        staff_base_query = staff_base_query.filter(or_(User.branch_id == branch_id, User.branch_id == None))

    all_staff = staff_base_query.all()
    staff_performance = []

    for staff in all_staff:
        stats = db.session.query(
            func.count(Delivery.id).label('total'),
            func.sum(case((Delivery.status == 'Completed', 1), else_=0)).label('completed')
        ).filter(Delivery.driver_id == staff.id).first()

        total_tasks = stats.total or 0
        completed = stats.completed or 0
        efficiency = (completed / total_tasks * 100) if total_tasks > 0 else 0

        staff_info = {
            'id': staff.id,
            'name': staff.name or staff.username,
            'username': staff.username,
            'role': staff.role.capitalize(),
            'efficiency': round(efficiency, 1) if has_premium else "Locked",
            'completed': completed,
            'phone': getattr(staff, 'phone_number', "") or "",
            'branch': staff.branch.name if staff.branch else "Head Office"
        }

        if not search_query or (search_query in staff_info['name'].lower() or search_query in staff_info['phone']):
            staff_performance.append(staff_info)

    staff_performance.sort(key=lambda x: (x['efficiency'] if isinstance(x['efficiency'], (int, float)) else 0), reverse=True)

    total_results = len(staff_performance)
    start = (page - 1) * per_page
    paginated_staff = staff_performance[start:start + per_page]

    pagination = {
        'page': page,
        'pages': (total_results + per_page - 1) // per_page if total_results > 0 else 1,
        'has_prev': page > 1,
        'has_next': page * per_page < total_results
    }

    recent_expenses = Expense.query.filter_by(org_id=org_id).order_by(Expense.date.desc()).limit(10).all()

    financial_summary = {
        "annual_revenue": total_annual_revenue,
        "annual_expenses": total_annual_expenses,
        "net_margin": total_annual_revenue - total_annual_expenses,
        "efficiency_avg": sum(s['efficiency'] for s in staff_performance if isinstance(s['efficiency'], (int, float))) / len(staff_performance) if staff_performance else 0,
        "restock_estimate": restock_capital_needed if has_premium else 0
    }

    branches = Branch.query.filter_by(org_id=org_id).all()

    render_params = {
        "financial_summary": financial_summary,
        "monthly_stats": monthly_stats,
        "category_stats": category_performance,
        "low_stock_items": low_stock_items,
        "staff": paginated_staff,
        "recent_expenses": recent_expenses,
        "pagination": pagination,
        "search_query": search_query,
        "current_year": year,
        "branches": branches,
        "active_branch_id": branch_id,
        "has_premium": has_premium
    }

    # FIX: Re-use analytics.html for HTMX requests to avoid TemplateNotFound.
    # The 'blank_layout.html' extension in the template will handle the slimming of the response.
    return render_template("pages/analytics.html", **render_params)

@analytics_bp.route("/forecast")
@login_required
@subscription_required
def get_forecast():
    """API Endpoint to provide revenue forecasting based on past 30 days."""
    days_to_forecast = request.args.get('days', default=7, type=int)
    org_id = current_user.org_id

    thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)
    past_revenue = db.session.query(func.sum(Invoice.total)).filter(
        Invoice.org_id == org_id,
        Invoice.status == 'Paid',
        Invoice.date >= thirty_days_ago
    ).scalar() or 0

    daily_avg = past_revenue / 30
    projected_revenue = daily_avg * days_to_forecast

    return jsonify({
        "status": "success",
        "days": days_to_forecast,
        "projected_revenue": round(projected_revenue, 2),
        "daily_avg": round(daily_avg, 2)
    })

@analytics_bp.route("/add-expense", methods=['POST'])
@login_required
@subscription_required
def add_expense():
    amount = request.form.get('amount', type=float)
    note = request.form.get('note', '').strip()
    if not amount or amount <= 0:
        flash("Please enter a valid expense amount.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))
    try:
        new_expense = Expense(
            amount=amount,
            description=note,
            date=datetime.now(timezone.utc),
            org_id=current_user.org_id,
            branch_id=current_user.branch_id,
            user_id=current_user.id
        )
        db.session.add(new_expense)
        db.session.commit()
        flash(f"Expense of ₦{amount:,.2f} recorded.", "success")
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Expense Log Error: {e}")
        flash(f"Error logging expense: {str(e)}", "danger")
    return redirect(url_for('analytics_bp.dashboard'))

@analytics_bp.route("/edit-expense/<int:expense_id>", methods=['POST'])
@login_required
@subscription_required
def edit_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, org_id=current_user.org_id).first_or_404()
    amount = request.form.get('amount', type=float)
    note = request.form.get('note', '').strip()
    if not amount or amount <= 0:
        flash("Invalid amount.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))
    try:
        expense.amount = amount
        expense.description = note
        db.session.commit()
        flash("Expense record updated.", "success")
    except Exception as e:
        db.session.rollback()
        flash("Error updating record.", "danger")
    return redirect(url_for('analytics_bp.dashboard'))

@analytics_bp.route("/delete-expense/<int:expense_id>", methods=['POST'])
@login_required
@subscription_required
def delete_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, org_id=current_user.org_id).first_or_404()
    try:
        db.session.delete(expense)
        db.session.commit()
        flash("Expense record deleted.", "info")
    except Exception:
        db.session.rollback()
        flash("System error: Could not remove record.", "warning")
    return redirect(url_for('analytics_bp.dashboard'))

@analytics_bp.route("/add-staff", methods=['POST'])
@login_required
@subscription_required
def add_staff():
    limit_check = guard_access("users", redirect_to="analytics_bp.dashboard")
    if limit_check: return limit_check

    name = request.form.get('name', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip().lower()
    password = request.form.get('password')
    role = request.form.get('role', 'staff').lower()
    branch_id = request.form.get('branch_id')

    if not username or not password or not email:
        flash("Required fields missing.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))

    if User.query.filter_by(email=email, is_active=True).first() or \
       User.query.filter_by(username=username, is_active=True).first():
        flash("Credentials already in use by an active member.", "warning")
        return redirect(url_for('analytics_bp.dashboard'))

    try:
        new_user = User(
            name=name, username=username, email=email,
            password=generate_password_hash(password),
            org_id=current_user.org_id,
            branch_id=int(branch_id) if branch_id and branch_id != "None" else None,
            role=role, is_active=True
        )
        db.session.add(new_user)
        db.session.commit()
        flash(f"Personnel '{name}' deployed successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "danger")
    return redirect(url_for('analytics_bp.dashboard'))

@analytics_bp.route("/delete-driver/<int:driver_id>", methods=['POST'])
@login_required
@subscription_required
def delete_driver(driver_id):
    driver = User.query.filter_by(id=driver_id, org_id=current_user.org_id).first_or_404()
    if driver.id == current_user.id:
        flash("Cannot delete yourself.", "danger")
        return redirect(url_for('analytics_bp.dashboard'))
    try:
        suffix = uuid.uuid4().hex[:6]
        driver.email = f"del_{suffix}_{driver.email}"
        driver.username = f"del_{suffix}_{driver.username}"
        driver.is_active = False
        db.session.commit()
        flash(f"Access revoked for {driver.name}.", "info")
    except Exception:
        db.session.rollback()
        flash("System error: Could not revoke access.", "warning")
    return redirect(url_for('analytics_bp.dashboard'))

@analytics_bp.route("/export-financials")
@login_required
@subscription_required
def export_financials():
    if not check_permission('branding'):
        flash("Financial exports are available on the Professional Plan.", "info")
        return redirect(url_for('analytics_bp.dashboard'))

    org_id = current_user.org_id
    invoices = Invoice.query.filter_by(org_id=org_id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['DATE', 'INVOICE_NO', 'CUSTOMER', 'PAYMENT', 'TOTAL', 'STATUS'])

    for inv in invoices:
        writer.writerow([
            inv.date.strftime('%Y-%m-%d'),
            inv.invoice_number,
            inv.customer.name if inv.customer else "Walk-in",
            getattr(inv, 'payment_method', 'N/A'),
            inv.total,
            inv.status
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename=financials_{datetime.now().strftime('%Y%m%d')}.csv"}
    )
