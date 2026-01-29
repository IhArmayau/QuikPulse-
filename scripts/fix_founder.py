from app import create_app
from app.extensions import db
from sqlalchemy import text
from datetime import datetime

app = create_app()
with app.app_context():
    # Set expiration to the year 2099 and plan to Premium
    db.session.execute(text("""
        UPDATE user 
        SET role='founder', 
            is_founder=1, 
            plan_name='Premium',
            subscription_end='2099-12-31 23:59:59'
        WHERE username='founder'
    """))
    db.session.commit()
    print("Permanent access anchor set in database.")
