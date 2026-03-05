import os
import redis
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

class Config:
    # --- 1. Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # --- 2. Database (Handling Render's 'postgres://' quirk) ---
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    if SQLALCHEMY_DATABASE_URI and SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace("postgres://", "postgresql://", 1)
    
    # Fallback to SQLite only if no DB URL is provided
    if not SQLALCHEMY_DATABASE_URI:
        SQLALCHEMY_DATABASE_URI = 'sqlite:///quikflo_v3.db'
        
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- 3. Professional Email (Brevo API) ---
    # We move away from MAIL_SERVER/SMTP because Render blocks those ports
    BREVO_API_KEY = os.environ.get('BREVO_API_KEY')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'habibuarmayau@gmail.com')

    # --- 4. Paystack Configuration ---
    PAYSTACK_PUBLIC_KEY = os.environ.get('PAYSTACK_PUBLIC_KEY', 'pk_test_your_public_key')
    PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', 'sk_test_your_secret_key')

    # --- 5. Session Management & Redis Optimization ---
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_USE_SIGNER = True

    # Cookie Security Settings
    SESSION_COOKIE_SECURE = os.environ.get('FLASK_ENV') == 'production'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    @staticmethod
    def init_session(app_config):
        """
        Connects to Redis for session storage.
        Falls back to filesystem if Redis is unavailable.
        """
        try:
            if app_config.REDIS_URL:
                client = redis.from_url(app_config.REDIS_URL, socket_timeout=2)
                client.ping()
                app_config.SESSION_TYPE = 'redis'
                app_config.SESSION_REDIS = client
            else:
                raise ValueError("No Redis URL")
        except (redis.ConnectionError, redis.TimeoutError, ValueError):
            app_config.SESSION_TYPE = 'filesystem'
            app_config.SESSION_REDIS = None

# Initialize session logic
Config.init_session(Config)
