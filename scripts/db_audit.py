import os
import sys
from app import create_app

sys.path.append(os.getcwd())
try:
    from app import db
except ImportError:
    from app.extensions import db

app = create_app()

def repair_links():
    with app.app_context():
        from app.models import SubscriptionRequest
        
        # This is your specific Cloudinary address
        BASE_URL = "https://res.cloudinary.com/dn4ymfd8x/image/upload/"
        
        requests = SubscriptionRequest.query.all()
        
        for req in requests:
            # If the link doesn't start with http, it's just a filename
            if req.proof_img and not req.proof_img.startswith('http'):
                old_filename = req.proof_img
                req.proof_img = f"{BASE_URL}{old_filename}"
                print(f"Fixed: {old_filename} -> {req.proof_img}")
        
        db.session.commit()
        print("\n--- Success! Refresh your dashboard. ---")

if __name__ == "__main__":
    repair_links()
