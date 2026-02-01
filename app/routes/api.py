from flask import Blueprint, request, jsonify, session
from flask_login import current_user
from app.models import db, Invoice, Customer, Milestone, User
from datetime import datetime, timezone
from sqlalchemy.exc import InterfaceError, OperationalError

api_bp = Blueprint('api_bp', __name__)

@api_bp.route('/api/sync', methods=['POST'])
def sync_offline_data():
    # 1. AUTHENTICATION CHECK (Resilient to DB failure)
    # If current_user is None because of DB outage, check session for user_id
    user_id = session.get('_user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "message": "No data provided"}), 400

    counts = {"invoices": 0, "customers": 0}

    try:
        # Re-verify user and org safely
        user = User.query.get(int(user_id))
        if not user or not user.org_id:
            return jsonify({"status": "error", "message": "No organization linked"}), 400
        
        org_id = user.org_id

        # 1. Sync Customers First
        for cust_data in data.get('customers', []):
            if not cust_data.get('phone'): continue
            
            exists = Customer.query.filter_by(
                phone=cust_data.get('phone'), 
                org_id=org_id
            ).first()

            if not exists:
                new_cust = Customer(
                    name=cust_data.get('name'),
                    phone=cust_data.get('phone'),
                    email=cust_data.get('email'),
                    address=cust_data.get('address'),
                    org_id=org_id
                )
                db.session.add(new_cust)
                counts["customers"] += 1
        
        db.session.flush() 

        # 2. Sync Invoices
        for inv_data in data.get('invoices', []):
            ref = inv_data.get('reference')
            if not ref: continue

            exists = Invoice.query.filter_by(
                reference=ref, 
                org_id=org_id
            ).first()

            if not exists:
                cust_id = inv_data.get('customer_id')
                # If local UI didn't have an ID, look up by phone
                if not cust_id and inv_data.get('customer_phone'):
                    c = Customer.query.filter_by(phone=inv_data['customer_phone'], org_id=org_id).first()
                    if c: cust_id = c.id

                new_inv = Invoice(
                    reference=ref,
                    customer_id=cust_id,
                    total_amount=inv_data.get('total_amount', 0),
                    status=inv_data.get('status', 'Paid'),
                    date=datetime.fromisoformat(inv_data.get('timestamp').replace('Z', '+00:00')) 
                         if inv_data.get('timestamp') else datetime.now(timezone.utc),
                    org_id=org_id,
                    synced=True
                )
                db.session.add(new_inv)
                counts["invoices"] += 1

        # 3. Finalize
        if counts["invoices"] > 0 or counts["customers"] > 0:
            db.session.add(Milestone(
                event_title=f"OFFLINE SYNC: {counts['invoices']} Invoices, {counts['customers']} Customers",
                user_id=user.id,
                timestamp=datetime.now(timezone.utc)
            ))
            db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Data integrated successfully",
            "counts": counts
        }), 200

    except (InterfaceError, OperationalError):
        # Database is currently unreachable - Tell the Service Worker to try again later
        return jsonify({"status": "error", "message": "Cloud database unreachable. Retrying later."}), 503
    except Exception as e:
        db.session.rollback()
        print(f"Sync Error: {str(e)}")
        return jsonify({"status": "error", "message": "Synchronization failed"}), 500
