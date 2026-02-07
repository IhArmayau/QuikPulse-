from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail

# The expire_on_commit=False prevents SQLAlchemy from "emptying" 
# your objects (like Menu or Invoice) after a database save.
db = SQLAlchemy(session_options={"expire_on_commit": False})

login_manager = LoginManager()
mail = Mail()

# Note: user_loader is handled in app.py to avoid circular imports
