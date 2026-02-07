import os
import redis
from dotenv import load_dotenv
from datetime import timedelta

load_dotenv()

class Config:
    # --- Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # --- Database ---
    # Changed to quikflo_v2.db to force a fresh schema sync on Render Free Tier
    db_url = os.environ.get('DATABASE_URL', 'sqlite:///quikflo_v2.db')
    
    # Handle Render's 'postgres://' vs SQLAlchemy's 'postgresql://' requirement
    if db_url and db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_DATABASE_URI = db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Email Settings (SMTP) ---
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')

    # Default sender formatting
    MAIL_DEFAULT_SENDER = (
        'QuikFlo HQ',
        os.environ.get('MAIL_DEFAULT_SENDER', os.environ.get('MAIL_USERNAME'))
    )

    # --- Session Management (Optimized for Render Redis) ---
    # We use Redis for persistent, fast session storage
    SESSION_TYPE = 'redis'

    # This checks for REDIS_URL from Render, falls back to local for Termux
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
    
    # Connection error handling for Redis to prevent boot crashes
    try:
        SESSION_REDIS = redis.from_url(REDIS_URL)
    except Exception:
        SESSION_REDIS = None

    # Crucial for Offline/PWA: Keep the user logged in even if they close the app
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)

    # Security: Ensure cookies are handled correctly
    SESSION_COOKIE_SECURE = True  # Required for HTTPS on Render
    SESSION_COOKIE_HTTPONLY = True
    SESSION_USE_SIGNER = True
