import hmac
import hashlib
import os
from flask import Blueprint, request, jsonify, current_app
from app.models import db, Organization
from app.utils.plan_mapper import get_limits_for_plan

webhook_bp = Blueprint("webhook_bp", __name__)

@webhook_bp.route("/paystack", methods=["POST"])
def paystack_webhook():
    secret = os.getenv('PAYSTACK_SECRET_KEY')
    payload = request.get_data()
    signature = request.headers.get('x-paystack-signature')

    if not signature or not secret:
        return jsonify({"status": "error"}), 400

    hash_check = hmac.new(secret.encode('utf-8'), payload, hashlib.sha512).hexdigest()
    
    if hash_check != signature:
        return jsonify({"status": "error"}), 400

    data = request.get_json()
    event = data.get('event')
    
    # Handle successful charges and subscription creation
    if event in ['charge.success', 'subscription.create']:
        event_data = data['data']
        # Paystack returns plan object if it's a subscription
        plan_code = event_data.get('plan', {}).get('plan_code')
        email = event_data['customer']['email']
        
        handle_upgrade(email, plan_code)

    return jsonify({"status": "success"}), 200

def handle_upgrade(email, plan_code):
    """Maps the Paystack plan to the Org limits and saves to DB."""
    org = Organization.query.filter_by(billing_email=email).first()
    if not org:
        # Fallback: check by owner email if billing_email isn't set
        from app.models import User
        user = User.query.filter_by(email=email).first()
        org = user.organization if user else None

    if org:
        limits = get_limits_for_plan(plan_code)
        
        # Update Org Model (Ensure your Organization model has these fields)
        org.subscription_plan = plan_code
        org.max_products = limits['max_products']
        org.max_branches = limits['max_branches']
        org.max_staff = limits['max_staff']
        org.has_branding_access = limits['branding']
        org.subscription_status = 'active'
        
        db.session.commit()
        current_app.logger.info(f"SUCCESS: {org.name} upgraded to {limits['name']}")
