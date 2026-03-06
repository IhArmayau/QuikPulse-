import hmac
import hashlib
import os
from datetime import datetime, timedelta, timezone
from flask import Blueprint, request, jsonify, current_app
from app.models import db, Organization, User, Plan
from app.utils.plan_mapper import get_limits_for_plan

webhook_bp = Blueprint("webhook_bp", __name__)

@webhook_bp.route("/paystack", methods=["POST"])
def paystack_webhook():
    secret = current_app.config.get('PAYSTACK_SECRET_KEY')
    payload = request.get_data()
    signature = request.headers.get('x-paystack-signature')

    if not signature or not secret:
        current_app.logger.warning("Webhook received without signature or secret.")
        return jsonify({"status": "error", "message": "Missing security context"}), 400

    hash_check = hmac.new(secret.encode('utf-8'), payload, hashlib.sha512).hexdigest()
    
    if not hmac.compare_digest(hash_check, signature):
        current_app.logger.error("🚫 INVALID WEBHOOK SIGNATURE RECEIVED")
        return jsonify({"status": "error", "message": "Invalid signature"}), 400

    data = request.get_json()
    event = data.get('event')
    event_data = data.get('data', {})

    metadata = event_data.get('metadata', {})
    org_id = metadata.get('org_id')
    # Metadata plan_id is safer than Paystack's plan_code for your internal DB IDs
    plan_id = metadata.get('plan_id') 
    email = event_data.get('customer', {}).get('email')

    if event in ['charge.success', 'subscription.create']:
        handle_upgrade(email, plan_id, org_id)
    elif event == 'subscription.not_renewed':
        handle_expiry(email, org_id)

    return jsonify({"status": "success"}), 200

def handle_upgrade(email, plan_id, org_id=None):
    """Updates both Organization limits AND User subscription status."""
    org = None
    if org_id:
        org = Organization.query.get(org_id)

    if not org:
        org = Organization.query.filter_by(billing_email=email).first()

    if not org:
        user_lookup = User.query.filter_by(email=email).first()
        org = user_lookup.organization if user_lookup else None

    if org:
        try:
            # 1. Update Organization Limits
            limits = get_limits_for_plan(plan_id)
            org.subscription_plan = str(plan_id)
            org.max_products = limits.get('max_products', 10)
            org.max_branches = limits.get('max_branches', 1)
            org.max_staff = limits.get('max_staff', 2)
            org.has_branding_access = limits.get('branding', False)
            org.subscription_status = 'active'
            org.billing_email = email

            # 2. Update User Subscription (Crucial for Dashboard check_subscription)
            # Find the admin/owner of this organization
            user = User.query.filter_by(org_id=org.id).filter(
                (User.role.ilike('admin')) | (User.role.ilike('founder'))
            ).first()
            
            # Fallback if roles aren't strictly 'admin'
            if not user:
                user = User.query.filter_by(email=email).first()

            if user:
                # Use your existing logic: 30 days extension
                # If plan_id from metadata is your DB primary key:
                plan = Plan.query.get(plan_id)
                if plan:
                    user.plan_id = plan.id
                    # Professional Conversion: Add 30 days to now
                    user.subscription_end = datetime.now(timezone.utc) + timedelta(days=30)
                    current_app.logger.info(f"Updated User {user.email} to Plan {plan.name}")

            db.session.commit()
            current_app.logger.info(f"✅ WEBHOOK SUCCESS: {org.name} fully upgraded.")
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"❌ WEBHOOK ERROR: {str(e)}")
    else:
        current_app.logger.error(f"⚠️ WEBHOOK ERROR: No Org found for {email}")

def handle_expiry(email, org_id=None):
    org = None
    if org_id:
        org = Organization.query.get(org_id)
    if not org:
        org = Organization.query.filter_by(billing_email=email).first()

    if org:
        org.subscription_status = 'expired'
        # Also expire the user's end date to be safe
        user = User.query.filter_by(org_id=org.id).first()
        if user:
            user.subscription_end = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()
        current_app.logger.info(f"🚨 WEBHOOK: {org.name} expired.")
