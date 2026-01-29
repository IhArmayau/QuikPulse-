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

    # --- PRODUCTION ENGINE OPTIMIZATIONS (For 100k Users) ---
    SQLALCHEMY_ENGINE_OPTIONS = {
        # 'pool_size' is the number of permanent connections to keep open
        "pool_size": 10,
        # 'max_overflow' allows 20 extra connections during massive traffic spikes
        "max_overflow": 20,
        # 'pool_timeout' prevents the app from hanging forever if DB is busy
        "pool_timeout": 30,
        # 'pool_recycle' prevents "Lost connection to server" by refreshing connections hourly
        "pool_recycle": 1800,
        # 'pool_pre_ping' checks if a connection is alive before using it (Crucial for Render/Supabase)
        "pool_pre_ping": True,
    }

    # --- Cloudinary Settings ---
    CLOUDINARY_URL = os.environ.get('CLOUDINARY_URL')

    # --- Email Settings (SMTP) ---
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = (
        'QuikFlo HQ',
        os.environ.get('MAIL_DEFAULT_SENDER', os.environ.get('MAIL_USERNAME'))
    )

    # --- Session/Redis ---
    # Note: On Render, your REDIS_URL will start with rediss:// (double 's' for secure)
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379')
