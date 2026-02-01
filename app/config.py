import os
import ssl
from datetime import timedelta
from dotenv import load_dotenv

# Load local .env file
load_dotenv()

class Config:
    # --- Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # FIX: Sync CSRF token life with session life
    WTF_CSRF_TIME_LIMIT = None
    # FIX: Prevent token invalidation due to IP shifts in Termux/Mobile
    WTF_CSRF_SSL_STRICT = False
    
    # --- FLASK-LOGIN SECURITY FIX ---
    # This prevents logout when switching from Offline -> Online (IP Change)
    SESSION_PROTECTION = None 
    REMEMBER_COOKIE_DURATION = timedelta(days=30)
    REMEMBER_COOKIE_REFRESH_EACH_REQUEST = True

    # --- Database (Aiven / Postgres) ---
    db_url = os.environ.get('DATABASE_URL')

    if not db_url:
        db_url = 'sqlite:///quikflo.db'
    elif db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    if "postgresql://" in db_url and "+" not in db_url.split("://")[0]:
        db_url = db_url.replace("postgresql://", "postgresql+pg8000://", 1)

    SQLALCHEMY_DATABASE_URI = db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- DATABASE ENGINE OPTIMIZATIONS (Fixes Broken Pipe/Network Error) ---
    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE

    

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_size": 5,           # Lower pool size is more stable for mobile/Termux
        "max_overflow": 10,
        "pool_timeout": 30,
        "pool_recycle": 60,       # CRITICAL: Recycle connections every 60s to prevent stale sockets
        "pool_pre_ping": True,    # CRITICAL: Test connection before every request to catch Broken Pipes
        "connect_args": {
            "ssl_context": ssl_context,
            "timeout": 10         # Prevent long hangs during network handovers
        }
    }

    # --- Cloudinary & Email ---
    CLOUDINARY_URL = os.environ.get('CLOUDINARY_URL')
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', MAIL_USERNAME)

    # --- Session Management (PWA / Offline-First) ---
    SESSION_TYPE = 'filesystem'
    SESSION_FILE_DIR = os.path.join(os.getcwd(), 'flask_session')
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_USE_SIGNER = True

    # --- Mobile/Termux Friendly Cookie Settings ---
    SESSION_COOKIE_NAME = 'quikflo_session'
    SESSION_COOKIE_SECURE = False  # Set to True only if using full HTTPS
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_PATH = '/'
