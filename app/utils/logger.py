from app.models import db, ActivityLog
from flask_login import current_user
from flask import request
from datetime import datetime, timezone

def log_activity(action, target=None):
    """
    Records an event in the ActivityLog.
    Example: log_activity("Access Revoked", target="Staff: Musa")
    """
    try:
        # Extract IDs safely. 
        # If it's a login event, current_user might not be fully loaded yet, 
        # so we use getattr to prevent crashes.
        org_id = getattr(current_user, 'org_id', None)
        user_id = getattr(current_user, 'id', None)

        if org_id:
            new_log = ActivityLog(
                org_id=org_id,
                user_id=user_id,
                action=action,
                target=target,
                ip_address=request.remote_addr,
                created_at=datetime.now(timezone.utc)
            )
            db.session.add(new_log)
            db.session.commit()
    except Exception as e:
        db.session.rollback()
        # Non-blocking error: we don't want a logging failure to break the main app
        print(f"SYSTEM LOGGING ERROR: {e}")
