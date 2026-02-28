import os
import redis
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

class Config:
    # --- Security ---
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # --- Database (Handle Render's 'postgres://' quirk) ---
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///quikflo_v3.db')
    if SQLALCHEMY_DATABASE_URI and SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Paystack Configuration ---
    PAYSTACK_PUBLIC_KEY = os.environ.get('PAYSTACK_PUBLIC_KEY', 'pk_test_your_public_key')
    PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', 'sk_test_your_secret_key')

    # --- Email Settings ---
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = ('QuikFlo HQ', os.environ.get('MAIL_USERNAME'))

    # --- Session Management & Redis Optimization ---
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_USE_SIGNER = True

    # Cookie Security Settings
    # SESSION_COOKIE_SECURE should be True in production with HTTPS
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'False') == 'True'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    @staticmethod
    def init_session(app_config):
        """
        Attempts to connect to Redis for session storage.
        Falls back to filesystem if Redis is unavailable (useful for Render Free Tier).
        """
        try:
            client = redis.from_url(app_config.REDIS_URL, socket_timeout=2)
            client.ping()
            app_config.SESSION_TYPE = 'redis'
            app_config.SESSION_REDIS = client
        except (redis.ConnectionError, redis.TimeoutError, ValueError):
            app_config.SESSION_TYPE = 'filesystem'
            app_config.SESSION_REDIS = None

# Initialize session logic
Config.init_session(Config)
