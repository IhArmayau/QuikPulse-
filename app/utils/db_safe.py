# app/utils/db_safe.py
from sqlalchemy.exc import SQLAlchemyError
from flask import current_app

def db_safe(func, fallback=None):
    """
    Executes a DB query/function safely.
    If DB is down, returns `fallback`.
    """
    try:
        return func()
    except SQLAlchemyError as e:
        # Optionally log once per request/session
        current_app.logger.warning(f"DB offline: {e}. Using fallback.")
        return fallback
