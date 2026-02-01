# app/extensions.py
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.exc import SQLAlchemyError
from flask import current_app
import time

# Initialize extensions
db = SQLAlchemy()
login_manager = LoginManager()
mail = Mail()
csrf = CSRFProtect()

# --- Offline-safe user loader ---
_warn_cache = {}

@login_manager.user_loader
def load_user(user_id):
    # Import inside the function to prevent circular import with models.py
    from app.models import User, OfflineUser
    
    try:
        return User.query.get(int(user_id))
    except (SQLAlchemyError, Exception) as e:
        # Throttle warnings to prevent log bloating
        now = time.time()
        last_warn = _warn_cache.get("user_loader", 0)
        
        if now - last_warn > 5:  # 5 seconds throttle
            current_app.logger.warning(f"Database connectivity issue: {e}. Falling back to OfflineUser.")
            _warn_cache["user_loader"] = now
            
        return OfflineUser()
