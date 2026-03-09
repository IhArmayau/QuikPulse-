import os
import math
import base64
from io import BytesIO
from datetime import datetime, timezone
from pathlib import Path
from flask import session, Blueprint, render_template, jsonify, request, send_file, current_app, url_for
from flask_login import login_required, current_user
from app.models import Delivery, db
from fpdf import FPDF

# Import the subscription decorator
from app.decorators import subscription_required

tracking_bp = Blueprint("tracking_bp", __name__, url_prefix="/tracking")

# --- PDF Receipt Generator ---
class ReceiptPDF(FPDF):
    def __init__(self, org_name="QuikFlo Business"):
        super().__init__()
        self.org_name = org_name

    def header(self):
        # Professional Heading with Indigo Accent
        self.set_font("helvetica", "B", 20)
        self.set_text_color(30, 41, 59)
        self.cell(0, 15, self.org_name, ln=True, align="L")
        self.set_draw_color(79, 70, 229)
        self.line(10, 26, 200, 26)
        self.ln(10)

def generate_fpdf_receipt(delivery):
    org_name = delivery.organization.name if delivery.organization else "QuikFlo Business"
    pdf = ReceiptPDF(org_name=org_name)
    pdf.add_page()

    pdf.set_font("helvetica", "B", 14)
    pdf.cell(0, 10, "OFFICIAL DELIVERY RECEIPT", ln=True)

    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 7, f"Order Reference: #{delivery.order_number}", ln=True)

    cust_name = delivery.customer.name if delivery.customer else "Valued Client"
    pdf.cell(0, 7, f"Client: {cust_name}", ln=True)

    # Use getattr to safely check for timestamps
    dt = getattr(delivery, 'last_updated', None) or getattr(delivery, 'date', None) or datetime.now()
    completion_date = dt.strftime('%B %d, %Y')
    pdf.cell(0, 7, f"Completion Date: {completion_date}", ln=True)
    pdf.ln(10)

    # Signature Handling
    sig_filename = f"sig_{delivery.order_number}.png"
    sig_path = Path(current_app.root_path) / "static" / "uploads" / "signatures" / sig_filename

    if sig_path.exists():
        pdf.set_font("helvetica", "B", 12)
        pdf.cell(0, 10, "Recipient Acknowledgment:", ln=True)
        # Ensure image is placed safely on the PDF
        pdf.image(str(sig_path), x=15, w=80)

    # Return as bytes for BytesIO
    return pdf.output(dest='S')

# --- Geospatial Logic ---
def calculate_haversine(lat1, lon1, lat2, lon2):
    """Calculates distance between two points in Kilometers."""
    if None in [lat1, lon1, lat2, lon2]:
        return 0.0
    R = 6371
    try:
        lat1, lon1, lat2, lon2 = map(float, [lat1, lon1, lat2, lon2])
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        a = math.sin(dphi/2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda/2)**2
        return round(R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a)), 2)
    except (ValueError, TypeError):
        return 0.0

# --- Routes ---

@tracking_bp.route("/live-grid")
@login_required
@subscription_required
def tracking():
    """Admin/Founder view for the entire fleet grid."""
    return render_template("pages/tracking.html")

@tracking_bp.route("/api/fleet/data")
@login_required
@subscription_required
def delivery_data():
    """API providing real-time fleet coordinates for the Leaflet/Google Maps grid."""
    deliveries = Delivery.query.filter_by(org_id=current_user.org_id)\
        .filter(Delivery.status != "Completed").all()

    fleet_data = []
    for d in deliveries:
        km = calculate_haversine(d.latitude, d.longitude, d.dest_lat, d.dest_lng)
        fleet_data.append({
            "id": d.id,
            "order_number": d.order_number,
            "latitude": float(d.latitude or 12.0022),
            "longitude": float(d.longitude or 8.5920),
            "dest_lat": float(d.dest_lat or 12.0022),
            "dest_lng": float(d.dest_lng or 8.5920),
            "status": d.status,
            "battery": d.battery_level if d.battery_level is not None else 100,
            "km_remaining": km,
            "pilot_name": d.driver.username if d.driver else "Unassigned"
        })
    return jsonify(fleet_data)

@tracking_bp.route("/track/<token>")
def public_track(token):
    """Public tracking page for customers."""
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    if delivery.status == "Completed":
        return render_template("pages/tracking_success.html", delivery=delivery)

    km_left = calculate_haversine(delivery.latitude, delivery.longitude, delivery.dest_lat, delivery.dest_lng)
    return render_template("pages/public_truck.html", delivery=delivery, km_left=km_left)

@tracking_bp.route("/api/driver/update/<token>", methods=['POST'])
def driver_update_api(token):
    """Endpoint for mobile driver app to push telemetry."""
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    data = request.json
    try:
        delivery.latitude = float(data['lat'])
        delivery.longitude = float(data['lng'])
        delivery.battery_level = int(data.get('battery', delivery.battery_level or 100))
        
        dist = calculate_haversine(delivery.latitude, delivery.longitude, delivery.dest_lat, delivery.dest_lng)
        
        # Geofencing: Auto-update status when close to destination (250 meters)
        if dist <= 0.25:
            delivery.status = "Arrived"
        elif delivery.status in ["Assigned", "Pending"]:
            delivery.status = "In Transit"

        db.session.commit()
        return jsonify({"status": "success", "dist": dist})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Telemetry Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

@tracking_bp.route("/api/driver/complete/<token>", methods=['POST'])
def complete_delivery(token):
    """Handles final delivery completion and signature storage."""
    delivery = Delivery.query.filter_by(tracking_token=token).first_or_404()
    data = request.json
    try:
        if 'signature' in data and "," in data['signature']:
            # Decode base64 signature image
            img_data = data['signature'].split(",")[1]
            filename = f"sig_{delivery.order_number}.png"
            upload_dir = Path(current_app.root_path) / "static" / "uploads" / "signatures"
            
            upload_dir.mkdir(parents=True, exist_ok=True)
            with open(upload_dir / filename, "wb") as fh:
                fh.write(base64.b64decode(img_data))

        delivery.status = "Completed"
        delivery.last_updated = datetime.now(timezone.utc)
        db.session.commit()
        return jsonify({"status": "success", "redirect_url": url_for('tracking_bp.public_track', token=token)})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Completion Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@tracking_bp.route("/export/<int:delivery_id>")
@login_required
@subscription_required
def export_pdf(delivery_id):
    """Exports a professional PDF receipt for a completed delivery."""
    delivery = Delivery.query.filter_by(id=delivery_id, org_id=current_user.org_id).first_or_404()
    
    if delivery.status != "Completed":
        return "Receipt only available for completed deliveries.", 403

    try:
        pdf_bytes = generate_fpdf_receipt(delivery)
        return send_file(
            BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"QuikFlo_Receipt_{delivery.order_number}.pdf"
        )
    except Exception as e:
        current_app.logger.error(f"PDF Export Error: {e}")
        return "Failed to generate receipt.", 500
