import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # --- Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')
    
    # --- Database ---
    # Handle Render's 'postgres://' vs SQLAlchemy's 'postgresql://' requirement
    db_url = os.environ.get('DATABASE_URL', 'sqlite:///quikflo.db')
    if db_url and db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    
    SQLALCHEMY_DATABASE_URI = db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Email Settings (SMTP) ---
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    
    # These now match the updated .env keys
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    
    # Default sender formatting
    MAIL_DEFAULT_SENDER = (
        'QuikFlo HQ', 
        os.environ.get('MAIL_DEFAULT_SENDER', os.environ.get('MAIL_USERNAME'))
    )

    # --- Session/Redis ---
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
