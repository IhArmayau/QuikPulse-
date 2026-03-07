import hmac
import hashlib
from datetime import datetime, timedelta, timezone
from flask import Blueprint, request, jsonify, current_app
from app.models import db, Organization, User, Plan

# Import the logic from main to ensure identical behavior
from app.routes.main import calculate_subscription_extension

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
    plan_id = metadata.get('plan_id')
    user_id = metadata.get('user_id') 
    email = event_data.get('customer', {}).get('email')

    if event in ['charge.success', 'subscription.create']:
        handle_upgrade(email, plan_id, org_id, user_id)
    elif event == 'subscription.not_renewed' or event == 'subscription.disable':
        handle_expiry(email, org_id)

    return jsonify({"status": "success"}), 200

def handle_upgrade(email, plan_id, org_id=None, user_id=None):
    """Updates Organization AND User with shared Pro-Rata logic."""
    try:
        # 1. Resolve Plan and User first (needed for calculate_subscription_extension)
        plan = Plan.query.get(plan_id)
        if not plan:
            current_app.logger.error(f"❌ Webhook Error: Plan {plan_id} not found.")
            return

        user = None
        if user_id:
            user = User.query.get(user_id)
        
        # 2. Resolve Organization
        org = None
        if org_id:
            org = Organization.query.get(org_id)
        
        # Fallbacks for missing ID data
        if not user and not org:
            user = User.query.filter_by(email=email).first()
            if user:
                org = Organization.query.get(user.org_id)
        elif user and not org:
            org = Organization.query.get(user.org_id)
        elif org and not user:
            user = User.query.filter_by(org_id=org.id).filter(
                (User.role.ilike('admin')) | (User.role.ilike('founder'))
            ).first()

        if not org or not user:
            current_app.logger.error(f"⚠️ WEBHOOK ERROR: Could not map payment to Org/User for {email}")
            return

        # 3. Calculate New Expiry using central logic (Pro-Rata)
        new_expiry = calculate_subscription_extension(user, plan)

        # 4. Apply Updates
        org.plan_id = plan.id
        org.subscription_end = new_expiry
        org.subscription_status = 'active' # Explicitly set
        org.billing_email = email

        user.plan_id = plan.id
        user.subscription_end = new_expiry
        
        db.session.commit()
        current_app.logger.info(f"🚀 WEBHOOK PRO-RATA SUCCESS: {org.name} upgraded to {plan.name} until {new_expiry}")

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"❌ WEBHOOK DATABASE ERROR: {str(e)}")

def handle_expiry(email, org_id=None):
    """Marks the entire organization and its users as expired."""
    try:
        org = Organization.query.get(org_id) if org_id else Organization.query.filter_by(billing_email=email).first()
        if org:
            expiry_time = datetime.now(timezone.utc) - timedelta(seconds=1)
            org.subscription_end = expiry_time
            org.subscription_status = 'expired'
            
            users = User.query.filter_by(org_id=org.id).all()
            for u in users:
                u.subscription_end = expiry_time
            
            db.session.commit()
            current_app.logger.info(f"🚨 WEBHOOK: {org.name} and all associated users expired.")
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"❌ WEBHOOK EXPIRY ERROR: {str(e)}")
