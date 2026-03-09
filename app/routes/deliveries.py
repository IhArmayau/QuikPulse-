import math
import secrets
import string
import base64
from io import BytesIO
from datetime import datetime, timezone
from flask import session, Blueprint, render_template, request, redirect, url_for, flash, jsonify, make_response, abort, current_app
from flask_login import login_required, current_user
from app.models import Delivery, Customer, User, Branch, db

# Import SaaS guards and subscription decorator
from app.utils.usage_guard import guard_access, get_usage_stats
from app.decorators import subscription_required

deliveries_bp = Blueprint("deliveries_bp", __name__, url_prefix="/deliveries")

# ===================== UTILITIES =====================

def generate_secure_token(length=12):
    """Generates a secure random token for public tracking URLs."""
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))

def haversine(lat1, lng1, lat2, lng2):
    """Calculate distance in KM using Haversine formula."""
    if None in [lat1, lng1, lat2, lng2]: 
        return 0.0
    try:
        # Convert degrees to radians
        lat1, lng1, lat2, lng2 = map(math.radians, map(float, [lat1, lng1, lat2, lng2]))
        dlat, dlng = lat2 - lat1, lng2 - lng1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
        # 6371 is the radius of the Earth in km
        return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    except (ValueError, TypeError): 
        return 0.0

def get_live_metrics(delivery):
    """Calculate remaining distance, ETA, and progress percentage."""
    rem_km = haversine(delivery.latitude, delivery.longitude, delivery.dest_lat, delivery.dest_lng)
    
    # Speed assumption: 22km/h (average for delivery bikes in Kano traffic)
    eta_mins = round((rem_km / 22) * 60) if rem_km > 0.1 else 0
    # Progress calculation based on distance from destination
    progress = max(0, min(100, round(100 - (rem_km * 5)))) 
    
    return round(rem_km, 2), eta_mins, progress

# ===================== CORE ROUTES =====================

@deliveries_bp.route("/")
@login_required
@subscription_required
def deliveries():
    if current_user.role == "driver":
        abort(403)

    # Show active deliveries (exclude Completed status)
    records = Delivery.query.filter_by(org_id=current_user.org_id)\
        .filter(Delivery.status != "Completed").order_by(Delivery.id.desc()).all()

    for d in records:
        d.remaining_km, d.eta_mins, d.progress = get_live_metrics(d)

    # Filter to only show active drivers belonging to this organization
    drivers = User.query.filter_by(org_id=current_user.org_id, role="driver", is_active=True).all()
    usage = get_usage_stats(current_user.org_id, "deliveries_per_month")

    return render_template("pages/deliveries.html", 
                           deliveries=records, 
                           drivers=drivers, 
                           usage_data=usage)

@deliveries_bp.route("/add", methods=["GET", "POST"])
@login_required
@subscription_required
def add_delivery():
    if current_user.role == "driver":
        abort(403)

    usage = get_usage_stats(current_user.org_id, "deliveries_per_month")
    usage['reached'] = usage['limit'] != "∞" and usage['current'] >= usage['limit']

    if request.method == "POST":
        if usage['reached']:
            flash("Action Blocked: Monthly dispatch limit reached. Upgrade your plan.", "warning")
            return redirect(url_for("deliveries_bp.add_delivery"))

        try:
            # Default coordinates for Kano (12.0022, 8.5920) if not provided
            p_lat = float(request.form.get("pickup_lat") or 12.0022)
            p_lng = float(request.form.get("pickup_lng") or 8.5920)
            d_lat = float(request.form.get("latitude"))
            d_lng = float(request.form.get("longitude"))

            delivery = Delivery(
                order_number=request.form.get("order_number"),
                customer_id=request.form.get("customer_id") or None,
                driver_id=request.form.get("driver_id") or None,
                pickup_location=request.form.get("pickup_location", "Warehouse"),
                pickup_lat=p_lat, 
                pickup_lng=p_lng,
                dest_lat=d_lat,
                dest_lng=d_lng,
                latitude=p_lat, 
                longitude=p_lng, # Start pilot tracking at pickup point
                status="Assigned" if request.form.get("driver_id") else "Pending",
                tracking_token=generate_secure_token(),
                org_id=current_user.org_id,
                user_id=current_user.id
            )
            db.session.add(delivery)
            db.session.commit()
            flash(f"Dispatch {delivery.order_number} initialized", "success")
            return redirect(url_for("deliveries_bp.deliveries"))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Add Delivery Error: {e}")
            flash(f"Error: {str(e)}", "danger")

    customers = Customer.query.filter_by(org_id=current_user.org_id).all()
    drivers = User.query.filter_by(org_id=current_user.org_id, role="driver", is_active=True).all()
    branches = Branch.query.filter_by(org_id=current_user.org_id).all()

    return render_template("pages/add_delivery.html", 
                           customers=customers, 
                           drivers=drivers, 
                           branches=branches, 
                           usage_data=usage)

# ===================== PILOT & CLIENT VIEWS =====================

@deliveries_bp.route("/drive/<token>")
def driver_page(token):
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    if delivery.status == "Completed":
        return make_response("Access Expired: This delivery session has ended.", 410)
    return render_template("pages/driver_push.html", delivery=delivery)

@deliveries_bp.route("/track/<token>")
def track_page(token):
    """Public Client Route - Industry Standard Professional View."""
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    
    if delivery.status == "Completed":
        return render_template("pages/public_delivery_summary.html",
                               delivery=delivery,
                               org=delivery.organization)
    
    rem_km, eta, prog = get_live_metrics(delivery)
    return render_template("pages/public_truck.html",
                           delivery=delivery,
                           remaining_km=rem_km,
                           eta_mins=eta,
                           progress=prog,
                           org=delivery.organization)

# ===================== TELEMETRY & API ENDPOINTS =====================

@deliveries_bp.route("/track/api/<token>")
def public_track_api(token):
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    
    if delivery.status == "Completed":
        return jsonify({"status": "Completed", "lat": None, "lng": None}), 200
        
    rem_km, eta, prog = get_live_metrics(delivery)
    return jsonify({
        "lat": delivery.latitude,
        "lng": delivery.longitude,
        "dest_lat": delivery.dest_lat,
        "dest_lng": delivery.dest_lng,
        "status": delivery.status,
        "remaining_km": rem_km,
        "eta_mins": eta,
        "progress": prog,
        "order_number": delivery.order_number,
        "driver_name": delivery.driver.username if delivery.driver else "Pilot",
        "recipient_info": delivery.pickup_location
    }), 200

@deliveries_bp.route("/api/driver/update/<token>", methods=['POST'])
def driver_update_api(token):
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    if delivery.status == "Completed":
        return jsonify({"status": "error", "message": "Expired"}), 410

    data = request.get_json()
    try:
        delivery.latitude = data.get('lat')
        delivery.longitude = data.get('lng')
        delivery.battery_level = data.get('battery')
        delivery.status = "In Transit"
        delivery.last_updated = datetime.now(timezone.utc)
        db.session.commit()
        return jsonify({"status": "success"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 400

@deliveries_bp.route("/api/driver/complete/<token>", methods=['POST'])
def driver_complete_api(token):
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    data = request.get_json()
    
    if data.get('signature'):
        delivery.signature = data.get('signature')

    delivery.status = "Completed"
    delivery.last_updated = datetime.now(timezone.utc)
    db.session.commit()
    
    return jsonify({
        "status": "success",
        "redirect_url": url_for('deliveries_bp.track_page', token=token)
    }), 200

# ===================== ADMIN & MANAGEMENT CONTROLS =====================

@deliveries_bp.route("/assign/<int:delivery_id>/<int:driver_id>", methods=["POST"])
@login_required
@subscription_required
def assign_pilot(delivery_id, driver_id):
    if current_user.role == "driver":
        abort(403)

    delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
    # Validate driver is active and belongs to the same org
    driver = User.query.filter_by(id=driver_id, org_id=current_user.org_id, role="driver", is_active=True).first_or_404()

    delivery.driver_id = driver.id
    delivery.status = "Assigned"
    db.session.commit()
    return jsonify({"status": "success", "message": f"Pilot {driver.username} assigned"}), 200

@deliveries_bp.route("/api/update-phone", methods=['POST'])
@login_required
@subscription_required
def update_phone_api():
    if current_user.role == "driver":
        abort(403)
        
    data = request.get_json()
    try:
        if data.get('type') == 'driver':
            target = User.query.filter_by(id=data.get('id'), org_id=current_user.org_id).first_or_404()
            target.phone_number = data.get('phone')
        else:
            target = Customer.query.filter_by(id=data.get('id'), org_id=current_user.org_id).first_or_404()
            target.phone = data.get('phone')
            
        db.session.commit()
        return jsonify({"status": "success"}), 200
    except Exception:
        db.session.rollback()
        return jsonify({"status": "error"}), 400

@deliveries_bp.route("/regenerate_token/<int:delivery_id>", methods=["POST"])
@login_required
@subscription_required
def regenerate_token(delivery_id):
    if current_user.role == "driver":
        abort(403)
    delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
    delivery.tracking_token = generate_secure_token()
    db.session.commit()
    return jsonify({"status": "success", "token": delivery.tracking_token}), 200

@deliveries_bp.route("/terminate/<int:delivery_id>", methods=["POST"])
@login_required
@subscription_required
def terminate_tracking(delivery_id):
    if current_user.role == "driver":
        abort(403)
    delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
    delivery.status = "Completed"
    db.session.commit()
    return jsonify({"status": "success"})

@deliveries_bp.route("/delete/<int:delivery_id>", methods=["POST"])
@login_required
@subscription_required
def delete_delivery(delivery_id):
    if current_user.role == "driver":
        abort(403)
    delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
    db.session.delete(delivery)
    db.session.commit()
    flash(f"Record removed.", "success")
    return redirect(url_for('deliveries_bp.history'))

@deliveries_bp.route("/history")
@login_required
@subscription_required
def history():
    if current_user.role == "driver":
        abort(403)
    records = Delivery.query.filter_by(org_id=current_user.org_id, status="Completed")\
        .order_by(Delivery.created_at.desc()).all()
    return render_template("pages/history.html", deliveries=records)

@deliveries_bp.route("/pdf/<int:delivery_id>")
@login_required
@subscription_required
def export_delivery_pdf(delivery_id):
    if current_user.role == "driver":
        abort(403)
    try:
        from xhtml2pdf import pisa
        delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
        html = render_template("pages/pdf_reciept.html", delivery=delivery)
        result = BytesIO()
        pisa.pisaDocument(BytesIO(html.encode("UTF-8")), result)
        response = make_response(result.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'inline; filename=delivery_{delivery.order_number}.pdf'
        return response
    except Exception as e:
        current_app.logger.error(f"PDF Gen Error: {e}")
        flash("Error generating PDF receipt.", "danger")
        return redirect(url_for('deliveries_bp.history'))
