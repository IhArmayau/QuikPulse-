# test_invoice_limits.py
from app import create_app
from app.extensions import db
from app.models import Organization, Invoice
from app.utils.usage_guard import check_invoice_limit
from datetime import datetime, timezone

app = create_app()

def reset_invoices(org):
    """Deletes all invoices for the org for this month."""
    now = datetime.now(timezone.utc)
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    deleted = Invoice.query.filter(
        Invoice.org_id == org.id,
        Invoice.date >= start_of_month
    ).delete()
    db.session.commit()
    print(f"✅ Invoices reset for this month for {org.name} ({deleted} deleted)")

def test_plan(org):
    """Attempt to create 7 invoices to test plan limits."""
    print(f"\n🔹 Testing plan: {org.plan_type.upper()} (Org ID: {org.id})")
    reset_invoices(org)

    for i in range(1, 8):
        if check_invoice_limit(org):
            print(f"🚫 Invoice {i} blocked by plan limit!")
        else:
            inv = Invoice(
                invoice_number=f"TEST-{i}",
                total=100,
                status="Paid",
                date=datetime.now(timezone.utc),
                org_id=org.id,
                user_id=1  # assuming admin user exists
            )
            db.session.add(inv)
            db.session.commit()
            print(f"✅ Invoice {i} created successfully")

if __name__ == "__main__":
    with app.app_context():
        orgs = Organization.query.all()
        for org in orgs:
            test_plan(org)

        print("\n✅ All plan tests complete!")
