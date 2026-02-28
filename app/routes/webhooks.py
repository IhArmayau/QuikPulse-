import hmac
import hashlib
import os
from flask import Blueprint, request, jsonify, current_app
from app.models import db, Organization
from app.utils.plan_mapper import get_limits_for_plan

webhook_bp = Blueprint("webhook_bp", __name__)

@webhook_bp.route("/paystack", methods=["POST"])
def paystack_webhook():
    # Use current_app.config for consistent access to secrets
    secret = current_app.config.get('PAYSTACK_SECRET_KEY')
    payload = request.get_data()
    signature = request.headers.get('x-paystack-signature')

    if not signature or not secret:
        current_app.logger.warning("Webhook received without signature or secret.")
        return jsonify({"status": "error", "message": "Missing security context"}), 400

    # Secure verification using HMAC-SHA512 (Standard for Paystack)
    hash_check = hmac.new(secret.encode('utf-8'), payload, hashlib.sha512).hexdigest()

    if not hmac.compare_digest(hash_check, signature):
        current_app.logger.error("🚫 INVALID WEBHOOK SIGNATURE RECEIVED")
        return jsonify({"status": "error", "message": "Invalid signature"}), 400

    data = request.get_json()
    event = data.get('event')
    event_data = data.get('data', {})

    # Extract metadata (this is where we pass org_id from the frontend)
    metadata = event_data.get('metadata', {})
    org_id = metadata.get('org_id')
    plan_id = metadata.get('plan_id') or event_data.get('plan', {}).get('plan_code')
    email = event_data.get('customer', {}).get('email')

    # Handle successful charges and subscription events
    if event in ['charge.success', 'subscription.create']:
        handle_upgrade(email, plan_id, org_id)
        
    elif event == 'subscription.not_renewed':
        handle_expiry(email, org_id)

    return jsonify({"status": "success"}), 200

def handle_upgrade(email, plan_id, org_id=None):
    """Maps the Paystack transaction to the Org limits and saves to DB."""
    # 1. Primary Lookup: Try using the Org ID passed in metadata
    org = None
    if org_id:
        org = Organization.query.get(org_id)

    # 2. Fallback Lookup: Use Billing Email if Org ID is missing
    if not org:
        org = Organization.query.filter_by(billing_email=email).first()

    # 3. Last Resort: Check User Email
    if not org:
        from app.models import User
        user = User.query.filter_by(email=email).first()
        org = user.organization if user else None

    if org:
        try:
            # Uses your existing utility to map Paystack plan to system limits
            limits = get_limits_for_plan(plan_id)

            # Update Organization state
            org.subscription_plan = str(plan_id)
            org.max_products = limits.get('max_products', 10)
            org.max_branches = limits.get('max_branches', 1)
            org.max_staff = limits.get('max_staff', 2)
            org.has_branding_access = limits.get('branding', False)
            org.subscription_status = 'active'
            
            # Store the billing email for future renewals
            org.billing_email = email 

            db.session.commit()
            current_app.logger.info(f"✅ WEBHOOK SUCCESS: {org.name} upgraded via {email}")
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"❌ WEBHOOK ERROR: Failed to upgrade {email}: {str(e)}")
    else:
        current_app.logger.error(f"⚠️ WEBHOOK ERROR: No Organization found for email {email} or ID {org_id}")

def handle_expiry(email, org_id=None):
    """Gracefully handles subscription expiration."""
    org = None
    if org_id:
        org = Organization.query.get(org_id)
    
    if not org:
        org = Organization.query.filter_by(billing_email=email).first()
        
    if org:
        org.subscription_status = 'expired'
        db.session.commit()
        current_app.logger.info(f"🚨 WEBHOOK: {org.name} subscription marked as expired.")
