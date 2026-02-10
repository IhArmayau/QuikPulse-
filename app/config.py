import os
import redis
from dotenv import load_dotenv
from datetime import timedelta

load_dotenv()

class Config:
    # --- Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # --- Database ---
    # Using v3 to ensure Render builds the absolute latest schema
    db_url = os.environ.get('DATABASE_URL', 'sqlite:///quikflo_v3.db')
    if db_url and db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_DATABASE_URI = db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Email Settings ---
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = ('QuikFlo HQ', os.environ.get('MAIL_USERNAME'))

    # --- Session Management (Render Free Tier Optimization) ---
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
    try:
        redis_client = redis.from_url(REDIS_URL, socket_timeout=2)
        redis_client.ping()
        SESSION_TYPE = 'redis'
        SESSION_REDIS = redis_client
    except Exception:
        SESSION_TYPE = 'filesystem'
        SESSION_REDIS = None
        
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    
    # FIX FOR LOGIN LOOP:
    SESSION_COOKIE_SECURE = False  # Change to False to fix the 200/Login loop
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax' # Helps with cross-site cookie issues
    SESSION_USE_SIGNER = True
