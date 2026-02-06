import os
from datetime import datetime, timedelta, timezone
from werkzeug.security import generate_password_hash
from app import create_app
from app.extensions import db
from app.models import (
    User, Organization, Branch, Plan, SystemConfig,
    Product, Customer, Invoice, InvoiceItem, Milestone, Delivery,
    Broadcast, BroadcastRead, StockLog
)

DUMMY_SIGNATURE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGQAAAAyCAYAAACqNK6UAAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAAsTAAALEwEAmpwYAAAAB3RJTUUH5QYCFg0S9wJ6AAAAZ0lEQVRo3u3SshEAIAzEwA9U8E9VpYAnOALskpnc7p0REf9S1S1X96Eq"

def seed_database():
    app = create_app()
    with app.app_context():
        print("🧹 Wiping and Rebuilding Production Database...")
        db.drop_all()
        db.create_all()

        # 1. System Config
        db.session.add(SystemConfig(maintenance_mode=False))

        # 2. SaaS Plans (Starter, Business, Premium)
        print("💳 Seeding SaaS Plans...")
        starter = Plan(
            name="Starter",
            price=5000.0,
            invoice_limit=500,
            deliveries_per_month=150,
            max_branches=2,
            staff_limit=5,
            customers=500,
            inventory_products=1000,
            branding=False
        )
        business = Plan(
            name="Business",
            price=15000.0,
            invoice_limit=2000,
            deliveries_per_month=1000,
            max_branches=5,
            staff_limit=15,
            customers=2000,
            inventory_products=2000,
            branding=True
        )
        premium = Plan(
            name="Premium",
            price=35000.0,
            invoice_limit=999999,
            deliveries_per_month=999999,
            max_branches=20,
            staff_limit=999999,
            customers=10000,
            inventory_products=999999,
            branding=True
        )

        db.session.add_all([starter, business, premium])
        db.session.commit()

        # 3. System Founder
        print("👑 Seeding Founder Account...")
        founder_org = Organization(name="QuikFlo System", slug="quikflo-hq", plan_type="System")
        db.session.add(founder_org)
        db.session.flush()

        founder = User(
            username="founder",
            name="QuikFlo Founder",
            email="founder@quikflo.com",
            password=generate_password_hash("founder123"),
            role="founder",
            is_founder=True,
            is_verified=True, # Bypass verification for test seed
            org_id=founder_org.id
        )
        db.session.add(founder)

        # 4. Global Broadcasts
        print("📢 Seeding Founder Broadcasts...")
        welcome_msg = Broadcast(
            content="Welcome to QuikFlo Pulse! Email recovery and activation protocols are now active.",
            category="update",
            link="https://quikflo.com/changelog"
        )
        db.session.add(welcome_msg)

        # 5. Standard Organization
        print("🏢 Seeding Test Organization...")
        org = Organization(name="QuikFlo Kano Ltd", slug="quikflo-kano", plan_type="Business", plan_id=business.id)
        db.session.add(org)
        db.session.flush()

        # 6. Branch
        branch = Branch(name="Kano Central Depot", org_id=org.id)
        db.session.add(branch)
        db.session.flush()

        # 7. Organization Users
        print("👤 Seeding Org Admin and Driver...")
        admin = User(
            username="admin",
            name="Ahmad Kano",
            email="admin@kano.com",
            password=generate_password_hash("admin123"),
            role="admin",
            is_verified=True, # Bypass verification for test seed
            org_id=org.id,
            branch_id=branch.id,
            plan_id=business.id,
            plan_name="Business",
            subscription_end=datetime.now(timezone.utc) + timedelta(days=365)
        )

        driver = User(
            username="driver1",
            name="Sani Pilot",
            email="driver1@kano.com",
            password=generate_password_hash("driver123"),
            role="driver",
            is_verified=True, # Bypass verification for test seed
            phone_number="08012345678",
            org_id=org.id,
            branch_id=branch.id
        )
        db.session.add_all([admin, driver])
        db.session.commit()

        # 8. Products with Stock Logs
        print("📦 Seeding Products & History...")
        products_to_create = [
            {"name": "Industrial Engine Oil", "sku": "OIL-001", "cat": "Automotive", "p": 15000.0, "c": 12000.0, "q": 100},
            {"name": "Heavy Duty Filter", "sku": "FIL-99", "cat": "Hardware", "p": 4500.0, "c": 3000.0, "q": 50}
        ]

        for p_info in products_to_create:
            p = Product(
                name=p_info["name"],
                sku=p_info["sku"],
                category=p_info["cat"],
                price=p_info["p"],
                cost_price=p_info["c"],
                stock_quantity=p_info["q"],
                org_id=org.id,
                branch_id=branch.id
            )
            db.session.add(p)
            db.session.flush()

            log = StockLog(
                product_id=p.id,
                user_id=admin.id,
                change_amount=p_info["q"],
                reason="Initial Stock Setup",
                timestamp=datetime.now(timezone.utc)
            )
            db.session.add(log)

        # 9. Customers
        print("👥 Seeding Customers...")
        c1 = Customer(
            name="Aliko General Stores",
            phone="07011223344",
            email="aliko@stores.com",
            balance=25000.0,
            org_id=org.id,
            user_id=admin.id,
            latitude=12.0000,
            longitude=8.5000
        )
        db.session.add(c1)
        db.session.flush()

        # 10. Active Delivery
        print("🚚 Seeding Active Delivery...")
        test_delivery = Delivery(
            order_number="QF-1001",
            status="In Transit",
            org_id=org.id,
            user_id=admin.id,
            driver_id=driver.id,
            customer_id=c1.id,
            battery_level=100
        )
        db.session.add(test_delivery)
        db.session.commit()

        print("\n" + "="*30)
        print("✅ PRODUCTION DATABASE READY")
        print("="*30)
        print(f"FOUNDER: founder / founder123")
        print(f"ADMIN:   admin / admin123")
        print(f"DRIVER:  driver1 / driver123")
        print("="*30)

if __name__ == "__main__":
    seed_database()
