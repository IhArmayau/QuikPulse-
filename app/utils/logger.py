from app.extensions import db
from app.models import ActivityLog
from flask import request
from flask_login import current_user

def log_activity(action, target=None, org_id=None):
    try:
        # Detect org_id from current user if not passed
        if not org_id and current_user.is_authenticated:
            org_id = getattr(current_user, 'org_id', None)
            
        log = ActivityLog(
            org_id=org_id,
            user_id=current_user.id if current_user.is_authenticated else None,
            action=action,
            target=target,
            ip_address=request.remote_addr
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"Logging failed: {e}")
