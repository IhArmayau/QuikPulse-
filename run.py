import os
from app.app import create_app
from app.extensions import db
from app.models import Plan, User, Organization
from werkzeug.security import generate_password_hash

app = create_app()

def seed_database_logic():
    """Logic to setup plans and admin user on first run"""
    # 1. Setup Subscription Plans
    plans_data = [
        {
            "name": "Starter", "price": 5000.0, "invoice_limit": 100,
            "deliveries_per_month": 50, "max_branches": 1, "staff_limit": 2,
            "inventory_products": 100, "branding": False
        },
        {
            "name": "Business", "price": 15000.0, "invoice_limit": 1000,
            "deliveries_per_month": 500, "max_branches": 3, "staff_limit": 10,
            "inventory_products": 1000, "branding": True
        },
        {
            "name": "Premium", "price": 35000.0, "invoice_limit": 999999,
            "deliveries_per_month": 999999, "max_branches": 10, "staff_limit": 50,
            "inventory_products": 999999, "branding": True
        }
    ]

    print("🌱 Seeding plans into the database...")
    for p_data in plans_data:
        plan = Plan.query.filter_by(name=p_data['name']).first()
        if not plan:
            plan = Plan(**p_data)
            db.session.add(plan)
            print(f"Created {p_data['name']} plan.")
        else:
            for key, value in p_data.items():
                setattr(plan, key, value)
            print(f"Updated {p_data['name']} plan.")
    
    db.session.commit()

    # 2. Setup Your Admin Login
    admin_email = "habibuarmayau@gmail.com"
    if not User.query.filter_by(email=admin_email).first():
        print(f"👤 Creating admin account for {admin_email}...")
        
        # Create default organization
                        org = Organization(name="QuikPulse HQ", slug="quikpulse-hq")
        db.session.add(org)
        db.session.commit()
        
        # Create user linked to Premium plan
        premium = Plan.query.filter_by(name='Premium').first()
        admin_user = User(
            email=admin_email,
            password=generate_password_hash("H4b!b0Ar9486"), 
            role='admin',
            organization_id=org.id,
            plan_id=premium.id if premium else None
        )
        db.session.add(admin_user)
        db.session.commit()
        print("✅ Admin account created successfully!")

# --- AUTO-INITIALIZE ON STARTUP ---
with app.app_context():
    try:
        print("🛠️ Syncing Database Tables...")
        db.create_all()
        seed_database_logic()
    except Exception as e:
        print(f"⚠️ Startup Notice: {e}")

if __name__ == "__main__":
    # Render provides the port via environment variable
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
