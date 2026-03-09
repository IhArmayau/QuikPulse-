from flask import Blueprint, request, jsonify, session, current_app
from flask_login import current_user
from app.models import db, Invoice, Customer, Milestone, User
from datetime import datetime, timezone
from sqlalchemy.exc import InterfaceError, OperationalError

api_bp = Blueprint('api_bp', __name__)

@api_bp.route('/api/sync', methods=['POST'])
def sync_offline_data():
    """
    High-availability sync endpoint for Dexie.js offline data.
    Designed to survive temporary database outages and prevent duplicate entries.
    """
    # 1. AUTHENTICATION CHECK (Resilient to DB session drops)
    user_id = session.get('_user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "message": "No data packet provided"}), 400

    counts = {"invoices": 0, "customers": 0}

    try:
        # Re-verify user and organization context safely
        user = User.query.get(int(user_id))
        if not user or not user.org_id:
            return jsonify({"status": "error", "message": "No organization linked to operator"}), 400

        org_id = user.org_id

        # 1. Sync Customers First (Ensures Foreign Key integrity for Invoices)
        for cust_data in data.get('customers', []):
            phone = cust_data.get('phone')
            if not phone:
                continue

            # Idempotency check: Don't recreate existing customers
            exists = Customer.query.filter_by(
                phone=phone,
                org_id=org_id
            ).first()

            if not exists:
                new_cust = Customer(
                    name=cust_data.get('name'),
                    phone=phone,
                    email=cust_data.get('email'),
                    address=cust_data.get('address'),
                    org_id=org_id
                )
                db.session.add(new_cust)
                counts["customers"] += 1
        
        # Flush to get Customer IDs for the Invoice loop
        db.session.flush()

        # 2. Sync Invoices
        for inv_data in data.get('invoices', []):
            ref = inv_data.get('reference')
            if not ref:
                continue

            # Idempotency check: Prevent duplicate sales records
            exists = Invoice.query.filter_by(
                reference=ref,
                org_id=org_id
            ).first()

            if not exists:
                cust_id = inv_data.get('customer_id')
                
                # If local UI didn't have an ID (new customer), look up by phone
                if not cust_id and inv_data.get('customer_phone'):
                    c = Customer.query.filter_by(
                        phone=inv_data['customer_phone'], 
                        org_id=org_id
                    ).first()
                    if c:
                        cust_id = c.id

                # Handle ISO timestamp conversion from JS Date.toISOString()
                ts_str = inv_data.get('timestamp')
                if ts_str:
                    # Replace Z with +00:00 for fromisoformat compatibility
                    dt = datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
                else:
                    dt = datetime.now(timezone.utc)

                new_inv = Invoice(
                    reference=ref,
                    customer_id=cust_id,
                    total_amount=inv_data.get('total_amount', 0),
                    status=inv_data.get('status', 'Paid'),
                    date=dt,
                    org_id=org_id,
                    synced=True
                )
                db.session.add(new_inv)
                counts["invoices"] += 1

        # 3. Finalize and Log Sync Event
        if counts["invoices"] > 0 or counts["customers"] > 0:
            sync_msg = f"OFFLINE SYNC: {counts['invoices']} Invoices, {counts['customers']} Customers"
            db.session.add(Milestone(
                event_title=sync_msg,
                user_id=user.id,
                timestamp=datetime.now(timezone.utc)
            ))
            db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Data integrated successfully",
            "counts": counts
        }), 200

    except (InterfaceError, OperationalError) as db_err:
        # DB is unreachable (e.g., Render/Aiven connection pool full or timeout)
        # Tell the PWA Service Worker to keep data in Dexie and retry
        current_app.logger.error(f"Sync DB Connection Error: {db_err}")
        return jsonify({
            "status": "error", 
            "message": "Cloud database unreachable. Retrying later."
        }), 503

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Critical Sync Failure: {str(e)}")
        return jsonify({
            "status": "error", 
            "message": f"Synchronization failed: {str(e)}"
        }), 500
