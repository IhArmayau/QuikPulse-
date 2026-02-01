import os
import sys
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta, timezone
from sqlalchemy import text

# Add current directory to path so it finds the 'app' package
sys.path.append(os.getcwd())

from app.app import create_app
from app.extensions import db
from app.models import User, Plan, Organization, SystemConfig

app = create_app()

def fix_postgresql_strftime():
    """Injects a compatibility function to make PostgreSQL support strftime"""
    try:
        db.session.execute(text("""
            CREATE OR REPLACE FUNCTION strftime(format text, date_time timestamp)
            RETURNS text AS $$
            BEGIN
                IF format = '%H' THEN RETURN TO_CHAR(date_time, 'HH24');
                ELSIF format = '%d' THEN RETURN TO_CHAR(date_time, 'DD');
                ELSIF format = '%m' THEN RETURN TO_CHAR(date_time, 'MM');
                ELSIF format = '%Y' THEN RETURN TO_CHAR(date_time, 'YYYY');
                ELSIF format = '%M' THEN RETURN TO_CHAR(date_time, 'MI');
                ELSE RETURN TO_CHAR(date_time, format);
                END IF;
            END;
            $$ LANGUAGE plpgsql;
        """))
        db.session.commit()
        print("🛠️ PostgreSQL strftime compatibility function installed.")
    except Exception as e:
        db.session.rollback()
        print(f"⚠️ Note: Could not inject strftime function: {e}")

def bootstrap():
    with app.app_context():
        print("🛠️ Starting QuikFlo Pulse Bootstrap...")

        # 0. Ensure Tables Exist
        db.create_all()
        fix_postgresql_strftime()

        # 1. Initialize System Config
        sys_config = SystemConfig.query.first()
        if not sys_config:
            sys_config = SystemConfig(maintenance_mode=False)
            db.session.add(sys_config)
            print("✅ System Config initialized.")

        # 2. SaaS Plans
        print("💳 Seeding SaaS Plans...")
        plans_data = [
            {"name": "Starter", "price": 5000.0, "invoice_limit": 500, "deliveries_per_month": 150, "max_branches": 2, "staff_limit": 5, "customers": 500, "inventory_products": 1000, "branding": False},
            {"name": "Business", "price": 15000.0, "invoice_limit": 2000, "deliveries_per_month": 1000, "max_branches": 5, "staff_limit": 15, "customers": 2000, "inventory_products": 2000, "branding": True},
            {"name": "Premium", "price": 35000.0, "invoice_limit": 999999, "deliveries_per_month": 999999, "max_branches": 20, "staff_limit": 999999, "customers": 10000, "inventory_products": 999999, "branding": True}
        ]

        for p_data in plans_data:
            existing_plan = Plan.query.filter_by(name=p_data["name"]).first()
            if not existing_plan:
                new_plan = Plan(**p_data)
                db.session.add(new_plan)
                print(f"📦 Plan '{p_data['name']}' added.")

        db.session.flush()
        premium_plan = Plan.query.filter_by(name="Premium").first()

        # 3. Create the Founder Organization (HQ)
        hq = Organization.query.filter_by(slug="hq").first()
        if not hq:
            hq = Organization(
                name="QuikFlo",
                slug="hq",
                address="Kano, Nigeria",
                phone="0800-PULSE",
                plan_type="Premium",  # Critical for OfflineUser stub
                is_active=True
            )
            db.session.add(hq)
            db.session.flush()
            print("✅ HQ Organization (QuikFlo) created.")

        # 4. Create Habibu (The Founder) - Optimized for Offline Mode
        founder_email = "habibuarmayau@gmail.com"
        founder = User.query.filter_by(email=founder_email).first()
        if not founder:
            founder = User(
                name="Habibu",
                username="Habibu",
                email=founder_email,
                password=generate_password_hash("H4b!b0Ar9486"),
                role="founder",       # Matches OfflineUser role check
                is_founder=True,      # Matches OfflineUser founder check
                is_verified=True,     # Bypasses login activation blocks
                is_active=True,
                org_id=hq.id,
                plan_id=premium_plan.id if premium_plan else None,
                plan_name="Premium",  # Saved to session for offline plan checks
                subscription_end=datetime.now(timezone.utc) + timedelta(days=36500)
            )
            db.session.add(founder)
            print(f"👤 Founder account for {founder.name} created (Offline Ready).")
        else:
            # Update existing founder to ensure offline compatibility
            founder.role = "founder"
            founder.is_founder = True
            founder.is_verified = True
            if premium_plan:
                founder.plan_id = premium_plan.id
                founder.plan_name = "Premium"
            print(f"🔄 Synced {founder.name}'s account for Offline Architecture.")

        db.session.commit()
        print("\n🚀 SUCCESS: QuikFlo Pulse Bootstrap Complete!")

if __name__ == "__main__":
    bootstrap()
