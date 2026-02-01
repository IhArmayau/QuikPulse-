from datetime import datetime, timezone
import time
import logging
from flask import current_app, session
from flask_login import UserMixin
from itsdangerous import URLSafeTimedSerializer as Serializer
from sqlalchemy.exc import SQLAlchemyError, InterfaceError, OperationalError
from app.extensions import db

# -------------------------
# DATABASE GUARD (Circuit Breaker)
# -------------------------
class DBGuard:
    """Manages global DB health state to prevent timeout hangs and log spam."""
    _is_offline = False
    _last_check = 0
    _check_interval = 20  # Seconds to wait before retrying the DB after a failure

    @classmethod
    def is_live(cls):
        if cls._is_offline and (time.time() - cls._last_check < cls._check_interval):
            return False
        return True

    @classmethod
    def mark_offline(cls, error=None):
        if not cls._is_offline:
            current_app.logger.error(f"DATABASE OFFLINE: {error}")
            cls._is_offline = True
        cls._last_check = time.time()

    @classmethod
    def mark_online(cls):
        if cls._is_offline:
            current_app.logger.info("DATABASE RESTORED: Resuming normal operations.")
            cls._is_offline = False

def db_safe(func, fallback=None):
    """Executes a DB query safely. If DB is down, returns `fallback` immediately."""
    if not DBGuard.is_live():
        return fallback
    try:
        result = func()
        DBGuard.mark_online()
        return result
    except (SQLAlchemyError, InterfaceError, OperationalError) as e:
        db.session.rollback()
        DBGuard.mark_offline(e)
        return fallback

# -------------------------
# OfflineUser Fallback
# -------------------------
class OfflineUser:
    """
    Robust User stub to allow Flask-Login and template rendering 
    when the database is offline. Pulls from session storage.
    """
    last_warn_time = 0

    def __init__(self, user_id=None, org_id=None, username=None, role=None):
        # Identity
        self.id = int(user_id or session.get('_user_id', 0))
        self.org_id = org_id or session.get('org_id')
        self.username = username or session.get('username', 'offline_user')
        self.name = session.get('user_name', self.username)
        self.email = session.get('user_email', 'offline@quikflo.app')

        # Permissions & Status
        self.role = role or session.get('role', 'staff')
        self.is_active = True
        self.is_verified = True
        self.is_founder = session.get('is_founder', False)
        self.plan_name = session.get('plan_name', 'Starter')

        # Relations Stubs
        self.branch = None
        self.branch_id = session.get('branch_id')
        self.phone_number = session.get('phone_number', "")

        # Organization stub for templates
        class StubOrg:
            def __init__(self, name):
                self.name = name
        self.organization = StubOrg(session.get('org_name', 'Offline Mode'))

        # Throttled Warning
        now = time.time()
        if now - OfflineUser.last_warn_time > 10:
            current_app.logger.warning(f"DB Connection Lost. User {self.id} switched to OfflineUser Stub.")
            OfflineUser.last_warn_time = now

    @property
    def is_authenticated(self): return True
    @property
    def is_anonymous(self): return False
    def get_id(self): return str(self.id)

    @property
    def subscription_active(self):
        # Force True in offline mode to prevent UI lockouts
        return True

    @property
    def has_active_subscription(self):
        return True

    def has_role(self, role_name):
        return self.role == role_name.lower()

# -------------------------
# SYSTEM & CONFIG MODELS
# -------------------------
class SystemConfig(db.Model):
    __tablename__ = 'system_config'
    id = db.Column(db.Integer, primary_key=True)
    maintenance_mode = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), 
                         onupdate=lambda: datetime.now(timezone.utc))

class ActivityLog(db.Model):
    __tablename__ = 'activity_log'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    action = db.Column(db.String(100), nullable=False, index=True)
    target = db.Column(db.String(100), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class DeviceSyncLog(db.Model):
    __tablename__ = 'device_sync_log'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    device_id = db.Column(db.String(100), nullable=True, index=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    status = db.Column(db.String(20), default="Success", index=True)
    details = db.Column(db.String(255), nullable=True)

# -------------------------
# BROADCAST MODELS
# -------------------------
class Broadcast(db.Model):
    __tablename__ = 'broadcast'
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(20), default="update", index=True)
    link = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    reads = db.relationship('BroadcastRead', backref='broadcast', lazy=True, cascade="all, delete-orphan")

class BroadcastRead(db.Model):
    __tablename__ = 'broadcast_read'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    broadcast_id = db.Column(db.Integer, db.ForeignKey('broadcast.id'), nullable=False, index=True)
    read_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

# -------------------------
# SAAS & AUTH MODELS
# -------------------------
class Organization(db.Model):
    __tablename__ = 'organization'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    slug = db.Column(db.String(150), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), 
                         onupdate=lambda: datetime.now(timezone.utc))
    logo_path = db.Column(db.String(500), nullable=True)
    address = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    tax_rate = db.Column(db.Float, default=7.5)
    plan_type = db.Column(db.String(20), default="Starter", index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    sender_id = db.Column(db.String(20), nullable=True, default="QuikFlo")

    plan = db.relationship('Plan', backref='organizations')
    branches = db.relationship('Branch', backref='organization', lazy=True, cascade="all, delete-orphan")
    users = db.relationship('User', backref='organization', lazy=True)
    customers = db.relationship('Customer', backref='organization', lazy=True)
    deliveries = db.relationship('Delivery', backref='organization', lazy=True)
    invoices = db.relationship('Invoice', backref='organization', lazy=True)
    products = db.relationship('Product', backref='organization', lazy=True)
    expenses = db.relationship('Expense', backref='organization', lazy=True)
    goals = db.relationship('SalesGoal', backref='organization', lazy=True)
    transactions = db.relationship('Transaction', backref='organization', lazy=True)
    activity_logs = db.relationship('ActivityLog', backref='organization', lazy=True)

class Branch(db.Model):
    __tablename__ = 'branch'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200), nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    products = db.relationship('Product', backref='branch', lazy=True)

class User(db.Model, UserMixin):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password = db.Column(db.String(200), nullable=False)
    phone_number = db.Column(db.String(20), nullable=True)
    role = db.Column(db.String(20), default="admin", index=True)
    is_founder = db.Column(db.Boolean, default=False, index=True)
    is_active = db.Column(db.Boolean, default=True)
    is_verified = db.Column(db.Boolean, default=False)
    availability_status = db.Column(db.String(20), default="Available", index=True)
    signature_data = db.Column(db.String(500), nullable=True)
    plan_name = db.Column(db.String(50), default="Starter")
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=True)
    subscription_end = db.Column(db.DateTime, nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True, index=True)

    branch = db.relationship('Branch', backref='staff', lazy=True, foreign_keys=[branch_id])
    stock_logs = db.relationship('StockLog', backref='user', lazy=True)
    sync_logs = db.relationship('DeviceSyncLog', backref='user', lazy=True)
    broadcast_reads = db.relationship('BroadcastRead', backref='user', lazy=True)
    user_activity_logs = db.relationship('ActivityLog', backref='user', lazy=True)

    def get_token(self, salt='security-token'):
        s = Serializer(current_app.config['SECRET_KEY'])
        return s.dumps({'user_id': self.id}, salt=salt)

    @staticmethod
    def verify_token(token, salt='security-token', expires_sec=1800):
        if not DBGuard.is_live():
            return None
        s = Serializer(current_app.config['SECRET_KEY'])
        try:
            data = s.loads(token, salt=salt, max_age=expires_sec)
            return db_safe(lambda: User.query.get(data['user_id']))
        except:
            return None

    @property
    def subscription_active(self):
        if self.is_founder or self.role == 'founder' or session.get('impersonator_id'):
            return True
        if not self.subscription_end:
            return False
        end_date = self.subscription_end
        if end_date.tzinfo is None:
            end_date = end_date.replace(tzinfo=timezone.utc)
        return end_date > datetime.now(timezone.utc)

    @property
    def has_active_subscription(self):
        return self.subscription_active

# -------------------------
# PLAN & TRANSACTION MODELS
# -------------------------
class Plan(db.Model):
    __tablename__ = 'plan'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    price = db.Column(db.Float, default=0.0)
    invoice_limit = db.Column(db.Integer, default=100)
    deliveries_per_month = db.Column(db.Integer, default=50)
    max_branches = db.Column(db.Integer, default=1)
    staff_limit = db.Column(db.Integer, default=2)
    customers = db.Column(db.Integer, default=100)
    inventory_products = db.Column(db.Integer, default=100)
    pdf_export = db.Column(db.Boolean, default=True)
    branding = db.Column(db.Boolean, default=False)
    features = db.Column(db.Text, nullable=True)

class Transaction(db.Model):
    __tablename__ = 'transaction'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=True, index=True)
    amount = db.Column(db.Float, nullable=False)
    reference = db.Column(db.String(100), unique=True, nullable=True, index=True)
    provider = db.Column(db.String(50), default='paystack')
    plan_name = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), default='pending', index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class SubscriptionRequest(db.Model):
    __tablename__ = 'subscription_request'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=False)
    proof_img = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), default="Pending", index=True)
    request_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    plan = db.relationship('Plan', backref='subscription_requests')
    organization = db.relationship('Organization', backref='sub_requests')

# -------------------------
# BUSINESS LOGIC MODELS
# -------------------------
class Product(db.Model):
    __tablename__ = 'product'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    sku = db.Column(db.String(50), nullable=False, index=True)
    category = db.Column(db.String(100), default="General", index=True)
    price = db.Column(db.Float, default=0.0)
    cost_price = db.Column(db.Float, default=0.0)
    stock_quantity = db.Column(db.Integer, default=0)
    min_stock_level = db.Column(db.Integer, default=5)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True, index=True)
    synced = db.Column(db.Boolean, default=True, index=True)
    stock_history = db.relationship('StockLog', backref='product', lazy=True, cascade="all, delete-orphan")

class Customer(db.Model):
    __tablename__ = 'customer'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=True, index=True)
    email = db.Column(db.String(150), nullable=True)
    mode = db.Column(db.String(20), default="retail", index=True)
    balance = db.Column(db.Float, default=0.0)
    credit_limit = db.Column(db.Float, default=0.0)
    latitude = db.Column(db.Float, default=12.0022)
    longitude = db.Column(db.Float, default=8.5920)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    synced = db.Column(db.Boolean, default=True, index=True)

class Invoice(db.Model):
    __tablename__ = 'invoice'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(50), nullable=False, index=True)
    total = db.Column(db.Float, default=0.0)
    tax_amount = db.Column(db.Float, default=0.0)
    tax_rate = db.Column(db.Float, default=7.5)
    status = db.Column(db.String(50), default="Unpaid", index=True)
    payment_method = db.Column(db.String(50), nullable=True, index=True)
    date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    signature = db.Column(db.Text, nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=True, index=True)
    synced = db.Column(db.Boolean, default=True, index=True)
    
    customer = db.relationship('Customer', backref='invoices_list')
    branch = db.relationship('Branch', backref='invoices_list')
    items = db.relationship('InvoiceItem', backref='invoice', lazy=True, cascade="all, delete-orphan")

class InvoiceItem(db.Model):
    __tablename__ = 'invoice_item'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), index=True)
    quantity = db.Column(db.Integer)
    unit_price = db.Column(db.Float)
    subtotal = db.Column(db.Float)
    product = db.relationship('Product')

class StockLog(db.Model):
    __tablename__ = 'stock_log'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    change_amount = db.Column(db.Integer)
    reason = db.Column(db.String(200))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class Delivery(db.Model):
    __tablename__ = 'delivery'
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(50), nullable=False, index=True)
    status = db.Column(db.String(50), default="Pending", index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    synced = db.Column(db.Boolean, default=True, index=True)
    creator = db.relationship('User', foreign_keys=[user_id], backref='created_deliveries')
    driver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    driver = db.relationship('User', foreign_keys=[driver_id], backref='assigned_deliveries')
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=True, index=True)
    customer = db.relationship('Customer', backref='deliveries')
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), nullable=True, index=True)
    invoice = db.relationship('Invoice', backref='delivery')
    pickup_location = db.Column(db.String(200), default="Warehouse")
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    pickup_lat = db.Column(db.Float)
    pickup_lng = db.Column(db.Float)
    dest_lat = db.Column(db.Float)
    dest_lng = db.Column(db.Float)
    tracking_token = db.Column(db.String(100), unique=True, index=True)
    battery_level = db.Column(db.Integer, default=100)

class Expense(db.Model):
    __tablename__ = 'expense'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True, index=True)
    amount = db.Column(db.Float)
    category = db.Column(db.String(50), index=True)
    synced = db.Column(db.Boolean, default=True, index=True)
    date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class SalesGoal(db.Model):
    __tablename__ = 'sales_goal'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), index=True)
    target_amount = db.Column(db.Float)
    start_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    end_date = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)

class Milestone(db.Model):
    __tablename__ = 'milestone'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    event_title = db.Column(db.String(100), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
