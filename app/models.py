from app.extensions import db
from flask_login import UserMixin
from datetime import datetime, timezone, time
from flask import current_app, session
from itsdangerous import URLSafeTimedSerializer as Serializer
import uuid

# --- SYSTEM & CONFIG MODELS ---
class SystemConfig(db.Model):
    __tablename__ = 'system_config'
    id = db.Column(db.Integer, primary_key=True)
    maintenance_mode = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class ActivityLog(db.Model):
    __tablename__ = 'activity_log'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    action = db.Column(db.String(100), nullable=False)
    target = db.Column(db.String(100), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class DeviceSyncLog(db.Model):
    __tablename__ = 'device_sync_log'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    device_id = db.Column(db.String(100), nullable=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    status = db.Column(db.String(20), default="Success")
    details = db.Column(db.String(255), nullable=True)

# --- BROADCAST MODELS ---
class Broadcast(db.Model):
    __tablename__ = 'broadcast'
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(20), default="update")
    link = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    reads = db.relationship('BroadcastRead', backref='broadcast', lazy='selectin', cascade="all, delete-orphan")

class BroadcastRead(db.Model):
    __tablename__ = 'broadcast_read'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    broadcast_id = db.Column(db.Integer, db.ForeignKey('broadcast.id'), nullable=False, index=True)
    read_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

# --- SAAS & AUTH MODELS ---
class Organization(db.Model):
    __tablename__ = 'organization'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=False, nullable=False)
    slug = db.Column(db.String(150), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    logo_path = db.Column(db.String(500), nullable=True)
    cac_path = db.Column(db.String(500), nullable=True)
    primary_color = db.Column(db.String(10), default="#4f46e5")
    address = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    tax_rate = db.Column(db.Float, default=7.5)
    plan_type = db.Column(db.String(20), default="Starter")
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    sender_id = db.Column(db.String(20), nullable=True, default="QuikFlo")
    sender_id_status = db.Column(db.String(20), default="Pending")
    termii_key = db.Column(db.String(255), nullable=True)
    rc_number = db.Column(db.String(100), nullable=True)
    is_verified = db.Column(db.Boolean, default=False)
    bank_name = db.Column(db.String(100), nullable=True)
    account_number = db.Column(db.String(50), nullable=True)
    account_name = db.Column(db.String(150), nullable=True)
    whatsapp_number = db.Column(db.String(50), nullable=True)
    welcome_text = db.Column(db.String(255), nullable=True)
    store_description = db.Column(db.Text, nullable=True)
    store_enabled = db.Column(db.Boolean, default=True)
    referral_enabled = db.Column(db.Boolean, default=False)
    growth_credits = db.Column(db.Integer, default=100)
    city = db.Column(db.String(100), default="Kano")

    plan = db.relationship('Plan', backref='organizations')
    branches = db.relationship('Branch', backref='organization', lazy='selectin', cascade="all, delete-orphan")
    users = db.relationship('User', backref='organization', lazy='selectin')
    customers = db.relationship('Customer', backref='organization', lazy='selectin')
    deliveries = db.relationship('Delivery', backref='organization', lazy='selectin')
    invoices = db.relationship('Invoice', backref='organization', lazy='selectin')
    products = db.relationship('Product', backref='organization', lazy='selectin')
    expenses = db.relationship('Expense', backref='organization', lazy='selectin')
    goals = db.relationship('SalesGoal', backref='organization', lazy='selectin')
    transactions = db.relationship('Transaction', backref='organization', lazy='selectin')
    activity_logs = db.relationship('ActivityLog', backref='organization', lazy='selectin')
    reviews = db.relationship('Review', backref='organization', lazy='selectin', cascade="all, delete-orphan")

class Branch(db.Model):
    __tablename__ = 'branch'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200), nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    products = db.relationship('Product', backref='branch', lazy='selectin')

class User(db.Model, UserMixin):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password = db.Column(db.String(200), nullable=False)
    phone_number = db.Column(db.String(20), nullable=True)
    role = db.Column(db.String(20), default="admin")
    is_founder = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    is_verified = db.Column(db.Boolean, default=False)
    availability_status = db.Column(db.String(20), default="Available")
    signature_data = db.Column(db.Text, nullable=True)
    plan_name = db.Column(db.String(50), default="Starter")
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=True)
    subscription_end = db.Column(db.DateTime, nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)
    
    # ADDED: This fixes the AttributeError on /founder/dashboard
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    branch = db.relationship('Branch', backref='staff', lazy='selectin', foreign_keys=[branch_id])
    stock_logs = db.relationship('StockLog', backref='user', lazy='selectin')
    sync_logs = db.relationship('DeviceSyncLog', backref='user', lazy='selectin')
    broadcast_reads = db.relationship('BroadcastRead', backref='user', lazy='selectin')
    user_activity_logs = db.relationship('ActivityLog', backref='user', lazy='selectin')
    expenses = db.relationship('Expense', backref='recorded_by', lazy='selectin')

    def get_token(self, salt='security-token'):
        s = Serializer(current_app.config['SECRET_KEY'])
        return s.dumps({'user_id': self.id}, salt=salt)

    @staticmethod
    def verify_token(token, salt='security-token', expires_sec=1800):
        s = Serializer(current_app.config['SECRET_KEY'])
        try:
            user_id = s.loads(token, salt=salt, max_age=expires_sec)['user_id']
        except:
            return None
        return User.query.get(user_id)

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

    @property
    def invoice_limit(self):
        if self.organization and self.organization.plan:
            return self.organization.plan.invoice_limit
        return 50

    @property
    def deliveries_per_month(self):
        if self.organization and self.organization.plan:
            return self.organization.plan.deliveries_per_month
        return 20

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
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=True, index=True)
    amount = db.Column(db.Float, nullable=False)
    reference = db.Column(db.String(100), unique=True, nullable=True, index=True)
    provider = db.Column(db.String(50), default='paystack')
    plan_name = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class SubscriptionRequest(db.Model):
    __tablename__ = 'subscription_request'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('plan.id'), nullable=False)
    proof_img = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), default="Pending")
    request_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    plan = db.relationship('Plan', backref='subscription_requests')
    organization = db.relationship('Organization', backref='sub_requests')

class Product(db.Model):
    __tablename__ = 'product'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    sku = db.Column(db.String(50), nullable=False)
    category = db.Column(db.String(100), default="General")
    price = db.Column(db.Float, default=0.0)
    cost_price = db.Column(db.Float, default=0.0)
    stock_quantity = db.Column(db.Integer, default=0)
    min_stock_level = db.Column(db.Integer, default=5)
    is_visible_on_store = db.Column(db.Boolean, default=True)
    is_deleted = db.Column(db.Boolean, default=False)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)
    synced = db.Column(db.Boolean, default=True)
    network_visibility = db.Column(db.Boolean, default=True)
    clicks = db.Column(db.Integer, default=0)
    gallery = db.relationship('ProductImage', backref='product', lazy='selectin', cascade="all, delete-orphan")
    stock_history = db.relationship('StockLog', backref='product', lazy='selectin', cascade="all, delete-orphan")
    reviews = db.relationship('Review', backref='product', lazy='selectin', cascade="all, delete-orphan")

class ProductImage(db.Model):
    __tablename__ = 'product_image'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    image_path = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class Review(db.Model):
    __tablename__ = 'review'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    customer_name = db.Column(db.String(150), default='Anonymous')
    rating = db.Column(db.Integer, nullable=False, default=5)
    comment = db.Column(db.Text, nullable=True)
    is_approved = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class Customer(db.Model):
    __tablename__ = 'customer'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(150), nullable=True)
    mode = db.Column(db.String(20), default="retail")
    balance = db.Column(db.Float, default=0.0)
    credit_limit = db.Column(db.Float, default=0.0)
    latitude = db.Column(db.Float, default=12.0022)
    longitude = db.Column(db.Float, default=8.5920)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    synced = db.Column(db.Boolean, default=True)

class Invoice(db.Model):
    __tablename__ = 'invoice'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(50), nullable=False, index=True)
    total = db.Column(db.Float, default=0.0)
    tax_amount = db.Column(db.Float, default=0.0)
    tax_rate = db.Column(db.Float, default=7.5)
    status = db.Column(db.String(50), default="Unpaid")
    source = db.Column(db.String(20), default="pos")
    payment_method = db.Column(db.String(50), nullable=True)
    date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    signature = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=True, index=True)
    synced = db.Column(db.Boolean, default=True)
    referred_by = db.Column(db.String(50), nullable=True)
    customer = db.relationship('Customer', backref='invoices_list')
    branch = db.relationship('Branch', backref='invoices_list')
    items = db.relationship('InvoiceItem', backref='invoice', lazy='selectin', cascade="all, delete-orphan")

class InvoiceItem(db.Model):
    __tablename__ = 'invoice_item'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), index=True)
    quantity = db.Column(db.Integer)
    unit_price = db.Column(db.Float)
    subtotal = db.Column(db.Float)
    product = db.relationship('Product', lazy='selectin')

class StockLog(db.Model):
    __tablename__ = 'stock_log'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    change_amount = db.Column(db.Integer)
    reason = db.Column(db.String(200))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class Delivery(db.Model):
    __tablename__ = 'delivery'
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(50), nullable=False, index=True)
    status = db.Column(db.String(50), default="Pending")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    synced = db.Column(db.Boolean, default=True)
    creator = db.relationship('User', foreign_keys=[user_id], backref='created_deliveries')
    driver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    driver = db.relationship('User', foreign_keys=[driver_id], backref='assigned_deliveries')
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=True)
    customer = db.relationship('Customer', backref='deliveries')
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), nullable=True)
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
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(255), nullable=True)
    category = db.Column(db.String(50), default="General")
    synced = db.Column(db.Boolean, default=True)
    date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class SalesGoal(db.Model):
    __tablename__ = 'sales_goal'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), index=True)
    target_amount = db.Column(db.Float)
    start_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    end_date = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)

class Milestone(db.Model):
    __tablename__ = 'milestone'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    event_title = db.Column(db.String(100), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class MessageLog(db.Model):
    __tablename__ = 'message_log'
    id = db.Column(db.Integer, primary_key=True)
    org_id = db.Column(db.Integer, db.ForeignKey('organization.id'), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='Sent')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    customer = db.relationship('Customer', backref=db.backref('message_history', lazy='dynamic', cascade="all, delete-orphan"))
