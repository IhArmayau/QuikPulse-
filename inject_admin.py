import psycopg2
from werkzeug.security import generate_password_hash

DB_URL = "postgres://avnadmin:AVNS_ET3noHQcRMhtGnENg2h@pg-3328c748-habibuarmayau-98cb.f.aivencloud.com:23710/defaultdb?sslmode=require"

def inject():
    try:
        conn = psycopg2.connect(DB_URL)
        cur = conn.cursor()

        # 1. Ensure the organization exists (using 'slug' as required by your model)
        print("🏢 Setting up organization...")
        cur.execute("""
            INSERT INTO organization (name, slug, is_active, is_verified) 
            VALUES ('QuikPulse HQ', 'quikpulse-hq', True, True) 
            ON CONFLICT (name) DO UPDATE SET name=EXCLUDED.name 
            RETURNING id;
        """)
        org_id = cur.fetchone()[0]

        # 2. Get the Premium Plan ID (assuming plans are already seeded)
        cur.execute("SELECT id FROM plan WHERE name = 'Premium' LIMIT 1;")
        plan_result = cur.fetchone()
        plan_id = plan_result[0] if plan_result else None

        # 3. Create the Admin User
        print("👤 Injecting admin account...")
        admin_email = "habibuarmayau@gmail.com"
        hashed_pw = generate_password_hash("H4b!b0Ar9486")
        
        # Note: using 'org_id' as found in your models.py
        cur.execute("""
            INSERT INTO "user" (username, name, email, password, role, is_founder, is_active, is_verified, org_id, plan_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING;
        """, ("admin_habibu", "Habibu Admin", admin_email, hashed_pw, 'admin', True, True, True, org_id, plan_id))

        conn.commit()
        print("✅ SUCCESS: Admin credentials injected directly into Aiven!")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"❌ ERROR: {e}")

if __name__ == "__main__":
    inject()
