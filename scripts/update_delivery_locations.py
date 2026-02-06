import time
import random
from app.app import create_app  # Ensure path matches your project structure
from app.extensions import db
from app.models import Delivery, DeliveryHistory

app = create_app()

# KANO LANDMARKS
KANO_AIRPORT = (12.0475, 8.5246)

def simulate_movement():
    with app.app_context():
        print("🚀 Kano Fleet Engine Active. Moving toward MAKIA...")
        
        while True:
            # Only move deliveries that are 'In Transit'
            active_deliveries = Delivery.query.filter_by(status='In Transit').all()

            if not active_deliveries:
                print("💤 No active shipments. Set a delivery to 'In Transit' in the dashboard.")

            for d in active_deliveries:
                # 1. CALCULATE DIRECTION
                # We move the truck 0.5% of the way toward the Airport in each tick
                lat_step = (KANO_AIRPORT[0] - d.latitude) * 0.005
                lng_step = (KANO_AIRPORT[1] - d.longitude) * 0.005
                
                # 2. ADD "TRAFFIC" VARIANCE
                # This small random noise makes the path look like real streets
                # and occasionally triggers the "Off-Course" alert if noise is high
                noise_lat = random.uniform(-0.0001, 0.0001)
                noise_lng = random.uniform(-0.0001, 0.0001)

                d.latitude += lat_step + noise_lat
                d.longitude += lng_step + noise_lng

                # 3. DYNAMIC ETA
                # In a real app, you'd calculate this based on distance/speed
                if d.eta_minutes > 1:
                    d.eta_minutes -= 1
                elif d.eta_minutes <= 1 and abs(d.latitude - KANO_AIRPORT[0]) < 0.001:
                    d.status = "Delivered"
                    print(f"✅ Order #{d.order_number} arrived at Airport.")

                # 4. LOG HISTORY (For the breadcrumb trail)
                history = DeliveryHistory(
                    delivery_id=d.id,
                    lat=d.latitude,
                    lng=d.longitude
                )
                db.session.add(history)

            db.session.commit()
            print(f"📍 Updated {len(active_deliveries)} units...")
            time.sleep(5)

if __name__ == "__main__":
    try:
        simulate_movement()
    except KeyboardInterrupt:
        print("\n🛑 Simulation stopped by user.")
