import os
from dotenv import load_dotenv

# Load local .env file if it exists
load_dotenv()

class Config:
    # --- Security ---
    # In production, Render uses the SECRET_KEY from Environment Variables
    SECRET_KEY = os.environ.get('SECRET_KEY', 'quikflo-industrial-secret-2026')

    # --- Database (Supabase / Postgres) ---
    # Handle Render's 'postgres://' vs SQLAlchemy's 'postgresql://' requirement
    db_url = os.environ.get('DATABASE_URL', 'sqlite:///quikflo.db')
    
    if db_url and db_url.startswith("postgres://"):
        # SQLAlchemy 1.4+ requires 'postgresql://'
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    
    # If using Supabase direct connection (port 5432), adding +psycopg2 is recommended
    if "supabase.co" in db_url and "postgresql+psycopg2" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    SQLALCHEMY_DATABASE_URI = db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- PRODUCTION ENGINE OPTIMIZATIONS ---
    SQLALCHEMY_ENGINE_OPTIONS = {
        # 'pool_size' is the number of permanent connections to keep open
        "pool_size": 10,
        # 'max_overflow' allows extra connections during traffic spikes
        "max_overflow": 20,
        # 'pool_timeout' prevents the app from hanging if DB is busy
        "pool_timeout": 30,
        # 'pool_recycle' prevents stale connections by refreshing every 30 mins
        "pool_recycle": 1800,
        # 'pool_pre_ping' checks connection health before use (Crucial for Supabase)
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
    
    # Format: "Display Name <email@example.com>"
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', MAIL_USERNAME)

    # --- Session/Redis ---
    # For Render Redis: use 'rediss://' for SSL if required by your plan
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
