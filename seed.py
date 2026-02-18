import os
from app.app import create_app
from app.extensions import db
from app.models import Plan

# Create the app instance using the correct path
app = create_app()

def seed_plans():
    plans = [
        {
            "name": "Starter",
            "price": 5000.0,
            "invoice_limit": 100,
            "deliveries_per_month": 50,
            "max_branches": 1,
            "staff_limit": 2,
            "inventory_products": 100,
            "branding": False
        },
        {
            "name": "Business",
            "price": 15000.0,
            "invoice_limit": 1000,
            "deliveries_per_month": 500,
            "max_branches": 3,
            "staff_limit": 10,
            "inventory_products": 1000,
            "branding": True
        },
        {
            "name": "Premium",
            "price": 35000.0,
            "invoice_limit": 999999,
            "deliveries_per_month": 999999,
            "max_branches": 10,
            "staff_limit": 50,
            "inventory_products": 999999,
            "branding": True
        }
    ]

    with app.app_context():
        print("🌱 Seeding plans into the database...")
        for p_data in plans:
            # Check if plan already exists by name
            plan = Plan.query.filter_by(name=p_data['name']).first()
            
            if not plan:
                # Create new plan if it doesn't exist
                plan = Plan(**p_data)
                db.session.add(plan)
                print(f"Created {p_data['name']} plan.")
            else:
                # Update existing plan with newest prices/limits
                for key, value in p_data.items():
                    setattr(plan, key, value)
                print(f"Updated {p_data['name']} plan details.")

        db.session.commit()
        print("✅ Plans seeded successfully!")

if __name__ == "__main__":
    seed_plans()
