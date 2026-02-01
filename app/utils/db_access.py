# app/utils/db_access.py
from app.models import db_safe, OfflineUser, DBGuard

def safe_query(func, fallback=None):
    """Wrap DB queries to automatically fallback if DB is offline."""
    return db_safe(func, fallback=fallback)
